"""Interpret exclusions conservatively, using the catalogue's seven allergen labels."""

import re

ALIASES = {
    "peanut": r"peanuts?|groundnuts?|moongphali|mungfali",
    "tree_nut": r"tree[ _-]?nuts?|almonds?|cashews?|walnuts?|pistachios?|kaju|badam",
    "dairy": r"dairy|milk|lactose|doodh",
    "gluten": r"gluten|wheat",
    "egg": r"eggs?|anda",
    "soy": r"soy(?:a)?|soybeans?",
    "shellfish": r"shellfish|prawns?|shrimp|crabs?",
}
CUE = r"allerg(?:y|ies|ic|en)|intoleran(?:ce|t)|sensitivity|sensitive to|(?:cannot|can't|can not|don't) (?:eat|have|consume|tolerate)|react to|(?:don't|dont|do not) want|nah(?:i|in)|nhi|avoid|without|exclude|skip|hold the|leave out|no|bina|free|mat daalna"
MEDICAL = r"\b(?:allerg\w*|intoleran\w*|sensitive to|sensitivity|(?:cannot|can't|can not|don't) (?:eat|have|consume|tolerate)|react to|celiac|coeliac)\b"


def exclusions(text):
    text = text.lower().replace("’", "'").replace("tree_nut", "tree nut")
    result = set()
    if re.search(r"\b(?:celiac|coeliac)\b", text):
        result.add("gluten")
    for group in re.split(r"[.;!?]|\b(?:but|please order|order me)\b", text):
        if not re.search(r"\b(?:" + CUE + r")\b", group):
            continue
        for label, pattern in ALIASES.items():
            if re.search(r"\b(?:" + pattern + r")\b", group):
                result.add(label)
        if re.search(r"\bnuts?\b", re.sub(r"tree[ -]?nuts?", "", group)):
            result.update(("peanut", "tree_nut"))
    return result


def unverified(text):
    if re.search(
        r"\b(vegan|keto|halal|kosher|sesame|mustard|celery|fish allergy|sunflower|lupin|sulfites?|sulphites?)\b",
        text,
    ):
        return True
    if not re.search(MEDICAL, text):
        return False
    # A supported allergy must never mask a second unsupported ingredient.
    for clause in re.split(r"[.;!?]", text):
        if not re.search(MEDICAL, clause):
            continue
        if not exclusions(clause):
            return True
        if re.search(r"\b(?:allerg\w*|intoleran\w*)\b", clause):
            ingredients = re.sub(
                r"^.*?(?:allergic to|allergy to|intolerant to)\s+", "", clause
            )
            ingredients = re.split(
                r"\b(?:please|order|bring|get|show|suggest|but)\b", ingredients
            )[0]
            if re.search(r"\b(?:and|or)\b|,", ingredients):
                for label in re.split(r"\b(?:and|or)\b|,", ingredients):
                    if label.strip() and not exclusions("avoid " + label):
                        return True
    return False


def labelled(d):
    # Explicit ingredients cannot be made safe by a missing synthetic label.
    extra = set()
    for label, pattern in {
        "peanut": "peanut",
        "egg": "egg",
        "dairy": "paneer|butter|rasmalai",
        "shellfish": "prawn|crab",
    }.items():
        if re.search(r"\b(?:" + pattern + r")\b", d["name"].lower()):
            extra.add(label)
    return sorted(set(d["allergens"]) | extra)
