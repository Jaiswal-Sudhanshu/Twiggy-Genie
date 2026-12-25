import re


def slots(s):
    def number(pattern, default):
        m = re.search(pattern, s)
        return int(m[1]) if m else default

    qty = number(
        r"(?:order|get|add|make it|for|bring|^|x)\s*(\d+)\b(?!\s*(?:min|rupee|rs|rupay))",
        1,
    )
    for word, n in {
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "do": 2,
        "ek": 1,
        "teen": 3,
    }.items():
        if re.search(r"\b" + word + r"\b", s) and (
            word != "do" or "kar do" not in s and "do you" not in s
        ):
            qty = n
    cap = number(
        r"(?:under|below|within(?! +[0-9]+ +min)|budget|less than|up to|max|₹)\s*(?:rs\.?|₹)?\s*(\d+)",
        number(r"(\d+)\s*(?:ke andar|se kam)", 100000),
    )
    eta = number(r"(\d+)\s*(?:mins?|minutes?)\b", 999)
    banned = set()
    for token, alias in {
        "peanut": "peanut",
        "groundnut": "peanut",
        "milk": "dairy",
        "dairy": "dairy",
        "gluten": "gluten",
        "soy": "soy",
        "egg": "egg",
        "tree nut": "tree_nut",
        "shellfish": "shellfish",
    }.items():
        if re.search(
            r"(?:no |without |allergic to |avoid )"
            + token
            + r"|"
            + token
            + r"s?[- ]free",
            s,
        ):
            banned.add(alias)
    if re.search(r"(?:no|without|avoid) nuts", s):
        banned.update(["peanut", "tree_nut"])
    for group in re.findall(r"(?:without|avoid|allergic to|no) ([a-z ,]+)", s):
        for alias, canonical in {
            "peanuts?": "peanut",
            "tree nuts?": "tree_nut",
            "eggs?": "egg",
            "shellfish": "shellfish",
            "dairy": "dairy",
            "milk": "dairy",
            "gluten": "gluten",
            "soya?": "soy",
        }.items():
            if re.search(r"\b" + alias + r"\b", group):
                banned.add(canonical)
    return qty, min(cap, 100000), eta, banned
