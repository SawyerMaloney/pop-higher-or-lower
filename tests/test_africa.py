"""Africa game data layer: seed backfill, DAO lookups, service helpers."""

import json
from pathlib import Path

from app import dao, services
from app.seed import backfill_africa

COUNTRIES_JSON = Path(__file__).parent.parent / "countries.json"


def _seed_all_db(db_session):
    data = json.loads(COUNTRIES_JSON.read_text(encoding="utf-8"))
    for name, values in data.items():
        dao.add_country(
            db_session,
            name,
            values["population"],
            values["flag_file_path"],
            continent=values["continent"],
        )
    db_session.commit()


def test_backfill_africa_is_idempotent_and_seeds_hints(db_session):
    _seed_all_db(db_session)
    assert backfill_africa(db_session) == 54
    assert backfill_africa(db_session) == 0

    algeria = dao.get_country_by_name(db_session, "Algeria")
    assert algeria.area_km2 == 2381741
    hint = dao.get_africa_hint(db_session, algeria.id)
    assert hint is not None
    assert hint.region == "Northern Africa"
    assert hint.neighbors_a == ["Morocco", "Tunisia", "Libya"]
    assert hint.neighbors_b == ["Niger", "Mali", "Mauritania"]

    # Non-African countries stay untouched.
    france = dao.get_country_by_name(db_session, "France")
    assert france.area_km2 is None
    assert dao.get_africa_hint(db_session, france.id) is None


def test_dao_area_ordering(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    countries = dao.list_africa_countries_by_area(db_session)
    assert len(countries) == 54
    assert countries[0].name == "Algeria"
    assert countries[-1].name == "Seychelles"
    areas = [c.area_km2 for c in countries]
    assert areas == sorted(areas, reverse=True)
    assert len(dao.list_africa_hints(db_session)) == 54


def test_service_list_returns_all_hints_ranked(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    countries = services.list_africa_countries(db_session)
    assert len(countries) == 54
    assert [c.area_rank for c in countries] == list(range(1, 55))

    nigeria = countries[13]
    assert nigeria.name == "Nigeria"
    assert nigeria.area_rank == 14
    assert nigeria.area_km2 == 923768
    assert nigeria.region == "Western Africa"
    assert nigeria.geography == "Gulf of Guinea, Niger Delta"
    assert nigeria.neighbors_a == ["Benin", "Niger"]
    assert nigeria.neighbors_b == ["Chad", "Cameroon"]
    assert nigeria.nearest is None

    madagascar = services.get_africa_country_by_name(db_session, "madagascar")
    assert madagascar is not None
    assert madagascar.neighbors_a == []
    assert madagascar.neighbors_b == []
    assert madagascar.nearest == ["Mozambique"]

    morocco = services.get_africa_country_by_name(db_session, "Morocco")
    assert morocco is not None
    assert morocco.neighbors_a == ["Algeria"]
    assert morocco.neighbors_b == []


def test_service_rank_name_and_next_lookups(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    first = services.get_africa_country_by_rank(db_session, 1)
    assert first is not None and first.name == "Algeria"
    last = services.get_africa_country_by_rank(db_session, 54)
    assert last is not None and last.name == "Seychelles"
    assert services.get_africa_country_by_rank(db_session, 55) is None
    assert services.get_africa_country_by_rank(db_session, 0) is None

    by_name = services.get_africa_country_by_name(db_session, "  nIgErIa ")
    assert by_name is not None and by_name.name == "Nigeria"
    assert services.get_africa_country_by_name(db_session, "France") is None

    nxt = services.get_next_country(db_session, "Algeria")
    assert nxt is not None and nxt.name == "DR Congo"
    assert services.get_next_country(db_session, "Seychelles") is None
    assert services.get_next_country(db_session, "Atlantis") is None


def test_is_correct_next_guess(db_session):
    _seed_all_db(db_session)
    backfill_africa(db_session)

    assert services.is_correct_next_guess(db_session, "Algeria", "DR Congo") is True
    assert services.is_correct_next_guess(db_session, "Algeria", "dr congo") is True
    assert services.is_correct_next_guess(db_session, "Algeria", "Sudan") is False
    assert services.is_correct_next_guess(db_session, "Seychelles", "Seychelles") is False
    assert services.is_correct_next_guess(db_session, "France", "Algeria") is False
