# 🎭 TalkMateAI 雙流實作：課堂版 × 雲端版 × 個人版

用手機掃描 QR Code，就能和電腦上的 **3D 虛擬 AI 人物**語音對話。AI 管線全部使用開源模型：

**手機麥克風 → Whisper（語音辨識）→ Qwen2.5（大型語言模型）→ Kokoro（語音合成＋嘴型時間戳）→ 手機上的 3D 人物（TalkingHead）**

本 repo 是大同大學通識「人工智能導論」的教學專案，收錄三種部署版本，三者互不影響。

| 資料夾 | 版本 | 誰當主機 | 誰掃碼 | 一鍵啟動 |
| --- | --- | --- | --- | --- |
| [`A-classroom/`](A-classroom/) | **A 流：課堂版（單機安裝運行）** | 老師的一台電腦 | 全班的手機（自動排隊、每人獨立記憶） | `一鍵安裝並啟動.bat` |
| [`B-cloud/`](B-cloud/) | **B 流：雲端版（HF Docker Space）** | Hugging Face 雲端容器 | 直接開 https 網址 | 推送到 Docker Space |
| [`C-personal/`](C-personal/) | **個人版** | 學生自己的電腦 | 學生自己的手機 | `啟動我的AI伴侶.bat` |

## A 流：課堂版（`A-classroom/`）

- 雙擊 `一鍵安裝並啟動.bat`：電腦**不需預先安裝 Python 或 Node.js**。腳本會用 [uv](https://github.com/astral-sh/uv) 下載 Python 3.10、依顯示卡安裝 CPU / CUDA 版 PyTorch、下載模型與 cloudflared。
- 啟動後自動開啟老師儀表板 `/host`：QR Code（自動偵測 Cloudflare Tunnel / ngrok / 區網 HTTPS 網址）、在線學生、排隊人數、平均回應時間。
- 伺服器為每支手機建立獨立 Session，推理以 Semaphore 排隊並通知順位。
- 互動教材 `/learn`；實作筆記本 `teaching/TalkMateAI_課堂版實作.ipynb`。
- 詳見 [`A-classroom/README_課堂版.md`](A-classroom/README_課堂版.md)。

## B 流：雲端版（`B-cloud/`）

- 兩段式 `Dockerfile`：Node 打包前端 → Python 3.10 容器以 FastAPI 一起提供，監聽 `0.0.0.0:7860`。
- 部署到 Hugging Face Docker Space 時，請把 **`B-cloud/` 的內容放在 Space repo 的根目錄**（README 開頭需有 `sdk: docker`、`app_port: 7860`）。
- 詳見 [`B-cloud/HUGGINGFACE_ZERO_DEPLOY_GUIDE.md`](B-cloud/HUGGINGFACE_ZERO_DEPLOY_GUIDE.md)。
- 注意：雲端版為原始單人程式，多人同時使用會互相干擾；全班上課請用 A 流。

## 個人版（`C-personal/`）

- 每位學生在自己的電腦執行，用自己的手機掃 QR Code；啟動後開啟「我的手機連線頁」`/me`。
- `啟動我的AI伴侶_輕量版.bat`：大腦改用 Qwen2.5-0.5B，適合記憶體 8 GB 的筆電。
- 詳見 [`C-personal/README_個人版.md`](C-personal/README_個人版.md)。

## 線上資源

- 互動教材（Static Space）：<https://huggingface.co/spaces/wangsongwen/TalkMateAI-Classroom>
- 雲端版（Docker Space）：<https://huggingface.co/spaces/wangsongwen/TalkmetaAI>

## 系統需求

- Windows 10 / 11；磁碟可用空間 8 GB 以上；記憶體建議 16 GB（輕量版 8 GB）
- 手機需透過 **HTTPS** 開啟才能使用麥克風（Tunnel 模式自動提供）

## 致謝

- [TalkingHead](https://github.com/met4citizen/TalkingHead)（met4citizen）：3D 人物與嘴型同步
- 原始專案架構：kiranbaby14/TalkMateAI；多模態靈感：yeyu2/Multimodal-local-phi4
- 模型：OpenAI Whisper、Qwen2.5（Alibaba）、Kokoro TTS（hexgrad）

授權：MIT（見 [LICENSE](LICENSE)）　·　教學整理：王頌文
