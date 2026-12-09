import { pageHref, sourceLabel } from "@/components/citation-list";
import { ApiError, api, type Classification } from "@/lib/api";
import { formatNumber } from "@/lib/format";

const RULE_STATUS: Record<Classification["rule_status"], { text: string; tone: string } | null> = {
  matches: { text: "與系統目前的分類一致。", tone: "text-ok" },
  alternative: {
    text: "系統目前的分類是另一種用途下的分類，請依實際用途確認。",
    tone: "text-warn",
  },
  differs: { text: "與系統目前的分類不一致，請人工判斷。", tone: "text-error" },
  unknown: null,
};

/** Suggested scope and category, quoted from the knowledge base. Calls the model only for a new kind of bill. */
export async function ClassificationSuggestion({ extractionId }: { extractionId: number }) {
  let suggestion: Classification;
  try {
    suggestion = await api.classification(extractionId);
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) return null; // nothing to classify
    return (
      <Frame>
        <p className="text-sm text-ink-soft">
          {error instanceof ApiError ? error.message : "目前無法取得分類建議。"}
          不影響核對與寫入。
        </p>
      </Frame>
    );
  }

  const ruleStatus = RULE_STATUS[suggestion.rule_status];
  return (
    <Frame>
      {suggestion.status === "not_found" ? (
        <p className="rounded-md border border-dashed border-rule px-4 py-3 text-sm">
          知識庫中找不到能判斷「{suggestion.activity_type}」分類的依據。
          {suggestion.explanation}
        </p>
      ) : (
        <div className="space-y-3 rounded-md border border-rule bg-sheet px-5 py-4">
          <p className="text-lg font-semibold">
            {suggestion.scope ?? "範疇未定"}
            {suggestion.category && <span className="ml-2 font-medium">{suggestion.category}</span>}
          </p>
          {suggestion.status === "partial" && <p className="text-sm text-warn">知識庫只有部分依據，以下判斷不完整。</p>}
          {suggestion.depends_on_use && <p className="text-sm text-warn">分類取決於實際用途，單據本身無法確定。</p>}
          <p className="text-sm leading-relaxed">{suggestion.explanation}</p>
          {suggestion.alternatives.length > 0 && (
            <div className="text-sm">
              <p className="font-medium">其他可能的分類</p>
              <ul className="mt-1 space-y-1">
                {suggestion.alternatives.map((alt, index) => (
                  <li key={index}>
                    <span className="font-medium">
                      {alt.scope ?? "範疇未定"} {alt.category ?? ""}
                    </span>
                    <span className="text-ink-soft">：{alt.condition}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {suggestion.citations.length > 0 && (
            <ol className="space-y-2 border-t border-rule-soft pt-3 text-sm">
              {suggestion.citations.map((c) => (
                <li key={c.marker} className="space-y-0.5">
                  <p>
                    <span className="num mr-1 text-ink-soft">[{c.marker}]</span>「{c.quote}」
                  </p>
                  <a
                    href={pageHref(c)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-ink-soft underline underline-offset-4"
                  >
                    {sourceLabel(c)}
                  </a>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt className="text-ink-soft">系統目前分類</dt>
        <dd>
          {suggestion.current_rule
            ? `${suggestion.current_rule.scope} ${suggestion.current_rule.category}`
            : "尚未設定"}
          {ruleStatus && <span className={`ml-2 ${ruleStatus.tone}`}>{ruleStatus.text}</span>}
        </dd>
        <dt className="text-ink-soft">計算使用的係數</dt>
        <dd className="num">
          {suggestion.current_factor ? (
            <>
              {formatNumber(suggestion.current_factor.factor_value)} {suggestion.current_factor.factor_unit}（
              {suggestion.current_factor.valid_year} 年
              {!suggestion.current_factor.is_demo && `，${suggestion.current_factor.source}`}）
              {suggestion.current_factor.is_demo && (
                <span className="ml-2 rounded bg-warn-bg px-1.5 py-0.5 text-warn">示範係數，非正式公告值</span>
              )}
            </>
          ) : (
            <span className="text-warn">{missingFactorReason(suggestion)}</span>
          )}
        </dd>
      </dl>
      <p className="text-xs text-ink-soft">
        {suggestion.origin === "reused" ? "沿用同類單據先前的建議" : "由 AI 依知識庫產生"}
        ，僅供參考；寫入的分類仍以系統規則為準。
      </p>
    </Frame>
  );
}

/** Why no factor matches this bill. The calculation matches activity type, unit and year exactly. */
function missingFactorReason(suggestion: Classification): string {
  if (!suggestion.unit) return "單據缺少單位，無法對應係數";
  if (suggestion.factor_year === null) return "單據缺少計費迄日，無法判斷係數年度";
  return `${suggestion.factor_year} 年尚無「${suggestion.activity_type}」（${suggestion.unit}）的係數，計算時會列為缺少係數`;
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="font-semibold">AI 分類建議</h2>
      {children}
    </section>
  );
}
