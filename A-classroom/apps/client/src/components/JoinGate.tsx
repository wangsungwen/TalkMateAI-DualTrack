'use client';

// 🎓 課堂模式：學生掃 QR Code 進來後的「加入畫面」
//   - 輸入暱稱（老師端儀表板會顯示）
//   - 檢查是否為 HTTPS（否則手機會封鎖麥克風）
//   - 偵測 LINE / FB 內建瀏覽器（無法取得麥克風權限）

import React, { useEffect, useState } from 'react';
import { getNickname, setNickname, useWebSocket } from '@/contexts/WebSocketContext';

export const JoinGate: React.FC = () => {
  const { socket } = useWebSocket();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [secure, setSecure] = useState(true);
  const [inApp, setInApp] = useState(false);

  useEffect(() => {
    setOpen(!getNickname());
    setName(getNickname());
    setSecure(window.isSecureContext);
    setInApp(/Line\/|FBAN|FBAV|Instagram/i.test(navigator.userAgent));
  }, []);

  const join = () => {
    const n = name.trim().slice(0, 16) || '匿名同學';
    setNickname(n);
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ type: 'hello', nickname: n }));
    }
    setOpen(false);
  };

  if (!open) {
    return (
      <button
        onClick={() => setOpen(true)}
        className="fixed top-4 left-4 z-50 rounded-full bg-black/70 px-3 py-2 text-xs text-white shadow-lg"
        title="修改暱稱"
      >
        👤 {getNickname() || '設定暱稱'}
      </button>
    );
  }

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/85 p-6 backdrop-blur">
      <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl">
        <h2 className="text-2xl font-bold text-slate-900">🎭 加入 AI 對話教室</h2>
        <p className="mt-2 text-sm text-slate-600">
          你將與老師主機上的 3D 虛擬 AI 人物用語音對話。請先輸入暱稱：
        </p>

        {!secure && (
          <div className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">
            ⚠️ 目前網址不是 HTTPS，手機瀏覽器會封鎖麥克風。請改掃老師畫面上標示「HTTPS ✓」的 QR Code。
          </div>
        )}
        {inApp && (
          <div className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-800">
            ⚠️ 你正在 LINE / FB 的內建瀏覽器中，可能無法使用麥克風。請點右上角「⋯」→「以預設瀏覽器開啟」。
          </div>
        )}

        <input
          autoFocus
          value={name}
          maxLength={16}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && join()}
          placeholder="例如：小明、A12"
          className="mt-4 w-full rounded-lg border border-slate-300 px-4 py-3 text-lg outline-none focus:border-cyan-500"
        />
        <button
          onClick={join}
          className="mt-4 w-full rounded-lg bg-cyan-600 py-3 text-lg font-bold text-white hover:bg-cyan-700"
        >
          加入
        </button>
        <ul className="mt-4 list-disc pl-5 text-xs leading-6 text-slate-500">
          <li>建議戴耳機，避免 AI 聽到自己的聲音</li>
          <li>同時很多人時會自動排隊，畫面上方會顯示順位</li>
          <li>你的對話只存在老師主機的記憶體中，離線即清除</li>
        </ul>
      </div>
    </div>
  );
};

export default JoinGate;
