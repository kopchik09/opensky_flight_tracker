"""Клиент OpenSky Network REST API: самолеты, которые сейчас видны внутри прямоугольника."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests

OPENSKY_STATES_URL = "https://opensky-network.org/api/states/all"


class OpenSkyError(Exception):
    """OpenSky отказал в запросе: превышен лимит, ошибка сервера или проблемы с сетью."""


@dataclass(frozen=True)
class Aircraft:
    """Состояние самолета на момент последнего снимка OpenSky."""

    icao24: str
    callsign: str | None
    origin_country: str | None
    longitude: float | None
    latitude: float | None
    baro_altitude: float | None  # метры
    velocity: float | None  # м/с
    on_ground: bool
    last_contact: datetime | None


def parse_state(row: list[Any]) -> Aircraft:
    """Разбирает один вектор состояния из ответа /states/all.

    Порядок полей по документации OpenSky:
    0 icao24, 1 callsign, 2 origin_country, 4 last_contact, 5 longitude,
    6 latitude, 7 baro_altitude, 8 on_ground, 9 velocity.
    """
    last_contact = row[4]
    return Aircraft(
        icao24=row[0],
        callsign=(row[1] or "").strip() or None,
        origin_country=row[2],
        longitude=row[5],
        latitude=row[6],
        baro_altitude=row[7],
        on_ground=bool(row[8]),
        velocity=row[9],
        last_contact=(
            datetime.fromtimestamp(last_contact, tz=timezone.utc) if last_contact else None
        ),
    )


def parse_states(rows: list[list[Any]] | None) -> list[Aircraft]:
    """OpenSky отдает states = null, если в прямоугольнике никого нет."""
    return [parse_state(row) for row in rows or []]


class OpenSkyClient:
    """Запросы к /states/all.

    Логин и пароль необязательны: без них работает анонимный режим с более низкими лимитами.
    """

    def __init__(
        self,
        auth: tuple[str, str] | None = None,
        session: requests.Session | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.auth = auth
        self.session = session if session is not None else requests.Session()
        self.timeout = timeout

    def get_aircraft_in_bbox(
        self, min_lat: float, max_lat: float, min_lon: float, max_lon: float
    ) -> list[Aircraft]:
        if min_lat >= max_lat or min_lon >= max_lon:
            raise ValueError("Некорректный bounding box: минимум должен быть меньше максимума")

        response = self.session.get(
            OPENSKY_STATES_URL,
            params={"lamin": min_lat, "lamax": max_lat, "lomin": min_lon, "lomax": max_lon},
            auth=self.auth,
            timeout=self.timeout,
        )
        if response.status_code == 429:
            raise OpenSkyError("Превышен лимит запросов OpenSky, попробуйте позже")
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            raise OpenSkyError(f"OpenSky вернул ошибку: {exc}") from exc

        payload = response.json() or {}
        return parse_states(payload.get("states"))
