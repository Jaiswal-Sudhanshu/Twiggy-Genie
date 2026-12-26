const backend = "https://twiggy-genie-ivwm.onrender.com";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    if (!(path.startsWith("/api/") || ["/mcp", "/health", "/docs", "/openapi.json"].includes(path))) {
      return new Response("Not found", { status: 404 });
    }
    const headers = new Headers(request.headers);
    const origin = headers.get("origin");
    if (origin && origin !== url.origin) {
      return new Response("Cross-origin request rejected", { status: 403 });
    }
    const local = ["localhost", "127.0.0.1"].includes(url.hostname);
    const target = local && env.LOCAL_TEST ? "http://127.0.0.1:8199" : backend;
    if (origin) headers.set("origin", target);
    for (const name of ["host", "forwarded", "x-forwarded-host", "x-forwarded-for", "x-forwarded-proto", "referer"]) {
      headers.delete(name);
    }
    if (path === "/mcp") headers.delete("cookie");
    // Pass through the original stream and status, never replay a write.
    const response = await fetch(target + path + url.search, {
      method: request.method,
      headers,
      body: request.body,
      redirect: "manual",
      cache: "no-store",
    });
    const result = new Response(response.body, response);
    result.headers.set("Cache-Control", "private, no-store");
    return result;
  },
};
