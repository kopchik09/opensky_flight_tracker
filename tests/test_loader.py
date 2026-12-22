from src.loader import airborne_only, run_load
from src.opensky_client import OpenSkyError
from tests.fakes import (
    RecordingStorage,
    StubNominatim,
    StubOpenSky,
    bbox_of,
    make_aircraft,
    make_country,
)


def test_airborne_only_drops_ground_traffic_and_missing_positions():
    flying = make_aircraft("a00001", "FLY1")
    on_ground = make_aircraft("a00002", "GND1", on_ground=True)
    no_position = make_aircraft("a00003", "NOPOS", latitude=None)

    result = airborne_only([flying, on_ground, no_position])

    assert [item.icao24 for item in result] == ["a00001"]


def test_run_load_saves_shared_aircraft_once_with_first_country_id():
    germany = make_country("Germany", "DE", bbox=(47.0, 55.0, 5.0, 15.0))
    poland = make_country("Poland", "PL", bbox=(49.0, 55.0, 14.0, 24.0))
    nominatim = StubNominatim({"Germany": germany, "Poland": poland})
    opensky = StubOpenSky({
        bbox_of(germany): [make_aircraft("a00001", "DLH1"), make_aircraft("a00002", "SHARED")],
        bbox_of(poland): [make_aircraft("a00002", "SHARED"), make_aircraft("a00003", "LOT7")],
    })
    storage = RecordingStorage()

    report = run_load(["Germany", "Poland"], nominatim, opensky, storage)

    assert report.countries_loaded == 2
    assert report.aeroplanes_saved == 3
    assert {a.icao24: country_id for a, country_id in storage.snapshot} == {
        "a00001": 1,
        "a00002": 1,
        "a00003": 2,
    }


def test_run_load_continues_after_single_country_failures():
    germany = make_country("Germany", "DE", bbox=(47.0, 55.0, 5.0, 15.0))
    austria = make_country("Austria", "AT", bbox=(46.0, 49.0, 9.5, 17.2))
    nominatim = StubNominatim({"Germany": germany, "Austria": austria})
    opensky = StubOpenSky({
        bbox_of(germany): [make_aircraft("a00001", "DLH1")],
        bbox_of(austria): OpenSkyError("Превышен лимит запросов OpenSky"),
    })
    storage = RecordingStorage()

    report = run_load(["Atlantis", "Germany", "Austria"], nominatim, opensky, storage)

    assert report.countries_loaded == 1
    assert set(report.failed) == {"Atlantis", "Austria"}
    assert report.aeroplanes_saved == 1


def test_snapshot_is_not_replaced_when_no_country_loaded():
    storage = RecordingStorage()

    report = run_load(["Atlantis"], StubNominatim({}), StubOpenSky({}), storage)

    assert report.countries_loaded == 0
    assert "Atlantis" in report.failed
    assert storage.snapshot is None  # старые данные в БД не стираем
