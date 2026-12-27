"""Twiggy's shared transactional commerce tools."""

import hashlib
import json
import math
import os
import secrets
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field, field_validator

import storage
from allergies import labelled
from policy import Limits


def load(name):
    return json.loads((Path(__file__).parent / "data" / f"{name}.json").read_text())


cities = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.076, 72.8777),
    "Chennai": (13.0827, 80.2707),
    "Hyderabad": (17.385, 78.4867),
    "Pune": (18.5204, 73.8567),
    "Delhi": (28.6139, 77.209),
}
restaurants = {
    r["id"]: {k: v for k, v in r.items() if k != "description"}
    for r in load("restaurants")
}
dishes = {d["id"]: d for d in load("dishes")}
menus = {r: [] for r in restaurants}
for d in dishes.values():
    d["allergens"] = labelled(d)
    menus[d["restaurant_id"]].append(d)


def norm(s):
    s = s.strip().lower().replace(" ", "_").replace("-", "_").removesuffix("s")
    return {
        "milk": "dairy",
        "groundnut": "peanut",
        "soya": "soy",
        "treenut": "tree_nut",
    }.get(s, s)


class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = "Bengaluru"
    budget: int = Field(500, gt=0, le=100000)
    address: str = Field("City centre", max_length=200, min_length=1)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("city")
    @classmethod
    def city_name(cls, v):
        v = v.strip().title().replace("Bangalore", "Bengaluru")
        if v not in cities:
            raise ValueError("Unsupported city")
        return v

    @field_validator("allergens")
    @classmethod
    def supported(cls, v):
        a = set(map(norm, v))
        if "nut" in a:
            a.update(["tree_nut", "peanut"])
            a.remove("nut")
        if a - {"tree_nut", "soy", "egg", "peanut", "gluten", "dairy", "shellfish"}:
            raise ValueError("Unsupported allergen")
        return sorted(a)


uid = ContextVar("uid")
dbpath = os.getenv("DB_PATH", "twiggy.db")


def db():
    return storage.transaction(dbpath, uid.get(None))


storage.initialize(dbpath)


def active_limits(c):
    return Limits.model_validate_json(current(c)["limits"])


def digest(t):
    return hashlib.sha256(t.encode()).hexdigest()


def current(c):
    return c.execute("SELECT * FROM users WHERE id=?", (uid.get(),)).fetchone()


def profile(c):
    return Profile.model_validate_json(current(c)["profile"])


def allowed(d, p):
    return (
        (
            p.diet == "nonveg"
            or d["veg_type"] == "veg"
            or (p.diet == "eggetarian" and d["veg_type"] == "egg")
        )
        and (p.diet != "jain" or d["jain_friendly"])
        and not set(p.allergens).intersection(d["allergens"])
    )


def travel(r, p):
    lat, lng = cities[p.city]
    if p.lat is not None and p.lng is not None:
        lat, lng = p.lat, p.lng
    km = 111.2 * math.hypot(
        lat - r["lat"], (lng - r["lng"]) * math.cos(math.radians(lat))
    )
    return math.ceil(km * 2.5)


def menu(r, p, safety):
    t = travel(r, p)
    return [
        dict(d, eta_minutes=t + d["prep_minutes"])
        for d in menus[r["id"]]
        if not safety.blocked
        and allowed(d, p)
        and d["price"] <= min(p.budget, safety.budget)
        and t + d["prep_minutes"] <= safety.minutes
    ]


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    price: int
    rating: float
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    spice_level: int
    prep_minutes: int
    eta_minutes: int


class Restaurant(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int
    min_price: int
    matches: list[Dish] | None = None


class Search(BaseModel):
    restaurants: list[Restaurant]


class Menu(BaseModel):
    restaurant_id: str
    is_open: bool
    dishes: list[Dish]


class Line(Dish):
    restaurant_name: str = ""
    quantity: int


class Cart(BaseModel):
    exclusions: list[str] = Field(default_factory=list)
    blocked: bool = False
    blocked_reason: str = ""
    max_minutes: int | None = None
    has_custom_limits: bool = False
    items: list[Line]
    total: int
    budget: int
    eta_minutes: int


class Preview(Cart):
    confirmation_id: str
    expires_in: int
    requires_second_confirmation: bool


class Order(Cart):
    order_id: str
    status: str


hosts = os.getenv(
    "ALLOWED_HOSTS", "localhost:*,127.0.0.1:*,localhost,127.0.0.1,testserver"
).split(",")
for env_name in ("RAILWAY_PUBLIC_DOMAIN", "RENDER_EXTERNAL_HOSTNAME"):
    if os.getenv(env_name):
        hosts.append(os.environ[env_name])
mcp = FastMCP(
    "Twiggy",
    stateless_http=True,
    json_response=True,
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=["http://localhost:*", "http://127.0.0.1:*"]
        + ["https://" + h for h in hosts],
    ),
)


def effective_profile():
    """Combine the account profile and conversation diet for both read tools."""
    with db() as c:
        p = profile(c)
        safety = active_limits(c)
        p.allergens = sorted(set(p.allergens) | safety.avoid)
        if safety.jain:
            p.diet = "jain"
        elif safety.veg and p.diet != "jain":
            p.diet = "veg"
        elif safety.eggetarian and p.diet == "nonveg":
            p.diet = "eggetarian"
        return p, safety


@mcp.tool()
def search_restaurants(
    cuisine: str = "",
    veg: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    query: str = "",
    city: str = "",
    include_matches: bool = False,
) -> Search:
    """Open restaurants in your delivery city. ETA and price reflect matching eligible dishes."""
    p, safety = effective_profile()
    out = []
    for r in restaurants.values():
        if (
            not r["is_open"]
            or r["city"] != p.city
            or (city and city.lower() != p.city.lower())
            or cuisine.lower() not in r["cuisine"].lower()
            or r["rating"] < min_rating
        ):
            continue
        ds = [
            d
            for d in menu(r, p, safety)
            if (not veg or d["veg_type"] == "veg")
            and (max_price is None or d["price"] <= max_price)
            and (max_eta is None or d["eta_minutes"] <= max_eta)
            and query.lower()
            in (r["name"] + " " + d["name"] + " " + r["cuisine"]).lower()
        ]
        if ds:
            out.append(
                Restaurant(
                    **r,
                    matches=ds if include_matches else None,
                    eta_minutes=min(d["eta_minutes"] for d in ds),
                    min_price=min(d["price"] for d in ds),
                )
            )
    return Search(restaurants=sorted(out, key=lambda r: -r.rating))


@mcp.tool()
def get_menu(restaurant_id: str) -> Menu:
    """List diet and allergy filtered dishes, including ETA."""
    p, safety = effective_profile()
    r = restaurants.get(restaurant_id)
    if not r or r["city"] != p.city:
        raise ValueError("Outside service area or unknown restaurant")
    return Menu(
        restaurant_id=restaurant_id, is_open=r["is_open"], dishes=menu(r, p, safety)
    )


def safety_only(limits):
    return Limits(
        avoid=limits.avoid,
        eggetarian=limits.eggetarian,
        veg=limits.veg,
        jain=limits.jain,
        blocked=limits.blocked,
    )


def apply_restrictions(extra, *, reset_bounds=False):
    """Persist safety even on empty carts, invalidate prior consent and remove conflicts atomically."""
    with db() as c:
        u = current(c)
        before = active_limits(c)
        after = safety_only(before) if reset_bounds else before.merge(extra)
        p = profile(c)
        cart = json.loads(u["cart"])
        removed = []
        for key in list(cart):
            try:
                summary({key: cart[key]}, p, after, allow_over_limit=True)
            except ValueError:
                removed.append(dishes[key]["name"])
                del cart[key]
        if after != before or removed:
            c.execute(
                "UPDATE users SET limits=?,cart=?,confirmation=NULL,waiting=0 WHERE id=?",
                (after.model_dump_json(), json.dumps(cart), uid.get()),
            )
        return after, removed


def summary(cart, p, limits, *, allow_over_limit=False):
    lines = []
    for key, n in cart.items():
        d = dishes.get(key)
        if not d or not allowed(d, p):
            raise ValueError("Dish unavailable or conflicts with diet or allergens")
        r = restaurants[d["restaurant_id"]]
        if not r["is_open"] or r["city"] != p.city:
            raise ValueError("Closed or outside service area")
        lines.append(
            Line(
                **d,
                restaurant_name=r["name"],
                quantity=n,
                eta_minutes=travel(r, p) + d["prep_minutes"],
            )
        )
    for line in lines:
        limits.validate_line(line)
    if len({d.restaurant_id for d in lines}) > 1:
        raise ValueError("Use one restaurant per cart")
    total = sum(d.price * d.quantity for d in lines)
    budget = min(p.budget, limits.budget)
    eta = max((d.eta_minutes for d in lines), default=0)
    reason = ""
    if limits.blocked:
        reason = "Unverified restriction. Review preferences before ordering."
    elif total > budget:
        reason = f"₹{total} exceeds your ₹{budget} cart budget."
    elif eta > limits.minutes:
        reason = f"{eta} min exceeds your {limits.minutes} min delivery limit."
    if reason and not allow_over_limit:
        raise ValueError(reason)
    return Cart(
        items=lines,
        exclusions=sorted(set(p.allergens) | limits.avoid),
        blocked=bool(reason),
        blocked_reason=reason,
        has_custom_limits=limits.budget < p.budget or limits.minutes < 999,
        max_minutes=limits.minutes if limits.minutes < 999 else None,
        total=total,
        budget=budget,
        eta_minutes=eta,
    )


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = Field(1, ge=0, le=100),
    mode: Literal["add", "set"] = "add",
    replace_dish_id: str | None = None,
    constraints: Limits | None = None,
) -> Cart:
    """Add or set quantity (set zero to remove). Optional atomic swap using replace_dish_id."""
    with db() as c:
        cart = json.loads(current(c)["cart"])
        reducing = (
            not replace_dish_id and mode == "set" and quantity < cart.get(dish_id, 0)
        )
        if replace_dish_id:
            if replace_dish_id not in cart:
                raise ValueError("Missing original dish")
            del cart[replace_dish_id]
        if not quantity and (mode != "set" or dish_id not in cart):
            raise ValueError("Choose an existing item to remove")
        n = quantity + (cart.get(dish_id, 0) if mode == "add" else 0)
        if n > 100:
            raise ValueError("Quantity too large")
        if n:
            cart[dish_id] = n
        else:
            del cart[dish_id]
        limits = (
            active_limits(c).merge(constraints or Limits())
            if cart
            else safety_only(active_limits(c))
        )
        result = summary(cart, profile(c), limits, allow_over_limit=reducing)
        c.execute(
            "UPDATE users SET cart=?,limits=?,confirmation=NULL,waiting=0 WHERE id=?",
            (json.dumps(cart), limits.model_dump_json(), uid.get()),
        )
        return result


@mcp.tool()
def view_cart() -> Cart:
    """Read your current cart."""
    with db() as c:
        return summary(
            json.loads(current(c)["cart"]),
            profile(c),
            active_limits(c),
            allow_over_limit=True,
        )


@mcp.tool()
def preview_order() -> Preview:
    """Show the total to the user and obtain approval before placement. Above ₹2000 ask twice."""
    with db() as c:
        cart = summary(json.loads(current(c)["cart"]), profile(c), active_limits(c))
        if not cart.items:
            raise ValueError("Empty cart")
        key = secrets.token_urlsafe(24)
        c.execute(
            "UPDATE users SET confirmation=?,expiry=?,waiting=0 WHERE id=?",
            (key, time.time() + 300, uid.get()),
        )
        return Preview(
            **cart.model_dump(),
            confirmation_id=key,
            expires_in=300,
            requires_second_confirmation=cart.total > 2000,
        )


stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def status(row):
    return (
        "CANCELLED"
        if row["cancelled"]
        else stages[min(4, max(0, int((time.time() - row["created"]) // 15)))]
    )


@mcp.tool()
def place_order(confirmation_id: str, confirm_high_value: bool = False) -> Order:
    """Only after explicit approval. For totals above ₹2000 retry after a second approval with confirm_high_value."""
    with db() as c:
        u = current(c)
        if (
            not u["confirmation"]
            or u["confirmation"] != confirmation_id
            or u["expiry"] <= time.time()
        ):
            raise ValueError("Invalid or expired confirmation. Preview again.")
        cart = summary(json.loads(u["cart"]), profile(c), active_limits(c))
        if not cart.items:
            raise ValueError("Empty cart")
        if cart.total > 2000 and not (u["waiting"] and confirm_high_value):
            c.execute("UPDATE users SET waiting=1 WHERE id=?", (uid.get(),))
        else:
            key = secrets.token_hex(10)
            c.execute(
                "INSERT INTO orders VALUES(?,?,?,?,0)",
                (key, uid.get(), time.time(), cart.model_dump_json()),
            )
            c.execute(
                "UPDATE users SET cart='{}',limits=?,confirmation=NULL,waiting=0 WHERE id=?",
                (safety_only(active_limits(c)).model_dump_json(), uid.get()),
            )
            return Order(**cart.model_dump(), order_id=key, status="PLACED")
    raise ValueError("Second approval required above ₹2000. Ask the user again.")


def reorder(key):
    """Restore a delivered receipt atomically, using today's catalogue and limits."""
    with db() as c:
        row = find_order(c, key)
        if status(row) != "DELIVERED":
            raise ValueError("Only delivered orders can be repeated.")
        if json.loads(current(c)["cart"]):
            raise ValueError("Your cart already has items. Finish or empty it first.")
        cart = {i["id"]: i["quantity"] for i in json.loads(row["receipt"])["items"]}
        result = summary(cart, profile(c), active_limits(c))
        c.execute(
            "UPDATE users SET cart=?,confirmation=NULL,waiting=0 WHERE id=?",
            (json.dumps(cart), uid.get()),
        )
        return result


def find_order(c, key):
    row = c.execute(
        "SELECT * FROM orders WHERE id=? AND owner=?", (key, uid.get())
    ).fetchone()
    if not row:
        raise ValueError("Order not found")
    return row


@mcp.tool()
def track_order(order_id: str) -> Order:
    """Simulated order progress, one stage every 15 seconds."""
    with db() as c:
        row = find_order(c, order_id)
        return Order(
            **json.loads(row["receipt"]), order_id=order_id, status=status(row)
        )


@mcp.tool()
def cancel_order(order_id: str) -> Order:
    """Cancel before preparation begins."""
    with db() as c:
        row = find_order(c, order_id)
        if status(row) not in stages[:2]:
            raise ValueError("Cancellation window closed")
        c.execute("UPDATE orders SET cancelled=1 WHERE id=?", (order_id,))
        return Order(
            **json.loads(row["receipt"]), order_id=order_id, status="CANCELLED"
        )
