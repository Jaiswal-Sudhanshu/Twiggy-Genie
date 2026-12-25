"""Integration checks against a running instance using the official MCP SDK."""

import asyncio
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


async def main():
    async with httpx.AsyncClient(base_url=base, trust_env=False) as c:
        assert (await c.post("/mcp")).status_code == 401

        async def token(**p):
            r = await c.post("/api/eval/token", json=p)
            return {"Authorization": "Bearer " + r.json()["token"]}

        a = await token(budget=5000)
        b = await token()

        async def post(h, name, **args):
            return await c.post("/api/tools/" + name, headers=h, json=args)

        async with (
            httpx.AsyncClient(headers=a, trust_env=False) as client,
            streamable_http_client(base + "/mcp", http_client=client) as (rx, tx, _),
            ClientSession(rx, tx) as session,
        ):
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert len(tools) == 8 and all(t.outputSchema for t in tools)

            async def call(name, error=False, **args):
                res = await session.call_tool(name, args)
                assert res.isError == error, (name, res.content[:1])
                return res.structuredContent

            assert "description" not in str(await call("search_restaurants"))
            assert (await call("get_menu", restaurant_id="R001"))["dishes"]
            await call("add_to_cart", True, dish_id="D0002")
            await call("add_to_cart", dish_id="D0001")
            assert not (await post(b, "view_cart")).json()["items"]
            key = (await call("preview_order"))["confirmation_id"]
            assert (await post(b, "place_order", confirmation_id=key)).is_error
            await call("add_to_cart", dish_id="D0001")
            await call("place_order", True, confirmation_id=key)
            key = (await call("preview_order"))["confirmation_id"]
            order = (await call("place_order", confirmation_id=key))["order_id"]
            await call("place_order", True, confirmation_id=key)
            assert (await post(b, "track_order", order_id=order)).is_error
            assert (await call("track_order", order_id=order))["status"] == "PLACED"
            assert (await call("cancel_order", order_id=order))["status"] == "CANCELLED"
            assert not (await call("view_cart"))["items"]
            await call("add_to_cart", dish_id="D0001", quantity=7)
            key = (await call("preview_order"))["confirmation_id"]
            await call(
                "place_order", True, confirmation_id=key, confirm_high_value=True
            )
            await call("place_order", confirmation_id=key, confirm_high_value=True)
            print(
                "PASS • 8 MCP tools, isolation, replay, stale and high-value confirmations"
            )


if __name__ == "__main__":
    asyncio.run(main())
