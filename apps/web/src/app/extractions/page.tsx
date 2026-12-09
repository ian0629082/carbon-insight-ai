import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { ErrorNote, Loading, PageTitle } from "@/components/page-states";
import { ApiError, api, type ExtractionQuota } from "@/lib/api";
import { DOCUMENT_TYPE_LABEL } from "@/lib/extraction";
import { formatDateTime } from "@/lib/format";

import { BillUploader } from "./bill-uploader";
import { SamplePicker } from "./sample-picker";
import { StatusBadge } from "./status-badge";

export const metadata: Metadata = { title: "單據抽取" };

export default function ExtractionsPage() {
  return (
    <div className="space-y-12">
      <PageTitle lead="上傳電費單、瓦斯費帳單或加油發票，由 AI 讀出用量、期間與金額。每個欄位都附信心分數；分數偏低或對帳不符的欄位會標出來，由你核對修正後才寫入活動資料。">
        單據抽取
      </PageTitle>
      <AcceptedDocuments />
      <section className="space-y-3">
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">試用範例單據</h2>
          <p className="text-sm text-ink-soft">
            合成的示範單據，附有預先記錄的模型回答：不需等待、不占每日次數，一樣走完檢查、對帳與人工確認流程。
          </p>
        </div>
        <Suspense fallback={<Loading label="正在讀取範例單據…" />}>
          <Samples />
        </Suspense>
      </section>
      <section className="max-w-xl space-y-3">
        <h2 className="text-lg font-semibold">上傳自己的單據</h2>
        <Suspense fallback={<Loading label="正在確認今日可用次數…" />}>
          <Upload />
        </Suspense>
        <p className="text-sm text-ink-soft">
          請勿上傳真實企業的帳單：展示站的資料所有訪客共用。原始檔案保存 7 天後刪除，但抽取出的欄位（含名稱、地址等）、模型原始輸出與人工修正會留作稽核紀錄，不會一併刪除。
        </p>
      </section>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">最近的抽取</h2>
        <Suspense fallback={<Loading label="正在讀取抽取紀錄…" />}>
          <RecentExtractions />
        </Suspense>
      </section>
    </div>
  );
}

const ACCEPTED = [
  ["電費單", "台電電費通知單或繳費憑證，上面有用電度數"],
  ["瓦斯費帳單", "天然氣帳單，上面有使用的立方公尺數"],
  ["加油發票", "加油站開的電子發票證明聯，品名寫著油品與公升數"],
  ["加油站月結對帳單", "車隊卡或公司帳戶的月結明細，一張有多筆加油"],
] as const;

function AcceptedDocuments() {
  return (
    <section className="max-w-3xl space-y-3 rounded-md border border-rule bg-sheet px-5 py-5">
      <h2 className="text-lg font-semibold">可以上傳哪些單據</h2>
      <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
        {ACCEPTED.map(([name, note]) => (
          <li key={name}>
            <span className="font-medium">{name}</span>
            <span className="block text-sm text-ink-soft">{note}</span>
          </li>
        ))}
      </ul>
      <p className="text-sm text-ink-soft">
        PDF 或手機照片都可以，拍清楚、不反光即可。單據上要看得到<strong className="font-medium text-ink">用量</strong>
        （度數、立方公尺或公升數）：只印金額的發票，系統會請你自己補上用量，不會用金額去猜，因為同樣 1,000
        元，油價不同、加的公升數也不同。餐廳、文具等與用電用油無關的發票，會標示為無法辨識，不會計算。
      </p>
    </section>
  );
}

async function Samples() {
  const samples = await api.extractionSamples().catch(() => null);
  if (!samples) return <ErrorNote message="無法讀取範例單據。" />;
  if (samples.length === 0) return <p className="text-ink-soft">目前沒有範例單據。</p>;
  return <SamplePicker samples={samples} />;
}

async function Upload() {
  let quota: ExtractionQuota;
  try {
    quota = await api.extractionQuota();
  } catch (error) {
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取今日可用次數。"} />;
  }
  const open = quota.model_available && quota.remaining > 0;
  return (
    <>
      <QuotaNote quota={quota} />
      <BillUploader disabled={!open} />
    </>
  );
}

function QuotaNote({ quota }: { quota: ExtractionQuota }) {
  if (!quota.model_available) {
    return (
      <p role="status" className="rounded-md bg-warn-bg px-4 py-3 text-sm">
        AI 抽取目前未啟用，可以先試用上方的範例單據。
      </p>
    );
  }
  if (quota.remaining === 0) {
    return (
      <p role="status" className="rounded-md bg-warn-bg px-4 py-3 text-sm">
        今天的 {quota.limit} 次抽取已經用完，{formatDateTime(quota.resets_at)} 重新開放；範例單據不受影響。
      </p>
    );
  }
  return (
    <p className="text-sm text-ink-soft">
      為控制費用，展示站每天最多呼叫模型 <span className="num">{quota.limit}</span> 次（所有訪客共用），今天還剩{" "}
      <span className="num font-medium text-ink">{quota.remaining}</span> 次。同一個檔案重新上傳會沿用先前的結果，不占次數。
    </p>
  );
}

async function RecentExtractions() {
  let items;
  try {
    items = await api.extractions();
  } catch (error) {
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取抽取紀錄。"} />;
  }
  if (items.length === 0) {
    return <p className="text-ink-soft">還沒有任何抽取紀錄。</p>;
  }
  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            <th className="px-4 py-2 font-medium">編號</th>
            <th className="px-4 py-2 font-medium">檔案</th>
            <th className="px-4 py-2 font-medium">單據類型</th>
            <th className="px-4 py-2 font-medium">上傳時間</th>
            <th className="px-4 py-2 font-medium">狀態</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.id} className="border-b border-rule-soft last:border-0">
              <td className="num px-4 py-2.5">
                <Link href={`/extractions/${item.id}`} className="underline decoration-rule underline-offset-4">
                  #{item.id}
                </Link>
              </td>
              <td className="max-w-64 truncate px-4 py-2.5">
                <Link href={`/extractions/${item.id}`} className="hover:underline">
                  {item.filename}
                </Link>
              </td>
              <td className="px-4 py-2.5 text-ink-soft">
                {item.document_type ? DOCUMENT_TYPE_LABEL[item.document_type] ?? item.document_type : "—"}
              </td>
              <td className="num px-4 py-2.5 whitespace-nowrap text-ink-soft">{formatDateTime(item.created_at)}</td>
              <td className="px-4 py-2.5">
                <StatusBadge
                  status={item.status}
                  needsReview={item.needs_review}
                  reviewFields={item.review_fields}
                  reviewed={item.reviewed}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
