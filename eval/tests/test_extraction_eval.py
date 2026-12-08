"""The extraction evaluation, run against FakeLLMClient: no network, no key, no cost.

The fake answers from the ground truth (an oracle), so these tests check the scoring
and bookkeeping, not any model.
"""

import json

import pytest
from app.extraction.prompt import FIELD_NAMES
from app.llm import FakeLLMClient, LLMResponseError, LLMUnavailable

from eval import extraction_eval as ev
from eval.synthetic_bills import fonts
from eval.synthetic_bills.generator import Options, generate

needs_fonts = pytest.mark.skipif(
    fonts.body_font_path() is None or fonts.hand_font_path() is None,
    reason="no Traditional Chinese font installed",
)


def oracle_answer(truth, confidence=0.95, **override):
    """What a perfect model would return for this bill, with optional misreads."""
    meta, values = truth["meta"], {**truth["fields"], **override}
    if meta["fills"]:
        items = [
            {"description": f["date"], "quantity": f["liters"], "unit_price": f["unit_price"], "amount": f["amount"]}
            for f in meta["fills"]
        ]
    else:
        items = [{k: i[k] for k in ("description", "quantity", "unit_price", "amount")} for i in meta["line_items"]]
    return {
        "document_type": ev.expected_document_type(meta),
        "printed_unit": meta["printed_unit"],
        "fields": {name: {"value": values[name], "confidence": confidence, "evidence": None} for name in FIELD_NAMES},
        "cross_check": {
            "line_items": items,
            "meter_previous": meta["meter_previous"],
            "meter_current": meta["meter_current"],
            "meter_multiplier": 1 if meta["meter_current"] else None,
        },
    }


def sequential_fake(answers):
    """Hands out answers in order; use with workers=1 so the order is the bill order."""
    queue = iter(answers)
    return FakeLLMClient(lambda request: next(queue))


@pytest.fixture(scope="module")
def bill_set(tmp_path_factory):
    if fonts.body_font_path() is None or fonts.hand_font_path() is None:
        pytest.skip("no Traditional Chinese font installed")
    out = tmp_path_factory.mktemp("bills")
    generate(out, Options(count=6, seed=5))  # six bills: one per layout
    return out, ev.load_ground_truth(out)


# ----------------------------------------------------------------------------- scoring rules


@pytest.mark.parametrize(
    ("name", "predicted", "expected", "match"),
    [
        ("quantity", 2846, 2846.0, True),
        ("quantity", 2846.004, 2846.0, True),  # rounding noise
        ("quantity", 2864.0, 2846.0, False),  # transposed digits
        ("quantity", "2846", 2846.0, False),  # a string is not a number
        ("total_amount", True, 1, False),
        ("document_number", "27 99 7724 41 8", "27-99-7724-41-8", True),
        ("document_number", "g45364966", "G45364966", True),
        ("document_number", "G45364969", "G45364966", False),
        ("customer_name", "示範物流有限公司　新竹辦公室", "示範物流有限公司 新竹辦公室", True),  # full-width space
        ("customer_name", "示範物流有限公司", "示範物流有限公司 新竹辦公室", False),
        ("site_address", None, None, True),
        ("site_address", "新竹市", None, False),
        ("period_end", None, "2025-06-30", False),
        ("period_end", "2025-06-30", "2025-06-30", True),
    ],
)
def test_values_match(name, predicted, expected, match):
    assert ev.values_match(name, predicted, expected) is match


def test_outcomes():
    assert ev.outcome(correct=True, flagged=False) == "accepted"
    assert ev.outcome(correct=True, flagged=True) == "false_alarm"
    assert ev.outcome(correct=False, flagged=True) == "caught"
    assert ev.outcome(correct=False, flagged=False) == "silent_error"


def test_price_lookup_matches_dated_snapshots():
    assert ev.price_for("gpt-6-luna") == (0.10, 0.50)
    assert ev.price_for("gpt-6-luna-2026-10-01") == (0.10, 0.50)
    assert ev.price_for("gpt-6.1-terra") == (1.00, 5.00)
    assert ev.price_for("some-other-model") is None
    assert ev.price_for("some-other-model", (1.0, 2.0)) == (1.0, 2.0)


# ----------------------------------------------------------------------------- end to end


@needs_fonts
def test_perfect_answers_score_full_marks(bill_set):
    bills_dir, truths = bill_set
    scores = ev.evaluate(truths, bills_dir, sequential_fake([oracle_answer(t) for t in truths]), workers=1)
    summary = ev.summarize(scores, requested_model="fake-model")

    assert summary["field_accuracy"] == 1.0
    assert summary["bills_all_fields_correct"] == 1.0
    assert summary["document_type_accuracy"] == 1.0
    assert summary["outcomes"]["silent_error"] == 0
    assert summary["outcomes"]["false_alarm"] == 0  # the checks do not flag correct readings
    assert summary["auto_accepted_bills"] == len(truths)
    assert summary["errors"] == []


@needs_fonts
def test_misreads_are_split_into_caught_and_silent(bill_set):
    bills_dir, truths = bill_set
    first, second = truths[0], truths[1]
    answers = [
        # A wrong total no longer matches the line items: reconciliation flags it.
        oracle_answer(first, total_amount=first["fields"]["total_amount"] + 450),
        # Nothing on the bill can confirm a customer name: a confident misread slips through.
        oracle_answer(second, customer_name="錯誤公司"),
        *[oracle_answer(t) for t in truths[2:]],
    ]
    scores = ev.evaluate(truths, bills_dir, sequential_fake(answers), workers=1)
    summary = ev.summarize(scores, requested_model="fake-model")

    assert scores[0].fields["total_amount"].outcome == "caught"
    assert scores[1].fields["customer_name"].outcome == "silent_error"
    assert summary["per_field"]["total_amount"]["caught"] == 1
    assert summary["per_field"]["customer_name"]["silent_error"] == 1
    assert summary["outcomes"]["caught"] >= 1
    assert summary["outcomes"]["silent_error"] == 1
    assert summary["catch_rate"] == pytest.approx(
        summary["outcomes"]["caught"] / (summary["outcomes"]["caught"] + 1), abs=1e-4
    )

    report = ev.render_report(summary, scores)
    assert "未攔截的錯誤明細" in report
    assert "錯誤公司" in report


@needs_fonts
def test_a_bad_answer_counts_as_a_failed_bill(bill_set):
    bills_dir, truths = bill_set
    answers = [LLMResponseError("truncated"), *[oracle_answer(t) for t in truths[1:]]]
    scores = ev.evaluate(truths, bills_dir, sequential_fake(answers), workers=1)
    summary = ev.summarize(scores, requested_model="fake-model")

    assert scores[0].status == "error"
    assert summary["errors"] == [{"bill_id": truths[0]["bill_id"], "error": "LLMResponseError: truncated"}]
    assert summary["bills_all_fields_correct"] == pytest.approx((len(truths) - 1) / len(truths), abs=1e-4)


@needs_fonts
def test_an_unusable_provider_aborts_the_run(bill_set):
    bills_dir, truths = bill_set
    client = FakeLLMClient(LLMUnavailable("bad key"))
    with pytest.raises(ev.Aborted, match="bad key"):
        ev.evaluate(truths, bills_dir, client, workers=1)


@needs_fonts
def test_cached_answers_are_reused_without_calling_the_model(bill_set, tmp_path):
    bills_dir, truths = bill_set
    truths = truths[:2]
    fake = sequential_fake([oracle_answer(t) for t in truths])
    first = ev.evaluate(truths, bills_dir, ev.CachingClient(fake, tmp_path), workers=1)
    assert len(fake.requests) == 2
    assert not any(s.cached for s in first)

    fake.responder = lambda request: pytest.fail("the model must not be called again")
    second = ev.evaluate(truths, bills_dir, ev.CachingClient(fake, tmp_path), workers=1)
    assert all(s.cached for s in second)
    assert [json.dumps(s.fields, default=vars) for s in second] == [json.dumps(s.fields, default=vars) for s in first]


@needs_fonts
def test_results_are_written(bill_set, tmp_path):
    bills_dir, truths = bill_set
    scores = ev.evaluate(truths, bills_dir, sequential_fake([oracle_answer(t) for t in truths]), workers=1)
    summary = ev.summarize(scores, requested_model="fake-model")
    ev.write_results(tmp_path, summary, scores, ev.render_report(summary, scores))

    assert json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))["field_accuracy"] == 1.0
    lines = (tmp_path / "results.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["bill_id"] for line in lines] == [t["bill_id"] for t in truths]
    assert (tmp_path / "report.md").read_text(encoding="utf-8").startswith("# 單據抽取評估")
