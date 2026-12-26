"""HTTP checks for user-reported scenarios outside the official first-turn suite."""

import os
import ssl
import sys

import httpx

from evaluate import chat


def check(c):
    def new():
        c.headers.pop("Authorization", None)
        profile = {"city": "Bengaluru", "budget": 1000, "diet": "veg", "allergens": []}
        response = c.post("/api/eval/token", json=profile).raise_for_status()
        c.headers["Authorization"] = "Bearer " + response.json()["token"]

    def tool(name, **args):
        return c.post("/api/tools/" + name, json=args)

    def cart():
        return tool("view_cart").raise_for_status().json()

    for prompt in (
        "I have a peanut allergy, order peanut chikki",
        "Paneer under ₹400. I have a dairy allergy.",
        "order pizza under ₹300",
        "don't order dosa",
    ):
        new()
        reply, _ = chat(c, prompt)
        assert reply["kind"] != "preview" and not cart()["items"], prompt
        print("No addition", prompt, flush=True)

    new()
    first = chat(c, "order paneer")[0]["preview"]
    chat(c, "no dairy please")
    assert not cart()["items"]
    assert (
        tool("place_order", confirmation_id=first["confirmation_id"]).status_code == 400
    )
    assert tool("add_to_cart", dish_id=first["items"][0]["id"]).status_code == 400
    assert chat(c, "preview")[0]["kind"] != "preview"
    assert not c.get("/api/orders").raise_for_status().json()
    print("Restriction invalidated old preview and blocked direct re-add", flush=True)

    new()
    before = chat(c, "order dosa")[0]["preview"]
    chat(c, "my budget is ₹10")
    assert not tool(
        "get_menu", restaurant_id=before["items"][0]["restaurant_id"]
    ).json()["dishes"]
    assert not tool("search_restaurants", max_price=9999).json()["restaurants"]
    assert cart()["blocked"] and tool("preview_order").is_error
    chat(c, "reset limits")
    assert tool("place_order", confirmation_id=before["confirmation_id"]).is_error
    assert not c.get("/api/orders").raise_for_status().json()
    print("Budget reset requires a new approval", flush=True)
    new()
    original = chat(c, "spicy veg under ₹300")[0]["preview"]
    for prompt in (
        "remove pizza",
        "swap pizza for dosa",
        "remove second item",
        "don't remove it",
    ):
        chat(c, prompt)
        assert cart()["items"] == original["items"], prompt
    chat(c, "make it two")
    assert cart()["total"] <= 300
    pair = chat(c, "cheaper option for 2")[0]["preview"]
    item = pair["items"][0]
    assert item["quantity"] == 2 and item["spice_level"] >= 4 and pair["total"] <= 300
    assert not c.get("/api/orders").raise_for_status().json()
    print("Edits passed", item["name"], item["spice_level"], pair["total"])

    new()
    first = chat(c, "order spicy paneer")[0]["preview"]
    second = chat(c, "swap the paneer for something less spicy")[0]["preview"]
    assert second["items"][0]["spice_level"] < first["items"][0]["spice_level"]
    assert (
        chat(c, "yes", confirmation_id=first["confirmation_id"])[0]["kind"] != "placed"
    )
    assert not c.get("/api/orders").raise_for_status().json()
    key = second["confirmation_id"]
    placed = chat(c, "yes", confirmation_id=key)[0]["order"]
    assert chat(c, "yes", confirmation_id=key)[0]["kind"] != "placed"
    assert len(c.get("/api/orders").raise_for_status().json()) == 1
    assert chat(c, "track order")[0]["order"]["order_id"] == placed["order_id"]
    assert chat(c, "cancel my order")[0]["order"]["status"] == "CANCELLED"
    print("Swap, stale approval, checkout, replay, tracking and cancellation passed")


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    with httpx.Client(
        base_url=url,
        timeout=65,
        trust_env=False,
        proxy=os.getenv("TEST_PROXY"),
        verify=ssl.create_default_context(),
    ) as client:
        check(client)
