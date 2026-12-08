"use server";

import { ApiError, api, type CalculationResponse, type DeidentifyResponse, type ImportResponse } from "@/lib/api";

export type ActionResult<T> = { ok: true; data: T } | { ok: false; error: string };

async function run<T>(fn: () => Promise<T>): Promise<ActionResult<T>> {
  try {
    return { ok: true, data: await fn() };
  } catch (error) {
    return { ok: false, error: error instanceof ApiError ? error.message : "發生未預期的錯誤，請稍後再試。" };
  }
}

function fileForm(form: FormData) {
  const file = form.get("file");
  if (!(file instanceof File) || file.size === 0) {
    throw new ApiError("請先選擇一個 CSV 檔案。", 400);
  }
  const out = new FormData();
  out.set("file", file, file.name);
  return out;
}

/** Validate and calculate without saving. */
export async function previewCsv(form: FormData): Promise<ActionResult<CalculationResponse>> {
  return run(() => api.preview(fileForm(form)));
}

/** Store the valid rows as one import batch. */
export async function importCsv(form: FormData): Promise<ActionResult<ImportResponse>> {
  return run(() => api.import(fileForm(form)));
}

export async function deidentifyCsv(form: FormData): Promise<ActionResult<DeidentifyResponse>> {
  return run(() => {
    const out = fileForm(form);
    for (const column of form.getAll("retained_free_text")) out.append("retained_free_text", column);
    return api.deidentify(out);
  });
}
