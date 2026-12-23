// Public read-only demo proxy: no session, a fixed allowlist, and a
// server-held demo API key. Only the demo query and collection listing are
// reachable — every write, admin, document, job or conversation path is
// refused before any upstream call is made.

export const maxDuration = 60;

type RouteContext = { params: Promise<{ path: string[] }> };
const forwardedHeaders = ["accept", "content-type", "idempotency-key", "traceparent", "x-request-id"];

function originAllowed(request: Request): boolean {
  const origin = request.headers.get("origin");
  const expected = process.env.APP_ORIGIN;
  return Boolean(origin && expected && new URL(origin).origin === new URL(expected).origin);
}

async function forward(request: Request, context: RouteContext): Promise<Response> {
  if (process.env.DEMO_ENABLED !== "true") return Response.json({ code: "not_found" }, { status: 404 });
  const method = request.method.toUpperCase();
  if (!new Set(["GET", "POST"]).has(method)) {
    return Response.json({ code: "method_not_allowed" }, { status: 405 });
  }
  if (method === "POST" && !originAllowed(request)) {
    return Response.json({ code: "csrf_origin_rejected" }, { status: 403 });
  }
  const { path } = await context.params;
  const allowedPost = path.length === 2 && path[0] === "v1" && path[1] === "query";
  const allowedGet =
    path.length === 2 && path[0] === "v1" && path[1] === "collections";
  if ((method === "POST" && !allowedPost) || (method === "GET" && !allowedGet)) {
    return Response.json({ code: "not_found" }, { status: 404 });
  }
  const key = process.env.DEMO_API_KEY;
  if (!key) return Response.json({ code: "dependency_unavailable" }, { status: 503 });
  const base = process.env.RAG_API_URL;
  if (!base) return Response.json({ code: "dependency_unavailable" }, { status: 503 });
  const suffix = path.map(encodeURIComponent).join("/");
  const target = new URL(`${suffix}${new URL(request.url).search}`, base.endsWith("/") ? base : `${base}/`);
  const headers = new Headers({ authorization: `Bearer ${key}` });
  for (const name of forwardedHeaders) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const init: RequestInit & { duplex?: "half" } = {
    method,
    headers,
    cache: "no-store",
    signal: AbortSignal.timeout(method === "POST" ? 70_000 : 15_000),
  };
  if (method === "POST" && request.body) {
    init.body = request.body;
    init.duplex = "half";
  }
  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    return Response.json({ code: "dependency_unavailable" }, { status: 503 });
  }
  const responseHeaders = new Headers();
  for (const name of [
    "content-type",
    "x-request-id",
    "x-trace-id",
    "retry-after",
    "ratelimit-limit",
    "ratelimit-remaining",
    "ratelimit-reset",
  ]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  responseHeaders.set("cache-control", "no-store, no-transform");
  responseHeaders.set("x-accel-buffering", "no");
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export const GET = forward;
export const POST = forward;
