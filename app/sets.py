"""Playable country sets (continent pools for free play).

A set slug is either "world" (the full dataset) or a continent slug
matching the `continent` values stored on countries. Daily mode does
not use sets.
"""

WORLD_SLUG = "world"

# slug -> display label, in picker order.
CONTINENTS: dict[str, str] = {
    "africa": "Africa",
    "asia": "Asia",
    "europe": "Europe",
    "north-america": "North America",
    "south-america": "South America",
    "oceania": "Oceania",
}


def normalize_set_slug(value: str | None) -> str:
    """Canonical slug for a user-supplied set; "world" when unset/world.

    Raises ValueError for unknown slugs (routers map that to 422).
    """
    if value is None:
        return WORLD_SLUG
    slug = value.strip().lower()
    if slug in ("", WORLD_SLUG):
        return WORLD_SLUG
    if slug in CONTINENTS:
        return slug
    raise ValueError(f"unknown set: {value!r}")


def set_label(slug: str) -> str:
    slug = normalize_set_slug(slug)
    return "World" if slug == WORLD_SLUG else CONTINENTS[slug]
