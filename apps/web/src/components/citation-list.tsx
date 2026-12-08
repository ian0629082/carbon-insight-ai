import type { Schemas } from "@/lib/api";

type Citation = Schemas["QACitation"];

/** Link to the cited page of the original PDF. */
export function pageHref(item: { url: string; pdf_page_start: number }) {
  return `${item.url}#page=${item.pdf_page_start}`;
}

export function sourceLabel(item: { document_title: string; section_title: string | null; page_label: string }) {
  return `${item.document_title}${item.section_title ? `・${item.section_title}` : ""}，第 ${item.page_label} 頁`;
}

/**
 * Verified quotes, each expandable to its document, section and page.
 * `anchor` prefixes the element ids so answer markers can link to them.
 */
export function CitationList({ citations, anchor }: { citations: Citation[]; anchor?: string }) {
  if (citations.length === 0) return null;
  return (
    <ol className="space-y-2 text-sm">
      {citations.map((c, index) => (
        <li key={index} id={anchor ? `${anchor}-${c.marker}` : undefined} className="scroll-mt-8">
          <details className="group rounded-md border border-rule-soft px-3 py-2 open:bg-paper">
            <summary className="cursor-pointer">
              <span className="num mr-1 text-ink-soft">[{c.marker}]</span>
              {c.document_title}，第 {c.page_label} 頁
            </summary>
            <div className="mt-2 space-y-1">
              <blockquote className="border-l-2 border-rule pl-3">「{c.quote}」</blockquote>
              {c.section_title && <p className="text-ink-soft">{c.section_title}</p>}
              <a href={pageHref(c)} target="_blank" rel="noreferrer" className="underline underline-offset-4">
                開啟原文第 {c.page_label} 頁
              </a>
            </div>
          </details>
        </li>
      ))}
    </ol>
  );
}
