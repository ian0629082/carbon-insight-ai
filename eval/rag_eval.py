"""Evaluate knowledge-base Q&A on eval/rag_questions.jsonl.

Runs the real pipeline (`app.rag.qa.answer_question`: query rewriting, vector search,
answering, citation checks) against the ingested knowledge base and scores it on:

    Recall@k            for answerable questions, whether any of the first k passages
                        given to the model falls on an expected page
    citation precision  of the verified citations, the share on an expected page
    refusal rate        of unanswerable questions, the share answered "not_found"
    false refusal rate  of answerable questions, the share answered "not_found"

Expected answers are labelled by document and PDF page, not chunk id, so the set stays
valid when chunking changes. A baseline without query rewriting (the raw question
only) shows what rewriting adds. Seed questions (real questions from the MOENV FAQ,
which is not in the knowledge base) and augmented ones are reported apart.

Needs the knowledge base in DATABASE_URL (python -m scripts.ingest_knowledge in
apps/api). Model answers and embeddings are cached, so re-scoring costs nothing.

    python -m eval.rag_eval                      # model from apps/api/.env
    python -m eval.rag_eval --only s01,a09       # a few questions
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.llm import LLMClient, LLMError, LLMUnavailable  # noqa: E402
from app.rag.qa import PER_QUERY_K, PROMPT_VERSION, TOP_K, QAResult, answer_question  # noqa: E402
from app.rag.retrieval import Passage, search  # noqa: E402

from eval.extraction_eval import CachingClient, price_for  # noqa: E402

DEFAULT_QUESTIONS = REPO_ROOT / "eval" / "rag_questions.jsonl"
DEFAULT_RESULTS = REPO_ROOT / "eval" / "results" / "rag"
DEFAULT_CACHE = REPO_ROOT / "eval" / ".cache" / "rag"
EMBEDDING_CACHE = REPO_ROOT / "data" / "knowledge" / ".cache" / "embeddings.sqlite3"
KS = (1, 3, TOP_K)


# --------------------------------------------------------------------------- scoring


def on_expected_page(source_id: str, page_start: int, page_end: int, expected: Sequence[dict[str, Any]]) -> bool:
    """A passage or citation counts when it is from an expected document and spans an expected page."""
    return any(
        item["source_id"] == source_id and any(page_start <= page <= page_end for page in item["pages"])
        for item in expected
    )


def passage_hits(passages: Sequence[Passage], expected: Sequence[dict[str, Any]]) -> list[bool]:
    return [on_expected_page(p.source_id, p.pdf_page_start, p.pdf_page_end, expected) for p in passages]


def recall_at(hits: Sequence[bool], k: int) -> bool:
    return any(hits[:k])


def first_hit_rank(hits: Sequence[bool]) -> int | None:
    return next((rank for rank, hit in enumerate(hits, start=1) if hit), None)


def outcome(answerable: bool, status: str) -> str:
    """answered / partial / false_refusal for answerable questions; correct_refusal / overanswered otherwise."""
    if answerable:
        return "false_refusal" if status == "not_found" else status
    return "correct_refusal" if status == "not_found" else "overanswered"


@dataclass
class CitationScore:
    source_id: str
    pdf_pages: list[int]
    page_label: str
    quote: str
    on_expected_page: bool


@dataclass
class QuestionScore:
    id: str
    question: str
    language: str
    origin: str
    answerable: bool
    status: str  # answered / partial / not_found / error
    outcome: str
    error: str | None = None
    recall: dict[str, bool] = field(default_factory=dict)  # "@1", "@3", "@6"
    first_hit_rank: int | None = None
    baseline_recall: bool | None = None  # no rewriting, raw question only, @TOP_K
    citations: list[CitationScore] = field(default_factory=list)
    dropped_citations: int = 0
    downgraded: bool = False
    answer: str = ""
    missing: str | None = None
    queries: list[str] = field(default_factory=list)
    retrieved: list[str] = field(default_factory=list)  # "source_id p12-13" per passage, best first
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cached: bool = False
    reviewed_by_human: bool = False


def _where(p: Passage) -> str:
    pages = f"p{p.pdf_page_start}" if p.pdf_page_start == p.pdf_page_end else f"p{p.pdf_page_start}-{p.pdf_page_end}"
    return f"{p.source_id} {pages}"


def score_question(item: dict[str, Any], result: QAResult, baseline: Sequence[Passage] | None) -> QuestionScore:
    expected = item["expected"]
    score = QuestionScore(
        id=item["id"],
        question=item["question"],
        language=item["language"],
        origin=item["origin"],
        answerable=item["answerable"],
        reviewed_by_human=item.get("reviewed_by_human", False),
        status=result.status,
        outcome=outcome(item["answerable"], result.status),
        dropped_citations=result.verification.dropped_citations,
        downgraded=result.verification.downgraded,
        answer=result.answer,
        missing=result.missing,
        queries=list(result.queries),
        retrieved=[_where(p) for p in result.passages],
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        latency_ms=result.latency_ms,
    )
    if item["answerable"]:
        hits = passage_hits(result.passages, expected)
        score.recall = {f"@{k}": recall_at(hits, k) for k in KS}
        score.first_hit_rank = first_hit_rank(hits)
        if baseline is not None:
            score.baseline_recall = recall_at(passage_hits(baseline, expected), TOP_K)
    for citation in result.citations:
        p = citation.passage
        score.citations.append(
            CitationScore(
                source_id=p.source_id,
                pdf_pages=list(range(p.pdf_page_start, p.pdf_page_end + 1)),
                page_label=p.page_label,
                quote=citation.quote,
                on_expected_page=on_expected_page(p.source_id, p.pdf_page_start, p.pdf_page_end, expected),
            )
        )
    return score


def failed_question(item: dict[str, Any], error: str) -> QuestionScore:
    return QuestionScore(
        id=item["id"],
        question=item["question"],
        language=item["language"],
        origin=item["origin"],
        answerable=item["answerable"],
        reviewed_by_human=item.get("reviewed_by_human", False),
        status="error",
        outcome="error",
        error=error,
    )


# --------------------------------------------------------------------------- summary


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _metrics(scores: Sequence[QuestionScore]) -> dict[str, Any]:
    ok = [s for s in scores if s.status != "error"]
    answerable = [s for s in ok if s.answerable]
    unanswerable = [s for s in ok if not s.answerable]
    supported = [s for s in answerable if s.status != "not_found"]
    citations = [c for s in supported for c in s.citations]
    with_baseline = [s for s in answerable if s.baseline_recall is not None]
    return {
        "questions": len(scores),
        "errors": len(scores) - len(ok),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "reviewed_by_human": sum(s.reviewed_by_human for s in scores),
        "recall": {f"@{k}": _rate(sum(s.recall[f"@{k}"] for s in answerable), len(answerable)) for k in KS},
        "baseline_recall": _rate(sum(bool(s.baseline_recall) for s in with_baseline), len(with_baseline)),
        "citation_precision": _rate(sum(c.on_expected_page for c in citations), len(citations)),
        "citations": len(citations),
        "answers_with_expected_citation": _rate(
            sum(any(c.on_expected_page for c in s.citations) for s in supported), len(supported)
        ),
        "answered": _rate(sum(s.status == "answered" for s in answerable), len(answerable)),
        "partial": _rate(sum(s.status == "partial" for s in answerable), len(answerable)),
        "false_refusal_rate": _rate(sum(s.outcome == "false_refusal" for s in answerable), len(answerable)),
        "refusal_rate": _rate(sum(s.outcome == "correct_refusal" for s in unanswerable), len(unanswerable)),
        "dropped_citations": sum(s.dropped_citations for s in ok),
        "downgraded": sum(s.downgraded for s in ok),
    }


def summarize(
    scores: Sequence[QuestionScore], *, model: str, embedding_model: str, price: tuple[float, float] | None = None
) -> dict[str, Any]:
    tokens_in = sum(s.input_tokens for s in scores)
    tokens_out = sum(s.output_tokens for s in scores)
    unit = price or price_for(model)
    groups: dict[str, Sequence[QuestionScore]] = {
        "all": scores,
        "seed": [s for s in scores if s.origin == "seed"],
        "augmented": [s for s in scores if s.origin == "augmented"],
        "zh": [s for s in scores if s.language == "zh"],
        "en": [s for s in scores if s.language == "en"],
    }
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": model,
        "embedding_model": embedding_model,
        "prompt_version": PROMPT_VERSION,
        "top_k": TOP_K,
        "groups": {name: _metrics(group) for name, group in groups.items() if group},
        "usage": {
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "cached_questions": sum(s.cached for s in scores),
            "estimated_cost_usd": round((tokens_in * unit[0] + tokens_out * unit[1]) / 1_000_000, 4) if unit else None,
        },
    }


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.0f}%"


GROUP_LABEL = {"all": "全部", "seed": "真實問題", "augmented": "補充問題", "zh": "中文", "en": "英文"}
STATUS_LABEL = {"answered": "有依據", "partial": "部分", "not_found": "查無依據", "error": "錯誤"}


def render_report(summary: dict[str, Any], scores: Sequence[QuestionScore]) -> str:
    g, usage, top = summary["groups"], summary["usage"], f"@{summary['top_k']}"
    reviewed, total = g["all"]["reviewed_by_human"], g["all"]["questions"]
    cost = "未知" if usage["estimated_cost_usd"] is None else f"US${usage['estimated_cost_usd']:.4f}"
    lines = [
        "# 法規問答評估報告",
        "",
        f"- 模型：{summary['model']}；embedding：{summary['embedding_model']}；prompt：{summary['prompt_version']}",
        f"- 產生時間：{summary['generated_at']}；每題交給模型 {summary['top_k']} 段",
        f"- 估計費用（完整跑一次，含快取題）：{cost}（{usage['cached_questions']} 題取自快取）",
        "",
        f"標準答案以「文件＋PDF 頁碼」標註，由 Claude 對照原文標記；其中 {reviewed}／{total} 題經人工複核"
        "（`reviewed_by_human: true`），其餘尚未複核。"
        "真實問題取自環境部盤查登錄作業問答集；問答集本身不在知識庫中。",
        "",
        "## 指標",
        "",
        f"| 群組 | 題數（可答／不可答） | Recall@1 | Recall@3 | Recall{top} | 不改寫 Recall{top} | "
        "引用正確率 | 拒答率 | 錯誤拒答率 | 部分回答 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, m in g.items():
        lines.append(
            f"| {GROUP_LABEL[name]} | {m['answerable']}／{m['unanswerable']} | {_pct(m['recall']['@1'])} | "
            f"{_pct(m['recall']['@3'])} | {_pct(m['recall'][top])} | {_pct(m['baseline_recall'])} | "
            f"{_pct(m['citation_precision'])}（{m['citations']} 個） | {_pct(m['refusal_rate'])} | "
            f"{_pct(m['false_refusal_rate'])} | {_pct(m['partial'])} |"
        )
    lines += [
        "",
        "- **Recall@k**：可答題中，交給模型的前 k 段有任一段落在標準答案頁。",
        "- **不改寫 Recall@6**：只用原始問題檢索（不經 LLM 改寫查詢）的對照組。",
        "- **引用正確率**：通過逐字核對的引用中，落在標準答案頁的比例；落在其他頁不一定是錯，但代表依據和標註不同。",
        "- **拒答率**：不可答題回答「查無依據」的比例；**錯誤拒答率**：可答題回答「查無依據」的比例。",
        "",
        "## 逐題結果",
        "",
        "| 題號 | 來源 | 可答 | 狀態 | 首個命中 | 不改寫命中 | 引用（命中／總數） | 問題 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for s in scores:
        cited = f"{sum(c.on_expected_page for c in s.citations)}／{len(s.citations)}" if s.citations else "—"
        rank = "—" if not s.answerable else (str(s.first_hit_rank) if s.first_hit_rank else "未命中")
        baseline = "—" if s.baseline_recall is None else ("是" if s.baseline_recall else "否")
        flag = "" if s.outcome in ("answered", "partial", "correct_refusal") else " ⚠"
        lines.append(
            f"| {s.id} | {'真實' if s.origin == 'seed' else '補充'} | {'是' if s.answerable else '否'} | "
            f"{STATUS_LABEL.get(s.status, s.status)}{flag} | {rank} | {baseline} | {cited} | {s.question} |"
        )

    problems = [s for s in scores if s.outcome in ("false_refusal", "overanswered", "error")]
    misses = [s for s in scores if s.answerable and s.status != "error" and not s.first_hit_rank]
    if problems or misses:
        lines += ["", "## 需要檢視的題目", ""]
        for s in problems:
            lines.append(f"- **{s.id}（{s.outcome}）** {s.question}")
            lines.append(f"  - 回答：{s.error or s.answer}")
            lines.append(f"  - 檢索到：{'、'.join(s.retrieved) or '—'}")
        for s in misses:
            if s in problems:
                continue
            lines.append(f"- **{s.id}（檢索未命中）** {s.question}")
            lines.append(f"  - 檢索到：{'、'.join(s.retrieved) or '—'}")
    return "\n".join(lines) + "\n"


def write_results(out_dir: Path, summary: dict[str, Any], scores: Sequence[QuestionScore], report: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "results.jsonl").write_text(
        "".join(json.dumps(asdict(s), ensure_ascii=False) + "\n" for s in scores), encoding="utf-8"
    )
    (out_dir / "report.md").write_text(report, encoding="utf-8")


# --------------------------------------------------------------------------- running


def load_questions(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Aborted(Exception):
    """The provider is unusable: stop instead of failing every question."""


def evaluate(
    items: Iterable[dict[str, Any]],
    session_factory: Callable[[], Any],
    llm: LLMClient,
    embedder: Any,
    *,
    workers: int = 4,
    progress: Callable[[QuestionScore], None] | None = None,
) -> list[QuestionScore]:
    items = list(items)
    hits = llm.hits if isinstance(llm, CachingClient) else set()

    def run(item: dict[str, Any]) -> QuestionScore:
        with session_factory() as session:
            try:
                result = answer_question(session, item["question"], llm, embedder)
                baseline = None
                if item["answerable"]:
                    vector = embedder.embed([item["question"]]).vectors
                    baseline = search(session, vector, TOP_K, PER_QUERY_K)
            except LLMUnavailable as exc:
                raise Aborted(str(exc)) from exc
            except LLMError as exc:
                score = failed_question(item, f"{exc.__class__.__name__}: {exc}")
            else:
                score = score_question(item, result, baseline)
                score.cached = bool(result.calls) and all(call.fingerprint in hits for call in result.calls)
        if progress:
            progress(score)
        return score

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(run, item) for item in items]
        try:
            return [future.result() for future in futures]
        except Aborted:
            for future in futures:
                future.cancel()
            raise


def _slug(model: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-._" else "-" for ch in model)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="評估法規問答的檢索、引用與拒答")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--out", type=Path, help="結果資料夾，預設 eval/results/rag/<模型>")
    parser.add_argument("--model", help="覆寫 apps/api/.env 的 OPENAI_MODEL")
    parser.add_argument("--only", help="只跑指定題號，以逗號分隔，例如 s01,a09")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--no-cache", action="store_true")
    args = parser.parse_args(argv)

    from app import config
    from app.db import SessionLocal
    from app.llm import CachedEmbeddingClient, OpenAIClient, create_embedding_client

    items = load_questions(args.questions)
    if args.only:
        wanted = {i.strip() for i in args.only.split(",") if i.strip()}
        items = [item for item in items if item["id"] in wanted]
    if not items:
        print("沒有要評估的題目", file=sys.stderr)
        return 1

    model = args.model or config.OPENAI_MODEL
    try:
        llm: LLMClient = OpenAIClient(config.OPENAI_API_KEY, model, timeout=config.LLM_TIMEOUT_SECONDS)
        embedder = CachedEmbeddingClient(create_embedding_client(), EMBEDDING_CACHE)
    except LLMUnavailable as exc:
        print(f"無法建立模型客戶端：{exc}（請在 apps/api/.env 設定）", file=sys.stderr)
        return 2
    if not args.no_cache:
        llm = CachingClient(llm, args.cache_dir)

    done = 0

    def progress(score: QuestionScore) -> None:
        nonlocal done
        done += 1
        rank = "" if not score.answerable else f"，首個命中 {score.first_hit_rank or '無'}"
        note = "（快取）" if score.cached else ""
        print(f"[{done}/{len(items)}] {score.id} {score.outcome}{rank}{note}", file=sys.stderr, flush=True)

    print(f"模型 {model}，共 {len(items)} 題", file=sys.stderr)
    try:
        scores = evaluate(items, SessionLocal, llm, embedder, workers=args.workers, progress=progress)
    except Aborted as exc:
        print(f"中止：{exc}", file=sys.stderr)
        return 2

    summary = summarize(scores, model=model, embedding_model=embedder.model)
    out_dir = args.out or DEFAULT_RESULTS / _slug(model)
    write_results(out_dir, summary, scores, render_report(summary, scores))

    m = summary["groups"]["all"]
    print(
        f"\nRecall@{TOP_K} {_pct(m['recall'][f'@{TOP_K}'])}（不改寫 {_pct(m['baseline_recall'])}），"
        f"引用正確率 {_pct(m['citation_precision'])}，拒答率 {_pct(m['refusal_rate'])}，"
        f"錯誤拒答率 {_pct(m['false_refusal_rate'])}"
    )
    print(f"報告：{out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
