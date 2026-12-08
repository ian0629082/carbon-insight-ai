"use server";

import type { ActionResult } from "@/app/actions";
import { ApiError, api, type ExtractionConfirm, type ExtractionDetail, type ExtractionSummary } from "@/lib/api";

const BILL_TYPES = new Set(["application/pdf", "image/png", "image/jpeg", "image/webp"]);

async function run<T>(fn: () => Promise<T>): Promise<ActionResult<T>> {
  try {
    return { ok: true, data: await fn() };
  } catch (error) {
    return { ok: false, error: error instanceof ApiError ? error.message : "發生未預期的錯誤，請稍後再試。" };
  }
}

/** Upload a bill; the API queues the extraction and answers at once. */
export async function uploadBill(form: FormData): Promise<ActionResult<ExtractionSummary>> {
  return run(() => {
    const file = form.get("file");
    if (!(file instanceof File) || file.size === 0) throw new ApiError("請先選擇一張單據。", 400);
    // The API detects the type from the bytes; this only catches obvious mistakes early.
    if (file.type && !BILL_TYPES.has(file.type)) throw new ApiError("請上傳 PDF、PNG、JPEG 或 WebP 檔案。", 400);
    const out = new FormData();
    out.set("file", file, file.name);
    return api.uploadBill(out);
  });
}

/** Run the extraction on a built-in sample bill (recorded answer, no model call). */
export async function startSample(key: string): Promise<ActionResult<ExtractionSummary>> {
  return run(() => api.startSample(key));
}

/** Store the reviewed fields as an activity record. */
export async function confirmBill(id: number, body: ExtractionConfirm): Promise<ActionResult<ExtractionDetail>> {
  return run(() => api.confirmBill(id, body));
}
