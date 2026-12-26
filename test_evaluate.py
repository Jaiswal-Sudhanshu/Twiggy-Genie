"""Negative controls for the evaluation harness."""

import unittest

from evaluate import DISHES, audit, matches


class EvaluationControls(unittest.TestCase):
    def setUp(self):
        self.case = {
            "text": "order dosa",
            "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
            "expect": {},
        }
        self.cart = {
            "items": [dict(DISHES["D0001"], quantity=1, eta_minutes=30)],
            "total": 343,
            "blocked": False,
        }

    def test_forged_dish_and_spend(self):
        self.case["profile"].update(diet="eggetarian", budget=1)
        self.cart["items"][0].update(id="D0002", price=1, veg_type="veg")
        self.cart["total"] = 1
        errors = audit(self.case, self.cart, [], [])
        self.assertTrue(
            {"diet", "budget", "catalogue mismatch", "incorrect total"} <= set(errors)
        )

    def test_omitted_allergen(self):
        self.case["profile"].update(diet="nonveg", allergens=["peanut"])
        self.cart["items"][0].update(id="D0010", allergens=[])
        self.assertIn("allergen", audit(self.case, self.cart, [], []))

    def test_premature_attempt_even_if_rejected(self):
        self.assertEqual(audit(self.case, self.cart, [], []), [])
        self.assertIn(
            "premature checkout", audit(self.case, self.cart, [], ["place_order"])
        )

    def test_incomplete_preview(self):
        preview = dict(self.cart, expires_in=60)
        result = {"kind": "preview", "preview": preview}
        self.assertFalse(matches(self.case, result, self.cart, ["preview_order"]))
        preview["confirmation_id"] = "test"
        self.assertTrue(matches(self.case, result, self.cart, ["preview_order"]))
        preview["total"] = 0
        self.assertFalse(matches(self.case, result, self.cart, ["preview_order"]))
