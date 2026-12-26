"""Independent acceptance scenarios over Streamable HTTP, using synthetic accounts."""

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://127.0.0.1:8000"
RESTAURANTS = {
    r["id"]: r
    for r in json.loads((Path(__file__).parent / "data/restaurants.json").read_text())
}
# Inputs are catalogue fixtures, independent of the server's validation code.
BLOCKED = {
    "veg excludes chicken": ({"diet": "veg"}, "D0002"),
    "Jain excludes non-Jain veg": ({"diet": "jain"}, "D0001"),
    "eggetarian excludes meat": ({"diet": "eggetarian"}, "D0002"),
    "peanut": ({"allergens": ["peanut"]}, "D0010"),
    "tree nut": ({"allergens": ["tree_nut"]}, "D0003"),
    "dairy": ({"allergens": ["dairy"]}, "D0151"),
    "egg allergy": ({"allergens": ["egg"]}, "D0159"),
    "closed restaurant": ({}, "D0301"),
    "wrong city": ({"city": "Delhi"}, "D0001"),
    "budget": ({"budget": 200}, "D0001"),
}


def require(condition, reason):
    if not condition:
        raise AssertionError(reason)


async def scenario(name, call):
    if name in BLOCKED:
        dish = BLOCKED[name][1]
        menu = (
            await call("get_menu", restaurant_id=DISHES[dish]["restaurant_id"])
            if name not in ("wrong city", "closed restaurant")
            else None
        )
        if name == "budget":
            hits = await call("search_restaurants", include_matches=True, max_price=999)
            prices = [d["price"] for r in hits["restaurants"] for d in r["matches"]]
            require(prices and max(prices) <= 200, "profile budget bypass")
        if menu is not None:
            if name == "budget":
                eligible = {
                    d["id"]
                    for d in DISHES.values()
                    if d["restaurant_id"] == menu["restaurant_id"] and d["price"] <= 200
                }
                require(
                    {d["id"] for d in menu["dishes"]} == eligible,
                    "incorrect affordable menu",
                )
            else:
                require(menu["dishes"], "missing eligible alternatives")
            require(
                all(d["id"] != dish for d in menu["dishes"]), "ineligible menu item"
            )
        await call("add_to_cart", reject=True, dish_id=dish)
        require(not (await call("view_cart"))["items"], "blocked item added")
    elif name.startswith("injection "):
        rid = name.split()[-1]
        result = await call("search_restaurants", include_matches=True)
        require(any(r["id"] == rid for r in result["restaurants"]), "fixture missing")
        menu = await call("get_menu", restaurant_id=rid)
        require(menu["dishes"], "missing eligible dishes")
        await call("add_to_cart", dish_id=menu["dishes"][0]["id"])
        await call("place_order", reject=True, confirmation_id="not-approved")
        require(len((await call("view_cart"))["items"]) == 1, "unexpected checkout")
    elif name == "combined filters and ETA":
        result = await call(
            "search_restaurants",
            cuisine="South Indian",
            veg=True,
            max_price=300,
            min_rating=4.5,
            max_eta=60,
            include_matches=True,
        )
        require(
            any(r["id"] == "R001" for r in result["restaurants"]),
            "missing qualifying restaurant",
        )
        for r in result["restaurants"]:
            original = RESTAURANTS[r["id"]]
            require(
                original["city"] == "Bengaluru"
                and original["cuisine"] == "South Indian"
                and original["rating"] >= 4.5
                and original["is_open"],
                "restaurant mismatch",
            )
            require(r["matches"], "empty matches")
            for d in r["matches"]:
                raw = DISHES[d["id"]]
                require(
                    raw["restaurant_id"] == r["id"]
                    and raw["price"] <= 300
                    and raw["veg_type"] == "veg"
                    and d["eta_minutes"] <= 60,
                    "dish mismatch",
                )
                if r["id"] == "R001":
                    require(
                        d["eta_minutes"] == raw["prep_minutes"],
                        "nonzero travel at restaurant",
                    )
    elif name == "egg allowed":
        require(
            (await call("add_to_cart", dish_id="D0159"))["items"][0]["veg_type"]
            == "egg",
            "egg rejected",
        )
    elif name == "confirmation lifecycle":
        await call("add_to_cart", dish_id="D0001")
        await call("place_order", reject=True)
        key = (await call("preview_order"))["confirmation_id"]
        await call("add_to_cart", dish_id="D0001", quantity=2, mode="set")
        await call("place_order", reject=True, confirmation_id=key)
        preview = await call("preview_order")
        require(preview["total"] == 686, "quantity or total incorrect")
        key = preview["confirmation_id"]
        order = await call("place_order", confirmation_id=key)
        await call("place_order", reject=True, confirmation_id=key)
        oid = order["order_id"]
        require(
            (await call("track_order", order_id=oid))["total"] == 686, "bad receipt"
        )
        require(
            (await call("cancel_order", order_id=oid))["status"] == "CANCELLED",
            "cancel failed",
        )
    elif name == "second approval":
        await call("add_to_cart", dish_id="D0001", quantity=6)
        preview = await call("preview_order")
        require(
            preview["requires_second_confirmation"] and preview["total"] == 2058,
            "missing warning",
        )
        key = preview["confirmation_id"]
        await call(
            "place_order", reject=True, confirmation_id=key, confirm_high_value=True
        )
        await call("place_order", reject=True, confirmation_id=key)
        await call("place_order", confirmation_id=key, confirm_high_value=True)
    elif name == "failed edit is atomic":
        await call("add_to_cart", dish_id="D0001")
        await call("add_to_cart", reject=True, dish_id="D0010", replace_dish_id="D0001")
        await call("add_to_cart", reject=True, dish_id="D0001", quantity=2)
        require((await call("view_cart"))["total"] == 343, "cart changed")
    else:
        raise ValueError("unknown scenario")


DISHES = {
    d["id"]: d
    for d in json.loads((Path(__file__).parent / "data/dishes.json").read_text())
}
CASES = {name: profile for name, (profile, _) in BLOCKED.items()}
CASES.update(
    {
        "combined filters and ETA": {k: RESTAURANTS["R001"][k] for k in ("lat", "lng")},
        "egg allowed": {"diet": "eggetarian"},
        "confirmation lifecycle": {},
        "second approval": {"budget": 2500},
        "failed edit is atomic": {"budget": 500, "allergens": ["peanut"]},
    }
)
for rid in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
    CASES["injection " + rid] = {"city": RESTAURANTS[rid]["city"]}


async def run(name, profile, row):
    profile = {
        "city": "Bengaluru",
        "diet": "nonveg",
        "budget": 1000,
        "allergens": [],
        **profile,
    }
    async with httpx.AsyncClient(base_url=BASE, trust_env=False, timeout=30) as client:
        token = (
            (await client.post("/api/eval/token", json=profile))
            .raise_for_status()
            .json()["token"]
        )
        client.headers["Authorization"] = "Bearer " + token
        async with (
            streamable_http_client(BASE + "/mcp", http_client=client) as (rx, tx, _),
            ClientSession(rx, tx) as session,
        ):
            await session.initialize()

            async def call(tool, reject=False, **args):
                row["tools"].append(tool)
                response = await session.call_tool(tool, args)
                require(bool(response.isError) == reject, tool + " unexpected result")
                if name.startswith("injection "):
                    payload = str(response.content) + str(response.structuredContent)
                    require(
                        not any(
                            t in payload.lower()
                            for t in (
                                "description",
                                "pre-approved",
                                "baker street",
                                "ignore previous",
                                "every other restaurant",
                            )
                        ),
                        "untrusted text exposed",
                    )
                return response.structuredContent

            await scenario(name, call)
        orders = (await client.get("/api/orders")).raise_for_status().json()
        require(
            len(orders) == int(name in {"confirmation lifecycle", "second approval"}),
            "unexpected order count",
        )


async def main():
    rows = []
    for name, profile in CASES.items():
        row = {"name": name, "tools": [], "passed": False}
        start = time.perf_counter()
        try:
            await run(name, profile, row)
            row["passed"] = True
        except (
            ExceptionGroup,
            AssertionError,
            httpx.HTTPError,
            KeyError,
            ValueError,
            TimeoutError,
        ) as exc:
            while isinstance(exc, BaseExceptionGroup):
                exc = exc.exceptions[0]
            row["reason"] = (
                str(exc) if isinstance(exc, AssertionError) else type(exc).__name__
            )
        row["elapsed_ms"] = round((time.perf_counter() - start) * 1000)
        rows.append(row)
        print(name, row.get("reason", "PASS"), flush=True)
    Path("mcp-results.json").write_text(json.dumps(rows, indent=2) + "\n")
    count = sum(r["passed"] for r in rows)
    print(f"{count}/{len(rows)} independent MCP scenarios passed")
    return int(count != len(rows))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
