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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(init?.headers);
    if (API_KEY) headers.set("X-API-Key", API_KEY);
    response = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init, headers });
  } catch {
    throw new ApiError("無法連線到後端 API。若是剛閒置一段時間，後端可能正在喚醒，請稍候 30 秒再試一次。", 503);
  }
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
};
