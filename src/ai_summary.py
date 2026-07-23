from __future__ import annotations

import os
from .analytics import make_demo_summary

def generate_summary(kpis: dict, results, mode: str | None = None) -> tuple[str, str]:
    mode = (mode or os.getenv("AI_MODE", "demo")).lower()
    if mode != "openai":
        return make_demo_summary(kpis, results), "demo"
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return "未設定 OPENAI_API_KEY，已改用示範摘要。\n\n" + make_demo_summary(kpis, results), "demo"
    try:
        from openai import OpenAI
        payload = {"total_tco2e": round(kpis["total"], 2), "scope1_tco2e": round(kpis["scope1"], 2), "scope2_tco2e": round(kpis["scope2"], 2), "largest_source": kpis["largest_source"], "largest_share_percent": round(kpis["largest_share"], 1)}
        response = OpenAI(api_key=api_key).responses.create(
            model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
            input=f"你是企業碳排分析助理。僅根據以下計算結果，以繁體中文產生 3 句務實摘要與 3 點建議；不得宣稱正式盤查或自行捏造數值。資料：{payload}",
        )
        return response.output_text, "openai"
    except Exception as exc:
        return f"AI 摘要暫時無法取得（{type(exc).__name__}），已改用示範摘要。\n\n" + make_demo_summary(kpis, results), "demo"
