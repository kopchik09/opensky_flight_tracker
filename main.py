"""Точка входа: создает таблицы, загружает самолеты над странами и выводит сводку."""

from __future__ import annotations

import argparse
import logging
import sys

from src.config import DEFAULT_COUNTRIES, load_db_config, load_opensky_auth, load_user_agent
from src.db_manager import DBManager
from src.loader import LoadReport, run_load
from src.nominatim_client import NominatimClient
from src.opensky_client import OpenSkyClient


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Собирает самолеты в воздушных пространствах стран и сохраняет их в PostgreSQL."
    )
    parser.add_argument(
        "--countries",
        nargs="+",
        default=list(DEFAULT_COUNTRIES),
        metavar="COUNTRY",
        help="названия стран на английском через пробел (по умолчанию: %(default)s)",
    )
    return parser.parse_args(argv)


def print_summary(report: LoadReport, db: DBManager) -> None:
    print(
        f"\nЗагружено стран: {report.countries_loaded}, "
        f"самолетов сохранено: {report.aeroplanes_saved}"
    )
    for name, reason in report.failed.items():
        print(f"  ! {name}: {reason}")

    print("\nСамолеты в воздухе по странам:")
    for row in db.get_countries_and_aeroplanes_count():
        print(f"  {row['country']:<12} {row['aeroplanes_count']}")

    avg_speed = db.get_avg_speed()
    if avg_speed is not None:
        print(f"\nСредняя скорость: {avg_speed} м/с")


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = parse_args(argv)

    with DBManager(load_db_config().to_kwargs()) as db:
        db.create_schema()
        report = run_load(
            args.countries,
            nominatim=NominatimClient(user_agent=load_user_agent()),
            opensky=OpenSkyClient(auth=load_opensky_auth()),
            storage=db,
        )
        print_summary(report, db)

    return 0 if report.countries_loaded else 1


if __name__ == "__main__":
    sys.exit(main())
