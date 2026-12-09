import type { Metadata } from "next";
import { Suspense, cache } from "react";

import { ErrorNote, Loading, PageTitle } from "@/components/page-states";
import { api, type QAScope } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";

import { QaWorkbench } from "./qa-workbench";

export const metadata: Metadata = { title: "法規問答" };

// The workbench (for its examples) and the side panel read the same scope: fetch it once.
const getScope = cache(() => api.qaScope());

export default function QaPage() {
  return (
    <div className="space-y-10">
      <PageTitle lead="用自然語言詢問溫室氣體盤查的規定。回答只根據下方列出的文件，附上出處頁碼與原文；每則引用的原文都經過逐字核對，確定出自文件。回答的文字由 AI 撰寫，沒有逐句驗證，請點開原文對照。文件裡找不到的，會直接告訴你查無依據。">
        法規問答
      </PageTitle>
      <div className="grid items-start gap-10 lg:grid-cols-[minmax(0,1fr)_18rem]">
        <Suspense fallback={<QaWorkbench examples={[]} />}>
          <Workbench />
        </Suspense>
        <aside className="space-y-3 text-sm">
          <Suspense fallback={<Loading label="正在讀取知識庫範圍…" />}>
            <Scope />
          </Suspense>
        </aside>
      </div>
    </div>
  );
}

async function Workbench() {
  const examples = await getScope().then(
    (scope) => scope.examples,
    () => [], // the side panel reports the error
  );
  return <QaWorkbench examples={examples} />;
}

async function Scope() {
  let scope: QAScope;
  try {
    scope = await getScope();
  } catch {
    return <ErrorNote message="無法讀取知識庫範圍。" />;
  }
  return (
    <>
      <section className="space-y-2 rounded-md border border-rule bg-sheet px-4 py-4">
        <h2 className="font-semibold">知識庫涵蓋的文件</h2>
        {scope.documents.length === 0 ? (
          <p className="text-ink-soft">知識庫目前是空的，尚無法回答問題。</p>
        ) : (
          <ul className="space-y-2">
            {scope.documents.map((doc) => (
              <li key={doc.source_id}>
                <a href={doc.url} target="_blank" rel="noreferrer" className="underline underline-offset-4">
                  {doc.title}
                </a>
                <p className="num text-xs text-ink-soft">
                  {doc.publisher}・{doc.page_count} 頁・
                  {doc.language === "en" ? "英文" : "中文"}・{formatDate(doc.ingested_at)} 匯入
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
      <p className="num text-ink-soft">
        {scope.model_available
          ? `今日還可提問 ${scope.remaining}／${scope.limit} 題（所有訪客共用），${formatDateTime(scope.resets_at)} 重置。`
          : "目前沒有設定模型，只能查看先前問過的問題。"}
        {scope.model_available && scope.remaining === 0 && " 今日額度已用完，只有先前問過的問題能直接取得回答。"}
      </p>
    </>
  );
}
