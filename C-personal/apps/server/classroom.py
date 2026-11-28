"""
TalkMateAI 課堂連線模組 (Classroom Mode)
=========================================
讓老師的「主機」產生 QR Code，學生用手機掃描後，各自與主機上的 3D 虛擬 AI 人物對話。

本模組負責：
  1. 學生連線管理（每位學生一個獨立 session：暱稱、對話記憶、角色、統計）
  2. 推理排隊（CPU 主機一次只跑 N 個推理，其餘學生排隊並收到「第幾位」通知）
  3. 找出學生該連的網址（PUBLIC_URL / Cloudflare Tunnel / ngrok / 區網 IP）
  4. 產生 QR Code（/qr.svg）
  5. 提供老師端儀表板（/host）與互動學習平台（/learn）

作者：王頌文（大同大學 通識「人工智能導論」教學用）
"""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

STATIC_DIR = Path(__file__).parent / "classroom_static"

# ──────────────────────────────── 參數（可用環境變數調整） ────────────────────────────────
SERVER_PORT = int(os.getenv("SERVER_PORT", "8000"))
SERVER_SCHEME = os.getenv("SERVER_SCHEME", "http")          # LAN HTTPS 模式時為 https
PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip().rstrip("/")  # 手動指定學生網址（最優先）
TUNNEL_LOG = os.getenv("TUNNEL_LOG", "")                     # cloudflared 的 log 檔，用來自動抓網址
MAX_STUDENTS = int(os.getenv("MAX_STUDENTS", "60"))          # 同時在線上限
MAX_CONCURRENT = int(os.getenv("MAX_CONCURRENT", "1"))       # 同時推理數（CPU 建議 1，GPU 可 2~4）
SAVE_IMAGES = os.getenv("SAVE_IMAGES", "0") == "1"           # 是否把學生鏡頭畫面存檔（預設不存，保護隱私）
HOST_TOKEN = os.getenv("HOST_TOKEN") or secrets.token_urlsafe(6)

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{3,40}$")


# ──────────────────────────────── 學生 Session ────────────────────────────────
@dataclass
class StudentSession:
    client_id: str
    nickname: str = "匿名同學"
    connected_at: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    avatar_id: str = "jessica"
    history: List[Dict[str, str]] = field(default_factory=list)  # LLM 對話記憶（只屬於這位學生）
    vision_on: bool = False
    turns: int = 0
    state: str = "idle"           # idle / queued / thinking / speaking
    latencies: List[float] = field(default_factory=list)
    last_text: str = ""
    websocket: Any = None
    task: Optional[asyncio.Task] = None
    stop_event: threading.Event = field(default_factory=threading.Event)

    def public(self, show_text: bool = False) -> Dict[str, Any]:
        avg = round(sum(self.latencies) / len(self.latencies), 1) if self.latencies else None
        d = {
            "client_id": self.client_id,
            "nickname": self.nickname,
            "online_sec": int(time.time() - self.connected_at),
            "idle_sec": int(time.time() - self.last_active),
            "avatar_id": self.avatar_id,
            "turns": self.turns,
            "state": self.state,
            "vision_on": self.vision_on,
            "avg_latency": avg,
        }
        if show_text:
            d["last_text"] = self.last_text
        return d


class ClassroomManager:
    """管理所有學生連線與推理排隊。"""

    def __init__(self) -> None:
        self.sessions: Dict[str, StudentSession] = {}
        self.sem = asyncio.Semaphore(MAX_CONCURRENT)
        self.waiting: List[str] = []           # 排隊中的 client_id（先來先服務）
        self.total_turns = 0
        self.recent_latencies: List[float] = []
        self.started_at = time.time()

    # ---- 連線 ----
    @staticmethod
    def valid_id(client_id: str) -> bool:
        return bool(CLIENT_ID_RE.match(client_id or ""))

    def is_full(self, client_id: str) -> bool:
        return client_id not in self.sessions and len(self.sessions) >= MAX_STUDENTS

    async def attach(self, client_id: str, websocket, nickname: str = "") -> StudentSession:
        old = self.sessions.get(client_id)
        if old is not None:
            # 同一支手機重新整理 → 沿用記憶，關掉舊連線
            self.cancel(old)
            try:
                await old.websocket.close(code=4000)
            except Exception:
                pass
            sess = old
        else:
            sess = StudentSession(client_id=client_id)
            self.sessions[client_id] = sess
        sess.websocket = websocket
        sess.state = "idle"
        sess.last_active = time.time()
        if nickname:
            sess.nickname = clean_nickname(nickname)
        return sess

    def detach(self, sess: StudentSession, websocket) -> None:
        # 只有「目前這條連線」斷線才移除（避免重新整理時誤刪新連線）
        if self.sessions.get(sess.client_id) is sess and sess.websocket is websocket:
            self.cancel(sess)
            self.sessions.pop(sess.client_id, None)
            if sess.client_id in self.waiting:
                self.waiting.remove(sess.client_id)

    def cancel(self, sess: StudentSession) -> None:
        sess.stop_event.set()
        if sess.task and not sess.task.done():
            sess.task.cancel()

    # ---- 推理排隊 ----
    def queue_position(self, client_id: str) -> int:
        try:
            return self.waiting.index(client_id) + 1
        except ValueError:
            return 0

    async def notify_queue(self) -> None:
        for cid in list(self.waiting):
            s = self.sessions.get(cid)
            if s and s.websocket:
                try:
                    await s.websocket.send_text(json.dumps(
                        {"type": "queue", "position": self.queue_position(cid), "message": f"排隊中：前面還有 {self.queue_position(cid) - 1} 位同學"}
                    ))
                except Exception:
                    pass

    def slot(self, sess: StudentSession) -> "_Slot":
        return _Slot(self, sess)

    # ---- 儀表板 ----
    def snapshot(self, show_text: bool = False) -> Dict[str, Any]:
        lat = self.recent_latencies[-15:]
        return {
            "online": len(self.sessions),
            "max_students": MAX_STUDENTS,
            "max_concurrent": MAX_CONCURRENT,
            "queue": len(self.waiting),
            "busy": MAX_CONCURRENT - self.sem._value,  # noqa: SLF001 (教學用途，直接讀 semaphore)
            "total_turns": self.total_turns,
            "avg_latency": round(sum(lat) / len(lat), 1) if lat else None,
            "uptime_sec": int(time.time() - self.started_at),
            "students": sorted([s.public(show_text) for s in self.sessions.values()], key=lambda d: -d["online_sec"]),
        }


class _Slot:
    """async with classroom.slot(sess): ...  → 取得推理名額，等待期間自動排隊並通知學生。"""

    def __init__(self, cm: ClassroomManager, sess: StudentSession):
        self.cm, self.sess, self.t0 = cm, sess, 0.0

    async def __aenter__(self):
        self.t0 = time.time()
        if self.cm.sem.locked():  # 名額已滿才需要排隊與通知
            self.sess.state = "queued"
            self.cm.waiting.append(self.sess.client_id)
            await self.cm.notify_queue()
        try:
            await self.cm.sem.acquire()
        except BaseException:
            if self.sess.client_id in self.cm.waiting:
                self.cm.waiting.remove(self.sess.client_id)
            raise
        if self.sess.client_id in self.cm.waiting:
            self.cm.waiting.remove(self.sess.client_id)
        await self.cm.notify_queue()
        self.sess.state = "thinking"
        self.sess.stop_event.clear()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.cm.sem.release()
        self.sess.state = "idle"
        if exc_type is None:
            self.sess.turns += 1
            self.cm.total_turns += 1
            dt = round(time.time() - self.t0, 1)
            self.sess.latencies = (self.sess.latencies + [dt])[-10:]
            self.cm.recent_latencies = (self.cm.recent_latencies + [dt])[-30:]
        return False


classroom = ClassroomManager()


def clean_nickname(name: str) -> str:
    name = re.sub(r"[<>\"'&\r\n\t]", "", (name or "").strip())[:16]
    return name or "匿名同學"


# ──────────────────────────────── 找出學生要連的網址 ────────────────────────────────
def lan_ips() -> List[str]:
    ips: List[str] = []
    try:  # 找「預設路由」那張網卡的 IP（不會真的送封包）
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith("127.") and ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    return ips


def tunnel_url() -> Optional[str]:
    # 1) cloudflared quick tunnel：從 log 找 https://xxxx.trycloudflare.com
    if TUNNEL_LOG and os.path.exists(TUNNEL_LOG):
        try:
            text = Path(TUNNEL_LOG).read_text(encoding="utf-8", errors="ignore")
            m = re.findall(r"https://[a-z0-9\-]+\.trycloudflare\.com", text)
            if m:
                return m[-1]
        except Exception:
            pass
    # 2) ngrok：查本機 4040 API
    try:
        with urllib.request.urlopen("http://127.0.0.1:4040/api/tunnels", timeout=0.4) as r:
            data = json.loads(r.read().decode())
            for t in data.get("tunnels", []):
                if str(t.get("public_url", "")).startswith("https://"):
                    return t["public_url"]
    except Exception:
        pass
    return None


def candidate_urls() -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if PUBLIC_URL:
        out.append({"url": PUBLIC_URL, "kind": "public", "label": "手動指定 PUBLIC_URL"})
    t = tunnel_url()
    if t:
        out.append({"url": t, "kind": "tunnel", "label": "公網通道（HTTPS，推薦）"})
    for ip in lan_ips():
        out.append({
            "url": f"{SERVER_SCHEME}://{ip}:{SERVER_PORT}",
            "kind": "lan",
            "label": "區網直連" + ("（自簽 HTTPS）" if SERVER_SCHEME == "https" else "（HTTP：手機無法開麥克風）"),
        })
    return out


def is_host_request(request: Request) -> bool:
    """老師端判斷：直接在主機上開（127.0.0.1 且不是經由通道轉發）或帶正確 token。"""
    if request.query_params.get("token") == HOST_TOKEN:
        return True
    client = request.client.host if request.client else ""
    forwarded = any(h in request.headers for h in ("x-forwarded-for", "cf-connecting-ip", "x-real-ip"))
    return client in ("127.0.0.1", "::1", "localhost") and not forwarded


# ──────────────────────────────── QR Code ────────────────────────────────
def make_qr_svg(text: str) -> bytes:
    import qrcode
    import qrcode.image.svg as qsvg

    factory = getattr(qsvg, "SvgPathFillImage", None) or qsvg.SvgPathImage
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(image_factory=factory)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue()


# ──────────────────────────────── HTTP 路由 ────────────────────────────────
router = APIRouter()


@router.get("/host", response_class=HTMLResponse)
async def host_page(request: Request):
    if not is_host_request(request):
        raise HTTPException(403, "老師端儀表板只能在主機上開啟（http://127.0.0.1:8000/host），或在網址加上 ?token=")
    return FileResponse(STATIC_DIR / "host.html")


@router.get("/me", response_class=HTMLResponse)
async def personal_page(request: Request):
    """個人版：自己的電腦產生 QR Code，給自己的手機掃。"""
    if not is_host_request(request):
        raise HTTPException(403, "這個頁面只能在主機電腦上開啟（http://127.0.0.1:8000/me）")
    return FileResponse(STATIC_DIR / "me.html")


@router.get("/learn", response_class=HTMLResponse)
async def learn_page():
    return FileResponse(STATIC_DIR / "learn.html")


@router.get("/qr.svg")
async def qr_svg(url: str):
    if not re.match(r"^https?://", url) or len(url) > 300:
        raise HTTPException(400, "url 必須是 http(s) 開頭")
    try:
        return Response(make_qr_svg(url), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})
    except ImportError:
        raise HTTPException(501, "尚未安裝 qrcode 套件：請執行 uv pip install qrcode")


@router.get("/api/classroom/info")
async def classroom_info(request: Request):
    return {
        "candidates": candidate_urls(),
        "scheme": SERVER_SCHEME,
        "port": SERVER_PORT,
        "max_students": MAX_STUDENTS,
        "max_concurrent": MAX_CONCURRENT,
        "is_host": is_host_request(request),
    }


@router.get("/api/classroom/students")
async def classroom_students(request: Request, show_text: int = 0):
    if not is_host_request(request):
        raise HTTPException(403, "僅限老師端")
    return JSONResponse(classroom.snapshot(bool(show_text)))


@router.post("/api/classroom/kick/{client_id}")
async def classroom_kick(client_id: str, request: Request):
    if not is_host_request(request):
        raise HTTPException(403, "僅限老師端")
    s = classroom.sessions.get(client_id)
    if s and s.websocket:
        try:
            await s.websocket.send_text(json.dumps({"type": "status", "message": "老師已結束你的連線"}))
            await s.websocket.close(code=4001)
        except Exception:
            pass
    return {"ok": True}
