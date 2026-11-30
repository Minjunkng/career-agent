import type { NextRequest } from "next/server";

async function forward(request: NextRequest, context: RouteContext<"/api/owner/[...segments]">) {
  const { segments } = await context.params;
  if (!["profile", "experience", "imports", "sources", "jobs", "applications", "privacy",
        "review-policy", "activity", "operations"].includes(segments[0]) ||
      segments.some((segment) => !/^[a-z0-9-]+$/i.test(segment))) {
    return new Response(null, { status: 404 });
  }
  const upstream = new URL(
    "/api/" + segments.join("/") + request.nextUrl.search,
    process.env.API_BASE_URL ?? "http://127.0.0.1:8000",
  );
  const providerRoute = request.method === "POST" && (
    (segments[0] === "imports" && segments.length === 2 &&
      ["resume-text", "resume-pdf", "resume-latex"].includes(segments[1])) ||
    (segments[0] === "applications" && segments.length === 3 && segments[2] === "materials"));
  try {
    const response = await fetch(upstream, {
      method: request.method,
      headers: {
        authorization: request.headers.get("authorization") ?? "",
        "content-type": "application/json",
      },
      body: request.method === "GET" ? undefined : await request.text(),
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(providerRoute ? 45000 : 10000),
    });
    const contentType = response.headers.get("content-type") ?? "";
    const mediaType = contentType.startsWith("application/pdf") ? "application/pdf" :
      contentType.startsWith("text/plain") ? "text/plain; charset=utf-8" : "application/json";
    return new Response(response.body, {
      status: response.status,
      headers: { "content-type": mediaType, "cache-control": "no-store", "x-content-type-options": "nosniff" },
    });
  } catch {
    return Response.json({ detail: "Career Agent API is unavailable" }, { status: 502 });
  }
}

export { forward as GET, forward as PUT, forward as POST };
