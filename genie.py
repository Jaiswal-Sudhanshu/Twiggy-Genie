"""Constrained tool planner. User language supplies filters, never permission to bypass checkout."""

import json
import re

import commerce as co
from allergies import unverified
from conversation import declines, opening, small_talk, translate
from edits import resolve, unknown_words
from language import normalize, rating_filter, slots
from policy import Limits
from ranking import rank, vocabulary


def say(kind, message, **more):
    return dict(kind=kind, message=message, **more)


def ask(message):
    return say("clarify", message)


def decline(message):
    return say("unavailable", message)


async def respond(text, confirmation, emit, choice=None, cancel_target=None):
    request_text, greeting = opening(text)
    if greeting:
        return say(
            "greeting",
            greeting,
            actions=["Show meals under ₹200", "Show fastest meals"],
        )
    if cancel_target and declines(request_text):
        return say("paused", "I’ll leave your order as it is.")
    if declines(request_text):
        # A refusal invalidates any pending approval, without changing cart items.
        with co.db() as c:
            pending = co.current(c)["confirmation"]
            if pending:
                c.execute(
                    "UPDATE users SET confirmation=NULL,waiting=0 WHERE id=?",
                    (co.uid.get(),),
                )
        if pending:
            return say("stopped", "Checkout stopped. Your cart is unchanged.")
        return say("paused", "No problem. I’m here whenever you’re ready.")
    question = small_talk(translate(request_text))
    if question:
        return say(
            "clarify",
            question,
            actions=["Show meals under ₹150", "Show meals under ₹300"],
        )
    with co.db() as c:
        p = co.profile(c)
        u = co.current(c)
        previous = co.active_limits(c)
        last = c.execute(
            "SELECT * FROM orders WHERE owner=? ORDER BY created DESC LIMIT 1",
            (co.uid.get(),),
        ).fetchone()
    s, min_rating = rating_filter(normalize(request_text))
    amount = re.fullmatch(r"(?:₹\s*)?(\d{1,5})(?: rupees)?", s)
    if amount:
        # A bare amount is a cart ceiling, even across a clarification.
        prefix = "budget " if json.loads(u["cart"]) else "show meals under ₹"
        s = prefix + amount[1]
    if re.fullmatch(
        r"(?:show |suggest )?(?:my )?(?:menu|restaurants|what's on the menu)", s
    ):
        s = "show meals"
    if re.search(r"\b(?:filling|comfort)\b", s) and not re.search(
        r"\b(?:order|add|get|bring|buy)\b", s
    ):
        s = "show " + s
    browse = (
        bool(re.search(r"\b(show|list|suggest|recommend|find|compare)\b", s))
        and "order" not in s
    )
    if choice and not browse:
        return ask("Please request fresh suggestions before choosing a dish.")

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
            f"{label} · ₹{cart['total']} · {cart['eta_minutes']} min. "
            f"Delivery to {p.address}, {p.city}. Place this order?",
            preview=cart,
            evidence=f"{restaurant} · ₹{cart['budget'] - cart['total']} below limit · Checked against your diet and listed allergens",
        )

    qty, cap, eta, banned = slots(s)
    reset_bounds = s in ("reset limits", "reset budget and time")
    extra = Limits(
        budget=cap,
        minutes=eta if not browse or choice else 999,
        eggetarian=bool(re.search(r"\beggetarian\b", s)),
        avoid=banned,
        veg=bool(re.search(r"\b(veg|vegetarian|shakahari|jain)\b", s)),
        jain=bool(re.search(r"\bjain\b", s)),
        blocked=unverified(s),
    )
    if extra != Limits() or reset_bounds:
        previous, removed = co.apply_restrictions(extra, reset_bounds=reset_bounds)
        if reset_bounds:
            return say(
                "updated",
                "I reset the price and delivery limits. Your profile budget and dietary restrictions still apply.",
            )
        if previous.blocked:
            return decline(
                "I cannot verify that restriction. Checkout is paused. Review your preferences to reset the demo cart."
            )
        if removed:
            return say(
                "updated",
                "I removed "
                + ", ".join(removed)
                + " because of the new restriction. Your previous checkout approval is invalid. What would you like instead?",
            )
    # A dietary declaration sets a restriction without selecting a meal.
    if re.fullmatch(
        r"(?:(?:i am|i'm|im|i eat|my diet is|main) )?(?:a |an )?(?:strictly |pure |only )?"
        r"(?:vegetarian|veg|jain|eggetarian|shakahari)(?: only| diet| hoon| hu)?",
        s,
    ):
        return say(
            "updated",
            "I’ll follow that diet for this chat. What would you like to eat?",
            actions=["Show meals", "Show fastest meals"],
        )
    if re.search(
        r"\b(?:do not|don't|never|dont|please don't)\s+(?:add|order|buy|place|remove|swap|cancel|change|confirm|checkout|double|replace)",
        s,
    ):
        with co.db() as c:
            c.execute(
                "UPDATE users SET confirmation=NULL,waiting=0 WHERE id=?",
                (co.uid.get(),),
            )
        return say(
            "stopped",
            "I left your cart and orders unchanged. Review the cart before ordering.",
        )
    # The browser sends the displayed order ID for one turn only. It is
    # never a purchase credential. The tool also checks ownership and time.
    cancelling = cancel_target and request_text in {
        "yes", "yes please", "yes cancel", "yes cancel it", "confirm", "haan", "ha",
    }
    if request_text in ("ok", "okay"):
        if cancel_target:
            return say("clarify", "Cancel this order? Reply yes or no.",
                       cancel_target=cancel_target, actions=["Yes", "No"])
        if confirmation:
            return say("clarify", "Please review the cart again before ordering.",
                       actions=["Preview order"])
        return say("paused", "Okay. I’m here if you need anything else.")
    if not cancelling and s in (
        "yes",
        "confirm",
        "haan",
        "ha",
        "yes please",
        "place it",
        "yes place order",
    ):
        if text.lower().strip(" .!?") != s:
            return ask("Please review the cart and reply with just “yes” to confirm.")
        if cancel_target:
            return ask("Please type cancel to review cancellation again.")
        if not confirmation or confirmation != u["confirmation"]:
            if json.loads(u["cart"]):
                return say("clarify", "Select Preview order to review your current cart.", actions=["Preview order"])
            return say("clarify", "There’s no pending request. What would you like to do?",
                       actions=["Track order"] if last else ["Show meals"])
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
    if cancelling or re.search(r"\b(track|status|cancel)\b|where is my order", s):
        cancel = cancelling or "cancel" in s
        if cancel and confirmation and confirmation == u["confirmation"] and not cancelling and request_text == "cancel":
            with co.db() as c:
                c.execute(
                    "UPDATE users SET confirmation=NULL,waiting=0 WHERE id=? AND confirmation=?",
                    (co.uid.get(), confirmation),
                )
            return say("stopped", "Checkout stopped. Your cart and existing orders are unchanged.")
        if not last:
            return decline("There is no order yet.")
        if cancel:
            if cancel_target and cancel_target != last["id"]:
                return decline("Your latest order changed. Check Orders before cancelling again.")
            state = co.status(last)
            if state == "CANCELLED":
                return say("paused", "This order is already cancelled.")
            if state not in co.stages[:2]:
                return decline(f"Your order is {state.lower().replace('_', ' ')}. Cancellation closes when cooking starts.")
            if not cancelling and request_text not in (
                "cancel order", "cancel my order", "cancel last order",
                "order cancel kar do", "mera order cancel kar do",
                "order cancel karo", "mera order cancel karo",
            ):
                receipt = json.loads(last["receipt"])
                restaurant = receipt["items"][0]["restaurant_name"]
                return say(
                    "clarify",
                    f"Cancel your ₹{receipt['total']} order from {restaurant}? Reply yes or no.",
                    cancel_target=last["id"], actions=["Yes", "No"],
                )
        order = await call("cancel_order" if cancel else "track_order", order_id=last["id"])
        return say("status", "Order cancelled." if cancel else order["status"].replace("_", " "), order=order)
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
        if cart["blocked"]:
            return say(
                "updated",
                cart["blocked_reason"] + " Checkout is paused.",
                actions=["Reset limits"] if not previous.blocked else [],
            )
        return (
            await preview()
            if lines
            else ask("Your cart is empty. What would you like?")
        )
    if re.fullmatch(
        r"(?:please )?(?:budget|within|under|below|up to|max|only|₹)\s*₹?\s*\d+(?:\s*(?:min|minutes?|rupees))?(?: please)?",
        s,
    ):
        if previous.blocked:
            return decline(cart["blocked_reason"])
        if cart["blocked"]:
            return say(
                "updated",
                cart["blocked_reason"]
                + " Checkout is paused. Remove an item or reset the price and time limits.",
                actions=["Reset limits"],
            )
        if not lines and cap < 100000 and cap > 0:
            return say(
                "updated",
                f"Your cart limit is ₹{cart['budget']}. What are you craving?",
                actions=["Show meals", "Show fastest meals"],
            )
        return say(
            "updated",
            f"Your cart limit is ₹{cart['budget']}"
            + (
                f" and {cart['max_minutes']} minutes"
                if cart["max_minutes"] is not None
                else ""
            )
            + (
                ". Review your cart before confirming."
                if lines
                else ". What would you like to order?"
            ),
            actions=["Review cart"] if lines else [],
        )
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
    if limits.blocked:
        return decline("Unverified restriction. Review preferences before ordering.")
    # "I don't want peanuts" declares an exclusion, not a request for a dish.
    intent = re.sub(r"\b(?:don't|dont|do not) want\b", "avoid", s)
    if (
        extra.avoid
        and not re.search(
            r"\b(?:order|add|buy|bring|get|want|need|show|find|suggest|list|compare|recommend|lunch|dinner|breakfast|something|food|swap|replace)\b",
            intent,
        )
        and not (
            set(re.findall("[a-z]+", s))
            & (vocabulary - {"egg", "peanut", "veg", "prawn", "crab"})
        )
    ):
        return say(
            "updated",
            "I’ll avoid "
            + ", ".join(sorted(extra.avoid)).replace("_", " ")
            + ". What would you like?",
        )
    if browse and re.search(
        r"\b(usual|remove|swap|replace|double|milder|change|make it)\b", s
    ):
        return ask("Would you like a list of dishes or a change to your cart?")
    if not browse and re.search(r"\bor\b", s):
        return ask("Which one would you like me to add?")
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
    if (
        re.fullmatch(
            r"(?:can you |please )?(?:make it |something )?(?:cheaper|less expensive|sasta|cheap)(?: please)?",
            s,
        )
        and len(lines) == 1
    ):
        s = f"cheaper option for {lines[0]['quantity']}"
    cheaper = re.fullmatch(r"cheaper option for (\d+)", s)
    swap = (
        bool(cheaper)
        or bool(re.search(r"\b(swap|replace)\b", s))
        or bool(
            lines
            and re.fullmatch(
                r"(?:make it |something )?(?:milder|less spicy)(?: please)?", s
            )
        )
    )
    edit = bool(re.search(r"make (it|that)|change quantity|^remove|^double", s))
    if swap or edit:
        old = resolve(lines, s)
        if not old:
            return ask(
                "I couldn’t identify that item in your cart. Which dish should I change?"
            )
        if (
            swap
            and not cheaper
            and not re.search(r"\b(?:for|with|milder)\b|less spicy", s)
        ):
            return ask("What would you like instead?")
        if edit and not swap:
            if s.startswith("remove"):
                qty = 0
            elif "double" in s:
                qty = old["quantity"] * 2
            elif not re.search(
                r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|ek|teen)\b",
                s,
            ):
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
            if changed["blocked"]:
                return say(
                    "updated", changed["blocked_reason"] + " Checkout remains paused."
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
    if remaining < 0:
        return ask(
            "The current cart already exceeds that budget. Which item should I remove?"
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
    if "butter" in words and words.intersection({"paneer", "chicken"}):
        terms.add("butter")
    if "egg" in words and "egg" not in banned:
        terms.add("egg")
    if re.search(r"\b(don't|do not|never) (add|order|buy|place)", s):
        return decline("I left your cart unchanged.")
    if "peanut" in banned and "chikki" not in words:
        terms.discard("peanut")
    if re.search(
        r"\b(?:no|not|without|avoid|exclude|skip)\s+(?:the\s+)?(?:chicken|meat|nonveg|fish|mutton|paneer|biryani|dosa|prawn|rice)\b",
        s,
    ):
        return ask("Which alternative dish would you like?")
    named = next(
        (
            r
            for r in co.restaurants.values()
            if re.search(r"\b" + re.escape(r["name"].lower()) + r"\b", s)
        ),
        None,
    )
    if re.fullmatch(
        r"(?:(?:please |do you |does twiggy |can you )?deliver(?:y)? (?:to|in)|i (?:live in|am from)|where do you deliver|which cities do you serve)\b.*",
        s,
    ):
        return say(
            "coverage",
            f"This demo serves {', '.join(co.cities)}. Your selected city is {p.city}. Use the city button to change it.",
        )
    if "from " in s and not named:
        return ask(
            "I couldn’t match that restaurant. Which local restaurant should I search?"
        )
    if named:
        terms = set(re.findall("[a-z]+", s.replace(named["name"].lower(), ""))) & terms
    request = s.replace(named["name"].lower(), "") if named else s
    if re.search(r"\b(?:roti|rotis|chapati|chapatis)\b", request):
        return say(
            "clarify",
            "Roti isn’t listed on this menu. Which alternative would you like to see?",
            actions=["Show dal", "Show rice"],
        )
    if re.search(r"[\u0900-\u097f]", request):
        return ask(
            "I didn’t understand every word. Could you try a dish and budget in English or Hinglish?"
        )
    if not cheaper and unknown_words(request, vocabulary):
        return ask(
            "I couldn’t match that to the menu. What dish or budget should I try? For example, “show meals under ₹200”."
        )
    if not (
        browse
        or named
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
        min_rating=min_rating,
        include_matches=True,
    )
    if cheaper:
        spicy = old["spice_level"] >= 4
        mild = old["spice_level"] <= 2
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
                and (not swap or cheaper)
                and d["spice_level"] > 2
            ):
                continue
            if swap and (
                d["id"] == old["id"]
                or mild
                and not cheaper
                and d["spice_level"] >= old["spice_level"]
                or cheaper
                and d["price"] >= old["price"]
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
        return say(
            "unavailable",
            f"No eligible match in {p.city} within ₹{remaining} for this cart. Try another dish or a different delivery time.",
            actions=["Reset limits"]
            if previous.budget < 100000 or previous.minutes < 999
            else [],
        )
    if choice:
        options = [d for d in options if d["id"] == choice and browse]
        if not options:
            return ask(
                "That option no longer matches. Would you like fresh suggestions?"
            )

    def score(d):
        if "fastest" in words:
            return -d["eta_minutes"]
        if words & {"cheapest", "cheap"}:
            return -d["price"]
        return rank(d, s)

    best = max(
        options,
        key=score,
    )
    if browse and not choice:
        picks = []
        seen = set()
        for d in sorted(options, key=score, reverse=True):
            name = d["name"].split(" (")[0]
            if name in seen:
                continue
            seen.add(name)
            picks.append(
                dict(d, restaurant_name=co.restaurants[d["restaurant_id"]]["name"])
            )
            if len(picks) == 3:
                break
        return say(
            "suggestion",
            choices=picks,
            quantity=qty,
            message=f"I found {len(picks)} matching {'options' if len(picks) > 1 else 'option'} for {qty}. Type a dish name or “first one” to preview it.",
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
