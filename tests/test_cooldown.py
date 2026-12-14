from app import dao, services

SESSION = "cooldown-session"


def _seed_many(db_session, n=25):
    """Countries C0..C{n-1} with strictly increasing populations."""
    countries = [
        dao.add_country(db_session, f"C{i}", 1_000 * (i + 1), f"flags/c{i}.svg")
        for i in range(n)
    ]
    db_session.commit()
    return countries


def test_replacement_excludes_recently_departed(db_session):
    countries = _seed_many(db_session, n=25)
    by_name = {c.name: c for c in countries}
    low, high = by_name["C0"], by_name["C24"]

    # Pretend the last 20 departed countries in this session were C1..C20
    # (logged as historical guess_made events), leaving C21..C23 eligible
    # besides the current pair.
    departed = [by_name[f"C{i}"] for i in range(1, 21)]
    for c in departed:
        dao.add_event(
            db_session,
            "guess_made",
            session_id=SESSION,
            details={"replaced_country_id": c.id, "correct": True},
        )
    db_session.commit()

    result = services.make_guess(
        db_session, high.id, low.id, session_id=SESSION, streak_before=20
    )
    assert result.correct is True
    assert result.replacement is not None
    assert result.replacement.id not in {c.id for c in departed}
    assert result.replacement.id not in {low.id, high.id}


def test_cooldown_falls_back_when_pool_would_be_empty(db_session):
    countries = _seed_many(db_session, n=4)
    by_name = {c.name: c for c in countries}
    # Departed history covers every non-pair country: C1, C2 already left.
    for name in ("C1", "C2"):
        dao.add_event(
            db_session,
            "guess_made",
            session_id=SESSION,
            details={"replaced_country_id": by_name[name].id, "correct": True},
        )
    db_session.commit()

    result = services.make_guess(
        db_session, by_name["C3"].id, by_name["C0"].id, session_id=SESSION
    )
    # Still returns a replacement (from the un-cooldowned pool).
    assert result.correct is True
    assert result.replacement is not None
    assert result.replacement.id in {by_name["C1"].id, by_name["C2"].id}


def test_chained_guesses_never_resurrect_immediately(db_session):
    countries = _seed_many(db_session, n=30)
    by_pop = sorted(countries, key=lambda c: c.population)
    pair = [by_pop[0], by_pop[1]]
    ages = [0, 0]
    seen_departed = []

    for _ in range(15):
        # Guess correctly: pick the higher-population slot.
        pick = 0 if pair[0].population >= pair[1].population else 1
        result = services.make_guess(
            db_session,
            pair[pick].id,
            pair[1 - pick].id,
            selected_rounds_on_screen=ages[pick],
            other_rounds_on_screen=ages[1 - pick],
            session_id=SESSION,
        )
        assert result.correct is True
        assert result.replacement is not None
        assert result.replacement.id not in {c.id for c in seen_departed[-20:]}
        ages = [a + 1 for a in ages]
        if ages[0] > ages[1]:
            replaced_idx = 0
        elif ages[1] > ages[0]:
            replaced_idx = 1
        else:
            replaced_idx = 1 - pick  # tie: the loser (unpicked slot) goes
        assert result.replaced_country_id == pair[replaced_idx].id
        seen_departed.append(pair[replaced_idx])
        pair[replaced_idx] = result.replacement
        ages[replaced_idx] = 0
