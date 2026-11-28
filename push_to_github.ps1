# 把 TalkMateAI-DualTrack 推送到 GitHub：https://github.com/wangsungwen/TalkMateAI-DualTrack
# 用法：雙擊「推送到GitHub.bat」。第一次推送時，Git 會跳出瀏覽器請您登入 GitHub。
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $MyInvocation.MyCommand.Path)
try { chcp 65001 | Out-Null } catch {}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "找不到 Git，請先安裝：winget install Git.Git （裝完重開視窗）" -ForegroundColor Red; exit 1
}
$remote = "https://github.com/wangsungwen/TalkMateAI-DualTrack.git"
if (-not (Test-Path ".git")) { git init -b main | Out-Null }
git config core.quotepath false
if (-not (git config user.name)) { git config user.name "wangsungwen" }
if (-not (git config user.email)) { git config user.email "wangsungwen@users.noreply.github.com" }
git add -A
git commit -m "TalkMateAI 雙流實作：課堂版 A、雲端版 B、個人版"
if ((git remote) -notcontains "origin") { git remote add origin $remote }
git push -u origin main
if ($LASTEXITCODE -eq 0) { Write-Host "完成：https://github.com/wangsungwen/TalkMateAI-DualTrack" -ForegroundColor Green }
else { Write-Host "推送失敗：請確認 GitHub 上已建立空的 TalkMateAI-DualTrack repo，並用 wangsungwen 帳號登入" -ForegroundColor Red }
