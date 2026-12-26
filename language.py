import re

from allergies import exclusions
from conversation import translate


def slots(s):
    def number(pattern, default):
        m = re.search(pattern, s)
        return int(m[1]) if m else default

    qty = number(
        r"(?:order|get|add|make it|make that|for|bring|^|x|please|me)\s*(\d+)\b(?!\s*(?:min|rupee|rs|rupay|star|rating))",
        1,
    )
    for word, n in {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
        "six": 6,
        "seven": 7,
        "eight": 8,
        "nine": 9,
        "ten": 10,
        "do": 2,
        "ek": 1,
        "teen": 3,
    }.items():
        if re.search(r"\b" + word + r"\b", s) and (
            word != "do" or bool(re.match(r"^(?:mujhe )?do (?!not|you|i|we)", s))
        ):
            qty = n

    def smallest(pattern):
        return [int(v) for v in re.findall(pattern, s)]

    caps = smallest(
        r"(?:under|below|within(?! +[0-9]+ +min)|budget|less than|up to|max|₹)\s*(?:rupees\.?|₹)?\s*(\d+)\b(?!\s*min)",
    ) + smallest(r"(\d+)\s*(?:rupees|ke andar|se kam)")
    cap = min([100000, *caps])
    eta = min([999, *smallest(r"(\d+)\s*(?:mins?|minutes?)\b")])
    return qty, cap, eta, exclusions(s)


def normalize(text):
    """Normalize everyday and Roman Hindi requests without granting consent."""
    s = re.sub(r"\s+", " ", translate(text).lower().replace("’", "'")).strip(" .!?")
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    s = re.sub(r"₹\s*(?=\d+ (?:mein|ke andar|tak)\b)", "", s)
    replacements = [
        (
            r"(?:what can i get|what do you have|what can i order|what is available)",
            "show meals",
        ),
        (
            r"show meals for (?:₹\s*)?(\d{2,5})(?!\d| people| portions)",
            r"show meals under ₹\1",
        ),
        (r"show (?:me )?(?:the |your )?menu", "show meals"),
        (r"mirch(?:i)? kam ho", "mild"),
        (r"pet bharne (?:wala|wali) kuch", "something filling"),
        (
            r"i(?:'m| am) (?:really |very )?(?:hungry|starving)[, ]*|(?:bahut |bohot )?bhookh? lagi hai[, ]*",
            " ",
        ),
        (
            r"(?:can|could|may) i (?:have|get|order)|i(?:'d| would) like to order|i wanna order",
            "get me",
        ),
        (r"i want (?:to order )?(?=\d+\b)", "get me "),
        (r"pls|plz|kindly", "please"),
        (r"pet bharne (?:wala|wali)|pet bhar", "filling"),
        (r"mirch(?:i)? kam|kam mirchi|kam teekha", "mild"),
        (r"jaldi|quickest", "fastest"),
        (r"ghar jaisa|ghar ka", "comfort"),
        (r"dabeli+s?|dabelli", "dabeli"),
        (r"dosai|dosa+s?", "dosa"),
        (r"daal", "dal"),
        (r"chawal", "rice"),
        (r"(\d+) (?:rupaye?|rupees) (?:mein|me)", r"under \1"),
        (r"(?:can you|could you) (?:suggest|recommend)", "show"),
        (r"(?:show|suggest) me something", "show something"),
        (r"my order status|where's my order", "track order"),
        (r"(?:mera )?order cancel (?:kar do|karo)", "cancel order"),
        (r"non[- ]?veg(?:etarian)?", "nonveg"),
        (r"non[- ]?spicy", "mild"),
        (r"egg[- ]?etarian|eggetarian", "eggetarian"),
        (r"(?:my )?budget (?:is|of|to|now|only|limit is)", "budget"),
        (r"reduce (?:my |the )?budget to|keep (?:it|this) under", "under"),
        (r"biryanis|biryaani|biriyani|briyani", "biryani"),
        (r"panir|panneer", "paneer"),
        (r"t[ie]+kha|teekhi|tikhi|chatpata|chatpati|masaledar", "spicy"),
        (
            r"zyada (?:teekha|spicy) nahi|kam mirch|halka|not too spicy|low spice|no spice",
            "mild",
        ),
        (r"moongfali|mungfali|moongphali|groundnuts?", "peanut"),
        (r"doodh", "milk"),
        (r"anda", "egg"),
        (r"mat (?:daalna|dalna|daalo)|nahi chahiye", "avoid"),
        (r"bina", "without"),
        (r"shakahari|shaakahari|meatless", "veg"),
        (r"mujhe|mere liye", "for me"),
        (r"chahiye|milega kya|milega|mil sakta hai", "please"),
        (r"dikhao|batao|sujhao|recommendations?|ideas?|options", "suggest"),
        (r"mangwa do|mangao|laa do|bhej do|order kar do|kar do|de do", "order"),
        (r"kuch", "something"),
        (r"sasta|sasti|budget[- ]friendly", "cheap"),
        (r"rupaye?|rupay|rs|bucks", "rupees"),
        (r"rupees\.?\s*(\d+)", r"₹\1"),
        (r"(\d+)\s*mein", r"under \1"),
        (r"(\d+) (?:rupees )?(?:ke andar|se kam|tak|or less|max)\b", r"under \1"),
        (
            r"(\d+) (?:minute|minutes|min|mins) (?:mein|me|ke andar|tak)",
            r"within \1 minutes",
        ),
        (r"half an hour|half hour", "30 minutes"),
        (r"no more than|at most|not more than|no higher than", "up to"),
        (
            r"i(?:'m| am) (?:in the mood for|craving)|i'd love|i feel like|i fancy",
            "i want",
        ),
        (r"can you|could you|would you|please can you", "please"),
    ]
    for pattern, replacement in replacements:
        s = re.sub(r"\b(?:" + pattern + r")\b", replacement, s)
    s = re.sub(r"\s+", " ", s).strip(" ,.!?")
    s = re.sub(r"^(?:please )?(?:remove|delete|take out|hatao)\b", "remove", s)
    s = re.sub(r"^(.+?) (?:hata do|nikal do)$", r"remove \1", s)
    s = re.sub(
        r"^(?:isko |ise |quantity )?(ek|do|teen|[1-9]\d?) (?:order|karo|karna)$",
        r"make it \1",
        s,
    )
    s = re.sub(
        r"^(?:make (?:that|it)|change (?:it|quantity) to|quantity) (?:do|two|2)(?: portions| please)?$",
        "make it two",
        s,
    )
    s = re.sub(r"^(for me )?do (?!(?:not|you|we|i)\b)", r"\1two ", s)
    s = re.sub(
        r"\b(?:panir|paneer|dosa|biryani|chicken|order|cart) (?:mat karo|mat karna|mat lana|nahi)\b",
        "don't order",
        s,
    )
    s = re.sub(
        r"^(?:mera |my )?order (?:kahan hai|kaha hai|kidhar hai)$", "track order", s
    )
    s = re.sub(r"^(?:mera )?cart dikha(?:o)?$|^cart suggest$", "view cart", s)
    return s


def rating_filter(text):
    pat = r"\b(?:rated?|rating|stars?)\s*(?:at least|above|over|of)?\s*([1-5](?:\.\d+)?)\+?|\b([1-5](?:\.\d+)?)\+?\s*(?:stars?|rating)\b"
    match = re.search(pat, text)
    if not match:
        return text, 0
    return re.sub(pat, " ", text), float(match[1] or match[2])
