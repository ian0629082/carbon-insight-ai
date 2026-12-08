"""Instructions and output schema for bill extraction.

Bump PROMPT_VERSION whenever INSTRUCTIONS or the schema change: it is stored with
every extraction and is part of the cache key, so old results are never reused for a
different prompt.
"""

from __future__ import annotations

from typing import Any

PROMPT_VERSION = "bill-extraction/v1"
SCHEMA_NAME = "bill_extraction"

# Must match data/activity_rules.csv (a test checks this).
ACTIVITY_UNITS = {"外購電力": "kWh", "天然氣": "m3", "柴油": "L", "汽油": "L"}
DOCUMENT_TYPES = ["electricity_bill", "gas_bill", "fuel_receipt", "fuel_statement", "other"]

# name -> JSON Schema of the value (always nullable: null means "not on the document").
FIELD_TYPES: dict[str, dict[str, Any]] = {
    "activity_type": {"type": ["string", "null"], "enum": [*ACTIVITY_UNITS, None]},
    "quantity": {"type": ["number", "null"]},
    "unit": {"type": ["string", "null"], "enum": [*sorted(set(ACTIVITY_UNITS.values())), None]},
    "period_start": {"type": ["string", "null"]},
    "period_end": {"type": ["string", "null"]},
    "issue_date": {"type": ["string", "null"]},
    "total_amount": {"type": ["number", "null"]},
    "document_number": {"type": ["string", "null"]},
    "vendor_name": {"type": ["string", "null"]},
    "customer_name": {"type": ["string", "null"]},
    "site_address": {"type": ["string", "null"]},
}
FIELD_NAMES = tuple(FIELD_TYPES)


def _field_schema(value_schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "value": value_schema,
            "confidence": {"type": "number", "description": "0 到 1：這個值正確的把握"},
            "evidence": {"type": ["string", "null"], "description": "單據上對應的原文，最多 40 字"},
        },
        "required": ["value", "confidence", "evidence"],
        "additionalProperties": False,
    }


NULLABLE_NUMBER: dict[str, Any] = {"type": ["number", "null"]}

# Copied from the document only to cross-check the scored fields; never scored itself.
CROSS_CHECK_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "line_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": ["string", "null"]},
                    "quantity": NULLABLE_NUMBER,
                    "unit_price": NULLABLE_NUMBER,
                    "amount": NULLABLE_NUMBER,
                },
                "required": ["description", "quantity", "unit_price", "amount"],
                "additionalProperties": False,
            },
        },
        "meter_previous": NULLABLE_NUMBER,
        "meter_current": NULLABLE_NUMBER,
        "meter_multiplier": NULLABLE_NUMBER,
    },
    "required": ["line_items", "meter_previous", "meter_current", "meter_multiplier"],
    "additionalProperties": False,
}

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "document_type": {"type": "string", "enum": DOCUMENT_TYPES},
        "printed_unit": {"type": ["string", "null"], "description": "單據上用量的單位原文，例如 度、公升、m³"},
        "fields": {
            "type": "object",
            "properties": {name: _field_schema(schema) for name, schema in FIELD_TYPES.items()},
            "required": list(FIELD_NAMES),
            "additionalProperties": False,
        },
        "cross_check": CROSS_CHECK_SCHEMA,
    },
    "required": ["document_type", "printed_unit", "fields", "cross_check"],
    "additionalProperties": False,
}

INSTRUCTIONS = """\
你是碳盤查助理，負責從台灣的電費單、天然氣帳單與加油單據影像中，抽取計算溫室氣體排放所需的活動資料。
只根據影像中看得到的內容回答；看不到或不確定的欄位填 null，絕對不要猜測或自行計算出單據上沒有的值。

欄位規則：
- activity_type：電費單為「外購電力」，天然氣帳單為「天然氣」，加油單據依油品填「柴油」或「汽油」。
- quantity：本期的計費用量（電力度數、用氣量、加油公升數），只填數字。
  - 不要用電表指數、前期用量、歷史用量圖或金額。
  - 月結對帳單有多筆加油時，填「合計」列的總公升數。
- unit：用量換算成標準單位：電力 kWh、天然氣 m3、油品 L。
  - 注意：電費單上的「度」是 kWh；天然氣帳單上的「度」是 m3。
- printed_unit：照抄單據上用量的單位原文。
- period_start、period_end：計費期間或對帳期間的起訖日；單張加油發票兩者都填交易日期。
- issue_date：出帳日、開立日或製表日期；不是繳費期限。
- 所有日期一律輸出 YYYY-MM-DD。民國年要加 1911 換算成西元年（例如 114年03月05日 → 2025-03-05）。
- total_amount：本期應繳或總計金額（新台幣，含稅），只填數字。
- document_number：電號、用戶編號、發票號碼或對帳單號。
- vendor_name：開立單據的公司或加油站。customer_name：用戶名稱或買方。
- site_address：用電／用氣地址或帳單地址；加油站站址不是客戶地址，沒有就填 null。
- 手寫註記不是單據內容，除非它是唯一來源，否則忽略。

confidence 代表你對該值正確的把握：字跡清楚且標籤明確給 0.9 以上；需要推斷、影像模糊或有多個候選值時給 0.5 到 0.8；
幾乎看不清楚給 0.3 以下。值為 null 時，confidence 代表你對「單據上確實沒有這個欄位」的把握。
evidence 填你依據的原文片段，值為 null 時 evidence 也填 null。

cross_check 用來核對上面的欄位，請照抄單據上印出的數字，不要自行計算：
- line_items：費用明細的每一列（項目、用量、單價、金額），包含基本費與營業稅；沒有的欄位填 null。
  月結對帳單每筆加油各一列，不要包含「合計」列。單張發票只有一列。
- meter_previous、meter_current、meter_multiplier：電表或瓦斯表的上期指數、本期指數與倍數；單據上沒有就填 null。
即使核對結果對不上，也不要為了湊數字而修改 fields 裡的值，照實填寫即可。

若影像不是上述任何一種單據，document_type 填 other，所有欄位填 null，line_items 填空陣列。
"""

USER_TEXT = "請抽取這張單據的活動資料。"
