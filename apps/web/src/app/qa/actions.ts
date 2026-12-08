"use server";

import type { ActionResult } from "@/app/actions";
import { ApiError, api, type QAResponse } from "@/lib/api";
import { QUESTION_LENGTH } from "@/lib/qa";

export async function askQuestion(question: string): Promise<ActionResult<QAResponse>> {
  const text = question.trim();
  if (text.length < QUESTION_LENGTH.min) return { ok: false, error: "請先輸入問題。" };
  if (text.length > QUESTION_LENGTH.max) return { ok: false, error: `問題請控制在 ${QUESTION_LENGTH.max} 字以內。` };
  try {
    return { ok: true, data: await api.ask(text) };
  } catch (error) {
    return {
      ok: false,
      error: error instanceof ApiError ? error.message : "發生未預期的錯誤，請稍後再試。",
    };
  }
}
