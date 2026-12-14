import math

from app import dao, services

SESSION = "difficulty-session"


def test_band_width_shrinks_to_floor():
    assert math.isinf(services.difficulty_band_width(0))
    widths = [services.difficulty_band_width(s) for s in range(0, 60)]
    assert all(b >= a for a, b in zip(widths[1:], widths))  # non-increasing... checked below
    for prev, cur in zip(widths, widths[1:]):
        assert cur <= prev
    assert services.difficulty_band_width(100) == services.DIFFICULTY_MIN_RATIO
    assert services.difficulty_band_width(5) > services.difficulty_band_width(10) > services.difficulty_band_width(20)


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


def test_draw_respects_band_when_pool_is_dense(db_session):
    # Anchor at 5M with a dense +/-12% neighbourhood plus far outliers.
    anchor = dao.add_country(db_session, "Anchor", 5_000_000, "flags/anchor.svg")
    for i, pop in enumerate(range(4_500_000, 5_600_001, 50_000)):
        if pop != 5_000_000:
            dao.add_country(db_session, f"Near{i}", pop, f"flags/near{i}.svg")
    dao.add_country(db_session, "FarLow", 10_000, "flags/farlow.svg")
    dao.add_country(db_session, "FarHigh", 900_000_000, "flags/farhigh.svg")
    db_session.commit()
    # streak 20 => floored width 0.12 => +/-12% around the anchor.
    result = services._draw_replacement(db_session, anchor, {anchor.id}, streak=20)
    assert result is not None
    assert result.id != anchor.id
    assert anchor.population / 1.12 <= result.population <= anchor.population * 1.12 + 1


def test_draw_widens_in_sparse_tail(db_session):
    countries = _seed_dense(db_session, n=40)
    anchor = max(countries, key=lambda c: c.population)
    # Only a couple of countries sit within +/-12% of the maximum; the band
    # must widen instead of failing or looping forever.
    result = services._draw_replacement(db_session, anchor, {anchor.id}, streak=20)
    assert result is not None
    assert result.id != anchor.id


def test_late_streak_draws_stay_inside_floor_band(db_session):
    # Dense cluster around 5M (1% steps): many neighbours inside +/-12%,
    # so the minimum-pool probe passes and no widening is triggered.
    anchor = dao.add_country(db_session, "Anchor", 5_000_000, "flags/anchor.svg")
    for i, pop in enumerate(range(4_000_000, 6_100_001, 50_000)):
        if pop != 5_000_000:
            dao.add_country(db_session, f"Near{i}", pop, f"flags/near{i}.svg")
    dao.add_country(db_session, "FarLow", 10_000, "flags/farlow.svg")
    dao.add_country(db_session, "FarHigh", 900_000_000, "flags/farhigh.svg")
    db_session.commit()
    for _ in range(30):
        result = services._draw_replacement(db_session, anchor, {anchor.id}, streak=25)
        assert result is not None and result.id != anchor.id
        assert anchor.population / 1.12 <= result.population <= anchor.population * 1.12 + 1


def test_chained_session_completes_under_difficulty_and_cooldown(db_session):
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
