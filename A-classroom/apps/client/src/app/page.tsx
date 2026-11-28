'use client';

import { useState } from 'react';
import VoiceActivityDetector from '@/components/VoiceActivityDetector';
import TalkingHead from '@/components/TalkingHead';
import { CameraToggleButton, CameraStream } from '@/components/CameraStream';
import { AvatarSelector } from '@/components/AvatarSelector';
import JoinGate from '@/components/JoinGate'; // 🎓 課堂模式：暱稱加入 + HTTPS/LINE 檢查
import ClassroomStatus from '@/components/ClassroomStatus'; // 🎓 課堂模式：排隊/思考提示

export default function Home() {
  const [cameraStream, setCameraStream] = useState<MediaStream | null>(null);

  return (
    <main className="relative min-h-screen bg-gradient-to-br from-gray-50 to-gray-100">
      <JoinGate />
      <ClassroomStatus />

      {/* 3D 伴侶懸浮換裝面板 */}
      <AvatarSelector />

      {/* 鏡頭畫面定時擷取（Live Eye） */}
      <CameraStream cameraStream={cameraStream} />

      <div className="container mx-auto px-3 py-6 sm:px-4 sm:py-8">
        <div className="mb-5 text-center sm:mb-8">
          <h1 className="mb-1 text-2xl font-bold text-gray-900 sm:text-4xl">TalkMateAI 課堂互動</h1>
          <p className="text-sm text-gray-600 sm:text-lg">
            用語音和主機上的 3D 虛擬 AI 人物對話 ·{' '}
            <a href="/learn" target="_blank" className="text-cyan-700 underline">
              這是怎麼做到的？
            </a>
          </p>
        </div>

        <div className="mb-8 grid grid-cols-1 gap-5 sm:gap-8 xl:grid-cols-2">
          <div className="relative order-1">
            <div className="rounded-lg bg-white p-3 shadow-lg sm:p-6">
              <TalkingHead cameraStream={cameraStream} />
            </div>
          </div>
          <div className="order-2">
            <VoiceActivityDetector cameraStream={cameraStream} />
          </div>
        </div>
      </div>

      <CameraToggleButton onStreamChange={setCameraStream} />
    </main>
  );
}
