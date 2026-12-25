import re

from allergies import exclusions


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
            word != "do" or bool(re.match(r"^(?:mujhe )?do (?!not|you|i|we)", s))
        ):
            qty = n
    cap = number(
        r"(?:under|below|within(?! +[0-9]+ +min)|budget|less than|up to|max|₹)\s*(?:rs\.?|₹)?\s*(\d+)\b(?!\s*min)",
        number(r"(\d+)\s*(?:ke andar|se kam)", 100000),
    )
    eta = number(r"(\d+)\s*(?:mins?|minutes?)\b", 999)
    return qty, min(cap, 100000), eta, exclusions(s)
