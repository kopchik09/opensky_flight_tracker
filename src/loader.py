"""Сбор данных: страны (Nominatim) → самолеты в воздухе над ними (OpenSky) → PostgreSQL."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import requests

from src.nominatim_client import Country, NominatimError
from src.opensky_client import Aircraft, OpenSkyError

log = logging.getLogger(__name__)


class CountryProvider(Protocol):
    def get_country(self, name: str) -> Country: ...


class AircraftProvider(Protocol):
    def get_aircraft_in_bbox(
        self, min_lat: float, max_lat: float, min_lon: float, max_lon: float
    ) -> list[Aircraft]: ...


class Storage(Protocol):
    def save_country(self, country: Country) -> int: ...

    def replace_aeroplanes(self, snapshot: Sequence[tuple[Aircraft, int]]) -> int: ...


@dataclass
class LoadReport:
    countries_loaded: int = 0
    aeroplanes_saved: int = 0
    failed: dict[str, str] = field(default_factory=dict)


def airborne_only(aircraft: Sequence[Aircraft]) -> list[Aircraft]:
    """Оставляет самолеты в воздухе, у которых известны координаты."""
    return [
        item
        for item in aircraft
        if not item.on_ground and item.latitude is not None and item.longitude is not None
    ]


def run_load(
    countries: Sequence[str],
    nominatim: CountryProvider,
    opensky: AircraftProvider,
    storage: Storage,
) -> LoadReport:
    """Загружает самолеты над каждой страной и заменяет ими снимок в БД.

    Ошибка по одной стране не останавливает загрузку остальных: она попадает в report.failed.
    Если не загрузилась ни одна страна, старый снимок в БД не трогаем.
    """
    report = LoadReport()
    snapshot: dict[str, tuple[Aircraft, int]] = {}

    for name in countries:
        try:
            country = nominatim.get_country(name)
            country_id = storage.save_country(country)
            aircraft = opensky.get_aircraft_in_bbox(
                country.min_lat, country.max_lat, country.min_lon, country.max_lon
            )
        except (NominatimError, OpenSkyError, requests.RequestException) as exc:
            log.warning("Пропускаем %s: %s", name, exc)
            report.failed[name] = str(exc)
            continue

        flying = airborne_only(aircraft)
        log.info("%s: в воздухе %d самолетов", name, len(flying))
        report.countries_loaded += 1
        for item in flying:
            # Самолет может оказаться в прямоугольниках двух стран: сохраняем его один раз.
            snapshot.setdefault(item.icao24, (item, country_id))

    if report.countries_loaded:
        report.aeroplanes_saved = storage.replace_aeroplanes(list(snapshot.values()))
    else:
        log.error("Ни одна страна не загружена, снимок в БД не изменен")
    return report
