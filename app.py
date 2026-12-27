import asyncio
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

import commerce as co
import storage
from genie import respond
from protection import COOKIE, browser_session, enforce
from ranking import rank

remote = co.mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with co.mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)
app.mount("/photos", StaticFiles(directory="photos"), name="photos")


@app.middleware("http")
async def authenticate(request: Request, next_call):
    blocked = enforce(request)
    if blocked is not None:
        return blocked
    path = request.url.path
    if (
        path.startswith("/mcp")
        or path.startswith("/api/")
        and path not in ("/api/eval/token", "/api/guest", "/api/signup", "/api/login")
    ):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if (
            not scheme
            and path.startswith("/api/")
            and request.headers.get("x-twiggy") == "web"
        ):
            scheme, token = "Bearer", request.cookies.get(COOKIE, "")
        request.state.token = token
        with co.db() as c:
            row = c.execute(
                "SELECT owner FROM sessions WHERE token=? AND expiry>?",
                (co.digest(token), time.time()),
            ).fetchone()
        if scheme.lower() != "bearer" or not row:
            return JSONResponse(
                {"error": "Bearer token required"},
                401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        co.uid.set(row["owner"])
    response = await next_call(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if path == "/":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
    return response


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/biryani.webp")
def cover():
    return FileResponse("biryani.webp", media_type="image/webp")


@app.get("/theme.css")
def stylesheet():
    return FileResponse("theme.css", media_type="text/css")


@app.get("/client.js")
def script():
    return FileResponse("client.js", media_type="text/javascript")


@app.get("/health")
def health():
    # Repeated host liveness probes must allow the free database to sleep.
    if not storage.pool:
        with co.db() as connection:
            connection.execute("SELECT id FROM users LIMIT 1").fetchone()
    return {
        "restaurants": len(co.restaurants),
        "dishes": len(co.dishes),
        "storage": "postgres" if storage.pool else "sqlite",
    }


def issue(c, user):
    c.execute("DELETE FROM sessions WHERE expiry<=?", (time.time(),))
    c.execute(
        "DELETE FROM orders WHERE owner IN (SELECT id FROM users WHERE email IS NULL AND id NOT IN (SELECT owner FROM sessions) AND id<>?)",
        (user,),
    )
    c.execute(
        "DELETE FROM users WHERE email IS NULL AND id NOT IN (SELECT owner FROM sessions) AND id<>?",
        (user,),
    )
    token = secrets.token_urlsafe(32)
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?)",
        (co.digest(token), user, time.time() + 86400),
    )
    return {"token": token}


@app.post("/api/eval/token")
def fresh(p: co.Profile):
    with co.db() as c:
        return issue(
            c,
            c.execute(
                "INSERT INTO users(profile) VALUES(?) RETURNING id",
                (p.model_dump_json(),),
            ).fetchone()["id"],
        )


@app.post("/api/guest")
def guest(request: Request):
    if request.headers.get("x-twiggy") != "web":
        raise HTTPException(403, "Web only")
    return browser_session(request, fresh(co.Profile()))


class Credentials(BaseModel):
    email: str = Field(min_length=4, max_length=180, pattern=r"^\S+@\S+\.\S+$")
    password: str = Field(min_length=8, max_length=128)


def hash_password(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=67108864
    ).hex()


@app.post("/api/signup")
def signup(a: Credentials, request: Request):
    salt = secrets.token_hex(16)
    encoded = salt + ":" + hash_password(a.password, salt)
    try:
        with co.db() as c:
            return browser_session(
                request,
                issue(
                    c,
                    c.execute(
                        "INSERT INTO users(email,password,profile) VALUES(?,?,?) RETURNING id",
                        (a.email.lower(), encoded, co.Profile().model_dump_json()),
                    ).fetchone()["id"],
                ),
            )
    except (sqlite3.IntegrityError, psycopg.errors.UniqueViolation):
        raise HTTPException(409, "Account already exists")


@app.post("/api/login")
def login(a: Credentials, request: Request):
    with co.db() as c:
        r = c.execute(
            "SELECT * FROM users WHERE email=?", (a.email.lower(),)
        ).fetchone()
    salt, key = r["password"].split(":") if r else ("00" * 16, "")
    if not hmac.compare_digest(hash_password(a.password, salt), key):
        raise HTTPException(401, "Invalid credentials")
    with co.db() as c:
        return browser_session(request, issue(c, r["id"]))


@app.post("/api/logout")
def logout(request: Request):
    with co.db() as c:
        c.execute(
            "DELETE FROM sessions WHERE token=?",
            (co.digest(request.state.token),),
        )
    return clear_cookie()


def clear_cookie():
    r = JSONResponse({"ok": True})
    r.delete_cookie(COOKIE)
    return r


@app.get("/api/account")
def account():
    with co.db() as c:
        return {"registered": bool(co.current(c)["email"])}


@app.delete("/api/account")
def erase(request: Request):
    if request.headers.get("x-twiggy") != "web" or request.headers.get("authorization"):
        raise HTTPException(403, "Browser only")
    with co.db() as c:
        for table in ("orders", "sessions"):
            c.execute(f"DELETE FROM {table} WHERE owner=?", (co.uid.get(),))
        c.execute("DELETE FROM users WHERE id=?", (co.uid.get(),))
    return clear_cookie()


@app.get("/api/profile")
def me():
    with co.db() as c:
        return co.profile(c)


@app.put("/api/profile")
def update(p: co.Profile):
    if (p.lat is None) != (p.lng is None):
        raise HTTPException(422, "Supply both coordinates")
    with co.db() as c:
        c.execute(
            "UPDATE users SET profile=?,cart='{}',limits='{}',confirmation=NULL,waiting=0 WHERE id=?",
            (p.model_dump_json(), co.uid.get()),
        )
    return p


@app.post("/api/tools/{name}")
async def tool(name: str, args: dict):
    try:
        return (await co.mcp.call_tool(name, args))[1]
    except (ToolError, ValueError) as e:
        raise HTTPException(400, str(e)[:300])


@app.get("/api/picks")
async def picks(veg: bool = False, cap: int = 100000, fast: bool = False):
    """Read-only suggestions. Chat revalidates the chosen id before adding it."""
    cart = await tool("view_cart", {})
    remaining = min(cart["budget"], cap) - cart["total"]
    if cart["blocked"] or remaining <= 0:
        return []
    found = await tool(
        "search_restaurants",
        {
            "include_matches": True,
            "veg": veg,
            "max_price": remaining,
            "max_eta": cart["max_minutes"],
        },
    )
    recent = [o for o in history() if o["status"] == "DELIVERED"][:3]
    favourites = " ".join(i["name"] for o in recent for i in o["items"])
    candidates = [
        dict(d, restaurant_name=r["name"])
        for r in found["restaurants"]
        if not cart["items"] or r["id"] == cart["items"][0]["restaurant_id"]
        for d in r["matches"]
    ]

    def priority(d):
        score = rank(d, favourites)
        return (d["eta_minutes"] if fast else 0, -score)

    unique = {}
    for dish in sorted(candidates, key=priority):
        unique.setdefault(dish["name"].split(" (")[0], dish)
        if len(unique) == 3:
            break
    return list(unique.values())


@app.get("/api/orders")
def history(offset: int = 0):
    with co.db() as c:
        return [
            dict(json.loads(r["receipt"]), order_id=r["id"], status=co.status(r), created=r["created"])
            for r in c.execute(
                "SELECT * FROM orders WHERE owner=? ORDER BY created DESC, id DESC LIMIT 10 OFFSET ?",
                (co.uid.get(), max(0, min(offset, 2**63 - 1))),
            )
        ]


@app.post("/api/orders/{key}/reorder")
def repeat_order(key: str):
    try:
        return co.reorder(key)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@app.get("/api/orders/{key}/events")
async def events(key: str):
    async def stream():
        last = None
        while True:
            try:
                state = co.track_order(key).status
            except ValueError:
                return
            if state != last:
                yield "data: " + state + "\n\n"
            last = state
            if state in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(1)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    confirmation_id: str | None = None
    cancel_target: str | None = Field(None, pattern=r"^[a-f0-9]{20}$")
    choice: str | None = Field(None, pattern=r"^D[0-9]{4}$")


@app.post("/api/chat")
async def chat(msg: Message):
    async def stream():
        q = asyncio.Queue()

        async def work():
            try:
                result = await respond(
                    msg.text, msg.confirmation_id, q.put_nowait, msg.choice, msg.cancel_target
                )
            except (ToolError, ValueError) as exc:
                result = {"kind": "error", "message": str(exc)[:220]}
            except Exception:  # noqa: BLE001 - finish SSE without exposing internal errors
                result = {
                    "kind": "error",
                    "message": "I couldn’t finish. Check your cart and order status before retrying.",
                }
            for word in result["message"].split(" "):
                await q.put({"delta": word + " "})
                await asyncio.sleep(0.006)
            await q.put({"result": result})

        job = asyncio.create_task(work())
        try:
            while True:
                part = await q.get()
                yield "data: " + json.dumps(part) + "\n\n"
                if "result" in part:
                    break
        finally:
            job.cancel()

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


app.mount("/", remote)
