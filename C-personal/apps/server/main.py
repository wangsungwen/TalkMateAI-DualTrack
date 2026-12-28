"""
TalkMateAI 地端多模態 AI 伴侶 — 課堂 QR Code 多人連線版 (Classroom Edition)
==========================================================================
語音管線：手機麥克風 → [Whisper STT] → [Qwen2.5 LLM] → [Kokoro TTS + 嘴型時間戳] → 手機 3D 人物

與舊版 main.py 的差異（舊版已備份為 main_v1_backup.py）：
  1. 每位學生一個獨立 session（對話記憶、角色、鏡頭狀態不再互相干擾）
  2. 推理排隊：CPU 一次只跑 MAX_CONCURRENT 個推理，其餘學生收到「排隊第 N 位」
  3. 推理改在背景執行緒進行，不再卡住 event loop（其他學生的連線不會因此斷線）
  4. 學生送出新的語音時，可中斷上一輪回答（StoppingCriteria）
  5. 新增 /host（老師儀表板 + QR Code）、/learn（互動學習平台）、/qr.svg
  6. 學生鏡頭畫面預設不存檔（SAVE_IMAGES=1 才存），且不再捏造「看到的內容」

作者：王頌文
"""

import asyncio
import base64
import json
import logging
import os
import re
import sys
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from threading import Thread
from typing import Any, Dict, List

import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from transformers import (AutoModelForCausalLM, AutoModelForSpeechSeq2Seq, AutoProcessor, AutoTokenizer,
                          StoppingCriteria, StoppingCriteriaList, TextIteratorStreamer, pipeline)

from classroom import HOST_TOKEN, SAVE_IMAGES, StudentSession, classroom, clean_nickname, router as classroom_router

CLIENT_OUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../client/out"))
DEVICE = "cuda" if torch.cuda.is_available() and os.getenv("FORCE_CPU", "0") != "1" else "cpu"
DTYPE = torch.float16 if DEVICE == "cuda" else torch.float32

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s",
                    handlers=[logging.StreamHandler(sys.stdout)])
logger = logging.getLogger(__name__)

_SENTINEL = object()


async def to_thread(fn, *args):
    """把會「卡住」的運算丟到背景執行緒，讓其他學生的 WebSocket 繼續順暢運作。"""
    return await asyncio.get_running_loop().run_in_executor(None, fn, *args)


async def next_chunk(streamer):
    """非阻塞地從 TextIteratorStreamer 取下一段文字；結束時回傳 None。"""
    chunk = await to_thread(next, streamer, _SENTINEL)
    return None if chunk is _SENTINEL else chunk


# ──────────────────────────────── 角色 ────────────────────────────────
AVATARS: List[Dict[str, Any]] = [
    {"id": "jessica", "name": "甜美家教 - 潔西卡", "description": "性格溫柔體貼，擅長日常英文口說與生活諮商。"},
    {"id": "ethan", "name": "陽光學長 - 伊森", "description": "充滿活力與朝氣的運動風學長，喜歡聊科技新知。"},
    {"id": "sakura", "name": "動漫少女 - 櫻花", "description": "二次元萌系美少女，帶點幽默活潑，是你的開心果。"},
    {"id": "cyber_spec", "name": "科幻特工 - 塞博", "description": "來自未來世界的AI助手，理性冷靜，擅長解答深度邏輯問題。"},
]


def get_avatar(avatar_id: str) -> Dict[str, Any]:
    return next((a for a in AVATARS if a["id"] == avatar_id), AVATARS[0])


# ──────────────────────────────── 1. 耳朵：Whisper STT ────────────────────────────────
class WhisperProcessor:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        model_id = os.getenv("STT_MODEL", "openai/whisper-tiny")
        model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id, torch_dtype=DTYPE, low_cpu_mem_usage=True).to(DEVICE)
        processor = AutoProcessor.from_pretrained(model_id)
        self.pipe = pipeline("automatic-speech-recognition", model=model, tokenizer=processor.tokenizer,
                             feature_extractor=processor.feature_extractor, torch_dtype=DTYPE, device=DEVICE)
        logger.info(f"✅ STT 就緒：{model_id} on {DEVICE}")

    def _run(self, audio_array):
        return self.pipe(audio_array, generate_kwargs={"language": "zh", "task": "transcribe"})

    async def transcribe_audio(self, audio_bytes: bytes):
        try:
            audio = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            audio = audio[: 16000 * 25]  # 最長 25 秒，避免回音環路造成超長音訊
            if len(audio) < 16000 * 0.3:
                return "NO_SPEECH"
            txt = (await to_thread(self._run, audio))["text"].strip()
            logger.info(f"🎤 [STT] {txt!r}")
            if len(txt) < 2:
                return "NO_SPEECH"
            if txt.lower() in ["thank you", "thanks for watching", "you", "."]:
                return "NOISE_DETECTED"
            return txt
        except Exception as e:
            logger.error(f"❌ Whisper STT 錯誤: {e}")
            return None


# ──────────────────────────────── 2. 大腦：Qwen LLM ────────────────────────────────
class _StopOnEvent(StoppingCriteria):
    def __init__(self, ev: threading.Event):
        self.ev = ev

    def __call__(self, input_ids, scores, **kwargs):
        return self.ev.is_set()


class QwenLLMProcessor:
    _instance = None
    MAX_HISTORY = 6

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        model_id = os.getenv("LLM_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")
        self.tokenizer = AutoTokenizer.from_pretrained(model_id)
        self.model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype=DTYPE, low_cpu_mem_usage=True).to(DEVICE)
        logger.info(f"✅ LLM 就緒：{model_id} on {DEVICE}")

    def build_messages(self, sess: StudentSession, text: str):
        av = get_avatar(sess.avatar_id)
        system = (
            f"你現在要扮演 3D 虛擬互動伴侶，名字叫：{av['name']}。\n"
            f"你的人設定位是：{av['description']}\n"
            f"正在和你說話的是一位大學生，暱稱「{sess.nickname}」。\n"
            "1. 請完全使用『繁體中文』（台灣習慣用語）回答。\n"
            "2. 回答親切、簡短、口語化，控制在 1 到 2 句話以內。\n"
            "3. 不要輸出 JSON、程式碼或大段重複字詞。\n"
        )
        if sess.vision_on:
            system += ("4. 使用者開啟了鏡頭，但你是純文字模型、看不到畫面內容。"
                       "若被問到看見什麼，請誠實說明你目前無法辨識影像（需要多模態模型才行）。\n")
        return [{"role": "system", "content": system}, *sess.history, {"role": "user", "content": text}]

    def start(self, sess: StudentSession, text: str):
        prompt = self.tokenizer.apply_chat_template(self.build_messages(sess, text), tokenize=False, add_generation_prompt=True)
        inputs = {k: v.to(DEVICE) for k, v in self.tokenizer([prompt], return_tensors="pt").items()}
        streamer = TextIteratorStreamer(self.tokenizer, skip_prompt=True, skip_special_tokens=True, timeout=180)
        kwargs = dict(**inputs, do_sample=True, temperature=0.7, top_p=0.9, repetition_penalty=1.2,
                      max_new_tokens=int(os.getenv("MAX_NEW_TOKENS", "120")), streamer=streamer,
                      stopping_criteria=StoppingCriteriaList([_StopOnEvent(sess.stop_event)]))
        Thread(target=self.model.generate, kwargs=kwargs, daemon=True).start()
        return streamer

    def remember(self, sess: StudentSession, user_text: str, reply: str):
        sess.history += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        sess.history = sess.history[-self.MAX_HISTORY:]


# ──────────────────────────────── 3. 嘴巴：Kokoro TTS ────────────────────────────────
class KokoroTTSProcessor:
    _instance = None
    SR = 24000

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        from kokoro import KPipeline
        self.pipeline = KPipeline(lang_code="z", device="cpu")
        self.voice = os.getenv("TTS_VOICE", "zf_xiaoxiao")
        self.lock = threading.Lock()  # Kokoro pipeline 不是 thread-safe
        logger.info(f"✅ TTS 就緒：Kokoro voice={self.voice}")

    # Chinese Kokoro emits IPA and frame counts instead of English word tokens.
    _visemes = {
        ch: shape for shape, chars in {
            "PP": "pbm", "FF": "fv", "DD": "td", "kk": "kɡgxh",
            "CH": "ʂɕʈʃʒʐ", "SS": "sz", "nn": "nlŋɲ", "RR": "ɻɹrɚ",
            "aa": "aɑɐ", "E": "ɛeəɤɜ", "I": "ijɪɨ", "O": "oɔ",
            "U": "uwyɥʊ", "sil": " ，。！？,.!?:;、"
        }.items() for ch in chars
    }

    def _mouth_cues(self, result, duration_ms, offset_ms):
        # Match KModel.forward: unsupported symbols are dropped, then BOS/EOS added.
        phones = [c for c in result.phonemes if c in self.pipeline.model.vocab]
        frames = result.pred_dur.tolist() if result.pred_dur is not None else []
        if not phones:
            return
        if len(frames) != len(phones) + 2:
            logger.warning("No matching phoneme durations; using approximate spacing")
            frames = [0, *([1] * len(phones)), 0]
        scale = duration_ms / sum(frames)
        cursor = frames[0]
        for phone, count in zip(phones, frames[1:-1]):
            start = cursor
            cursor += count
            # Tone and aspiration marks take time but have no separate mouth shape.
            if phone in self._visemes:
                yield {"word": phone, "viseme": self._visemes[phone],
                       "start_time": offset_ms + start * scale,
                       "end_time": offset_ms + cursor * scale}

    def _synth(self, text: str):
        if len(text) <= 3:
            text = f"{text}！很高興能和你聊天。"
        # 沿用 v1 的少量繁→簡對照，讓 Kokoro 中文發音字典查得到
        cc_map = {"這": "这", "個": "个", "還": "还", "興": "兴", "顯": "显", "點": "点", "嗎": "吗", "狀況": "状况"}
        for k, v in cc_map.items():
            text = text.replace(k, v)
        audio_segments, timings, offset = [], [], 0.0
        with self.lock:
            for result in self.pipeline(text, voice=self.voice, speed=1.0, split_pattern=r"[。！？!?]+"):
                if result.audio is None:
                    continue
                audio = result.audio.cpu().numpy()
                timings.extend(self._mouth_cues(result, len(audio) * 1000 / self.SR, offset * 1000))
                offset += len(audio) / self.SR
                audio_segments.append(audio)
        if not audio_segments:
            return None, []
        return np.concatenate(audio_segments), timings

    async def synthesize(self, text: str):
        try:
            return await to_thread(self._synth, text)
        except Exception as e:
            logger.error(f"❌ Kokoro 合成錯誤: {e}")
            return None, []


# ──────────────────────────────── 文字清理 ────────────────────────────────
def clean_llm_text(raw: str) -> str:
    raw = re.sub(r"(?i)^(assistant|system|user)\s*[:：]?", "", raw.strip())
    return re.sub(r"[`#*\r\n]", "", raw).strip()


SENTENCE_END = re.compile(r"[。！？!?]")


# ──────────────────────────────── 一輪對話：STT → LLM → TTS ────────────────────────────────
async def send_json(ws: WebSocket, payload: Dict[str, Any]):
    await ws.send_text(json.dumps(payload, ensure_ascii=False))


async def send_speech(ws: WebSocket, text: str, tts: KokoroTTSProcessor, chunk: bool):
    audio, timings = await tts.synthesize(text)
    if audio is None or len(audio) == 0:
        return
    b64 = base64.b64encode((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()).decode()
    await send_json(ws, {"type": "audio_response", "audio": b64, "text": text, "word_timings": timings,
                         "sample_rate": tts.SR, "method": "kokoro_ipa", "chunk": chunk})


async def handle_turn(sess: StudentSession, audio_bytes: bytes):
    ws = sess.websocket
    stt, llm, tts = WhisperProcessor.get_instance(), QwenLLMProcessor.get_instance(), KokoroTTSProcessor.get_instance()
    try:
        async with classroom.slot(sess):
            await send_json(ws, {"type": "thinking", "message": "AI 正在聽你說話…"})
            text = await stt.transcribe_audio(audio_bytes)
            if text in ("NOISE_DETECTED", "NO_SPEECH", None):
                await send_json(ws, {"type": "status", "message": "沒聽清楚，請再說一次（建議戴耳機）"})
                return
            sess.last_text = text
            await send_json(ws, {"type": "transcription", "text": text})

            sess.state = "speaking"
            streamer = await to_thread(llm.start, sess, text)
            buffer, spoken = "", []
            first = True
            while True:
                piece = await next_chunk(streamer)
                if piece is not None:
                    buffer += piece
                # 第一句盡快送出（降低等待感），之後每滿一個句子送一段
                ready = SENTENCE_END.search(buffer) and (len(buffer) >= (8 if first else 20))
                if ready or (piece is None and buffer.strip()):
                    sentence = clean_llm_text(buffer)
                    buffer = ""
                    if sentence:
                        spoken.append(sentence)
                        await send_speech(ws, sentence, tts, chunk=not first)
                        first = False
                if piece is None:
                    break
            reply = "".join(spoken)
            logger.info(f"🤖 [{sess.nickname}] {reply!r}")
            llm.remember(sess, text, reply)
            await send_json(ws, {"audio_complete": True})
    except asyncio.CancelledError:
        sess.stop_event.set()
        raise
    except Exception as e:
        logger.error(f"❌ handle_turn 失敗: {e}", exc_info=True)
        try:
            await send_json(ws, {"error": f"伺服器處理失敗：{e}"})
        except Exception:
            pass


# ──────────────────────────────── FastAPI ────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    WhisperProcessor.get_instance()
    QwenLLMProcessor.get_instance()
    KokoroTTSProcessor.get_instance()
    logger.info("=" * 60)
    logger.info("🎓 課堂模式就緒！老師請在主機開啟： /host")
    logger.info(f"🔑 若要從其他裝置開老師頁，請加上 ?token={HOST_TOKEN}")
    logger.info("=" * 60)
    yield


app = FastAPI(title="TalkMateAI Classroom Server", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(classroom_router)


@app.get("/avatars")
async def list_avatars():
    return {"current_avatar_id": "jessica", "avatars": AVATARS}


@app.get("/healthz")
async def healthz():
    return {"ok": True, "device": DEVICE, "online": len(classroom.sessions),
            "llm": os.getenv("LLM_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")}


def save_frame(img_bytes: bytes, client_id: str):
    folder = Path("received_images")
    folder.mkdir(exist_ok=True)
    (folder / f"live_eye_{client_id}_{datetime.now():%Y%m%d_%H%M%S_%f}.jpg").write_bytes(img_bytes)


@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    if not classroom.valid_id(client_id):
        await websocket.close(code=4002)
        return
    await websocket.accept()
    if classroom.is_full(client_id):
        await send_json(websocket, {"error": "教室人數已滿，請稍後再試"})
        await websocket.close(code=4003)
        return

    sess = await classroom.attach(client_id, websocket, websocket.query_params.get("name", ""))
    logger.info(f"👋 {sess.nickname} ({client_id}) 加入，目前在線 {len(classroom.sessions)} 人")
    await send_json(websocket, {"status": "connected", "client_id": client_id, "nickname": sess.nickname,
                                "current_avatar": get_avatar(sess.avatar_id)})

    def start_turn(audio: bytes):
        classroom.cancel(sess)  # 新的一句話 → 打斷上一輪
        sess.last_active = datetime.now().timestamp()
        sess.task = asyncio.create_task(handle_turn(sess, audio))

    try:
        while True:
            raw = await websocket.receive()
            if raw.get("type") == "websocket.disconnect":
                break
            if raw.get("bytes"):
                start_turn(raw["bytes"])
                continue
            if not raw.get("text"):
                continue
            try:
                msg = json.loads(raw["text"])
            except json.JSONDecodeError:
                continue

            if "audio_segment" in msg:
                start_turn(base64.b64decode(msg["audio_segment"]))
            elif msg.get("type") == "hello":
                sess.nickname = clean_nickname(msg.get("nickname", ""))
                await send_json(websocket, {"type": "status", "message": f"歡迎 {sess.nickname}！"})
            elif msg.get("type") == "image_update":
                first_time = not sess.vision_on
                sess.vision_on = True
                if SAVE_IMAGES:
                    save_frame(base64.b64decode(msg["image"]), client_id)
                if first_time:
                    await send_json(websocket, {"type": "status", "message": "鏡頭已開啟（本版文字模型無法辨識影像內容）"})
            elif msg.get("type") == "camera_off":
                sess.vision_on = False
            elif msg.get("type") == "switch_avatar":
                if any(a["id"] == msg.get("avatarId") for a in AVATARS):
                    sess.avatar_id = msg["avatarId"]
                    sess.history.clear()  # 換角色 → 重新開始對話
                    await send_json(websocket, {"type": "status", "message": "換裝成功", "current_avatar": get_avatar(sess.avatar_id)})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        classroom.detach(sess, websocket)
        logger.info(f"👋 {sess.nickname} 離開，目前在線 {len(classroom.sessions)} 人")


if os.path.exists(CLIENT_OUT_DIR):
    app.mount("/", StaticFiles(directory=CLIENT_OUT_DIR, html=True), name="static")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("SERVER_PORT", "8000")))
