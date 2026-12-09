import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { ErrorNote, Loading } from "@/components/page-states";
import { ApiError, api, type ExtractionDetail } from "@/lib/api";
import { DOCUMENT_TYPE_LABEL, FIELD_LABEL, ORIGIN_LABEL, ORIGIN_NOTE, isPending } from "@/lib/extraction";
import { formatDateTime, formatNumber } from "@/lib/format";

import { StatusBadge } from "../status-badge";
import { AutoRefresh } from "./auto-refresh";
import { ClassificationSuggestion } from "./classification";
import { ReviewForm } from "./review-form";

export const metadata: Metadata = { title: "核對單據" };

export default function ExtractionPage({ params }: PageProps<"/extractions/[id]">) {
  return (
    <div className="space-y-8">
      <Link href="/extractions" className="text-sm text-ink-soft underline decoration-rule underline-offset-4">
        所有抽取紀錄
      </Link>
      <Suspense fallback={<Loading label="正在讀取抽取結果…" />}>
        <Detail params={params} />
      </Suspense>
    </div>
  );
}

async function Detail({ params }: Pick<PageProps<"/extractions/[id]">, "params">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();

  let extraction: ExtractionDetail;
  try {
    extraction = await api.extraction(id);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取抽取結果。"} />;
  }

  const reviewable = extraction.status === "succeeded" && !extraction.review;
  const companies = reviewable ? await api.companies().then((list) => list.map((c) => c.name)).catch(() => []) : [];

  return (
    <>
      <header className="space-y-2">
        <h1 className="text-[clamp(1.4rem,2.6vw,1.75rem)] leading-tight font-semibold tracking-tight break-all">
          {extraction.filename}
        </h1>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-soft">
          <StatusBadge
            status={extraction.status}
            needsReview={extraction.needs_review}
            reviewFields={extraction.review_fields}
            reviewed={extraction.reviewed}
          />
          <span className="num">抽取 #{extraction.id}</span>
          {extraction.document_type && (
            <span>{DOCUMENT_TYPE_LABEL[extraction.document_type] ?? extraction.document_type}</span>
          )}
          <span className="num">上傳於 {formatDateTime(extraction.created_at)}</span>
        </div>
        {ORIGIN_NOTE[extraction.origin] && <p className="text-sm text-ink-soft">{ORIGIN_NOTE[extraction.origin]}</p>}
      </header>

      {isPending(extraction.status) && (
        <div role="status" className="rounded-md border border-rule bg-sheet px-5 py-4">
          <AutoRefresh />
          <p className="font-medium">AI 正在讀取單據…</p>
          <p className="text-sm text-ink-soft">通常需要 10–30 秒，完成後這個頁面會自動更新。</p>
        </div>
      )}

      {extraction.status === "failed" && <FailedNote extraction={extraction} />}

      {extraction.status === "succeeded" && (
        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <DocumentViewer extraction={extraction} />
          <div className="space-y-10">
            {extraction.review ? (
              <ReviewedSummary extraction={extraction} />
            ) : (
              <ReviewForm extraction={extraction} companies={companies} />
            )}
            <Suspense fallback={<Loading label="正在依知識庫產生分類建議…" />}>
              <ClassificationSuggestion extractionId={extraction.id} />
            </Suspense>
            <CrossCheck extraction={extraction} />
            <AuditTrail extraction={extraction} />
          </div>
        </div>
      )}
    </>
  );
}

function DocumentViewer({ extraction }: { extraction: ExtractionDetail }) {
  const src = `/extractions/${extraction.id}/document`;
  if (!extraction.document_available) {
    return (
      <p className="rounded-md border border-dashed border-rule bg-sheet px-5 py-8 text-ink-soft">
        原始檔案已超過保存期限並刪除；抽取出的欄位、模型原始輸出與人工修正仍保留作為稽核紀錄。
      </p>
    );
  }
  return (
    <figure className="space-y-2 lg:sticky lg:top-8">
      {extraction.media_type === "application/pdf" ? (
        // Hide the thumbnail pane and fit the page to the width, so the bill is readable beside the form.
        <iframe
          src={`${src}#navpanes=0&view=FitH`}
          title="原始單據"
          className="h-[75vh] w-full rounded-md border border-rule bg-sheet"
        />
      ) : (
        // A proxied, uploaded file of unknown size: next/image would need it allow-listed and resized.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="原始單據" className="w-full rounded-md border border-rule bg-sheet" />
      )}
      <figcaption className="text-sm text-ink-soft">
        原始單據，保存到 {formatDateTime(extraction.document_expires_at)}；之後只刪除原始檔案，抽取結果會保留。
        <a href={src} target="_blank" rel="noreferrer" className="ml-1 underline underline-offset-4">
          另開視窗
        </a>
      </figcaption>
    </figure>
  );
}

function FailedNote({ extraction }: { extraction: ExtractionDetail }) {
  return (
    <div className="space-y-3">
      <ErrorNote message={extraction.error_message ?? "抽取失敗。"} />
      {extraction.raw_output && (
        <details className="rounded-md border border-rule bg-sheet px-4 py-3 text-sm">
          <summary className="cursor-pointer text-ink-soft">模型原始輸出</summary>
          <pre className="mt-2 overflow-x-auto whitespace-pre-wrap">{extraction.raw_output}</pre>
        </details>
      )}
      <Link href="/extractions" className="inline-block font-medium underline underline-offset-4">
        重新上傳
      </Link>
    </div>
  );
}

function ReviewedSummary({ extraction }: { extraction: ExtractionDetail }) {
  const review = extraction.review!;
  return (
    <section className="space-y-4 rounded-md bg-ok-bg px-5 py-4">
      <div className="space-y-1">
        <p className="font-medium text-ok">已確認並寫入活動資料</p>
        <p className="num text-sm">
          {formatDateTime(review.reviewed_at)}，紀錄編號 {review.record_id ?? "（已刪除）"}
          {review.import_batch_id && `，匯入批次 #${review.import_batch_id}`}
        </p>
      </div>
      {review.corrections.length > 0 ? (
        <table className="w-full text-left text-sm">
          <caption className="mb-1 text-left font-medium">人工修正</caption>
          <thead className="text-ink-soft">
            <tr>
              <th className="py-1 pr-4 font-medium">欄位</th>
              <th className="py-1 pr-4 font-medium">AI 抽取</th>
              <th className="py-1 font-medium">修正為</th>
            </tr>
          </thead>
          <tbody>
            {review.corrections.map((c) => (
              <tr key={c.field} className="border-t border-ok/20">
                <td className="py-1 pr-4">{FIELD_LABEL[c.field] ?? c.field}</td>
                <td className="num py-1 pr-4 text-ink-soft line-through">{c.extracted ?? "空白"}</td>
                <td className="num py-1 font-medium">{c.corrected ?? "空白"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-sm">沒有修正，AI 抽取的值全部照用。</p>
      )}
      <div className="flex flex-wrap gap-4 text-sm font-medium">
        {review.company_id && (
          <Link href={`/companies/${review.company_id}`} className="underline underline-offset-4">
            查看排放儀表板
          </Link>
        )}
        {review.import_batch_id && (
          <Link href={`/imports#batch-${review.import_batch_id}`} className="underline underline-offset-4">
            查看匯入批次
          </Link>
        )}
      </div>
    </section>
  );
}

function CrossCheck({ extraction }: { extraction: ExtractionDetail }) {
  const check = extraction.cross_check;
  if (!check || (check.line_items.length === 0 && check.meter_current === null)) return null;
  const cell = (v: number | null) => (v === null ? "—" : formatNumber(v));
  return (
    <section className="space-y-3">
      <h2 className="font-semibold">對帳依據</h2>
      <p className="text-sm text-ink-soft">
        AI 另外抄下的明細與抄表數字，用來交叉核對用量與總金額；對不上的欄位會在上方標出。
      </p>
      {check.line_items.length > 0 && (
        <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-rule text-ink-soft">
              <tr>
                <th className="px-3 py-2 font-medium">項目</th>
                <th className="px-3 py-2 text-right font-medium">用量</th>
                <th className="px-3 py-2 text-right font-medium">單價</th>
                <th className="px-3 py-2 text-right font-medium">金額</th>
              </tr>
            </thead>
            <tbody>
              {check.line_items.map((item, index) => (
                <tr key={index} className="border-b border-rule-soft last:border-0">
                  <td className="px-3 py-1.5">{item.description ?? "—"}</td>
                  <td className="num px-3 py-1.5 text-right">{cell(item.quantity)}</td>
                  <td className="num px-3 py-1.5 text-right">{cell(item.unit_price)}</td>
                  <td className="num px-3 py-1.5 text-right">{cell(item.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {check.meter_current !== null && (
        <p className="num text-sm">
          抄表：上期 {cell(check.meter_previous)} → 本期 {cell(check.meter_current)}，倍數 {cell(check.meter_multiplier)}
        </p>
      )}
    </section>
  );
}

function AuditTrail({ extraction }: { extraction: ExtractionDetail }) {
  const llm = extraction.llm;
  if (!llm) return null;
  return (
    <details className="rounded-md border border-rule bg-sheet px-4 py-3 text-sm">
      <summary className="cursor-pointer text-ink-soft">稽核紀錄：模型、prompt 版本與原始輸出</summary>
      <dl className="num mt-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
        <dt className="text-ink-soft">模型</dt>
        <dd>
          {llm.provider} / {llm.model}
        </dd>
        <dt className="text-ink-soft">Prompt 版本</dt>
        <dd>{llm.prompt_version}</dd>
        <dt className="text-ink-soft">來源</dt>
        <dd>{ORIGIN_LABEL[extraction.origin]}</dd>
        <dt className="text-ink-soft">Token</dt>
        <dd>
          輸入 {llm.input_tokens ?? "—"}，輸出 {llm.output_tokens ?? "—"}
        </dd>
        <dt className="text-ink-soft">耗時</dt>
        <dd>{llm.latency_ms ?? "—"} ms</dd>
        <dt className="text-ink-soft">請求指紋</dt>
        <dd className="break-all">{llm.fingerprint}</dd>
      </dl>
      {extraction.raw_output && (
        <pre className="mt-3 max-h-80 overflow-auto rounded bg-paper p-3 text-xs whitespace-pre-wrap">
          {extraction.raw_output}
        </pre>
      )}
    </details>
  );
}
