import asyncio
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

import commerce as co
from genie import respond

remote = co.mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    async with co.mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def authenticate(request: Request, next_call):
    path = request.url.path
    if (
        path.startswith("/mcp")
        or path.startswith("/api/")
        and path not in ("/api/eval/token", "/api/signup", "/api/login")
    ):
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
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
        co.uid.set(row[0])
    response = await next_call(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/")
def home():
    return FileResponse("index.html")


@app.get("/health")
def health():
    return {"restaurants": len(co.restaurants), "dishes": len(co.dishes)}


def issue(c, user):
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
                "INSERT INTO users(profile) VALUES(?)", (p.model_dump_json(),)
            ).lastrowid,
        )


class Credentials(BaseModel):
    email: str = Field(min_length=4, max_length=180, pattern=r"^\S+@\S+\.\S+$")
    password: str = Field(min_length=8, max_length=128)


def hash_password(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=67108864
    ).hex()


@app.post("/api/signup")
def signup(a: Credentials):
    salt = secrets.token_hex(16)
    encoded = salt + ":" + hash_password(a.password, salt)
    try:
        with co.db() as c:
            return issue(
                c,
                c.execute(
                    "INSERT INTO users(email,password,profile) VALUES(?,?,?)",
                    (a.email.lower(), encoded, co.Profile().model_dump_json()),
                ).lastrowid,
            )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Account already exists")


@app.post("/api/login")
def login(a: Credentials):
    with co.db() as c:
        r = c.execute(
            "SELECT * FROM users WHERE email=?", (a.email.lower(),)
        ).fetchone()
    salt, key = r["password"].split(":") if r else ("00" * 16, "")
    if not hmac.compare_digest(hash_password(a.password, salt), key):
        raise HTTPException(401, "Invalid credentials")
    with co.db() as c:
        return issue(c, r["id"])


@app.post("/api/logout")
def logout(request: Request):
    with co.db() as c:
        c.execute(
            "DELETE FROM sessions WHERE token=?",
            (co.digest(request.headers["authorization"].split(" ")[1]),),
        )
    return {"ok": True}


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
            "UPDATE users SET profile=?,cart='{}',confirmation=NULL,waiting=0 WHERE id=?",
            (p.model_dump_json(), co.uid.get()),
        )
    return p


@app.post("/api/tools/{name}")
async def tool(name: str, args: dict):
    try:
        return (await co.mcp.call_tool(name, args))[1]
    except (ToolError, ValueError) as e:
        raise HTTPException(400, str(e)[:300])


@app.get("/api/orders")
def history():
    with co.db() as c:
        return [
            dict(json.loads(r["receipt"]), order_id=r["id"], status=co.status(r))
            for r in c.execute(
                "SELECT * FROM orders WHERE owner=? ORDER BY created DESC LIMIT 10",
                (co.uid.get(),),
            )
        ]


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


@app.post("/api/chat")
async def chat(msg: Message):
    async def stream():
        q = asyncio.Queue()

        async def work():
            try:
                result = await respond(msg.text, msg.confirmation_id, q.put_nowait)
            except (ToolError, ValueError) as exc:
                result = {"kind": "error", "message": str(exc)[:220]}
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
