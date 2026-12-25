"""Constrained tool planner. User language supplies filters, never permission to bypass checkout."""

import json
import re

import commerce as co
from language import slots
from policy import Limits
from ranking import rank, vocabulary


def say(kind, message, **more):
    return dict(kind=kind, message=message, **more)


def ask(message):
    return say("clarify", message)


def decline(message):
    return say("unavailable", message)


async def respond(text, confirmation, emit):
    s = (
        text.lower()
        .strip(" .!?")
        .replace("biryanis", "biryani")
        .replace("non-veg", "nonveg")
        .replace("non veg", "nonveg")
    )

    async def call(name, **args):
        emit(
            {
                "tool": name,
                "args": {k: v for k, v in args.items() if k != "confirmation_id"},
            }
        )
        return (await co.mcp.call_tool(name, args))[1]

    async def preview():
        cart = await call("preview_order")
        label = ", ".join(f"{d['quantity']} × {d['name']}" for d in cart["items"])
        first = cart["items"][0]
        restaurant = co.restaurants[first["restaurant_id"]]["name"]
        return say(
            "preview",
            f"{label} · ₹{cart['total']} · {cart['eta_minutes']} min. Place this order?",
            preview=cart,
            evidence=f"{restaurant} · ₹{cart['budget'] - cart['total']} below limit · Checked against your diet and listed allergens",
        )

    with co.db() as c:
        p = co.profile(c)
        u = co.current(c)
        previous = co.active_limits(c)
        last = c.execute(
            "SELECT * FROM orders WHERE owner=? ORDER BY created DESC LIMIT 1",
            (co.uid.get(),),
        ).fetchone()
    if s in (
        "yes",
        "confirm",
        "haan",
        "ha",
        "yes please",
        "place it",
        "yes place order",
    ):
        if not confirmation or confirmation != u["confirmation"]:
            return ask("Please preview your cart first. Ready to review?")
        try:
            order = await call(
                "place_order",
                confirmation_id=confirmation,
                confirm_high_value=bool(u["waiting"]),
            )
        except Exception as exc:
            if "Second approval" in str(exc):
                return say(
                    "reconfirm",
                    "This exceeds ₹2,000. Confirm the displayed total again with yes?",
                    confirmation_id=confirmation,
                )
            raise
        return say(
            "placed",
            f"Order placed for ₹{order['total']}. I’ll track it here.",
            order=order,
        )
    if s in ("no", "nope", "nahi", "stop"):
        with co.db() as c:
            c.execute(
                "UPDATE users SET confirmation=NULL,waiting=0 WHERE id=?",
                (co.uid.get(),),
            )
        return say("stopped", "Checkout stopped. Your cart is unchanged.")
    if re.search(r"\b(track|status|cancel)\b|where is my order", s):
        if not last:
            return decline("There is no order yet.")
        if "cancel" in s and s not in (
            "cancel order",
            "cancel my order",
            "cancel last order",
        ):
            return ask("Do you mean cancel my order?")
        order = await call(
            "cancel_order" if "cancel" in s else "track_order", order_id=last["id"]
        )
        return say("status", order["status"].replace("_", " "), order=order)
    cart = await call("view_cart")
    lines = cart["items"]
    if s in (
        "checkout",
        "preview",
        "view cart",
        "place order",
        "show cart",
        "cart",
        "preview order",
        "review cart",
    ):
        return (
            await preview()
            if lines
            else ask("Your cart is empty. What would you like?")
        )
    qty, cap, eta, banned = slots(s)
    explicit_budget = cap < 100000
    limits = previous.merge(
        Limits(
            budget=min(cap, p.budget),
            minutes=eta,
            avoid=banned,
            veg=bool(re.search(r"\b(veg|vegetarian|shakahari|jain)\b", s)),
            jain="jain" in s,
        )
    )
    cap, eta, banned = limits.budget, limits.minutes, limits.avoid
    if re.search(r"\b(vegan|keto|halal|kosher|sesame|mustard|celery)\b", s):
        return decline(
            "The catalogue cannot verify that restriction. I haven’t added anything."
        )
    if "usual" in s or "reorder" in s:
        if lines:
            return ask("Your cart already has items. Start with an empty cart?")
        if not last or last["cancelled"]:
            return ask("No previous favourite yet. Which dish would you like?")
        old = json.loads(last["receipt"])["items"]
        if len(old) != 1:
            return ask(
                "Your previous order had multiple items. Which dish should I repeat?"
            )
        await call(
            "add_to_cart",
            dish_id=old[0]["id"],
            quantity=old[0]["quantity"],
            constraints=limits.model_dump(mode="json"),
        )
        return await preview()
    cheaper = re.fullmatch(r"cheaper option for (\d+)", s)
    swap = bool(cheaper) or bool(re.search(r"\b(swap|replace|milder)\b|less spicy", s))
    edit = bool(re.search(r"make (it|that)|change quantity|^remove|^double", s))
    if swap or edit:
        selected = (
            [
                d
                for d in lines
                if any(w in s for w in d["name"].lower().split() if len(w) > 3)
            ]
            if len(lines) > 1
            else lines
        )
        if len(selected) != 1:
            return ask("Which dish should I change?")
        old = selected[0]
        if edit and not swap:
            if s.startswith("remove"):
                qty = 0
            elif "double" in s:
                qty = old["quantity"] * 2
            elif not re.search(r"\d|one|two|three|four|ek|teen", s):
                return ask("What quantity would you like?")
            total = cart["total"] + (qty - old["quantity"]) * old["price"]
            if total > cap:
                return say(
                    "clarify",
                    f"That would cost ₹{total}, above your ₹{cap} limit. I kept your cart unchanged. What would you like to change?",
                    actions=[f"Cheaper option for {qty}", "Review cart"]
                    if len(lines) == 1
                    else ["Review cart"],
                )
            changed = await call(
                "add_to_cart",
                dish_id=old["id"],
                quantity=qty,
                mode="set",
                constraints=limits.model_dump(mode="json"),
            )
            return (
                await preview()
                if changed["items"]
                else say("empty", "Your cart is empty.")
            )
        qty = int(cheaper[1]) if cheaper else old["quantity"]
        s = (
            "affordable"
            if cheaper
            else (
                re.split(r" for | with ", s)[-1]
                if " for " in s or " with " in s
                else "less spicy"
            )
        )
    if qty < 1 or qty > 100:
        return ask("How many portions, from 1 to 100?")
    remaining = (
        min(cap, p.budget)
        - cart["total"]
        + (old["price"] * old["quantity"] if swap else 0)
    )
    if (
        qty > 1
        and any(
            qty * d["price"] > 2000
            for d in co.dishes.values()
            if d["name"]
            .lower()
            .startswith(s.split(str(qty))[-1].strip().split(" for ")[0])
            and str(qty) in s
        )
        and remaining < 2000
    ):
        return ask(
            "This quantity may exceed ₹2,000 and your budget. Would you like fewer portions?"
        )
    cuisine = next(
        (
            v
            for v in [
                "north indian",
                "south indian",
                "chinese",
                "healthy",
                "street food",
                "seafood",
                "desserts",
            ]
            if v in s
        ),
        "",
    )
    if re.search(r"dessert|sweet|meetha", s):
        cuisine = "desserts"
    veg = bool(re.search(r"\b(veg|vegetarian|shakahari|jain)\b", s))
    spicy = bool(re.search("spicy|teekha|tikha|teekhi", s)) and not re.search(
        "less spicy|not spicy|non spicy", s
    )
    mild = bool(re.search("mild|less spicy|not spicy|non spicy|kam mirch", s))
    words = set(re.findall("[a-z]+", s))
    terms = words & (vocabulary - {"veg", "butter", "masala", "dum", "egg"})
    if "egg" in words and "egg" not in banned:
        terms.add("egg")
    if re.search(r"\b(don't|do not|never) (add|order|buy|place)", s):
        return decline("I left your cart unchanged.")
    if "peanut" in banned:
        terms.discard("peanut")
    if "no chicken" in s:
        return ask("Would you like a vegetarian option?")
    named = next(
        (
            r
            for r in co.restaurants.values()
            if re.search(r"\b" + re.escape(r["name"].lower()) + r"\b", s)
        ),
        None,
    )
    if "from " in s and not named:
        return ask(
            "I couldn’t match that restaurant. Which local restaurant should I search?"
        )
    if named:
        terms = set(re.findall("[a-z]+", s.replace(named["name"].lower(), ""))) & terms
    if not (
        named
        or terms
        or cuisine
        or veg
        or spicy
        or mild
        or swap
        or explicit_budget
        or re.search("dinner|breakfast|lunch|khana|nonveg", s)
    ):
        return ask("What dish or cuisine would you like?")
    found = await call(
        "search_restaurants",
        cuisine=cuisine,
        veg=veg,
        max_price=remaining // qty,
        max_eta=eta,
        include_matches=True,
    )
    options = []
    alternatives = []
    for r in found["restaurants"]:
        if named and r["id"] != named["id"]:
            continue
        if (
            lines
            and (not swap or len(lines) > 1)
            and r["id"] != lines[0]["restaurant_id"]
        ):
            continue
        for d in r["matches"]:
            if (
                d["price"] * qty > remaining
                or d["eta_minutes"] > eta
                or banned.intersection(d["allergens"])
            ):
                continue
            if (
                limits.veg
                and d["veg_type"] != "veg"
                or limits.jain
                and not d["jain_friendly"]
            ):
                continue
            if "nonveg" in s and d["veg_type"] != "nonveg":
                continue
            if (
                spicy
                and d["spice_level"] < 4
                or mild
                and not swap
                and d["spice_level"] > 2
            ):
                continue
            if swap and (
                d["id"] == old["id"] or mild and d["spice_level"] >= old["spice_level"]
            ):
                continue
            if terms.issubset(set(re.findall("[a-z]+", d["name"].lower()))):
                options.append(d)
            else:
                alternatives.append(d)
    if not options and alternatives:
        alt = max(alternatives, key=lambda d: rank(d, s))
        return decline(
            f"No exact match in {p.city}. An alternative is {qty} × {alt['name']} for ₹{qty * alt['price']}. I left your cart unchanged."
        )
    if not options:
        return decline(
            f"No eligible match in {p.city} within ₹{remaining} for this cart. Try another dish or a different delivery time."
        )
    best = max(
        options,
        key=lambda d: rank(d, s),
    )
    if re.search(r"\b(show|list|suggest|recommend|find)\b", s) and "order" not in s:
        return say(
            "suggestion",
            f"{best['name']} costs ₹{best['price']} and takes {best['eta_minutes']} minutes. Say “order {best['name']}” to add it.",
        )
    checked = await call("get_menu", restaurant_id=best["restaurant_id"])
    if not checked["is_open"] or not any(
        d["id"] == best["id"] for d in checked["dishes"]
    ):
        return decline("This menu has changed. Please search again.")
    await call(
        "add_to_cart",
        dish_id=best["id"],
        quantity=qty,
        constraints=limits.model_dump(mode="json"),
        replace_dish_id=old["id"] if swap else None,
    )
    return await preview()
