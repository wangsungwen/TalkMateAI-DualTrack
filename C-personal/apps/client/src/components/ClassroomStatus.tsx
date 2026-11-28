'use client';

// 🎓 課堂模式：顯示「排隊第幾位 / AI 思考中 / 系統訊息 / 你說了什麼」的浮動提示條
import React, { useEffect, useState } from 'react';

type StatusDetail = { type: string; message?: string; text?: string; position?: number };

export const ClassroomStatus: React.FC = () => {
  const [msg, setMsg] = useState<StatusDetail | null>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const onStatus = (e: Event) => {
      const d = (e as CustomEvent<StatusDetail>).detail;
      setMsg(d);
      if (timer) clearTimeout(timer);
      // 排隊訊息持續顯示，其他訊息 4 秒後淡出
      if (d.type !== 'queue' || (d.position ?? 0) <= 1) {
        timer = setTimeout(() => setMsg(null), d.type === 'queue' ? 1500 : 4000);
      }
    };
    window.addEventListener('tm-status', onStatus);
    return () => window.removeEventListener('tm-status', onStatus);
  }, []);

  if (!msg) return null;

  const style =
    msg.type === 'error'
      ? 'bg-red-600'
      : msg.type === 'queue'
        ? 'bg-amber-500'
        : msg.type === 'transcription'
          ? 'bg-slate-800'
          : 'bg-cyan-600';
  const text =
    msg.type === 'transcription'
      ? `🗣️ 你說：「${msg.text}」`
      : msg.type === 'queue'
        ? `⏳ 排隊中：前面還有 ${Math.max(0, (msg.position ?? 1) - 1)} 位同學`
        : msg.message;

  return (
    <div className="pointer-events-none fixed top-4 left-1/2 z-[90] -translate-x-1/2 px-4">
      <div className={`${style} max-w-[90vw] rounded-full px-4 py-2 text-sm text-white shadow-xl`}>{text}</div>
    </div>
  );
};

export default ClassroomStatus;
