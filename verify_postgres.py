import os
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

import httpx

if urlparse(os.environ.get("DATABASE_URL", "")).hostname not in (
    "localhost",
    "127.0.0.1",
):
    raise SystemExit("Provide a disposable local PostgreSQL DATABASE_URL")
url = "http://127.0.0.1:8176"


def start():
    global p
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", "8176"])
    for _ in range(60):
        if p.poll() is not None:
            raise RuntimeError("startup")
        try:
            if c.get("/health").json()["storage"] == "postgres":
                return
        except httpx.ConnectError:
            time.sleep(0.25)
    raise RuntimeError("timeout")


with httpx.Client(base_url=url, trust_env=False) as c:
    try:
        start()
        creds = {
            "email": secrets.token_hex(10) + "@example.org",
            "password": "fakepassword123",
        }
        c.headers["Authorization"] = (
            "Bearer "
            + c.post("/api/signup", json=creds).raise_for_status().json()["token"]
        )

        def tool(name, **args):
            return c.post("/api/tools/" + name, json=args)

        tool("add_to_cart", dish_id="D0001").raise_for_status()
        key = tool("preview_order").raise_for_status().json()["confirmation_id"]
        p.terminate()
        p.wait()
        start()
        assert tool("view_cart").json()["items"]
        with ThreadPoolExecutor(2) as ex:
            assert sorted(
                ex.map(
                    lambda _: tool("place_order", confirmation_id=key).status_code,
                    range(2),
                )
            ) == [200, 400]
        c.headers["Authorization"] = (
            "Bearer "
            + c.post("/api/login", json=creds).raise_for_status().json()["token"]
        )
        assert len(c.get("/api/orders").json()) == 1
        print("Restart and duplicate checkout passed", flush=True)
        for script in ("verify.py", "regression.py"):
            subprocess.run([sys.executable, script, url], check=True)
    finally:
        p.terminate()
        p.wait()
