"""Интеграционные тесты DBManager на реальной PostgreSQL.

Запуск: задайте переменные TEST_DB_* и выполните `pytest -m integration`.
ВНИМАНИЕ: фикстура удаляет таблицы countries и aeroplanes в тестовой базе,
поэтому используйте отдельную базу (например opensky_test), а не рабочую.
Если база недоступна, тесты пропускаются.
"""

import os

import psycopg2
import pytest

from src.db_manager import DBManager
from src.loader import run_load
from tests.fakes import (
    StubNominatim,
    StubOpenSky,
    bbox_of,
    make_aircraft,
    make_country,
)

pytestmark = pytest.mark.integration


def _test_db_params() -> dict:
    return {
        "host": os.getenv("TEST_DB_HOST", "localhost"),
        "port": int(os.getenv("TEST_DB_PORT", "5432")),
        "dbname": os.getenv("TEST_DB_NAME", "opensky_test"),
        "user": os.getenv("TEST_DB_USER", "postgres"),
        "password": os.getenv("TEST_DB_PASSWORD", ""),
    }


@pytest.fixture
def db():
    manager = DBManager(_test_db_params())
    try:
        _ = manager.connection
    except psycopg2.OperationalError as exc:
        pytest.skip(f"PostgreSQL недоступен: {exc}")

    with manager.connection as conn, conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS aeroplanes, countries CASCADE")
    manager.create_schema()
    yield manager
    manager.close()


def test_create_schema_is_idempotent(db):
    db.create_schema()  # повторный вызов не должен падать

    assert db.get_all_aeroplanes() == []


def test_save_country_twice_updates_the_same_row(db):
    first_id = db.save_country(make_country("Germany", "DE", bbox=(47.0, 55.0, 5.0, 15.0)))
    second_id = db.save_country(make_country("Germany", "DE", bbox=(47.2, 55.1, 5.9, 15.0)))

    assert first_id == second_id
    assert db.get_countries_and_aeroplanes_count() == [
        {"country": "Germany", "aeroplanes_count": 0}
    ]


def test_count_includes_countries_without_aircraft(db):
    germany_id = db.save_country(make_country("Germany", "DE"))
    db.save_country(make_country("Poland", "PL"))
    db.replace_aeroplanes([
        (make_aircraft("3c6444", "DLH9AB"), germany_id),
        (make_aircraft("3c6445", None), germany_id),
    ])

    counts = {row["country"]: row["aeroplanes_count"] for row in db.get_countries_and_aeroplanes_count()}

    assert counts == {"Germany": 2, "Poland": 0}


def test_replace_aeroplanes_overwrites_previous_snapshot(db):
    germany_id = db.save_country(make_country())
    db.replace_aeroplanes([(make_aircraft("aaaaaa", "OLD1"), germany_id)])

    db.replace_aeroplanes([(make_aircraft("bbbbbb", "NEW1"), germany_id)])

    assert [row["icao24"] for row in db.get_all_aeroplanes()] == ["bbbbbb"]


def test_average_speed_and_faster_than_average(db):
    germany_id = db.save_country(make_country())
    db.replace_aeroplanes([
        (make_aircraft("a00001", "AAA1", velocity=100.0), germany_id),
        (make_aircraft("a00002", "AAA2", velocity=200.0), germany_id),
        (make_aircraft("a00003", "AAA3", velocity=300.0), germany_id),
        (make_aircraft("a00004", "AAA4", velocity=None), germany_id),  # без скорости не учитываем
    ])

    assert db.get_avg_speed() == 200.0
    assert [row["icao24"] for row in db.get_aeroplanes_with_higher_speed()] == ["a00003"]


def test_average_speed_is_none_without_data(db):
    assert db.get_avg_speed() is None


def test_keyword_search_is_case_insensitive_substring(db):
    germany_id = db.save_country(make_country())
    db.replace_aeroplanes([
        (make_aircraft("a00001", "ACA123"), germany_id),
        (make_aircraft("a00002", "aca45"), germany_id),
        (make_aircraft("a00003", "DLH9AB"), germany_id),
    ])

    callsigns = [row["callsign"] for row in db.get_aeroplanes_with_keyword("ACA")]

    assert sorted(callsigns) == ["ACA123", "aca45"]


def test_keyword_wildcards_are_matched_literally(db):
    germany_id = db.save_country(make_country())
    db.replace_aeroplanes([
        (make_aircraft("a00001", "A_C2"), germany_id),
        (make_aircraft("a00002", "AXC3"), germany_id),
    ])

    callsigns = [row["callsign"] for row in db.get_aeroplanes_with_keyword("A_C")]

    assert callsigns == ["A_C2"]


def test_run_load_end_to_end(db):
    germany = make_country("Germany", "DE", bbox=(47.0, 55.0, 5.0, 15.0))
    poland = make_country("Poland", "PL", bbox=(49.0, 55.0, 14.0, 24.0))
    nominatim = StubNominatim({"Germany": germany, "Poland": poland})
    opensky = StubOpenSky({
        bbox_of(germany): [
            make_aircraft("a00001", "DLH1"),
            make_aircraft("a00002", "SHARED"),
        ],
        bbox_of(poland): [
            make_aircraft("a00002", "SHARED"),  # дубль из соседней страны
            make_aircraft("a00003", "LOT7"),
            make_aircraft("a00004", "TAXI", on_ground=True),  # на земле — не сохраняем
        ],
    })

    report = run_load(["Germany", "Poland"], nominatim, opensky, db)

    assert report.aeroplanes_saved == 3
    assert db.get_countries_and_aeroplanes_count() == [
        {"country": "Germany", "aeroplanes_count": 2},
        {"country": "Poland", "aeroplanes_count": 1},
    ]
    assert {row["icao24"]: row["country"] for row in db.get_all_aeroplanes()} == {
        "a00001": "Germany",
        "a00002": "Germany",
        "a00003": "Poland",
    }
