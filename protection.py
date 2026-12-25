"""Single-process demo traffic controls and browser-only session transport."""

import os
from collections import OrderedDict, deque
from time import monotonic

from fastapi.responses import JSONResponse

COOKIE = "twiggy_session"


class Window:
    def __init__(self):
        self.buckets = OrderedDict()

    def accept(self, key, limit, now):
        if key not in self.buckets and len(self.buckets) >= 4096:
            self.buckets.popitem(last=False)
        bucket = self.buckets.setdefault(key, deque())
        self.buckets.move_to_end(key)
        while bucket and bucket[0] <= now - 60:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


window = Window()


def enforce(request):
    path = request.url.path
    if path == "/health":
        return
    if int(request.headers.get("content-length", "0")) > 262144:
        return JSONResponse({"detail": "Request too large"}, 413)
    peer = request.client.host if request.client else "unknown"
    group, limit = (
        ("auth", 20)
        if path in ("/api/signup", "/api/login")
        else ("new", 150)
        if path in ("/api/eval/token", "/api/guest")
        else ("general", 900)
    )
    if not window.accept((peer, group), limit, monotonic()):
        return JSONResponse(
            {"detail": "Please retry in one minute"}, 429, headers={"Retry-After": "60"}
        )
    if (
        request.headers.get("x-twiggy") == "web"
        and request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return JSONResponse({"detail": "Same-origin request required"}, 403)


def browser_session(request, issued):
    if request.headers.get("x-twiggy") != "web":
        return issued
    response = JSONResponse({"ok": True})
    response.set_cookie(
        COOKIE,
        issued["token"],
        max_age=86400,
        httponly=True,
        samesite="strict",
        secure=bool(os.getenv("RENDER")) or request.url.scheme == "https",
    )
    return response
