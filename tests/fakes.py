"""Заглушки для тестов: вместо интернета, OpenSky, Nominatim и PostgreSQL."""

from __future__ import annotations

from datetime import datetime, timezone

import requests

from src.nominatim_client import Country, NominatimError
from src.opensky_client import Aircraft


# ----- HTTP -----


class FakeResponse:
    def __init__(self, payload=None, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    """Вместо requests.Session: по очереди отдает подготовленные ответы и запоминает вызовы."""

    def __init__(self, *responses: FakeResponse) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []

    def get(self, url, **kwargs) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if not self._responses:
            raise AssertionError(f"Неожиданный запрос: {url}")
        return self._responses.pop(0)


# ----- psycopg2 -----


class FakeCursor:
    def __init__(self, rows=None, description=None) -> None:
        self.rows = list(rows or [])
        self.description = list(description or [])
        self.executed: list[tuple] = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def execute(self, sql, params=None) -> None:
        self.executed.append((sql, params))

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None


class FakeConnection:
    def __init__(self, cursor: FakeCursor) -> None:
        self._cursor = cursor
        self.closed = False

    def cursor(self) -> FakeCursor:
        return self._cursor

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    def close(self) -> None:
        self.closed = True


# ----- заглушки сервисов для сценария загрузки -----


class StubNominatim:
    def __init__(self, countries: dict[str, Country]) -> None:
        self._countries = countries

    def get_country(self, name: str) -> Country:
        if name not in self._countries:
            raise NominatimError(f"Страна не найдена: «{name}»")
        return self._countries[name]


class StubOpenSky:
    """Ключ — bounding box страны, значение — список самолетов или исключение."""

    def __init__(self, by_bbox: dict) -> None:
        self._by_bbox = by_bbox

    def get_aircraft_in_bbox(self, min_lat, max_lat, min_lon, max_lon):
        result = self._by_bbox[(min_lat, max_lat, min_lon, max_lon)]
        if isinstance(result, Exception):
            raise result
        return result


class RecordingStorage:
    """Запоминает, что было записано, вместо настоящей БД."""

    def __init__(self) -> None:
        self.countries: dict[str, int] = {}
        self.snapshot: list | None = None

    def save_country(self, country: Country) -> int:
        return self.countries.setdefault(country.name, len(self.countries) + 1)

    def replace_aeroplanes(self, snapshot) -> int:
        self.snapshot = list(snapshot)
        return len(self.snapshot)


# ----- фабрики объектов -----


def make_country(
    name: str = "Germany",
    code: str = "DE",
    bbox: tuple[float, float, float, float] = (47.27, 55.08, 5.87, 15.04),
) -> Country:
    min_lat, max_lat, min_lon, max_lon = bbox
    return Country(
        name,
        code,
        (min_lat + max_lat) / 2,
        (min_lon + max_lon) / 2,
        min_lat,
        max_lat,
        min_lon,
        max_lon,
    )


def bbox_of(country: Country) -> tuple[float, float, float, float]:
    return (country.min_lat, country.max_lat, country.min_lon, country.max_lon)


def make_aircraft(
    icao24: str = "3c6444",
    callsign: str | None = "DLH9AB",
    velocity: float | None = 245.0,
    on_ground: bool = False,
    latitude: float | None = 50.0,
    longitude: float | None = 10.0,
) -> Aircraft:
    return Aircraft(
        icao24=icao24,
        callsign=callsign,
        origin_country="Germany",
        longitude=longitude,
        latitude=latitude,
        baro_altitude=10000.0,
        velocity=velocity,
        on_ground=on_ground,
        last_contact=datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc),
    )
