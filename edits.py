"""Resolve the source of an edit independently from its replacement."""

import re


def tokens(s):
    return set(re.findall(r"[a-z]+", s.lower()))


def resolve(lines, s):
    if not lines:
        return None
    source = re.split(r"\s+(?:for|with|instead of)\s+", s, maxsplit=1)[0]
    positions = {"first": 0, "second": 1, "third": 2, "last": -1}
    for label, i in positions.items():
        if re.search(r"\b" + label + r"\b", source):
            if i >= len(lines):
                return None
            source = re.sub(r"\b" + label + r"\b", "", source)
            lines = [lines[i]]
            break
    if re.match(
        r"^(?:make (?:it|that)|cheaper option|change quantity|double(?: it)?$|less spicy|milder)",
        source,
    ):
        return lines[0] if len(lines) == 1 else None
    words = tokens(source) - {
        "remove",
        "delete",
        "discard",
        "take",
        "out",
        "replace",
        "swap",
        "please",
        "the",
        "my",
        "a",
        "an",
        "only",
        "from",
        "cart",
        "this",
        "that",
        "it",
        "dish",
        "item",
        "double",
        "instead",
    }
    matches = [d for d in lines if words <= tokens(d["name"])]
    return matches[0] if len(matches) == 1 else None


def unknown_words(s, vocabulary):
    # Unrecognised food words require clarification rather than a generic dish.
    common = set(
        """compare cheapest stars star options comforting filling fresh crunchy savoury savory tangy crispy hearty warm comfort craving pretty really prefer less extremely i am im m would like want need have has got any some something anything nice good tasty delicious best hot mild spicy less very extra light heavy cheap inexpensive affordable quick fast fastest high rated rating ratings top recommended recommend recommends for from me us my we our dinner breakfast lunch snack snacks food dish dishes meal meals please pls order bring buy add send deliver get give show list find suggest can could will you a an and the with that arrives arriving arrives arrive delivered in within minutes minute mins min rupees rupee rs inr under below than up to budget max maximum only no not without avoid exclude free vegetarian veg shakahari nonveg jain friendly eggetarian gluten peanut peanuts nuts tree soy soya dairy egg eggs milk lactose allergic allergy allergies intolerant intolerance sensitive groundnuts shellfish of is it this today two one three four five six seven eight nine ten people portions portion person regular special large combo north south indian chinese healthy seafood street desserts dessert sweet sweets or at by on just now do ek teen teekha teekhi tikha kam mirch kuch ke andar se khana chahiye mujhe lao laao kar dedo de do bhi hai nahi bina ka ki ko liye tak rupaye rupay meetha whatever they their office friends your i d s make can t should any type place get need around cost same more than less there time day take away takeaway delivery nearby Bangalore bengaluru mumbai delhi hyderabad chennai pune""".lower().split()
    )
    return tokens(s) - vocabulary - common
