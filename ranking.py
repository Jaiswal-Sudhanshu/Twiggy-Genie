"""Catalogue-trained inverse document frequencies for ranking and alternative retrieval."""

import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from commerce import dishes, restaurants


def tokens(text):
    return set(re.findall("[a-z]+", text.lower()))


def features(d):
    return tokens(d["name"] + " " + restaurants[d["restaurant_id"]]["cuisine"])


documents = {key: features(d) for key, d in dishes.items()}
frequency = Counter(t for terms in documents.values() for t in terms)
idf = {t: math.log((len(documents) + 1) / (n + 1)) + 1 for t, n in frequency.items()}
vocabulary = set().union(*(tokens(d["name"].split("(")[0]) for d in dishes.values()))


def rank(d, query):
    hour = datetime.now(timezone(timedelta(hours=5, minutes=30))).hour
    meal = (
        "idli dosa upma"
        if 5 <= hour < 11
        else "chaat roll pav"
        if 15 <= hour < 18
        else "rice thali biryani rogan"
    )
    words = tokens(query)
    if "light" in words:
        words.update(["salad", "sprouts", "healthy"])
    if words.intersection({"sweet", "dessert", "meetha"}):
        words.add("desserts")
    doc = documents[d["id"]]

    def length(v):
        return math.sqrt(sum(idf.get(t, 0) ** 2 for t in v)) or 1

    similarity = sum(idf[t] ** 2 for t in words & doc) / (length(words) * length(doc))
    return (
        2 * similarity
        + 0.15 * bool(tokens(meal) & doc)
        + d["rating"]
        - 0.01 * d["eta_minutes"]
        - 0.0005 * d["price"]
    )
