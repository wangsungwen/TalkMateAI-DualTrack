import type { Metadata } from 'next';
// 字型改用 geist 套件內建檔案：打包時不需連 Google Fonts（教室離線也能 build）
import { GeistSans } from 'geist/font/sans';
import { GeistMono } from 'geist/font/mono';
import './globals.css';
import Script from 'next/script';
import { WebSocketProvider } from '@/contexts/WebSocketContext';

const geistSans = GeistSans;
const geistMono = GeistMono;

export const metadata: Metadata = {
  title: 'TalkMateAI 課堂互動',
  description: '掃描 QR Code 與主機上的 3D 虛擬 AI 人物對話'
};

export default function RootLayout({
  children
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-Hant">
      <head>
        {/* Import map for TalkingHead ES modules */}
        <script
          type="importmap"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify({
              imports: {
                three:
                  'https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js',
                'three/addons/':
                  'https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/',
                talkinghead:
                  'https://cdn.jsdelivr.net/gh/met4citizen/TalkingHead@1.4/modules/talkinghead.mjs'
              }
            })
          }}
        />
      </head>

      <body
        className={`${geistSans.variable} ${geistMono.variable} antialiased`}
      >
        <WebSocketProvider>{children}</WebSocketProvider>

        {/* Load TalkingHead library */}
        <Script
          id="load-talkinghead"
          strategy="lazyOnload"
          dangerouslySetInnerHTML={{
            __html: `
              import('https://cdn.jsdelivr.net/gh/met4citizen/TalkingHead@1.4/modules/talkinghead.mjs')
                .then(module => {
                  window.TalkingHead = module.TalkingHead;
                  console.log('TalkingHead loaded globally');
                  window.dispatchEvent(new Event('talkinghead-loaded'));
                })
                .catch(err => {
                  console.error('Failed to load TalkingHead:', err);
                  window.dispatchEvent(new Event('talkinghead-error'));
                });
            `
          }}
        />
      </body>
    </html>
  );
}
