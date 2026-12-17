"""Flat-random replacement draws (no difficulty band) + session cooldown."""

from app import dao, services

SESSION = "flat-session"


def _seed_dense(db_session, n=60):
    """Log-spaced populations 1k..~700M, ratio step ~1.25 then denser."""
    import math as _math

    lo, hi = _math.log(1_000), _math.log(700_000_000)
    countries = []
    for i in range(n):
        pop = int(_math.exp(lo + (hi - lo) * i / (n - 1)))
        countries.append(dao.add_country(db_session, f"D{i}", pop, f"flags/d{i}.svg"))
    db_session.commit()
    return countries


def test_flat_draw_can_land_far_from_anchor_scale(db_session):
    anchor = dao.add_country(db_session, "Anchor", 5_000_000, "flags/anchor.svg")
    near = dao.add_country(db_session, "Near", 5_100_000, "flags/near.svg")
    far = dao.add_country(db_session, "FarHigh", 900_000_000, "flags/farhigh.svg")
    db_session.commit()

    seen = set()
    for _ in range(40):
        result = services._draw_replacement(db_session, {anchor.id})
        assert result is not None
        assert result.id != anchor.id
        seen.add(result.id)
    # Flat draws move across population scales instead of orbiting the anchor.
    assert far.id in seen
    assert near.id in seen


def test_flat_draw_respects_continent_and_id_pools(db_session):
    for name, pop, continent in [
        ("A1", 1_000_000, "asia"),
        ("A2", 2_000_000, "asia"),
        ("E1", 3_000_000, "africa"),
        ("E2", 4_000_000, "africa"),
        ("E3", 5_000_000, "africa"),
    ]:
        dao.add_country(db_session, name, pop, f"flags/{name.lower()}.svg", continent=continent)
    db_session.commit()

    for _ in range(20):
        result = services._draw_replacement(db_session, set(), continent="africa")
        assert result is not None and result.continent == "africa"

    e1 = dao.get_country_by_name(db_session, "E1")
    e3 = dao.get_country_by_name(db_session, "E3")
    for _ in range(20):
        result = services._draw_replacement(
            db_session, set(), country_ids=[e1.id, e3.id]
        )
        assert result is not None and result.id in {e1.id, e3.id}


def test_chained_session_completes_under_cooldown(db_session):
    countries = _seed_dense(db_session, n=207)
    by_pop = sorted(countries, key=lambda c: c.population)
    pair = [by_pop[10], by_pop[60]]
    ages = [0, 0]
    departed = []
    for streak_before in range(25):
        pick = 0 if pair[0].population >= pair[1].population else 1
        result = services.make_guess(
            db_session,
            pair[pick].id,
            pair[1 - pick].id,
            selected_rounds_on_screen=ages[pick],
            other_rounds_on_screen=ages[1 - pick],
            session_id=SESSION,
            streak_before=streak_before,
        )
        assert result.correct is True
        assert result.replacement is not None
        assert result.replacement.id not in {c.id for c in departed[-20:]}
        ages = [a + 1 for a in ages]
        if ages[0] > ages[1]:
            replaced_idx = 0
        elif ages[1] > ages[0]:
            replaced_idx = 1
        else:
            replaced_idx = 1 - pick
        departed.append(pair[replaced_idx])
        pair[replaced_idx] = result.replacement
        ages[replaced_idx] = 0
