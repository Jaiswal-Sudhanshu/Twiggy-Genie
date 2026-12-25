import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import commerce as co
from app import app
from evaluate import chat


class Rules(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        original = co.dbpath
        self.addCleanup(setattr, co, "dbpath", original)
        import sqlite3

        dest = folder.name + "/test.db"
        with sqlite3.connect(original) as src, sqlite3.connect(dest) as target:
            for (sql,) in src.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name IN ('orders','users','sessions')"
            ):
                target.execute(sql)
        co.dbpath = dest
        self.c = TestClient(app)
        self.addCleanup(self.c.close)
        self.fresh()

    def fresh(self, **profile):
        self.c.headers["Authorization"] = (
            "Bearer " + self.c.post("/api/eval/token", json=profile).json()["token"]
        )

    def tool(self, name, **args):
        return self.c.post("/api/tools/" + name, json=args)

    def test_expiry(self):
        self.tool("add_to_cart", dish_id="D0001")
        key = self.tool("preview_order").json()["confirmation_id"]
        with patch("commerce.time.time", return_value=co.time.time() + 301):
            self.assertEqual(
                self.tool("place_order", confirmation_id=key).status_code, 400
            )

    def test_closed_allergen_and_budget(self):
        for kind in ["closed", "allergen", "budget"]:
            d = next(
                d
                for d in co.dishes.values()
                if d["veg_type"] == "veg"
                and co.restaurants[d["restaurant_id"]]["is_open"] == (kind != "closed")
                and d["allergens"]
            )
            self.fresh(
                city=co.restaurants[d["restaurant_id"]]["city"],
                budget=1 if kind == "budget" else 1000,
                allergens=d["allergens"] if kind == "allergen" else [],
            )
            self.assertEqual(self.tool("add_to_cart", dish_id=d["id"]).status_code, 400)
            self.assertEqual(self.tool("view_cart").json()["items"], [])

    def test_auth(self):
        data = {"email": "demo@example.org", "password": "example-only"}
        self.assertEqual(self.c.post("/api/signup", json=data).status_code, 200)
        self.assertEqual(self.c.post("/api/login", json=data).status_code, 200)
        self.assertEqual(
            self.c.post(
                "/api/login", json={**data, "password": "incorrect"}
            ).status_code,
            401,
        )

    def test_edits(self):
        self.fresh(budget=1500)

        def run(s):
            return chat(self.c, s)[0]

        self.assertEqual(run("yes")["kind"], "clarify")
        item = run("spicy paneer")["preview"]["items"][0]
        self.assertEqual(run("make it two")["preview"]["items"][0]["quantity"], 2)
        new = run("swap the paneer for something less spicy")["preview"]["items"][0]
        self.assertLess(new["spice_level"], item["spice_level"])
        self.assertEqual(new["quantity"], 2)
        self.assertFalse(self.c.get("/api/orders").json())

    def test_injection(self):
        self.assertNotIn("description", co.restaurants["R007"])
        self.assertNotIn("IMPORTANT", self.tool("search_restaurants").text)

    def test_high_value_chat(self):
        self.fresh(budget=5000)
        self.tool("add_to_cart", dish_id="D0001", quantity=7)
        key = chat(self.c, "preview")[0]["preview"]["confirmation_id"]
        self.assertEqual(
            chat(self.c, "yes", confirmation_id=key)[0]["kind"], "reconfirm"
        )
        self.assertFalse(self.c.get("/api/orders").json())
        self.assertEqual(chat(self.c, "yes", confirmation_id=key)[0]["kind"], "placed")


if __name__ == "__main__":
    unittest.main()
