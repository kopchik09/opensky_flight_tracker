from decimal import Decimal

import pytest

from src.db_manager import SCHEMA_PATH, DBManager, build_keyword_pattern
from tests.fakes import FakeConnection, FakeCursor, make_aircraft


def make_db(cursor: FakeCursor, seen_params: dict | None = None) -> DBManager:
    def connect(**kwargs):
        if seen_params is not None:
            seen_params.update(kwargs)
        return FakeConnection(cursor)

    return DBManager({"dbname": "test_db"}, connect=connect)


def test_connection_params_are_passed_to_connect():
    seen: dict = {}
    db = make_db(FakeCursor(), seen)

    _ = db.connection

    assert seen == {"dbname": "test_db"}


def test_countries_count_maps_columns_to_dicts():
    cursor = FakeCursor(
        rows=[("Germany", 3), ("Poland", 0)],
        description=[("country",), ("aeroplanes_count",)],
    )

    assert make_db(cursor).get_countries_and_aeroplanes_count() == [
        {"country": "Germany", "aeroplanes_count": 3},
        {"country": "Poland", "aeroplanes_count": 0},
    ]


def test_decimal_values_become_floats():
    cursor = FakeCursor(
        rows=[("3c6444", Decimal("245.30"))],
        description=[("icao24",), ("velocity_ms",)],
    )

    assert make_db(cursor).get_all_aeroplanes() == [{"icao24": "3c6444", "velocity_ms": 245.3}]


def test_avg_speed_is_rounded_to_two_decimals():
    cursor = FakeCursor(rows=[(Decimal("203.456789"),)])

    assert make_db(cursor).get_avg_speed() == 203.46


def test_avg_speed_is_none_without_data():
    cursor = FakeCursor(rows=[(None,)])

    assert make_db(cursor).get_avg_speed() is None


@pytest.mark.parametrize(
    "keyword, expected",
    [
        ("ACA", "%ACA%"),
        ("  dlh ", "%dlh%"),
        ("A_B%", "%A\\_B\\%%"),
    ],
)
def test_keyword_pattern(keyword, expected):
    assert build_keyword_pattern(keyword) == expected


def test_empty_keyword_is_rejected():
    with pytest.raises(ValueError):
        build_keyword_pattern("   ")


def test_keyword_search_passes_pattern_to_query():
    cursor = FakeCursor()

    make_db(cursor).get_aeroplanes_with_keyword("ACA")

    sql, params = cursor.executed[-1]
    assert "ILIKE" in sql
    assert params == ("%ACA%",)


def test_replace_aeroplanes_clears_table_then_inserts(monkeypatch):
    inserted: list = []
    monkeypatch.setattr(
        "src.db_manager.execute_values",
        lambda cur, sql, rows, page_size=None: inserted.append(rows),
    )
    cursor = FakeCursor()
    db = make_db(cursor)

    count = db.replace_aeroplanes([(make_aircraft("3c6444", "DLH9AB", velocity=245.3), 2)])

    assert count == 1
    assert cursor.executed[0][0] == "DELETE FROM aeroplanes"
    row = inserted[0][0]
    assert row[0] == "3c6444"
    assert row[3] == 2  # country_id
    assert row[7] == 245.3  # velocity_ms


def test_replace_with_empty_snapshot_only_clears_table(monkeypatch):
    calls: list = []
    monkeypatch.setattr(
        "src.db_manager.execute_values",
        lambda *args, **kwargs: calls.append(args),
    )
    cursor = FakeCursor()

    assert make_db(cursor).replace_aeroplanes([]) == 0
    assert cursor.executed[0][0] == "DELETE FROM aeroplanes"
    assert calls == []


def test_create_schema_executes_file_contents(tmp_path):
    schema = tmp_path / "schema.sql"
    schema.write_text("CREATE TABLE t (id int);", encoding="utf-8")
    cursor = FakeCursor()

    make_db(cursor).create_schema(schema)

    assert cursor.executed == [("CREATE TABLE t (id int);", None)]


def test_project_schema_file_exists():
    assert SCHEMA_PATH.is_file()


def test_context_manager_closes_connection():
    connection = FakeConnection(FakeCursor())

    with DBManager({}, connect=lambda **_: connection) as db:
        _ = db.connection

    assert connection.closed is True
