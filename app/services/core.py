"""Shared primitives for the free-play and daily engines: the Eastern
timezone and pair resolution against DB populations."""

import math
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import dao
from app.models import Country, Event, Player, Score
from app.sets import CONTINENTS, WORLD_SLUG, normalize_set_slug

EASTERN = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class ResolvedPair:
    """A validated pair with the guess resolved against DB populations."""

    selected: Country
    other: Country

    @property
    def correct(self) -> bool:
        return self.selected.population >= self.other.population


def resolve_pair(db: Session, selected_id: int, other_id: int) -> ResolvedPair:
    """Load and validate a guessed pair (shared by free play and daily)."""
    if selected_id == other_id:
        raise ValueError("selected and other countries must differ")
    selected = dao.get_country(db, selected_id)
    if selected is None:
        raise LookupError(f"country {selected_id} not found")
    other = dao.get_country(db, other_id)
    if other is None:
        raise LookupError(f"country {other_id} not found")
    return ResolvedPair(selected=selected, other=other)


