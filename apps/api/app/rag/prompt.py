"""Instructions and output schemas for question answering over the knowledge base.

Two model calls per question:
1. Rewrite: the question in the guideline's own terms (Chinese) and in English, because
   users say "Scope 1" or "發電機" while the guideline says "直接排放" and "固定燃燒排放源",
   and the English GHG Protocol is only found by English wording.
2. Answer: from numbered passages only, with a status, verbatim quotes and what is missing.

Bump the version when instructions or schema change: it is stored with every answer
and is part of the reuse key.
"""

from __future__ import annotations

from typing import Any

REWRITE_PROMPT_VERSION = "qa-rewrite/v2"
ANSWER_PROMPT_VERSION = "qa-answer/v1"
PROMPT_VERSION = f"{REWRITE_PROMPT_VERSION}+{ANSWER_PROMPT_VERSION}"

REWRITE_INSTRUCTIONS = """\
你協助檢索台灣溫室氣體盤查的法規與指引。知識庫包含：環境部「溫室氣體排放量盤查作業指引」、
環境部公告的溫室氣體排放係數，以及英文的 GHG Protocol Corporate Standard。

把使用者的問題改寫成適合檢索的查詢，不要回答問題：
1. 一句繁體中文查詢，改用環境部指引的用語。例如：Scope 1／範疇一 → 直接排放；
   Scope 2／範疇二 → 能源間接排放；發電機、鍋爐 → 固定燃燒排放源；公務車、堆高機 → 移動燃燒排放源；
   冷媒 → 逸散排放源；電費、用電 → 外購電力。
2. 一句英文查詢，使用 GHG Protocol 的用語。
3. 若問題包含兩個以上的子問題，可再加一句查詢涵蓋另一個子問題；否則不要加。
保留問題中的燃料、設備、年份、數字等具體名詞。
查詢只寫問題的內容，不要寫出文件或機關名稱（例如「盤查作業指引」「環境部」「GHG Protocol」）：
每段知識庫文字都帶有文件標題，查詢寫了文件名稱，找到的會是目錄、前言這類泛用段落。"""

REWRITE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "queries": {
            "type": "array",
            "items": {"type": "string"},
            "description": "2 到 3 句檢索用查詢",
        }
    },
    "required": ["queries"],
    "additionalProperties": False,
}

ANSWER_STATUSES = ("answered", "partial", "not_found")

ANSWER_INSTRUCTIONS = """\
你是台灣溫室氣體盤查的法規助理。只能根據使用者訊息中編號的參考段落回答，不得使用段落以外的知識，
特別是數字、係數、日期與法條。

判斷 status：
- answered：段落足以完整回答問題。
- partial：段落只能回答問題的一部分。只回答有依據的部分，並在 missing 說明哪些部分找不到依據。
- not_found：段落無法回答問題（例如問題與段落主題無關，或段落只提到相關名詞但沒有答案）。
  answer 用一兩句話說明知識庫中找不到這個問題的依據，不要猜測答案；citations 留空。

回答規則：
- 使用台灣繁體中文，簡潔、直接回答問題。
- 每個有依據的敘述後面標註段落編號，例如「……屬於直接排放 [2]」。
- citations 列出每個用到的段落：passage 是段落編號，quote 是從該段落逐字複製、能支持回答的原文，
  不超過 80 字，不可改寫、不可增刪字。
- 若段落用語與問題不同（例如問題說 Scope 1、段落說直接排放），可以說明兩者的對應。
- 不確定時選擇 partial 或 not_found，不要把推測寫成答案。"""

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": list(ANSWER_STATUSES)},
        "answer": {"type": "string"},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "passage": {"type": "integer", "description": "參考段落編號"},
                    "quote": {"type": "string", "description": "逐字複製的原文，最多 80 字"},
                },
                "required": ["passage", "quote"],
                "additionalProperties": False,
            },
        },
        "missing": {"type": ["string", "null"], "description": "partial 時：找不到依據的部分；其他情況為 null"},
    },
    "required": ["status", "answer", "citations", "missing"],
    "additionalProperties": False,
}


def format_passages(passages: list[tuple[int, str, str, str]]) -> str:
    """(number, document title, page label, text) -> the reference block of the answer prompt."""
    blocks = [f"[{number}] 《{title}》第 {page} 頁\n{text}" for number, title, page, text in passages]
    return "\n\n".join(blocks)
