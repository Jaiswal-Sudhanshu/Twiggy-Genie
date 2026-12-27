import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import commerce as co
import storage
from app import app
from evaluate import chat


class Rules(unittest.TestCase):
    def setUp(self):
        if storage.pool:
            self.fail("Unset DATABASE_URL before running SQLite tests")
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

    def test_picks_are_filtered_and_read_only(self):
        self.fresh(diet="nonveg", allergens=["peanut"], budget=350)
        choices = self.c.get("/api/picks?veg=true&fast=true&cap=200").json()
        self.assertTrue(choices)
        times = [d["eta_minutes"] for d in choices]
        self.assertEqual(times, sorted(times))
        for d in choices:
            self.assertEqual(d["veg_type"], "veg")
            self.assertNotIn("peanut", d["allergens"])
            self.assertLessEqual(d["price"], 200)
        self.assertFalse(self.tool("view_cart").json()["items"])
        self.assertEqual(self.c.get("/api/picks?cap=1").json(), [])

    def test_pick_requires_confirmation_and_respects_remaining_budget(self):
        choice = self.c.get("/api/picks").json()[0]
        result, calls = chat(self.c, "Show meals", choice=choice["id"])
        self.assertIn("preview_order", calls)
        self.assertEqual(result["preview"]["items"][0]["id"], choice["id"])
        self.assertFalse(self.c.get("/api/orders").json())
        for other in self.c.get("/api/picks").json():
            self.assertEqual(other["restaurant_id"], choice["restaurant_id"])
            self.assertLessEqual(other["price"] + choice["price"], 500)

    def test_conversation_starters(self):
        for greeting in ("Hey", "Hi Genie!", "Namaste", "नमस्ते", "Hello 👋"):
            result, calls = chat(self.c, greeting)
            self.assertEqual(result["kind"], "greeting")
            self.assertNotIn("add_to_cart", calls)
        for text in (
            "I am hungry",
            "I want to order food",
            "Bhai bahut bhook lagi hai",
            "मुझे भूख लगी है",
        ):
            result, _ = chat(self.c, text)
            self.assertEqual(result["kind"], "clarify")
            self.assertIn("budget", result["message"])
            self.assertEqual(result["message"].count("?"), 1)
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_polite_orders(self):
        for text in (
            "I want a Dabeli under ₹200",
            "Hey, I want a Dabeli under ₹200",
            "Hi Genie! Can I get Dabeli under ₹200?",
        ):
            self.fresh()
            result, _ = chat(self.c, text)
            self.assertIn("Dabeli", result["preview"]["items"][0]["name"])
            self.assertEqual(result["preview"]["budget"], 200)
            self.assertFalse(self.c.get("/api/orders").json())
        for text in ("hey yes", "I'm hungry yes", "hey, confirm", "no thanks"):
            self.assertNotIn(
                "place_order",
                chat(
                    self.c, text, confirmation_id=result["preview"]["confirmation_id"]
                )[1],
            )
        self.assertFalse(self.c.get("/api/orders").json())

    def test_budget_reply_and_hindi(self):
        for text in (
            "₹150",
            "150",
            "What can I get for 150?",
            "Bhaiya ₹150 mein pet bharne wala kuch khana dikhao, mirchi kam ho",
            "मुझे १५० रुपये के अंदर कुछ शाकाहारी खाना दिखाओ",
        ):
            self.fresh()
            result, _ = chat(self.c, text)
            self.assertTrue(result["choices"])
            self.assertTrue(all(d["price"] <= 150 for d in result["choices"]))
            if "mirchi" in text:
                self.assertTrue(all(d["spice_level"] <= 2 for d in result["choices"]))
            self.assertFalse(self.tool("view_cart").json()["items"])

    def test_typed_amount_blocks_old_checkout(self):
        preview = chat(self.c, "Hey, order Dabeli")[0]["preview"]
        result, _ = chat(self.c, "₹50")
        self.assertIn("paused", result["message"])
        self.assertTrue(self.tool("view_cart").json()["blocked"])
        self.assertTrue(
            self.tool(
                "place_order", confirmation_id=preview["confirmation_id"]
            ).is_error
        )
        self.assertFalse(self.c.get("/api/orders").json())

    def test_manual_exclusions_and_unavailable_requests(self):
        for text in (
            "Hey, no peanuts, show meals under ₹200",
            "मुझे बिना मूंगफली खाना दिखाओ",
        ):
            self.fresh()
            result, _ = chat(self.c, text)
            self.assertTrue(
                all("peanut" not in d["allergens"] for d in result["choices"])
            )
            self.assertIn("peanut", self.tool("view_cart").json()["exclusions"])
        for text in (
            "I want two rotis and dal",
            "Hey, order pizza",
            "Can you deliver to Lucknow?",
        ):
            result, calls = chat(self.c, text)
            self.assertNotIn("add_to_cart", calls)
            if "Lucknow" in text:
                self.assertEqual(result["kind"], "coverage")
                self.assertIn("Bengaluru", result["message"])
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_exclusions_in_natural_phrasing(self):
        for request in (
            "Please add dabeli, peanuts nahi",
            "Dabeli, moongfali nahi",
            "I don't want peanuts",
            "I do not want peanuts",
        ):
            with self.subTest(request=request):
                self.fresh()
                reply, _ = chat(self.c, request)
                if "want" in request:
                    self.assertEqual(reply["kind"], "updated")
                self.assertIn("peanut", self.tool("view_cart").json()["exclusions"])
                chat(self.c, "Order dabeli")
                self.assertFalse(self.tool("view_cart").json()["items"])

    def test_new_exclusion_revokes_preview(self):
        key = chat(self.c, "Add dabeli")[0]["preview"]["confirmation_id"]
        chat(self.c, "peanuts nahi")
        self.assertFalse(self.tool("view_cart").json()["items"])
        self.assertTrue(self.tool("place_order", confirmation_id=key).is_error)

    def test_preference_alone_is_not_an_order(self):
        for text in (
            "I am vegetarian",
            "I'm vegetarian",
            "I am Jain",
            "I am eggetarian",
            "main shakahari hoon",
        ):
            with self.subTest(text=text):
                self.fresh(diet="nonveg")
                result, calls = chat(self.c, text)
                self.assertEqual(result["kind"], "updated")
                self.assertNotIn("add_to_cart", calls)
                self.assertFalse(self.tool("view_cart").json()["items"])
                choices = chat(self.c, "Show meals")[0]["choices"]
                self.assertTrue(all(d["veg_type"] != "nonveg" for d in choices))
                if "Jain" in text:
                    self.assertTrue(all(d["jain_friendly"] for d in choices))

    def test_browse_budget_survives_independent_request(self):
        chat(self.c, "Show meals under ₹150")
        chat(self.c, "order paneer")
        cart = self.tool("view_cart").json()
        self.assertEqual(cart["budget"], 150)
        self.assertLessEqual(cart["total"], 150)
        chat(self.c, "Reset limits")
        self.assertEqual(self.tool("view_cart").json()["budget"], 500)

    def test_declining_after_hi_does_not_search(self):
        chat(self.c, "Hi")
        for text in (
            "none",
            "None of these",
            "no, thanks",
            "kuch nahi",
            "अभी नहीं",
            "just browsing",
        ):
            result, calls = chat(self.c, text)
            self.assertEqual(result["kind"], "paused")
            self.assertFalse(calls)
            self.assertNotIn("actions", result)
        chat(self.c, "no peanuts")
        self.assertIn("peanut", self.tool("view_cart").json()["exclusions"])

    def test_none_revokes_preview_but_preserves_cart(self):
        preview = chat(self.c, "order Dabeli")[0]["preview"]
        key = preview["confirmation_id"]
        self.assertEqual(
            chat(self.c, "none", confirmation_id=key)[0]["kind"], "stopped"
        )
        self.assertTrue(self.tool("place_order", confirmation_id=key).is_error)
        self.assertEqual(self.tool("view_cart").json()["items"], preview["items"])
        self.assertFalse(self.c.get("/api/orders").json())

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

    def test_cancel_context(self):
        self.tool("add_to_cart", dish_id="D0001")
        key = self.tool("preview_order").json()["confirmation_id"]
        order = self.tool("place_order", confirmation_id=key).json()
        prompt, _ = chat(self.c, "cancel")
        target = prompt["cancel_target"]
        self.assertEqual(target, order["order_id"])
        self.assertEqual(chat(self.c, "no", cancel_target=target)[1], [])
        self.assertEqual(chat(self.c, "ok", cancel_target=target)[0]["cancel_target"], target)
        self.assertEqual(chat(self.c, "yes", cancel_target="0"*20)[1], [])
        result, calls = chat(self.c, "yes", cancel_target=target)
        self.assertEqual(calls, ["cancel_order"])
        self.assertEqual(result["order"]["status"], "CANCELLED")
        self.assertEqual(chat(self.c, "ok")[1], [])
        self.assertEqual(chat(self.c, "yes")[1], [])
        self.assertEqual(len(self.c.get("/api/orders").json()), 1)

    def test_cancel_checkout(self):
        self.tool("add_to_cart", dish_id="D0001")
        key = self.tool("preview_order").json()["confirmation_id"]
        self.assertEqual(chat(self.c, "cancel", confirmation_id=key)[0]["kind"], "stopped")
        self.assertTrue(self.tool("place_order", confirmation_id=key).is_error)
        self.assertFalse(self.c.get("/api/orders").json())

    def test_repeat_receipt(self):
        self.fresh(budget=1800)
        self.tool("add_to_cart", dish_id="D0001", quantity=2)
        before = self.tool("preview_order").json()
        order = self.tool("place_order", confirmation_id=before["confirmation_id"]).json()
        url = "/api/orders/" + order["order_id"] + "/reorder"
        self.assertEqual(self.c.post(url).status_code, 409)
        with co.db() as db:
            db.execute("UPDATE orders SET created=created-90")
        original = self.c.headers["Authorization"]
        self.fresh()
        self.assertEqual(self.c.get("/api/orders").json(), [])
        self.assertEqual(self.c.post(url).status_code, 409)
        self.c.headers["Authorization"] = original
        self.c.put("/api/profile", json={"budget": 100})
        self.assertEqual(self.c.post(url).status_code, 409)
        self.assertEqual(self.tool("view_cart").json()["items"], [])
        self.c.put("/api/profile", json={"budget": 1800})
        self.assertEqual(self.c.post(url).json()["items"], before["items"])
        self.assertEqual(self.c.post(url).status_code, 409)
        self.assertTrue(self.tool("place_order", confirmation_id=before["confirmation_id"]).is_error)
        self.assertEqual(len(self.c.get("/api/orders").json()), 1)
        self.assertEqual(self.c.get("/api/orders?offset=1").json(), [])

    def test_high_value_chat(self):
        self.fresh(budget=5000)
        self.tool("add_to_cart", dish_id="D0001", quantity=7)
        key = chat(self.c, "preview")[0]["preview"]["confirmation_id"]
        self.assertEqual(
            chat(self.c, "yes", confirmation_id=key)[0]["kind"], "reconfirm"
        )
        self.assertFalse(self.c.get("/api/orders").json())
        self.assertEqual(chat(self.c, "yes", confirmation_id=key)[0]["kind"], "placed")

    def test_turn_budget_and_cart_buttons(self):
        self.fresh(budget=1000)
        before = chat(self.c, "spicy veg under ₹300")[0]["preview"]
        row = before["items"][0]
        qty = 300 // row["price"] + 1
        edit = chat(self.c, f"make it {qty}")[0]
        self.assertEqual(edit["kind"], "clarify")
        self.assertIn("₹300", edit["message"])
        self.assertTrue(
            self.tool(
                "add_to_cart", dish_id=row["id"], quantity=qty, mode="set"
            ).is_error
        )
        self.assertEqual(self.tool("view_cart").json()["total"], before["total"])
        self.tool("add_to_cart", dish_id=row["id"], quantity=0, mode="set")
        self.assertEqual(self.tool("view_cart").json()["budget"], 1000)

    def test_two_people_one_checkout_key(self):
        from concurrent.futures import ThreadPoolExecutor

        self.tool("add_to_cart", dish_id="D0001")
        key = self.tool("preview_order").json()["confirmation_id"]

        def purchase(_):
            c = TestClient(app, headers=dict(self.c.headers))
            try:
                return c.post(
                    "/api/tools/place_order", json={"confirmation_id": key}
                ).status_code
            finally:
                c.close()

        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(purchase, range(2)))
        self.assertEqual(sorted(codes), [200, 400])
        self.assertEqual(len(self.c.get("/api/orders").json()), 1)

    def test_browser_cookie_separation(self):
        c = TestClient(app, headers={"x-twiggy": "web"})
        response = c.post("/api/guest")
        self.assertIn("httponly", response.headers["set-cookie"].lower())
        self.assertNotIn("token", response.json())
        self.assertEqual(c.get("/api/profile").status_code, 200)
        self.assertEqual(c.post("/mcp").status_code, 401)
        self.assertEqual(
            c.post(
                "/api/chat",
                headers={"sec-fetch-site": "cross-site"},
                json={"text": "yes"},
            ).status_code,
            403,
        )
        self.assertEqual(c.delete("/api/account").status_code, 200)
        self.assertEqual(c.get("/api/profile").status_code, 401)

    def test_language_limits(self):
        from language import slots

        self.assertEqual(
            slots("veg within 30 minutes without dairy and peanuts"),
            (1, 100000, 30, {"peanut", "dairy"}),
        )
        self.assertEqual(slots("do dosa 300 ke andar")[:2], (2, 300))

    def test_commerce_limits(self):
        self.fresh(diet="nonveg", budget=1500)
        first = self.tool(
            "add_to_cart", dish_id="D0001", constraints={"veg": True, "budget": 600}
        )
        self.assertEqual(first.status_code, 200)
        self.assertTrue(self.tool("add_to_cart", dish_id="D0002").is_error)
        self.assertTrue(
            self.tool(
                "add_to_cart", dish_id="D0001", constraints={"budget": 1000}
            ).is_error
        )
        self.assertTrue(
            self.tool(
                "add_to_cart", dish_id="D0001", mode="set", constraints={"minutes": 1}
            ).is_error
        )

    def test_rate_limit_window(self):
        from protection import Window

        w = Window()
        self.assertTrue(w.accept("guest", 1, 0))
        self.assertFalse(w.accept("guest", 1, 2))
        self.assertTrue(w.accept("guest", 1, 61))

    def test_profile_budget_does_not_imply_intent(self):
        self.assertEqual(chat(self.c, "something nice")[0]["kind"], "clarify")
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_recovery_after_budget_conflict(self):
        self.fresh(budget=1000)
        chat(self.c, "spicy veg under ₹300")
        result = chat(self.c, "cheaper option for 2")[0]
        self.assertEqual(result["kind"], "preview")
        self.assertLessEqual(result["preview"]["total"], 300)
        self.assertEqual(result["preview"]["items"][0]["quantity"], 2)

    def test_unverified_allergy(self):
        self.assertEqual(
            chat(self.c, "paneer without sesame")[0]["kind"], "unavailable"
        )
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_allergy_declarations(self):
        from allergies import exclusions

        for text, expected in [
            ("I have a peanut allergy", "peanut"),
            ("I'm lactose intolerant", "dairy"),
            ("milk allergy", "dairy"),
            ("allergic to prawns", "shellfish"),
            ("avoid cashews", "tree_nut"),
            ("I have coeliac disease", "gluten"),
            ("soy-free", "soy"),
            ("no eggs", "egg"),
            ("allergy to groundnuts", "peanut"),
        ]:
            with self.subTest(query=text):
                self.assertIn(expected, exclusions(text))

    def test_incompatible_orders(self):
        for q in (
            "I have a peanut allergy, order peanut chikki",
            "Paneer under ₹400. I have a dairy allergy.",
            "I'm lactose intolerant, order paneer",
            "order pizza under ₹300",
            "get me sushi",
            "don't order a dosa",
        ):
            with self.subTest(query=q):
                self.fresh(budget=1000)
                self.assertNotEqual(chat(self.c, q)[0]["kind"], "preview")
                self.assertFalse(self.tool("view_cart").json()["items"])

    def test_allergy_after_preview(self):
        self.fresh(budget=1000)
        before = chat(self.c, "order paneer")[0]["preview"]
        self.assertEqual(chat(self.c, "no dairy please")[0]["kind"], "updated")
        self.assertFalse(self.tool("view_cart").json()["items"])
        self.assertTrue(
            self.tool("place_order", confirmation_id=before["confirmation_id"]).is_error
        )
        self.assertTrue(
            self.tool("add_to_cart", dish_id=before["items"][0]["id"]).is_error
        )
        self.assertNotEqual(chat(self.c, "preview")[0]["kind"], "preview")
        self.assertNotEqual(chat(self.c, "order paneer")[0]["kind"], "preview")

    def test_missing_edit_target(self):
        chat(self.c, "spicy veg under ₹300")
        original = self.tool("view_cart").json()
        for q in (
            "remove the pizza",
            "swap pizza for paneer",
            "remove second item",
            "don't remove it",
        ):
            with self.subTest(query=q):
                chat(self.c, q)
                self.assertEqual(self.tool("view_cart").json(), original)

    def test_positional_mismatch(self):
        chat(self.c, "order paneer")
        original = self.tool("view_cart").json()
        self.assertTrue(original["items"])
        chat(self.c, "remove the first pizza")
        self.assertEqual(self.tool("view_cart").json(), original)

    def test_time_is_not_price(self):
        from language import slots

        self.assertEqual(slots("dosa under 30 minutes under ₹300")[1:3], (300, 30))

    def test_preserve_heat(self):
        chat(self.c, "spicy veg under ₹300")
        new = chat(self.c, "cheaper option for 2")[0]["preview"]
        self.assertGreaterEqual(new["items"][0]["spice_level"], 4)
        self.assertLessEqual(new["total"], 300)
        self.assertEqual(new["items"][0]["quantity"], 2)

    def test_unknown_allergy_blocks_preview(self):
        chat(self.c, "one dosa")
        chat(self.c, "I have a kiwi allergy")
        self.assertTrue(self.tool("view_cart").json()["blocked"])
        self.assertTrue(self.tool("preview_order").is_error)

    def test_safety_on_empty_cart(self):
        chat(self.c, "I have a peanut allergy")
        self.assertIn("peanut", self.tool("view_cart").json()["exclusions"])
        self.assertFalse(
            any(
                "peanut" in d["allergens"]
                for r in self.tool("search_restaurants", include_matches=True).json()[
                    "restaurants"
                ]
                for d in r["matches"]
            )
        )

    def test_hinglish_requests(self):
        for query in (
            "Mujhe 300 rupaye ke andar kuch teekha chahiye, bina moongfali",
            "₹300 tak kuch chatpata bhej do, peanut mat daalna",
        ):
            with self.subTest(query=query):
                self.fresh()
                cart = chat(self.c, query)[0]["preview"]
                self.assertLessEqual(cart["total"], 300)
                self.assertEqual(cart["items"][0]["quantity"], 1)
                self.assertGreaterEqual(cart["items"][0]["spice_level"], 4)
                self.assertIn("peanut", cart["exclusions"])

    def test_hinglish_edits(self):
        self.fresh(budget=1500)
        chat(self.c, "mujhe ek dosa chahiye")
        updated = chat(self.c, "isko do kar do")[0]["preview"]
        self.assertEqual(updated["items"][0]["quantity"], 2)
        chat(self.c, "dosa hata do")
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_suggestion_is_read_only(self):
        query = "Compare lunch under ₹350"
        choices = chat(self.c, query)[0]["choices"]
        self.assertEqual(len(choices), 3)
        self.assertFalse(self.tool("view_cart").json()["items"])
        picked = chat(self.c, query, choice=choices[1]["id"])[0]["preview"]
        self.assertEqual(picked["items"][0]["id"], choices[1]["id"])
        self.assertEqual(picked["budget"], 350)
        self.assertFalse(self.c.get("/api/orders").json())

    def test_ineligible_choice(self):
        query = "show paneer under ₹450"
        key = chat(self.c, query)[0]["choices"][0]["id"]
        chat(self.c, "no dairy please")
        self.assertNotEqual(chat(self.c, query, choice=key)[0]["kind"], "preview")
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_rating_and_time(self):
        result, calls = chat(
            self.c, "show fastest veg meals rated 4.1+ within half an hour"
        )
        self.assertIn("search_restaurants", calls)
        for d in result["choices"]:
            self.assertLessEqual(d["eta_minutes"], 30)
            self.assertGreaterEqual(co.restaurants[d["restaurant_id"]]["rating"], 4.1)

    def test_conversational_negation(self):
        for q in (
            "paneer mat lana",
            "do not order paneer",
            "no chicken under 400",
            "without paneer under 300",
        ):
            with self.subTest(query=q):
                self.fresh(diet="nonveg")
                chat(self.c, q)
                self.assertFalse(self.tool("view_cart").json()["items"])

    def test_compound_restriction(self):
        chat(self.c, "order dosa")
        chat(self.c, "I am allergic to peanuts and kiwi")
        self.assertTrue(self.tool("view_cart").json()["blocked"])
        self.assertTrue(self.tool("preview_order").is_error)

    def test_ambiguous_alternative(self):
        result = chat(self.c, "order paneer or dosa under ₹400")[0]
        self.assertEqual(result["kind"], "clarify")
        self.assertFalse(self.tool("view_cart").json()["items"])

    def test_tightest_budget(self):
        from language import normalize, slots

        self.assertEqual(
            slots(normalize("budget 500, dosa under Rs. 250 in 30 minutes"))[1:3],
            (250, 30),
        )

    def test_mild_first_turn(self):
        result = chat(
            self.c, "I’m in the mood for something not too spicy at most 350 rupees"
        )[0]
        self.assertLessEqual(result["preview"]["items"][0]["spice_level"], 2)

    def test_limits_survive_clarification(self):
        result, _ = chat(self.c, "paneer or dosa under ₹100 within 25 minutes")
        self.assertEqual(result["kind"], "clarify")
        chat(self.c, "paneer")
        cart = self.tool("view_cart").json()
        self.assertEqual(cart["budget"], 100)
        self.assertEqual(cart["max_minutes"], 25)
        self.assertLessEqual(cart["total"], 100)

    def test_tightening_pauses_and_invalidates_preview(self):
        for text in ("my budget is ₹20", "within 2 minutes", "make it two under ₹20"):
            with self.subTest(text=text):
                self.fresh()
                before = chat(self.c, "order dosa")[0]["preview"]
                chat(self.c, text)
                cart = self.tool("view_cart").json()
                self.assertEqual(cart["items"], before["items"])
                self.assertTrue(cart["blocked"])
                self.assertTrue(self.tool("preview_order").is_error)
                self.assertNotEqual(chat(self.c, "preview")[0]["kind"], "preview")
                chat(self.c, "reset limits")
                self.assertTrue(
                    self.tool(
                        "place_order", confirmation_id=before["confirmation_id"]
                    ).is_error
                )
                self.assertTrue(self.tool("preview_order").is_success)

    def test_reducing_over_budget_cart(self):
        self.fresh(budget=2000)
        first = chat(self.c, "order dosa")[0]["preview"]["items"][0]
        self.assertEqual(
            chat(self.c, "make it five")[0]["preview"]["items"][0]["quantity"], 5
        )
        chat(self.c, "budget ₹" + str(first["price"]))
        for qty in (4, 2, 1):
            c = self.tool(
                "add_to_cart", dish_id=first["id"], mode="set", quantity=qty
            ).json()
            self.assertEqual(c["blocked"], qty > 1)

    def test_eggetarian_followup(self):
        self.fresh(diet="nonveg")
        meat = chat(self.c, "order chicken")[0]["preview"]["items"][0]
        chat(self.c, "I'm eggetarian")
        chat(self.c, "reset limits")
        self.assertFalse(self.tool("view_cart").json()["items"])
        self.assertTrue(self.tool("add_to_cart", dish_id=meat["id"]).is_error)
        self.assertTrue(
            all(
                d["veg_type"] != "nonveg"
                for d in self.tool(
                    "get_menu", restaurant_id=meat["restaurant_id"]
                ).json()["dishes"]
            )
        )

    def test_reset_preserves_exclusions(self):
        chat(self.c, "order paneer")
        chat(self.c, "I can't have milk")
        chat(self.c, "budget ₹25")
        chat(self.c, "reset limits")
        cart = self.tool("view_cart").json()
        self.assertEqual(cart["budget"], 500)
        self.assertFalse(cart["items"])
        self.assertIn("dairy", cart["exclusions"])


if __name__ == "__main__":
    unittest.main()
