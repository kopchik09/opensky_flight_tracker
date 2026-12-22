"""Настройки проекта. Пароли и логины берутся из переменных окружения, в коде их нет."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_COUNTRIES: tuple[str, ...] = ("Germany", "Poland", "Czechia", "Austria")
DEFAULT_USER_AGENT = "opensky-flight-tracker/1.0 (college project)"


@dataclass(frozen=True)
class DBConfig:
    host: str
    port: int
    name: str
    user: str
    password: str

    def to_kwargs(self) -> dict[str, object]:
        """Параметры для psycopg2.connect()."""
        return {
            "host": self.host,
            "port": self.port,
            "dbname": self.name,
            "user": self.user,
            "password": self.password,
        }


def load_db_config(env: Mapping[str, str] | None = None) -> DBConfig:
    env = os.environ if env is None else env
    return DBConfig(
        host=env.get("DB_HOST", "localhost"),
        port=int(env.get("DB_PORT", "5432")),
        name=env.get("DB_NAME", "opensky_tracker"),
        user=env.get("DB_USER", "postgres"),
        password=env.get("DB_PASSWORD", ""),
    )


def load_opensky_auth(env: Mapping[str, str] | None = None) -> tuple[str, str] | None:
    """Логин и пароль OpenSky. Без них API работает анонимно, с более низкими лимитами."""
    env = os.environ if env is None else env
    username = env.get("OPENSKY_USERNAME")
    password = env.get("OPENSKY_PASSWORD")
    if username and password:
        return username, password
    return None


def load_user_agent(env: Mapping[str, str] | None = None) -> str:
    """Идентификатор приложения для Nominatim: сервис требует, чтобы он был указан."""
    env = os.environ if env is None else env
    return env.get("NOMINATIM_USER_AGENT", DEFAULT_USER_AGENT)
