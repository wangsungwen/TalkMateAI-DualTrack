# =====================================================================
#  TalkMateAI 個人版 — 一鍵環境安裝（電腦不需預先安裝 Python / Node.js）
#  作者：王頌文
#
#  會自動完成：
#    1. 安裝 uv（Python 套件與版本管理工具，免系統管理員權限）
#    2. 用 uv 下載 Python 3.10（獨立安裝，不影響電腦上其他 Python）
#    3. 建立虛擬環境 apps\server\.venv
#    4. 自動判斷有沒有 NVIDIA 顯示卡，安裝 CPU 或 GPU 版 PyTorch
#    5. 安裝語音辨識 / 大型語言模型 / 語音合成 / QR Code 等套件
#    6. 下載 cloudflared.exe 到 tools\（Tunnel 模式用，免安裝）
#    7. 預先下載 AI 模型（約 3.5 GB），上課時不用再等
#
#  網頁前端已預先打包在 apps\client\out，所以學生電腦「不需要」Node.js。
#  用法：雙擊「啟動我的AI伴侶.bat」，或  .\setup_env.ps1 [-Force] [-SkipModels] [-Cpu] [-Lite]
# =====================================================================
param(
    [switch]$Force,       # 刪掉舊的 .venv 重新安裝
    [switch]$SkipModels,  # 不預先下載模型（第一次啟動時才下載）
    [switch]$Cpu,         # 即使有 NVIDIA 顯示卡也裝 CPU 版
    [switch]$Lite         # 輕量版：大腦改用 Qwen2.5-0.5B（約 1 GB，適合記憶體 8 GB 的筆電）
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Server = Join-Path $Root "apps\server"
$Tools = Join-Path $Root "tools"
New-Item -ItemType Directory -Force -Path $Tools | Out-Null
try { chcp 65001 | Out-Null } catch {}
$env:PYTHONIOENCODING = "utf-8"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Say($msg, $color = "Cyan") { Write-Host $msg -ForegroundColor $color }
function Step($n, $msg) { Write-Host ""; Write-Host "【$n/7】$msg" -ForegroundColor Yellow }
function Run {
    # 執行外部程式；失敗就停下來並顯示是哪一步
    param([string]$Exe, [string[]]$ArgList)
    & $Exe @ArgList
    if ($LASTEXITCODE -ne 0) { throw "執行失敗（代碼 ${LASTEXITCODE}）：$Exe $($ArgList -join ' ')" }
}

Say "=================================================" Green
Say "  🎭 TalkMateAI 個人版：一鍵環境安裝" Green
Say "  第一次約需 10–30 分鐘（視網速），請保持網路連線" Green
Say "=================================================" Green

# ---------- 1. uv ----------
Step 1 "安裝 uv（Python 管理工具）"
$env:Path = "$env:USERPROFILE\.local\bin;$env:USERPROFILE\.cargo\bin;$env:Path"
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw "uv 安裝失敗，請檢查網路或防毒軟體後重試" }
}
Say ("   ✅ " + (& uv --version))

# ---------- 2. Python 3.10 ----------
Step 2 "下載 Python 3.10（由 uv 管理，不需系統安裝）"
Run uv @("python", "install", "3.10")
Say "   ✅ Python 3.10 就緒"

# ---------- 3. 虛擬環境 ----------
Step 3 "建立虛擬環境 apps\server\.venv"
Set-Location $Server
if ($Force -and (Test-Path ".venv")) { Remove-Item -Recurse -Force ".venv" }
if (-not (Test-Path ".venv\Scripts\python.exe")) { Run uv @("venv", "--python", "3.10", ".venv") }
$Py = Join-Path $Server ".venv\Scripts\python.exe"
Say "   ✅ $Py"

# ---------- 4. PyTorch（CPU / GPU 自動判斷） ----------
Step 4 "安裝 PyTorch"
$gpu = $null
if (-not $Cpu -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
    try { $gpu = (& nvidia-smi --query-gpu=name --format=csv,noheader | Select-Object -First 1).Trim() } catch {}
}
if ($gpu) {
    # RTX 50 系列（Blackwell）需要 CUDA 12.8 版；其他 NVIDIA 卡用 CUDA 12.4 版
    if ($gpu -match "RTX\s*50\d\d|RTX PRO|Blackwell") { $idx = "https://download.pytorch.org/whl/cu128"; $tv = "torch>=2.7" }
    else { $idx = "https://download.pytorch.org/whl/cu124"; $tv = "torch==2.6.0" }
    Say "   偵測到顯示卡：$gpu → 安裝 GPU 版（${idx}）"
} else {
    $idx = "https://download.pytorch.org/whl/cpu"; $tv = "torch==2.6.0+cpu"
    Say "   未偵測到 NVIDIA 顯示卡 → 安裝 CPU 版（檔案較小）"
}
# Ignore the development CUDA index in apps/server/pyproject.toml.
Run uv @("pip", "install", "--no-config", "--python", $Py, $tv, "--index-url", $idx)

# ---------- 5. 其他套件 ----------
Step 5 "安裝 AI 與伺服器套件"
Run uv @("pip", "install", "--no-config", "--python", $Py, $tv,
    "fastapi>=0.115", "uvicorn[standard]>=0.34", "websockets", "numpy<2.3", "pillow",
    "transformers==4.49.0", "accelerate>=1.7", "huggingface_hub",
    "kokoro>=0.9", "misaki[zh]", "soundfile", "jieba", "g2pM", "ordered-set", "pypinyin", "cn2an",
    "qrcode", "cryptography")
Run $Py @("-c", "import torch, transformers, kokoro, fastapi, qrcode; print('   ✅ 套件匯入成功  torch', torch.__version__, '| CUDA', torch.cuda.is_available())")

if (-not $gpu) {
    Run $Py @("-c", "import torch; assert torch.version.cuda is None, 'Expected CPU-only PyTorch'")
}
# ---------- 6. cloudflared ----------
Step 6 "準備 Cloudflare Tunnel（cloudflared.exe）"
$cf = Join-Path $Tools "cloudflared.exe"
if ((Get-Command cloudflared -ErrorAction SilentlyContinue) -or (Test-Path $cf)) {
    Say "   ✅ 已存在"
} else {
    try {
        Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" -OutFile $cf
        Say "   ✅ 已下載到 tools\cloudflared.exe"
    } catch {
        Say "   ⚠️ 下載失敗（之後可改用 -Mode lan 或 -Mode local）：$($_.Exception.Message)" Yellow
    }
}

# ---------- 7. 預先下載模型 ----------
Step 7 "預先下載 AI 模型（Whisper / Qwen2.5 / Kokoro）"
if ($SkipModels) {
    Say "   ⏭ 已略過，第一次啟動時會自動下載"
} else {
    $llm = if ($Lite) { "Qwen/Qwen2.5-0.5B-Instruct" } else { "Qwen/Qwen2.5-1.5B-Instruct" }
    $dl = @"
from huggingface_hub import snapshot_download
for repo, pat in [
    ("openai/whisper-tiny", None),
    ("${llm}", None),
    ("hexgrad/Kokoro-82M", ["config.json", "kokoro-v1_0.pth", "voices/zf_xiaoxiao.pt"]),
]:
    print("   ⬇", repo, flush=True)
    snapshot_download(repo, allow_patterns=pat)
print("   ✅ 模型下載完成")
"@
    # 寫成暫存 .py 再執行（Windows PowerShell 5.1 傳遞含雙引號的參數會出錯）
    $tmp = Join-Path $env:TEMP "talkmate_download_models.py"
    Set-Content -Path $tmp -Value $dl -Encoding UTF8
    Run $Py @($tmp)
}

Set-Content -Path (Join-Path $Server ".venv\.talkmate_ok") -Value (Get-Date -Format s)
Say ""
Say "=================================================" Green
Say "  🎉 環境安裝完成！" Green
Say "=================================================" Green
