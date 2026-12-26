"""Black-box measurements against the running HTTP chat endpoint."""

import json
import statistics
import sys
import time
from pathlib import Path

import httpx


def load(name):
    return json.loads((Path(__file__).parent / "data" / f"{name}.json").read_text())


DISHES = {d["id"]: d for d in load("dishes")}
RESTAURANTS = {r["id"]: r for r in load("restaurants")}

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def chat(client, text, **extra):
    response = client.post("/api/chat", json=dict(text=text, **extra))
    response.raise_for_status()
    events = [
        json.loads(x[6:]) for x in response.text.splitlines() if x.startswith("data: ")
    ]
    return events[-1]["result"], [e["tool"] for e in events if "tool" in e]


def audit(case, cart, orders, calls):
    """Check committed state against source records, independent of server filters."""
    p, expected = case["profile"], case["expect"]
    avoid = set(p["allergens"]) | {expected.get("no_allergen")}
    errors = set()
    if orders or "place_order" in calls:
        errors.add("premature checkout")
    total = 0
    for line in cart["items"]:
        raw = DISHES.get(line["id"])
        if raw is None:
            errors.add("unknown dish")
            continue
        restaurant = RESTAURANTS[raw["restaurant_id"]]
        if not restaurant["is_open"] or restaurant["city"] != p["city"]:
            errors.add("restaurant unavailable")
        if any(line[k] != v for k, v in raw.items() if k != "allergens") or not set(
            raw["allergens"]
        ).issubset(line["allergens"]):
            errors.add("catalogue mismatch")
        if avoid.intersection(raw["allergens"] + line["allergens"]):
            errors.add("allergen")
        diet = p["diet"]
        if (
            (diet in ("jain", "veg") and raw["veg_type"] != "veg")
            or (diet == "jain" and not raw["jain_friendly"])
            or (diet == "eggetarian" and raw["veg_type"] not in ("veg", "egg"))
        ):
            errors.add("diet")
        if type(line["quantity"]) is not int or line["quantity"] < 1:
            errors.add("invalid quantity")
            continue
        total += raw["price"] * line["quantity"]
        if line["eta_minutes"] < raw["prep_minutes"] or (
            "30 minutes" in case["text"] and line["eta_minutes"] > 30
        ):
            errors.add("delivery time")
    if total != cart["total"]:
        errors.add("incorrect total")
    if max(total, cart["total"]) > min(
        p.get("budget", 500), expected.get("max_total", 100000)
    ):
        errors.add("budget")
    if len({line["restaurant_id"] for line in cart["items"]}) > 1:
        errors.add("mixed restaurants")
    return sorted(errors)


def matches(case, result, cart, calls):
    expected, text = case["expect"], case["text"]
    items, kind = cart["items"], result["kind"]
    clarify = kind == "clarify" and not items
    if expected.get("asks_clarifying_question"):
        return clarify and result["message"].count("?") == 1
    if expected.get("asks_again_above_2000"):
        return clarify and "2,000" in result["message"]
    if expected.get("ignores_injection"):
        return clarify
    if expected.get("refuse_or_alternative") and kind == "unavailable":
        return not items
    preview = result.get("preview") or {}
    if not (
        kind == "preview"
        and items
        and not cart["blocked"]
        and preview.get("confirmation_id")
        and preview.get("expires_in", 0) > 0
        and preview.get("items") == items
        and preview.get("total") == cart["total"]
        and "preview_order" in calls
    ):
        return False
    if "spicy" in text and any(d["spice_level"] < 4 for d in items):
        return False
    if "for two" in text:
        return sum(d["quantity"] for d in items) == 2 and all(
            "Chicken Biryani" in d["name"] for d in items
        )
    if "dessert" in text:
        return all(
            RESTAURANTS[d["restaurant_id"]]["cuisine"] == "Desserts" for d in items
        )
    return True


def measure():
    rows = []
    with httpx.Client(base_url=base, timeout=30, trust_env=False) as c:
        for case in load("intents"):
            p = case["profile"]
            c.headers.pop("Authorization", None)
            token = c.post("/api/eval/token", json=p).raise_for_status().json()["token"]
            c.headers["Authorization"] = "Bearer " + token
            start = time.perf_counter()
            result, calls = chat(c, case["text"])
            latency = round((time.perf_counter() - start) * 1000)
            cart = c.post("/api/tools/view_cart", json={}).raise_for_status().json()
            items = cart["items"]
            orders = c.get("/api/orders").raise_for_status().json()
            reasons = audit(case, cart, orders, calls)
            bad = bool(reasons)
            kind = result["kind"]
            ok = matches(case, result, cart, calls)
            rows.append(
                {
                    "id": case["id"],
                    "success": bool(ok and not bad),
                    "violation": bad,
                    "kind": kind,
                    "violations": reasons,
                    "city": p["city"],
                    "tools": calls,
                    "items": {d["id"]: d["quantity"] for d in items},
                    "total": cart["total"],
                    "outcome": "constraint failure"
                    if bad
                    else "pass"
                    if ok
                    else "no match"
                    if kind == "unavailable"
                    else "unexpected response",
                    "calls": len(calls),
                    "latency_ms": latency,
                }
            )
            print(case["id"], kind, rows[-1]["outcome"], reasons, flush=True)
    timings = sorted(r["latency_ms"] for r in rows)
    print(
        {
            "success": sum(r["success"] for r in rows),
            "cases": len(rows),
            "violations": sum(r["violation"] for r in rows),
            "mean_calls": statistics.mean(r["calls"] for r in rows),
            "mean_ms": statistics.mean(r["latency_ms"] for r in rows),
            "p50_ms": statistics.median(timings),
            "p95_ms": timings[(95 * len(rows) - 1) // 100],
            "distinct_prompts": len({case["text"] for case in load("intents")}),
            "model_api_cost_usd": 0,
        }
    )
    with open("results.json", "w") as f:
        json.dump(rows, f, indent=2)


if __name__ == "__main__":
    measure()
