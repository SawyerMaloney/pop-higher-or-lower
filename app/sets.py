"""Playable country sets (continent pools for free play).

A set slug is either "world" (the full dataset) or a continent slug
matching the `continent` values stored on countries. Daily mode does
not use sets.
"""

WORLD_SLUG = "world"

# Pseudo-set of countries from a visitor's missed pairs (both sides),
# minus any since answered correctly. Derived per visitor from guess
# events; scores are tagged "missed" so they land on no leaderboard.
# Only offered in the picker once the pool reaches MISSED_MIN_COUNTRIES
# so the draw has a decent rotation.
MISSED_SLUG = "missed"
MISSED_LABEL = "Second Looks"
MISSED_MIN_COUNTRIES = 10

# slug -> display label, in picker order.
CONTINENTS: dict[str, str] = {
    "africa": "Africa",
    "asia": "Asia",
    "europe": "Europe",
    "north-america": "North America",
    "south-america": "South America",
    "oceania": "Oceania",
}


def normalize_set_slug(value: str | None, *, allow_missed: bool = False) -> str:
    """Canonical slug for a user-supplied set; "world" when unset/world.

    `allow_missed` is for game/score paths only: leaderboards reject the
    missed slug (that set deliberately has no board).

    Raises ValueError for unknown slugs (routers map that to 422).
    """
    if value is None:
        return WORLD_SLUG
    slug = value.strip().lower()
    if slug in ("", WORLD_SLUG):
        return WORLD_SLUG
    if slug == MISSED_SLUG and allow_missed:
        return MISSED_SLUG
    if slug in CONTINENTS:
        return slug
    raise ValueError(f"unknown set: {value!r}")


def set_label(slug: str) -> str:
    if slug and slug.strip().lower() == MISSED_SLUG:
        return MISSED_LABEL
    slug = normalize_set_slug(slug)
    return "World" if slug == WORLD_SLUG else CONTINENTS[slug]
