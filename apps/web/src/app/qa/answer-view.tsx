import { CitationList, pageHref, sourceLabel } from "@/components/citation-list";
import type { QAResponse } from "@/lib/api";
import { STATUS_LABEL } from "@/lib/qa";

const STATUS_STYLE: Record<QAResponse["status"], string> = {
  answered: "bg-ok-bg text-ok",
  partial: "bg-warn-bg text-warn",
  not_found: "bg-paper text-ink-soft border border-rule",
};

/** One answer, styled by how much of it the knowledge base supports. */
export function AnswerView({ answer }: { answer: QAResponse }) {
  const anchor = `qa-${answer.id}`;
  return (
    <article className="space-y-4 rounded-md border border-rule bg-sheet px-5 py-5">
      <header className="space-y-2">
        <span className={`inline-block rounded px-2 py-0.5 text-sm font-medium ${STATUS_STYLE[answer.status]}`}>
          {STATUS_LABEL[answer.status]}
        </span>
        <h2 className="font-semibold">{answer.question}</h2>
      </header>

      {answer.status === "not_found" ? <NotFound answer={answer} /> : <Supported answer={answer} anchor={anchor} />}

      <Footer answer={answer} />
    </article>
  );
}

function Supported({ answer, anchor }: { answer: QAResponse; anchor: string }) {
  return (
    <>
      <p className="leading-relaxed whitespace-pre-line">
        <WithMarkers text={answer.answer} anchor={anchor} />
      </p>
      {answer.status === "partial" && answer.missing && (
        <div className="rounded-md bg-warn-bg px-4 py-3 text-sm">
          <p className="font-medium text-warn">以下部分在知識庫中找不到依據，沒有回答：</p>
          <p className="mt-1">{answer.missing}</p>
        </div>
      )}
      <section className="space-y-2">
        <h3 className="text-sm font-medium text-ink-soft">出處（點開可看原文）</h3>
        <CitationList citations={answer.citations} anchor={anchor} />
      </section>
    </>
  );
}

function NotFound({ answer }: { answer: QAResponse }) {
  return (
    <>
      <div className="space-y-1 rounded-md border border-dashed border-rule px-4 py-3">
        <p>{answer.answer}</p>
        {answer.verification.downgraded && (
          <p className="text-sm text-ink-soft">模型原本給了答案，但引用的原文都無法在知識庫中核對，因此不採用。</p>
        )}
        <p className="text-sm text-ink-soft">
          知識庫只收錄下方列出的文件；問題超出這些範圍時，系統會直接說明查無依據，而不是猜測。可以換個說法，或改問文件涵蓋的主題。
        </p>
      </div>
      {answer.related.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-sm font-medium text-ink-soft">最接近的段落（僅供參考，不是答案）</h3>
          <ul className="space-y-2 text-sm">
            {answer.related.map((p) => (
              <li key={p.chunk_id} className="rounded-md border border-rule-soft px-3 py-2">
                <p className="line-clamp-3 text-ink-soft">{p.excerpt}</p>
                <a href={pageHref(p)} target="_blank" rel="noreferrer" className="underline underline-offset-4">
                  {sourceLabel(p)}
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

const ORIGIN_NOTE: Record<QAResponse["origin"], string> = {
  model: "由 AI 依知識庫回答。",
  sample: "這是範例問題預先錄好的 AI 回答，不占每日次數。",
  reused: "相同問題先前已回答過，沿用該回答。",
};

function Footer({ answer }: { answer: QAResponse }) {
  const dropped = answer.verification.dropped_citations;
  return (
    <footer className="space-y-1 border-t border-rule-soft pt-3 text-xs text-ink-soft">
      {dropped > 0 && !answer.verification.downgraded && (
        <p>有 {dropped} 個引用無法在原文中核對，已移除這些引用與回答中的對應標記；原本靠它們支持的說法缺少依據，請謹慎參考。</p>
      )}
      <p>
        {ORIGIN_NOTE[answer.origin]}
        引用的原文都已逐字核對、確定出自文件，但回答本身沒有逐句驗證，請對照原文判斷；內容僅供參考，正式盤查請以主管機關公告為準。
      </p>
      {answer.queries.length > 0 && (
        <details>
          <summary className="cursor-pointer">檢索使用的查詢</summary>
          <ul className="mt-1 list-disc pl-5">
            {answer.queries.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </details>
      )}
    </footer>
  );
}

/** Turn the answer's [n] markers into links to the matching citation. */
function WithMarkers({ text, anchor }: { text: string; anchor: string }) {
  return text.split(/(\[\d+\])/).map((part, index) => {
    const marker = /^\[(\d+)\]$/.exec(part);
    if (!marker) return part;
    return (
      <a
        key={index}
        href={`#${anchor}-${marker[1]}`}
        className="num mx-0.5 align-super text-xs text-focus no-underline hover:underline"
      >
        [{marker[1]}]
      </a>
    );
  });
}
