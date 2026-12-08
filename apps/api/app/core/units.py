from __future__ import annotations

UNIT_ALIASES = {
    "kwh": "kWh",
    "KWH": "kWh",
    "度": "kWh",
    "千瓦小時": "kWh",
    "l": "L",
    "liter": "L",
    "litre": "L",
    "公升": "L",
    "m3": "m3",
    "m³": "m3",
    "立方公尺": "m3",
}


def normalize_unit(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return UNIT_ALIASES.get(text, UNIT_ALIASES.get(text.lower(), text))
