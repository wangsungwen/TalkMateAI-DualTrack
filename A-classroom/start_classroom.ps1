# =====================================================================
#  TalkMateAI 課堂 QR Code 多人連線版 — 一鍵啟動腳本 (Windows PowerShell)
#  作者：王頌文
#
#  用法（在專案根目錄）：
#    Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process -Force
#    .\start_classroom.ps1                    # 預設 tunnel 模式（Cloudflare 免費通道，推薦）
#    .\start_classroom.ps1 -Mode lan          # 區網直連 + 自簽 HTTPS（不需外網通道）
#    .\start_classroom.ps1 -Mode ngrok        # 使用 ngrok（需先 ngrok config add-authtoken）
#    .\start_classroom.ps1 -Mode local        # 只在本機測試
#    .\start_classroom.ps1 -Install           # 重新安裝環境（第一次會自動安裝，不必加）
#    .\start_classroom.ps1 -Build             # 修改前端程式後重新打包（需要 Node.js + pnpm）
#    .\start_classroom.ps1 -MaxConcurrent 2   # GPU 主機可同時推理 2 位學生
# =====================================================================
param(
    [ValidateSet("tunnel", "lan", "ngrok", "local")] [string]$Mode = "tunnel",
    [int]$Port = 8000,
    [int]$MaxConcurrent = 1,
    [int]$MaxStudents = 60,
    [switch]$Build,
    [switch]$Install
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Server = Join-Path $Root "apps\server"
$Client = Join-Path $Root "apps\client"
$Logs = Join-Path $Root "logs"
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
chcp 65001 | Out-Null
$env:PYTHONIOENCODING = "utf-8"

function Say($msg, $color = "Cyan") { Write-Host $msg -ForegroundColor $color }
Say "=================================================" Green
Say " 🎓 TalkMateAI 課堂模式  (Mode = $Mode, Port = $Port)" Green
Say "=================================================" Green

# ---------- 1. 環境（電腦沒有 Python 也可以：setup_env.ps1 會用 uv 自動安裝） ----------
$env:Path = "$env:USERPROFILE\.local\bin;$(Join-Path $Root 'tools');$env:Path"
$Py = Join-Path $Server ".venv\Scripts\python.exe"
if ($Install -or -not (Test-Path (Join-Path $Server ".venv\.talkmate_ok"))) {
    Say "🧰 第一次使用：自動安裝執行環境（不需預先安裝 Python）..." Yellow
    & (Join-Path $Root "setup_env.ps1") -Force:$Install
}

# ---------- 2. 前端：已預先打包在 apps\client\out；只有加 -Build 才重新打包 ----------
if ($Build -or -not (Test-Path (Join-Path $Client "out\index.html"))) {
    if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
        Say "❌ 需要重新打包前端，但找不到 Node.js / pnpm。請安裝 Node.js 20+ 後執行 npm install -g pnpm" Red
        exit 1
    }
    Say "📦 打包前端 Next.js → apps\client\out ..." Yellow
    Set-Location $Root
    pnpm install
    Set-Location $Client
    if (Test-Path ".next") { Remove-Item -Recurse -Force .next -ErrorAction SilentlyContinue }
    if (Test-Path "out") { Remove-Item -Recurse -Force out -ErrorAction SilentlyContinue }
    pnpm run build
}
Set-Location $Server

# ---------- 3. 檢查埠號 ----------
$old = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($old) {
    Say "連接埠 $Port 使用中，請先停止原服務或使用 -Port 指定其他埠號。" Red
    exit 1
}

# ---------- 4. 依模式準備連線方式 ----------
$env:SERVER_PORT = "$Port"
$env:MAX_CONCURRENT = "$MaxConcurrent"
$env:MAX_STUDENTS = "$MaxStudents"
$env:SERVER_SCHEME = "http"
$bindAddress = if ($Mode -eq "local") { "127.0.0.1" } else { "0.0.0.0" }
$uvArgs = @("-m", "uvicorn", "main:app", "--host", $bindAddress, "--port", "$Port")
$helper = $null

switch ($Mode) {
    "tunnel" {
        if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
            Say "❌ 找不到 cloudflared。請重新執行 .\setup_env.ps1，或改用 -Mode lan / -Mode local" Red
            exit 1
        }
        # 先關掉上次沒關乾淨的通道（例如直接按 X 關掉視窗時），再用一個新的 log 檔
        Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -match "127\.0\.0\.1:$Port" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; Say "🧹 已關閉上次殘留的通道程式" }
        Start-Sleep -Milliseconds 500
        $tlog = Join-Path $Logs ("tunnel_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")
        $cfExe = (Get-Command cloudflared).Source
        $helper = Start-Process $cfExe -ArgumentList "tunnel", "--url", "http://127.0.0.1:$Port" `
            -RedirectStandardError $tlog -RedirectStandardOutput "$tlog.out" -WindowStyle Hidden -PassThru
        $env:TUNNEL_LOG = $tlog
        Say "🌐 已啟動 Cloudflare Quick Tunnel（免帳號），網址會自動顯示在 /host 的 QR Code" Green
    }
    "ngrok" {
        $ng = Join-Path $Root "ngrok.exe"
        if (-not (Test-Path $ng)) { $ng = "ngrok" }
        $helper = Start-Process $ng -ArgumentList "http", "$Port" -WindowStyle Minimized -PassThru
        Say "🌐 已啟動 ngrok，/host 會自動讀取 https 網址" Green
    }
    "lan" {
        Say "🔐 產生區網自簽 HTTPS 憑證 ..." Yellow
        & $Py make_cert.py
        $env:SERVER_SCHEME = "https"
        $uvArgs += @("--ssl-keyfile", "certs\key.pem", "--ssl-certfile", "certs\cert.pem")
        try {
            New-NetFirewallRule -DisplayName "TalkMateAI $Port" -Direction Inbound -LocalPort $Port -Protocol TCP -Action Allow -ErrorAction Stop | Out-Null
            Say "🧱 已開放 Windows 防火牆 TCP $Port" Green
        } catch { Say "⚠️ 無法自動開防火牆（需系統管理員），若手機連不到請以管理員身分重跑" Yellow }
    }
    "local" { Say "💻 本機模式：只有這台電腦能連線" }
}

# ---------- 5. 伺服器就緒後自動開啟老師端儀表板 ----------
$scheme = $env:SERVER_SCHEME
Start-Job -ArgumentList "${scheme}://127.0.0.1:$Port" -ScriptBlock {
    param($u)
    for ($i = 0; $i -lt 600; $i++) {
        $code = & curl.exe -k -s -o NUL -w "%{http_code}" "$u/healthz"
        if ($code -eq "200") { Start-Process "$u/host"; break }
        Start-Sleep -Seconds 2
    }
} | Out-Null
Say "⏳ 正在載入 AI 模型（第一次會下載模型，約需數分鐘）... 就緒後會自動開啟 ${scheme}://127.0.0.1:${Port}/host" Yellow

# ---------- 6. 啟動一體化主機 ----------
try {
    & $Py @uvArgs
} finally {
    if ($helper -and -not $helper.HasExited) { Stop-Process -Id $helper.Id -Force -ErrorAction SilentlyContinue }
    Get-Job | Remove-Job -Force -ErrorAction SilentlyContinue
    Say "👋 已關閉伺服器與連線通道" Green
}
