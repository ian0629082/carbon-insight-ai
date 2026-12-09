import type { Metadata } from "next";
import { IBM_Plex_Sans, Noto_Sans_TC } from "next/font/google";
import Link from "next/link";

import { MainNav } from "@/components/nav-link";
import "./globals.css";

const plex = IBM_Plex_Sans({ variable: "--font-plex", subsets: ["latin"], weight: ["400", "500", "600"] });
const notoTc = Noto_Sans_TC({ variable: "--font-noto-tc", weight: ["400", "500", "700"], preload: false });

export const metadata: Metadata = {
  title: { default: "Carbon Insight：AI 碳排盤查系統", template: "%s｜Carbon Insight" },
  description: "AI 碳排盤查系統：LLM 讀取帳單、RAG 檢索法規，產出有出處、可追溯的 Scope 1／Scope 2 排放量。",
};

const NAV = [
  { href: "/", label: "首頁" },
  { href: "/import", label: "匯入資料" },
  { href: "/extractions", label: "單據抽取" },
  { href: "/qa", label: "法規問答" },
  { href: "/companies", label: "排放儀表板" },
  { href: "/imports", label: "匯入紀錄" },
  { href: "/factors", label: "排放係數" },
  { href: "/deidentify", label: "去識別匯出" },
] as const;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="zh-Hant-TW" className={`${plex.variable} ${notoTc.variable}`}>
      <body className="min-h-screen md:grid md:grid-cols-[13rem_minmax(0,1fr)]">
        <header className="border-b border-rule bg-sheet md:sticky md:top-0 md:h-screen md:border-r md:border-b-0">
          <div className="flex items-center gap-6 overflow-x-auto px-5 py-4 md:block md:px-6 md:py-8">
            <Link href="/" className="block shrink-0 text-[17px] font-semibold tracking-tight">
              Carbon Insight
            </Link>
            <nav aria-label="主要功能" className="md:mt-10">
              <MainNav items={NAV} />
            </nav>
          </div>
          <p className="hidden px-6 text-xs leading-relaxed text-ink-soft md:absolute md:bottom-8 md:block">
            排放係數依環境部、經濟部公告值換算；計算結果僅供展示與初步分析，不代表正式盤查結果。
          </p>
        </header>
        <main className="mx-auto w-full max-w-6xl min-w-0 px-5 py-8 md:px-10 md:py-12">{children}</main>
      </body>
    </html>
  );
}
