"""Problems found while loading, building or checking a game."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Issue:
    level: str  # error | warning | info
    message: str
    component: str | None = None
    card: str | None = None

    def __str__(self) -> str:
        where = "/".join(x for x in (self.component, self.card) if x)
        return f"{self.level.upper():7} {where + ': ' if where else ''}{self.message}"

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}
