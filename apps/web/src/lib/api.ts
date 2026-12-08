import "server-only";

import type { components } from "./api-types";

export type Schemas = components["schemas"];
export type CalculationResponse = Schemas["CalculationResponse"];
export type ImportResponse = Schemas["ImportResponse"];
export type ImportBatch = Schemas["ImportBatchOut"];
export type Company = Schemas["CompanyOut"];
export type CompanyEmissions = Schemas["CompanyEmissionsResponse"];
export type EmissionFactor = Schemas["EmissionFactor"];
export type DeidentifyResponse = Schemas["DeidentifyResponse"];
export type ExtractionSummary = Schemas["ExtractionSummary"];
export type ExtractionDetail = Schemas["ExtractionDetail"];
export type ExtractionConfirm = Schemas["ExtractionConfirm"];
export type ExtractionSample = Schemas["ExtractionSample"];
export type ExtractionQuota = Schemas["ExtractionQuota"];
export type Classification = Schemas["ClassificationOut"];
export type QAResponse = Schemas["QAResponse"];
export type QAScope = Schemas["QAScope"];

// The browser never talks to the API directly: Server Components and Server Actions
// call it from the Next.js server, so the API URL stays internal and no CORS is needed.
const API_URL = process.env.API_URL ?? "http://localhost:8000";
// Shared secret checked by the API (see apps/api/app/security.py). Server-only: no NEXT_PUBLIC_ prefix.
const API_KEY = process.env.API_KEY;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function send(path: string, init?: RequestInit): Promise<Response> {
  try {
    const headers = new Headers(init?.headers);
    if (API_KEY) headers.set("X-API-Key", API_KEY);
    return await fetch(`${API_URL}${path}`, { cache: "no-store", ...init, headers });
  } catch {
    throw new ApiError("無法連線到後端 API。若是剛閒置一段時間，後端可能正在喚醒，請稍候 30 秒再試一次。", 503);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await send(path, init);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : `API 回應 ${response.status}`;
    throw new ApiError(detail, response.status);
  }
  return response.json() as Promise<T>;
}

export const api = {
  companies: () => request<Company[]>("/api/v1/companies"),
  companyEmissions: (id: number, filters: { year?: number; siteId?: number } = {}) => {
    const query = new URLSearchParams();
    if (filters.year) query.set("year", String(filters.year));
    if (filters.siteId) query.set("site_id", String(filters.siteId));
    const qs = query.size ? `?${query}` : "";
    return request<CompanyEmissions>(`/api/v1/companies/${id}/emissions${qs}`);
  },
  imports: () => request<ImportBatch[]>("/api/v1/imports"),
  factors: () => request<EmissionFactor[]>("/api/v1/emission-factors"),
  preview: (form: FormData) => request<CalculationResponse>("/api/v1/calculations", { method: "POST", body: form }),
  import: (form: FormData) => request<ImportResponse>("/api/v1/imports", { method: "POST", body: form }),
  deidentify: (form: FormData) => request<DeidentifyResponse>("/api/v1/deidentify", { method: "POST", body: form }),
  extractions: () => request<ExtractionSummary[]>("/api/v1/extractions"),
  extraction: (id: number) => request<ExtractionDetail>(`/api/v1/extractions/${id}`),
  /** May call the model (seconds) the first time a kind of bill is seen. */
  classification: (id: number) => request<Classification>(`/api/v1/extractions/${id}/classification`),
  extractionSamples: () => request<ExtractionSample[]>("/api/v1/extractions/samples"),
  extractionQuota: () => request<ExtractionQuota>("/api/v1/extractions/quota"),
  startSample: (key: string) =>
    request<ExtractionSummary>(`/api/v1/extractions/samples/${encodeURIComponent(key)}`, { method: "POST" }),
  uploadBill: (form: FormData) =>
    request<ExtractionSummary>("/api/v1/extractions", { method: "POST", body: form }),
  confirmBill: (id: number, body: ExtractionConfirm) =>
    request<ExtractionDetail>(`/api/v1/extractions/${id}/confirm`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
    }),
  qaScope: () => request<QAScope>("/api/v1/qa/scope"),
  ask: (question: string) =>
    request<QAResponse>("/api/v1/qa", {
      method: "POST",
      body: JSON.stringify({ question }),
      headers: { "Content-Type": "application/json" },
    }),
  /** Raw response, streamed to the browser by the document route handler. */
  billDocument: (id: number) => send(`/api/v1/extractions/${id}/document`),
};
