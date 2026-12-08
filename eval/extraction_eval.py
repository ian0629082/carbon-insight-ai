"""Field-level evaluation of bill extraction on the synthetic set.

Runs the real pipeline (`app.extraction.extract_bill`: document preparation, the LLM
call, rule checks and reconciliation) on every bill and compares the result with the
ground truth written by the generator.

Accuracy alone is not the question for a review workflow. A misread that is flagged
for human review gets corrected; a misread that looks confident goes straight into
the emission inventory. Every field therefore lands in one of four outcomes:

    accepted      correct and not flagged
    false_alarm   correct but flagged (costs reviewer time)
    caught        wrong and flagged (the review screen catches it)
    silent_error  wrong and not flagged (the outcome that matters most)

Model answers are cached by request fingerprint, so re-running or changing the
scoring costs nothing; a new model, prompt version or image means a new call.

    python -m eval.synthetic_bills --count 50 --seed 42      # once, if output/ is empty
    python -m eval.extraction_eval                           # model from apps/api/.env
    python -m eval.extraction_eval --model gpt-6.1-terra --limit 5
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
API_DIR = REPO_ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.extraction import DocumentError, extract_bill  # noqa: E402
from app.extraction.pipeline import REQUIRED_FOR_CALCULATION, ExtractionResult  # noqa: E402
from app.extraction.prompt import PROMPT_VERSION  # noqa: E402
from app.llm import (  # noqa: E402
    LLMClient,
    LLMError,
    LLMUnavailable,
    StructuredRequest,
    StructuredResponse,
    Usage,
)

from eval.synthetic_bills.schema import EXTRACTION_FIELDS  # noqa: E402

DEFAULT_BILLS = REPO_ROOT / "eval" / "synthetic_bills" / "output"
DEFAULT_RESULTS = REPO_ROOT / "eval" / "results" / "extraction"
DEFAULT_CACHE = REPO_ROOT / "eval" / ".cache" / "extraction"

# USD per 1M tokens (input, output), from developers.openai.com/api/docs/pricing on
# 2026-12-08. Prices change: pass --price to override. Matched by model-id prefix,
# because the API may report a dated snapshot (e.g. gpt-6-luna-2026-10-01).
PRICES_PER_MILLION: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "gpt-6.2-astra": (8.00, 40.00),
}

NUMBER_FIELDS = {"quantity", "total_amount"}
OUTCOMES = ("accepted", "false_alarm", "caught", "silent_error")
CONFIDENCE_BUCKETS = ((0.0, 0.5), (0.5, 0.8), (0.8, 0.9), (0.9, 0.95), (0.95, 1.0001))
DOCUMENT_TYPES = {"electricity": "electricity_bill", "gas": "gas_bill"}
_DOC_NUMBER_NOISE = re.compile(r"[\s\-‐‑–—－]")


# --------------------------------------------------------------------------- scoring


def expected_document_type(meta: dict[str, Any]) -> str:
    return DOCUMENT_TYPES.get(meta["bill_type"]) or f"fuel_{meta['layout']}"


def _text(value: Any) -> str:
    """NFKC folds full-width characters; whitespace carries no meaning on a bill."""
    return "".join(unicodedata.normalize("NFKC", str(value)).split())


def values_match(name: str, predicted: Any, expected: Any) -> bool:
    """Whether an extracted value counts as correct.

    Numbers allow rounding noise only (0.1 % or 0.01). Document numbers ignore spaces
    and dashes, which are printed inconsistently. Other text must match after
    width/whitespace normalization: a wrong character in a name or address is wrong.
    """
    if expected is None:
        return predicted is None
    if predicted is None:
        return False
    if name in NUMBER_FIELDS:
        if isinstance(predicted, bool) or not isinstance(predicted, int | float):
            return False
        return math.isclose(float(predicted), float(expected), rel_tol=1e-3, abs_tol=0.01)
    if name == "document_number":
        return _DOC_NUMBER_NOISE.sub("", _text(predicted)).upper() == _DOC_NUMBER_NOISE.sub("", _text(expected)).upper()
    return _text(predicted) == _text(expected)


def outcome(correct: bool, flagged: bool) -> str:
    if correct:
        return "false_alarm" if flagged else "accepted"
    return "caught" if flagged else "silent_error"


@dataclass
class FieldScore:
    expected: Any
    predicted: Any
    correct: bool
    flagged: bool
    outcome: str
    confidence: float
    model_confidence: float
    issues: list[str] = field(default_factory=list)


@dataclass
class BillScore:
    bill_id: str
    file: str
    bill_type: str
    layout: str
    perturbations: list[str]
    status: str  # "ok" or "error"
    error: str | None = None
    document_type: str | None = None
    document_type_correct: bool | None = None
    needs_review: bool | None = None
    fields: dict[str, FieldScore] = field(default_factory=dict)
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cached: bool = False

    @property
    def all_correct(self) -> bool:
        return self.status == "ok" and all(f.correct for f in self.fields.values())

    @property
    def calculation_correct(self) -> bool:
        return self.status == "ok" and all(self.fields[name].correct for name in REQUIRED_FOR_CALCULATION)


def score_bill(truth: dict[str, Any], result: ExtractionResult) -> BillScore:
    meta = truth["meta"]
    score = BillScore(
        bill_id=truth["bill_id"],
        file=truth["file"],
        bill_type=meta["bill_type"],
        layout=meta["layout"],
        perturbations=list(meta["perturbations"]),
        status="ok",
        document_type=result.document_type,
        document_type_correct=result.document_type == expected_document_type(meta),
        needs_review=result.needs_review,
    )
    # A document classified as "other" goes to review as a whole, so every field is flagged.
    whole_document_flagged = result.document_type == "other"
    for name in EXTRACTION_FIELDS:
        f = result.fields[name]
        expected = truth["fields"][name]
        correct = values_match(name, f.value, expected)
        flagged = whole_document_flagged or f.needs_review
        score.fields[name] = FieldScore(
            expected=expected,
            predicted=f.value,
            correct=correct,
            flagged=flagged,
            outcome=outcome(correct, flagged),
            confidence=round(f.confidence, 3),
            model_confidence=round(f.model_confidence, 3),
            issues=list(f.issues),
        )
    if result.llm is not None:
        score.model = result.llm.model
        score.input_tokens = result.llm.usage.input_tokens
        score.output_tokens = result.llm.usage.output_tokens
        score.latency_ms = result.llm.latency_ms
    return score


def failed_bill(truth: dict[str, Any], error: str) -> BillScore:
    meta = truth["meta"]
    return BillScore(
        bill_id=truth["bill_id"],
        file=truth["file"],
        bill_type=meta["bill_type"],
        layout=meta["layout"],
        perturbations=list(meta["perturbations"]),
        status="error",
        error=error,
    )


# --------------------------------------------------------------------------- caching


class CachingClient:
    """Wraps an `LLMClient` and stores each answer under its request fingerprint.

    Only successful answers are cached; failures are retried on the next run.
    """

    def __init__(self, inner: LLMClient, cache_dir: Path):
        self.inner = inner
        self.provider = inner.provider
        self.model = inner.model
        self.cache_dir = cache_dir
        self.hits: set[str] = set()

    def _path(self, fingerprint: str) -> Path:
        return self.cache_dir / f"{fingerprint}.json"

    def generate_structured(self, request: StructuredRequest) -> StructuredResponse:
        fingerprint = request.fingerprint(self.model)
        path = self._path(fingerprint)
        if path.exists():
            stored = json.loads(path.read_text(encoding="utf-8"))
            stored["usage"] = Usage(**stored["usage"])
            self.hits.add(fingerprint)
            return StructuredResponse(**stored)
        response = self.inner.generate_structured(request)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(response), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        return response


# --------------------------------------------------------------------------- running


def load_ground_truth(bills_dir: Path) -> list[dict[str, Any]]:
    path = bills_dir / "ground_truth.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"{path} 不存在，請先執行 python -m eval.synthetic_bills --count 50 --seed 42")
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


class Aborted(Exception):
    """The provider is unusable (bad key, no quota, no network): stop instead of failing every bill."""


def evaluate(
    truths: Iterable[dict[str, Any]],
    bills_dir: Path,
    client: LLMClient,
    *,
    workers: int = 4,
    progress: Callable[[BillScore], None] | None = None,
) -> list[BillScore]:
    truths = list(truths)
    hits = client.hits if isinstance(client, CachingClient) else set()

    def run(truth: dict[str, Any]) -> BillScore:
        data = (bills_dir / truth["file"]).read_bytes()
        try:
            result = extract_bill(data, client)
        except LLMUnavailable as exc:
            raise Aborted(str(exc)) from exc
        except (DocumentError, LLMError) as exc:
            score = failed_bill(truth, f"{exc.__class__.__name__}: {exc}")
        else:
            score = score_bill(truth, result)
            score.cached = result.llm is not None and result.llm.fingerprint in hits
        if progress:
            progress(score)
        return score

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(run, truth) for truth in truths]
        try:
            return [future.result() for future in futures]
        except Aborted:
            for future in futures:
                future.cancel()
            raise


# --------------------------------------------------------------------------- summary


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def price_for(model: str | None, override: tuple[float, float] | None = None) -> tuple[float, float] | None:
    if override:
        return override
    if not model:
        return None
    matches = [key for key in PRICES_PER_MILLION if model.startswith(key)]
    return PRICES_PER_MILLION[max(matches, key=len)] if matches else None


def _group(scores: list[BillScore]) -> dict[str, Any]:
    ok = [s for s in scores if s.status == "ok"]
    fields = [f for s in ok for f in s.fields.values()]
    return {
        "bills": len(scores),
        "field_accuracy": _rate(sum(f.correct for f in fields), len(fields)),
        "calculation_fields_correct": _rate(sum(s.calculation_correct for s in ok), len(scores)),
        "silent_errors": sum(f.outcome == "silent_error" for f in fields),
    }


def summarize(
    scores: list[BillScore], *, requested_model: str, price: tuple[float, float] | None = None
) -> dict[str, Any]:
    ok = [s for s in scores if s.status == "ok"]
    models = sorted({s.model for s in ok if s.model})

    per_field = {}
    for name in EXTRACTION_FIELDS:
        counts = Counter(s.fields[name].outcome for s in ok)
        wrong = counts["caught"] + counts["silent_error"]
        per_field[name] = {
            "accuracy": _rate(counts["accepted"] + counts["false_alarm"], len(ok)),
            **{key: counts[key] for key in OUTCOMES},
            "catch_rate": _rate(counts["caught"], wrong),
        }

    all_fields = [f for s in ok for f in s.fields.values()]
    totals = Counter(f.outcome for f in all_fields)
    wrong = totals["caught"] + totals["silent_error"]
    auto_accepted = [s for s in ok if not s.needs_review]

    by_perturbation: dict[str, list[BillScore]] = defaultdict(list)
    for s in scores:
        for tag in s.perturbations or ["none"]:
            by_perturbation[tag].append(s)
    by_layout: dict[str, list[BillScore]] = defaultdict(list)
    for s in scores:
        by_layout[f"{s.bill_type}/{s.layout}"].append(s)

    calibration = []
    for low, high in CONFIDENCE_BUCKETS:
        bucket = [f for f in all_fields if low <= f.model_confidence < high]
        calibration.append(
            {
                "range": f"{low:.2f}–{min(high, 1.0):.2f}",
                "fields": len(bucket),
                "accuracy": _rate(sum(f.correct for f in bucket), len(bucket)),
            }
        )

    input_tokens = sum(s.input_tokens for s in ok)
    output_tokens = sum(s.output_tokens for s in ok)
    unit_price = price_for(models[0] if models else requested_model, price)
    cost = (input_tokens * unit_price[0] + output_tokens * unit_price[1]) / 1_000_000 if unit_price else None
    latencies = sorted(s.latency_ms for s in ok if s.latency_ms)

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "requested_model": requested_model,
        "models": models,
        "prompt_version": PROMPT_VERSION,
        "bills": len(scores),
        "errors": [{"bill_id": s.bill_id, "error": s.error} for s in scores if s.status == "error"],
        "document_type_accuracy": _rate(sum(bool(s.document_type_correct) for s in ok), len(scores)),
        "field_accuracy": _rate(totals["accepted"] + totals["false_alarm"], len(all_fields)),
        "bills_all_fields_correct": _rate(sum(s.all_correct for s in ok), len(scores)),
        "bills_calculation_fields_correct": _rate(sum(s.calculation_correct for s in ok), len(scores)),
        "outcomes": {key: totals[key] for key in OUTCOMES},
        "catch_rate": _rate(totals["caught"], wrong),
        "review_rate": _rate(totals["false_alarm"] + totals["caught"], len(all_fields)),
        "auto_accepted_bills": len(auto_accepted),
        "auto_accepted_bills_all_correct": sum(s.all_correct for s in auto_accepted),
        "per_field": per_field,
        "by_perturbation": {tag: _group(group) for tag, group in sorted(by_perturbation.items())},
        "by_layout": {key: _group(group) for key, group in sorted(by_layout.items())},
        "calibration": calibration,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "price_per_million": list(unit_price) if unit_price else None,
            "estimated_cost_usd": round(cost, 4) if cost is not None else None,
            "cost_per_bill_usd": round(cost / len(ok), 5) if cost is not None and ok else None,
            "latency_ms_p50": int(statistics.median(latencies)) if latencies else None,
            "latency_ms_p95": latencies[min(len(latencies) - 1, math.ceil(0.95 * len(latencies)) - 1)]
            if latencies
            else None,
            "cached_answers": sum(s.cached for s in ok),
        },
    }


# --------------------------------------------------------------------------- report

FIELD_LABELS = {
    "activity_type": "活動類型",
    "quantity": "用量",
    "unit": "單位",
    "period_start": "計費起日",
    "period_end": "計費迄日",
    "issue_date": "出帳日",
    "total_amount": "總金額",
    "document_number": "單據號碼",
    "vendor_name": "開立單位",
    "customer_name": "客戶名稱",
    "site_address": "地址",
}
PERTURBATION_LABELS = {
    "none": "無干擾",
    "unit_alias": "單位別名（度、公升）",
    "roc_date": "民國日期",
    "rotation": "旋轉",
    "blur": "模糊",
    "handwriting": "手寫備註",
    "jpeg_artifacts": "JPEG 壓縮雜訊",
}


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}%"


def _shown(value: Any) -> str:
    return "（空白）" if value is None else str(value)


def render_report(summary: dict[str, Any], scores: list[BillScore], manifest: dict[str, Any] | None = None) -> str:
    o = summary["outcomes"]
    usage = summary["usage"]
    model = ", ".join(summary["models"]) or summary["requested_model"]
    lines = [
        f"# 單據抽取評估：{model}",
        "",
        f"- 產生時間：{summary['generated_at']}",
        f"- Prompt 版本：`{summary['prompt_version']}`",
        f"- 資料：{summary['bills']} 張合成單據"
        + (f"（seed {manifest['seed']}，字型 {manifest.get('body_font')}）" if manifest else ""),
        "- 只用合成資料：版面、干擾與字型都是產生器做出來的，不代表真實帳單的表現。",
        "",
        "## 總覽",
        "",
        "| 指標 | 數值 |",
        "|---|---|",
        f"| 欄位準確率 | {_pct(summary['field_accuracy'])} |",
        f"| 計算必要欄位全對的單據¹ | {_pct(summary['bills_calculation_fields_correct'])} |",
        f"| 全部欄位都對的單據 | {_pct(summary['bills_all_fields_correct'])} |",
        f"| 單據類型判斷正確 | {_pct(summary['document_type_accuracy'])} |",
        f"| **讀錯但未標記（silent error）** | **{o['silent_error']} 個欄位** |",
        f"| 讀錯且被標記需確認（攔截率） | {o['caught']} 個（{_pct(summary['catch_rate'])}） |",
        f"| 讀對卻被標記（誤報） | {o['false_alarm']} 個 |",
        f"| 需人工確認的欄位比例 | {_pct(summary['review_rate'])} |",
        f"| 完全不需確認的單據 | {summary['auto_accepted_bills']} 張，其中全對 "
        f"{summary['auto_accepted_bills_all_correct']} 張 |",
        f"| 呼叫失敗 | {len(summary['errors'])} 張 |",
        "",
        "¹ 活動類型、用量、單位、計費迄日：算排放量需要的四個欄位。",
        "",
        "## 各欄位",
        "",
        "| 欄位 | 準確率 | 自動通過 | 誤報 | 攔截 | 未攔截錯誤 |",
        "|---|---|---|---|---|---|",
    ]
    for name, row in summary["per_field"].items():
        lines.append(
            f"| {FIELD_LABELS.get(name, name)} | {_pct(row['accuracy'])} | {row['accepted']} | "
            f"{row['false_alarm']} | {row['caught']} | {row['silent_error']} |"
        )

    lines += [
        "",
        "## 依干擾類型",
        "",
        "一張單據可能有多種干擾，會同時計入多列。",
        "",
        "| 干擾 | 單據數 | 欄位準確率 | 計算欄位全對 | 未攔截錯誤 |",
        "|---|---|---|---|---|",
    ]
    for tag, row in summary["by_perturbation"].items():
        lines.append(
            f"| {PERTURBATION_LABELS.get(tag, tag)} | {row['bills']} | {_pct(row['field_accuracy'])} | "
            f"{_pct(row['calculation_fields_correct'])} | {row['silent_errors']} |"
        )

    lines += [
        "",
        "## 依版面",
        "",
        "| 版面 | 單據數 | 欄位準確率 | 計算欄位全對 | 未攔截錯誤 |",
        "|---|---|---|---|---|",
    ]
    for key, row in summary["by_layout"].items():
        lines.append(
            f"| {key} | {row['bills']} | {_pct(row['field_accuracy'])} | "
            f"{_pct(row['calculation_fields_correct'])} | {row['silent_errors']} |"
        )

    lines += [
        "",
        "## 模型自評信心與實際準確率",
        "",
        "模型自己回報的信心（規則檢查之前）。若高信心區間的準確率明顯低於信心值，表示不能直接相信模型自評。",
        "",
        "| 模型信心 | 欄位數 | 實際準確率 |",
        "|---|---|---|",
    ]
    for row in summary["calibration"]:
        lines.append(f"| {row['range']} | {row['fields']} | {_pct(row['accuracy'])} |")

    cost = usage["estimated_cost_usd"]
    lines += [
        "",
        "## 用量與費用",
        "",
        f"- Token：輸入 {usage['input_tokens']:,}、輸出 {usage['output_tokens']:,}",
        "- 估計費用："
        + (
            f"US${cost:.4f}（每張 US${usage['cost_per_bill_usd']:.5f}，"
            f"單價 ${usage['price_per_million'][0]} / ${usage['price_per_million'][1]} 每百萬 token）"
            if cost is not None
            else "未知（沒有這個模型的單價，可用 --price 指定）"
        ),
        f"- 延遲：p50 {usage['latency_ms_p50']} ms、p95 {usage['latency_ms_p95']} ms",
        f"- 本次使用快取的回答：{usage['cached_answers']} 張（費用與延遲仍以原始呼叫計）",
    ]

    silent = [(s, name, f) for s in scores for name, f in s.fields.items() if f.outcome == "silent_error"]
    if silent:
        lines += [
            "",
            "## 未攔截的錯誤明細",
            "",
            "| 單據 | 欄位 | 正確答案 | 模型讀到 | 模型信心 |",
            "|---|---|---|---|---|",
        ]
        for s, name, f in silent:
            lines.append(
                f"| {s.bill_id} | {FIELD_LABELS.get(name, name)} | {_shown(f.expected)} | {_shown(f.predicted)} | "
                f"{f.model_confidence:.2f} |"
            )
    if summary["errors"]:
        lines += ["", "## 呼叫失敗", ""]
        lines += [f"- {e['bill_id']}：{e['error']}" for e in summary["errors"]]
    return "\n".join(lines) + "\n"


def write_results(out_dir: Path, summary: dict[str, Any], scores: list[BillScore], report: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (out_dir / "results.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for s in scores:
            fh.write(json.dumps(asdict(s), ensure_ascii=False) + "\n")
    (out_dir / "report.md").write_text(report, encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- CLI


def _slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", model).strip("-") or "model"


def _parse_price(text: str) -> tuple[float, float]:
    try:
        price_in, price_out = (float(part) for part in text.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("格式為 輸入單價,輸出單價（每百萬 token 美元），例如 0.1,0.5") from exc
    return price_in, price_out


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="用合成單據評估帳單抽取的逐欄準確率")
    parser.add_argument("--bills", type=Path, default=DEFAULT_BILLS, help="合成單據資料夾（含 ground_truth.jsonl）")
    parser.add_argument("--out", type=Path, help="結果資料夾，預設 eval/results/extraction/<模型>")
    parser.add_argument("--model", help="覆寫 apps/api/.env 的 OPENAI_MODEL")
    parser.add_argument("--limit", type=int, help="只跑前 N 張（先小量試跑）")
    parser.add_argument("--only", help="只跑指定單據，以逗號分隔，例如 bill-001,bill-007")
    parser.add_argument("--workers", type=int, default=4, help="同時送出的請求數")
    parser.add_argument("--price", type=_parse_price, help="每百萬 token 單價：輸入,輸出（美元）")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--no-cache", action="store_true", help="不讀也不寫快取，每張都重新呼叫")
    args = parser.parse_args(argv)

    from app import config
    from app.llm import OpenAIClient

    truths = load_ground_truth(args.bills)
    if args.only:
        wanted = {bill_id.strip() for bill_id in args.only.split(",") if bill_id.strip()}
        truths = [t for t in truths if t["bill_id"] in wanted]
    if args.limit:
        truths = truths[: args.limit]
    if not truths:
        print("沒有要評估的單據", file=sys.stderr)
        return 1

    model = args.model or config.OPENAI_MODEL
    try:
        client: LLMClient = OpenAIClient(config.OPENAI_API_KEY, model, timeout=config.LLM_TIMEOUT_SECONDS)
    except LLMUnavailable as exc:
        print(f"無法建立模型客戶端：{exc}（請在 apps/api/.env 設定）", file=sys.stderr)
        return 2
    if not args.no_cache:
        client = CachingClient(client, args.cache_dir)

    done = 0

    def progress(score: BillScore) -> None:
        nonlocal done
        done += 1
        if score.status == "error":
            status = f"失敗：{score.error}"
        else:
            correct = sum(f.correct for f in score.fields.values())
            silent = sum(f.outcome == "silent_error" for f in score.fields.values())
            status = f"{correct}/{len(score.fields)} 欄正確" + (f"，{silent} 個未攔截錯誤" if silent else "")
            status += "（快取）" if score.cached else f"（{score.latency_ms} ms）"
        print(f"[{done}/{len(truths)}] {score.bill_id} {status}", file=sys.stderr, flush=True)

    print(f"模型 {model}，共 {len(truths)} 張單據", file=sys.stderr)
    try:
        scores = evaluate(truths, args.bills, client, workers=args.workers, progress=progress)
    except Aborted as exc:
        print(f"中止：{exc}", file=sys.stderr)
        return 2

    manifest_path = args.bills / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else None
    summary = summarize(scores, requested_model=model, price=args.price)
    report = render_report(summary, scores, manifest)
    out_dir = args.out or DEFAULT_RESULTS / _slug(model)
    write_results(out_dir, summary, scores, report)

    o = summary["outcomes"]
    print(
        f"\n欄位準確率 {_pct(summary['field_accuracy'])}，計算欄位全對 "
        f"{_pct(summary['bills_calculation_fields_correct'])}，未攔截錯誤 {o['silent_error']} 個，"
        f"攔截率 {_pct(summary['catch_rate'])}，估計費用 "
        + (
            f"US${summary['usage']['estimated_cost_usd']:.4f}"
            if summary["usage"]["estimated_cost_usd"] is not None
            else "未知"
        )
    )
    print(f"報告：{out_dir / 'report.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
