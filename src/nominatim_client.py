"""Клиент Nominatim (OpenStreetMap): координаты и bounding box страны по её названию."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

import requests

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"


class NominatimError(Exception):
    """Страна не найдена или ответ сервиса нельзя разобрать."""


@dataclass(frozen=True)
class Country:
    """Страна с координатами и прямоугольником, в котором ищем самолеты."""

    name: str
    code: str  # ISO 3166-1 alpha-2, например "DE"
    latitude: float
    longitude: float
    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float


def parse_country(name: str, item: dict) -> Country:
    """Превращает элемент ответа Nominatim в Country.

    Nominatim отдает boundingbox в порядке [min_lat, max_lat, min_lon, max_lon].
    """
    try:
        min_lat, max_lat, min_lon, max_lon = (float(value) for value in item["boundingbox"])
        latitude = float(item["lat"])
        longitude = float(item["lon"])
    except (KeyError, TypeError, ValueError) as exc:
        raise NominatimError(f"Не удалось разобрать ответ Nominatim для «{name}»") from exc

    code = str(item.get("address", {}).get("country_code", "")).upper()
    if len(code) != 2:
        raise NominatimError(f"Для «{name}» не найден код страны")

    return Country(name, code, latitude, longitude, min_lat, max_lat, min_lon, max_lon)


class NominatimClient:
    """Запросы к Nominatim с паузой между ними: сервис просит не чаще одного запроса в секунду."""

    def __init__(
        self,
        user_agent: str,
        session: requests.Session | None = None,
        min_interval: float = 1.0,
        timeout: float = 15.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.user_agent = user_agent
        self.session = session if session is not None else requests.Session()
        self.min_interval = min_interval
        self.timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._last_request_at: float | None = None

    def get_country(self, name: str) -> Country:
        if not name or not name.strip():
            raise ValueError("Название страны не может быть пустым")

        self._throttle()
        response = self.session.get(
            NOMINATIM_SEARCH_URL,
            params={
                "q": name,
                "format": "json",
                "limit": 1,
                "featuretype": "country",
                "addressdetails": 1,
            },
            headers={"User-Agent": self.user_agent},
            timeout=self.timeout,
        )
        response.raise_for_status()

        results = response.json()
        if not results:
            raise NominatimError(f"Страна не найдена: «{name}»")
        return parse_country(name, results[0])

    def _throttle(self) -> None:
        if self._last_request_at is not None:
            elapsed = self._clock() - self._last_request_at
            if elapsed < self.min_interval:
                self._sleep(self.min_interval - elapsed)
        self._last_request_at = self._clock()
