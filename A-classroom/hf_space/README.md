---
title: TalkMateAI 課堂互動平台
emoji: 🎭
colorFrom: green
colorTo: yellow
sdk: static
pinned: false
license: mit
short_description: 掃碼與 AI 人物對話：原理、實作與排隊試算互動教材
---

# TalkMateAI 課堂互動平台

大同大學通識「人工智能導論」教材（講者：王頌文）。

學生用手機掃描老師主機產生的 QR Code，就能和主機上的 3D 虛擬 AI 人物語音對話。本頁用 8 個互動單元說明背後原理與實作：

1. 全貌：手機、網路、主機與三個 AI 模型
2. 連線原理：QR Code → HTTPS → WebSocket，連線模式比較
3. QR Code 小實驗
4. 一句話的旅程（8 站資料流）
5. 排隊與效能試算（M/M/c 排隊模型）
6. 一鍵安裝與實作步驟
7. 除錯診所
8. 隨堂測驗

本 Space 只放互動教材（靜態網頁）；實際的 AI 對話伺服器在老師主機上執行（TalkMateAI_Classroom 專案）。
