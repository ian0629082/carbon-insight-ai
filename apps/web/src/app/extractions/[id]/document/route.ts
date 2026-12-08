import { ApiError, api } from "@/lib/api";

/**
 * Streams the original bill to the browser. The browser cannot call the API itself
 * (the API key stays on the server), so the review page loads the file through here.
 */
export async function GET(_request: Request, ctx: RouteContext<"/extractions/[id]/document">) {
  const id = Number((await ctx.params).id);
  if (!Number.isInteger(id) || id <= 0) return new Response("Not found", { status: 404 });

  let upstream: Response;
  try {
    upstream = await api.billDocument(id);
  } catch (error) {
    const message = error instanceof ApiError ? error.message : "無法讀取原始單據";
    return new Response(message, { status: 503 });
  }
  if (!upstream.ok) {
    const body = await upstream.json().catch(() => null);
    return new Response(typeof body?.detail === "string" ? body.detail : "無法讀取原始單據", {
      status: upstream.status,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }
  const headers = new Headers({ "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" });
  for (const name of ["Content-Type", "Content-Disposition", "Content-Length"]) {
    const value = upstream.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(upstream.body, { status: 200, headers });
}
