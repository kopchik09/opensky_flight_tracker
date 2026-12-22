"""DBManager: подключение к PostgreSQL, создание схемы, запись данных и выборки для отчетов."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2.extras import execute_values

from src.nominatim_client import Country
from src.opensky_client import Aircraft

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_ROOT / "schema.sql"

_UPSERT_COUNTRY_SQL = """
    INSERT INTO countries (name, code, latitude, longitude,
                           min_latitude, max_latitude, min_longitude, max_longitude, updated_at)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
    ON CONFLICT (name) DO UPDATE SET
        code          = EXCLUDED.code,
        latitude      = EXCLUDED.latitude,
        longitude     = EXCLUDED.longitude,
        min_latitude  = EXCLUDED.min_latitude,
        max_latitude  = EXCLUDED.max_latitude,
        min_longitude = EXCLUDED.min_longitude,
        max_longitude = EXCLUDED.max_longitude,
        updated_at    = now()
    RETURNING id
"""

_INSERT_AEROPLANES_SQL = """
    INSERT INTO aeroplanes (icao24, callsign, origin_country, country_id,
                            longitude, latitude, baro_altitude_m, velocity_ms, last_contact)
    VALUES %s
"""

_AEROPLANES_SELECT = """
    SELECT a.icao24, a.callsign, a.origin_country, c.name AS country,
           a.longitude, a.latitude, a.baro_altitude_m, a.velocity_ms, a.last_contact
    FROM aeroplanes AS a
    JOIN countries AS c ON c.id = a.country_id
"""

_COUNTRIES_COUNT_SQL = """
    SELECT c.name AS country, COUNT(a.id) AS aeroplanes_count
    FROM countries AS c
    LEFT JOIN aeroplanes AS a ON a.country_id = c.id
    GROUP BY c.id, c.name
    ORDER BY aeroplanes_count DESC, c.name
"""

_AVG_SPEED_SQL = "SELECT AVG(velocity_ms) FROM aeroplanes"


def build_keyword_pattern(keyword: str) -> str:
    """Шаблон для ILIKE: поиск подстроки без учета регистра.

    Символы % и _ в LIKE-шаблонах имеют особый смысл, поэтому экранируем их:
    пользователь ищет буквальный текст.
    """
    cleaned = keyword.strip()
    if not cleaned:
        raise ValueError("Ключевое слово не может быть пустым")
    escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _aircraft_row(aircraft: Aircraft, country_id: int) -> tuple[Any, ...]:
    return (
        aircraft.icao24,
        aircraft.callsign,
        aircraft.origin_country,
        country_id,
        aircraft.longitude,
        aircraft.latitude,
        aircraft.baro_altitude,
        aircraft.velocity,
        aircraft.last_contact,
    )


def _row_to_dict(columns: Sequence[str], row: Sequence[Any]) -> dict[str, Any]:
    # NUMERIC из PostgreSQL приходит как Decimal; для отчетов и JSON удобнее float.
    return {
        column: float(value) if isinstance(value, Decimal) else value
        for column, value in zip(columns, row)
    }


class DBManager:
    """Подключение к PostgreSQL и методы для записи и выборок по таблицам countries и aeroplanes."""

    def __init__(
        self,
        connection_params: dict[str, Any],
        connect: Callable[..., Any] = psycopg2.connect,
    ) -> None:
        self._connection_params = dict(connection_params)
        self._connect = connect
        self._connection: Any = None

    # ----- подключение -----

    @property
    def connection(self) -> Any:
        """Соединение создается при первом обращении и переоткрывается, если было закрыто."""
        if self._connection is None or self._connection.closed:
            self._connection = self._connect(**self._connection_params)
        return self._connection

    def close(self) -> None:
        if self._connection is not None and not self._connection.closed:
            self._connection.close()
        self._connection = None

    def __enter__(self) -> DBManager:
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    # ----- схема и запись -----

    def create_schema(self, schema_path: Path | str = SCHEMA_PATH) -> None:
        """Создает таблицы из schema.sql. Можно вызывать повторно: используется IF NOT EXISTS."""
        sql = Path(schema_path).read_text(encoding="utf-8")
        with self.connection as conn, conn.cursor() as cur:
            cur.execute(sql)

    def save_country(self, country: Country) -> int:
        """Сохраняет страну или обновляет существующую запись. Возвращает id страны."""
        params = (
            country.name,
            country.code,
            country.latitude,
            country.longitude,
            country.min_lat,
            country.max_lat,
            country.min_lon,
            country.max_lon,
        )
        with self.connection as conn, conn.cursor() as cur:
            cur.execute(_UPSERT_COUNTRY_SQL, params)
            return cur.fetchone()[0]

    def replace_aeroplanes(self, snapshot: Sequence[tuple[Aircraft, int]]) -> int:
        """Полностью заменяет снимок самолетов.

        snapshot — пары (самолет, id страны). Возвращает количество сохраненных самолетов.
        Удаление и вставка идут в одной транзакции, поэтому таблица не остается пустой при сбое.
        """
        rows = [_aircraft_row(aircraft, country_id) for aircraft, country_id in snapshot]
        with self.connection as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM aeroplanes")
            if rows:
                execute_values(cur, _INSERT_AEROPLANES_SQL, rows, page_size=500)
        return len(rows)

    # ----- выборки -----

    def get_countries_and_aeroplanes_count(self) -> list[dict[str, Any]]:
        """Все страны и количество самолетов над каждой (страны без самолетов тоже попадают в список)."""
        return self._query(_COUNTRIES_COUNT_SQL)

    def get_all_aeroplanes(self) -> list[dict[str, Any]]:
        """Все самолеты из последнего снимка."""
        return self._query(_AEROPLANES_SELECT + " ORDER BY a.icao24")

    def get_avg_speed(self) -> float | None:
        """Средняя скорость самолетов в м/с. None, если данных о скорости нет."""
        value = self._scalar(_AVG_SPEED_SQL)
        return None if value is None else round(float(value), 2)

    def get_aeroplanes_with_higher_speed(self) -> list[dict[str, Any]]:
        """Самолеты, скорость которых строго выше средней по всем самолетам."""
        return self._query(
            _AEROPLANES_SELECT
            + " WHERE a.velocity_ms > (SELECT AVG(velocity_ms) FROM aeroplanes)"
            + " ORDER BY a.velocity_ms DESC, a.icao24"
        )

    def get_aeroplanes_with_keyword(self, keyword: str) -> list[dict[str, Any]]:
        """Самолеты, у которых позывной содержит keyword (без учета регистра).

        Например, "ACA" находит рейсы Air Canada.
        """
        pattern = build_keyword_pattern(keyword)
        return self._query(
            _AEROPLANES_SELECT + " WHERE a.callsign ILIKE %s ORDER BY a.callsign, a.icao24",
            (pattern,),
        )

    # ----- служебные методы -----

    def _query(self, sql: str, params: Sequence[Any] | None = None) -> list[dict[str, Any]]:
        with self.connection as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            columns = [column[0] for column in cur.description]
            rows = cur.fetchall()
        return [_row_to_dict(columns, row) for row in rows]

    def _scalar(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        with self.connection as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            row = cur.fetchone()
        return row[0] if row else None
