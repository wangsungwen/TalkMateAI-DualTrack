# 🎓 TalkMateAI 課堂 QR Code 多人連線版

讓學生在教室用手機掃描主機產生的 QR Code，各自與主機上的 3D 虛擬 AI 人物語音對話。

## 一鍵安裝並啟動（電腦不需預先安裝 Python 或 Node.js）

**雙擊「一鍵安裝並啟動.bat」**。第一次會自動完成（約 10–30 分鐘，視網速）：

1. 安裝 uv（Python 管理工具，免系統管理員）
2. 由 uv 下載 Python 3.10，建立 `apps\server\.venv`
3. 自動判斷有無 NVIDIA 顯示卡，安裝 CPU 或 GPU 版 PyTorch（RTX 50 系列自動用 CUDA 12.8）
4. 安裝語音辨識、語言模型、語音合成、QR Code 等套件
5. 下載 `tools\cloudflared.exe`（Tunnel 模式用，免安裝）
6. 預先下載 AI 模型（約 3.5 GB）

之後每次雙擊同一個檔案，就直接啟動。網頁前端已預先打包在 `apps\client\out`，所以不需要 Node.js。

| 雙擊檔案 | 用途 |
| --- | --- |
| `一鍵安裝並啟動.bat` | 課堂模式（Cloudflare Tunnel，推薦） |
| `本機測試啟動.bat` | 只在這台電腦測試 |
| `區網HTTPS啟動.bat` | 沒有外網時，區網自簽 HTTPS |
| `僅安裝環境.bat` | 只安裝環境（例如前一天先裝好） |

PowerShell 用法：`.\start_classroom.ps1 -Mode tunnel`；環境壞掉時加 `-Install` 重裝；改了前端程式才需 `-Build`（此時才需要 Node.js + pnpm）。`setup_env.ps1` 可加 `-Cpu`（強制 CPU 版）、`-SkipModels`（不預先下載模型）。

模型載入完成後，瀏覽器會自動開啟老師儀表板 `http://127.0.0.1:8000/host`，投影上面的 QR Code 即可。

| 模式 | 指令 | 說明 |
| --- | --- | --- |
| tunnel（推薦） | `-Mode tunnel` | Cloudflare 免費通道，正式 HTTPS，學生用任何網路都能連 |
| ngrok | `-Mode ngrok` | 需先 `ngrok config add-authtoken` |
| lan | `-Mode lan` | 區網自簽 HTTPS；需同一個 Wi-Fi、首次要按「繼續前往」，部分 iPhone 會擋 |
| local | `-Mode local` | 只在本機測試 |

其他參數：`-MaxConcurrent 2`（GPU 主機同時推理數）、`-MaxStudents 50`、`-Port 8000`。
環境變數：`PUBLIC_URL`（手動指定 QR 網址）、`MAX_NEW_TOKENS`（回答長度）、`SAVE_IMAGES=1`（保存學生鏡頭畫面，預設不存）、`STT_MODEL` / `LLM_MODEL` / `TTS_VOICE`。

## 網址一覽

| 網址 | 給誰 |
| --- | --- |
| `/` | 學生頁（掃碼進入：暱稱 → 允許麥克風 → 對話） |
| `/host` | 老師儀表板（QR Code、在線學生、排隊、平均回應時間）；僅主機本機或 `?token=`（見啟動日誌） |
| `/learn` | 互動學習平台（原理、QR 實驗、排隊試算、實作清單、除錯、測驗） |
| `/healthz` | 伺服器狀態 |

## 這次整合改了什麼

- **每位學生獨立 Session**：前端不再寫死 `test-client`，每支手機產生 `stu-xxxx` ID；主機分開保存暱稱、對話記憶、角色。
- **推理排隊、不卡線**：STT/LLM/TTS 改在背景執行緒；`asyncio.Semaphore` 控制同時推理數，等待中的學生收到排隊順位。新的一句話會中斷上一輪回答。
- **QR Code 與儀表板**：`classroom.py` 自動偵測 PUBLIC_URL → Tunnel/ngrok → 區網 IP，產生 `/qr.svg`。
- **一鍵啟動**：`start_classroom.ps1`（四種模式、自動清埠、自動開儀表板）、`make_cert.py`（區網自簽憑證）。
- **誠實與隱私**：移除舊版寫死的假視覺描述（純文字模型會誠實說看不到）；學生鏡頭畫面預設不存檔。
- **前端**：暱稱加入畫面（偵測 HTTP 與 LINE 內建瀏覽器）、排隊提示條、繁體中文介面；字型改用 `geist` 套件，打包不需連 Google Fonts。

原始版本保留在同層的 `TalkMateAI` 資料夾，可對照比較。

## 教材

- `teaching/TalkMateAI_課堂版實作.ipynb`：實作筆記本（環境、IP、QR、TTS→STT、LLM 記憶實驗、WebSocket 假學生、全班模擬、排隊理論）
- 互動平台：`apps/server/classroom_static/learn.html`（主機上的 `/learn`）；線上版部署於 Hugging Face Space（`hf_space/`，部署方式見 `hf_space/部署說明.md`）
- 簡報與講稿：在 Claude 中（Slides / Docs），可匯出 PowerPoint、Word、PDF

講者：王頌文 · 大同大學通識「人工智能導論」
