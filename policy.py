"""Constraints can only tighten within a cart. An empty cart starts a new intent."""

from pydantic import BaseModel, Field


class Limits(BaseModel):
    budget: int = Field(default=100000, ge=0, le=100000)
    minutes: int = Field(default=999, ge=0)
    avoid: frozenset[str] = frozenset()
    eggetarian: bool = False
    veg: bool = False
    jain: bool = False
    blocked: bool = False

    def merge(self, other):
        return Limits(
            budget=min(self.budget, other.budget),
            minutes=min(self.minutes, other.minutes),
            avoid=self.avoid | other.avoid,
            eggetarian=self.eggetarian or other.eggetarian,
            veg=self.veg or other.veg,
            jain=self.jain or other.jain,
            blocked=self.blocked or other.blocked,
        )

    def validate_line(self, d):
        if self.blocked:
            raise ValueError(
                "Unverified restriction. Review preferences before ordering."
            )
        if self.avoid.intersection(d.allergens):
            raise ValueError(
                "Conflicts with an allergen excluded in this conversation."
            )
        if (
            (self.veg or self.jain)
            and d.veg_type != "veg"
            or self.jain
            and not d.jain_friendly
        ):
            raise ValueError("Conflicts with the requested diet.")
        if self.eggetarian and d.veg_type not in ("veg", "egg"):
            raise ValueError("Conflicts with the requested eggetarian diet.")
