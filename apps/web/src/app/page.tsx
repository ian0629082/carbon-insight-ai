import type { Metadata } from "next";

import { ImportWorkbench } from "./import-workbench";

export const metadata: Metadata = { title: "匯入資料" };

export default function ImportPage() {
  return (
    <div className="space-y-10">
      <header className="max-w-2xl space-y-3">
        <h1 className="text-[clamp(1.75rem,3.5vw,2.25rem)] leading-tight font-semibold tracking-tight">
          把活動資料變成可追溯的排放量
        </h1>
        <p className="text-ink-soft">
          上傳用電、燃料等活動資料 CSV。系統會先逐列檢查，再依年度排放係數計算 Scope 1／Scope 2
          排放量；確認無誤後才寫入資料庫，每個數字都能追溯到它的來源檔案與係數出處。
        </p>
      </header>
      <ImportWorkbench />
    </div>
  );
}
