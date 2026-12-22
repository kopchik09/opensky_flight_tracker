from datetime import datetime, timezone

import pytest

from src.opensky_client import (
    OPENSKY_STATES_URL,
    Aircraft,
    OpenSkyClient,
    OpenSkyError,
    parse_state,
    parse_states,
)
from tests.fakes import FakeResponse, FakeSession

# Вектор состояния из документации OpenSky (18 полей).
FLYING_ROW = [
    "3c6444", "DLH9AB  ", "Germany", 1671710400, 1671710401,
    10.5, 50.2, 10668.0, False, 245.3,
    90.0, 0.0, None, 10972.8, "1000", False, 0, 0,
]
GROUND_ROW = [
    "3c6445", None, "Germany", None, None,
    None, None, None, True, 0.0,
    None, None, None, None, None, False, 0, 0,
]


def test_parse_state_maps_fields_by_documented_positions():
    aircraft = parse_state(FLYING_ROW)

    assert aircraft == Aircraft(
        icao24="3c6444",
        callsign="DLH9AB",  # пробелы по краям обрезаны
        origin_country="Germany",
        longitude=10.5,
        latitude=50.2,
        baro_altitude=10668.0,
        velocity=245.3,
        on_ground=False,
        last_contact=datetime.fromtimestamp(1671710401, tz=timezone.utc),
    )


def test_parse_state_turns_empty_values_into_none():
    aircraft = parse_state(GROUND_ROW)

    assert aircraft.callsign is None
    assert aircraft.last_contact is None
    assert aircraft.on_ground is True


def test_parse_states_handles_null_list():
    assert parse_states(None) == []


def test_get_aircraft_in_bbox_sends_bbox_and_auth_and_parses_result():
    session = FakeSession(FakeResponse({"time": 1671710401, "states": [FLYING_ROW, GROUND_ROW]}))
    client = OpenSkyClient(auth=("user", "secret"), session=session)

    aircraft = client.get_aircraft_in_bbox(47.27, 55.08, 5.87, 15.04)

    call = session.calls[0]
    assert call["url"] == OPENSKY_STATES_URL
    assert call["params"] == {"lamin": 47.27, "lamax": 55.08, "lomin": 5.87, "lomax": 15.04}
    assert call["auth"] == ("user", "secret")
    assert [item.icao24 for item in aircraft] == ["3c6444", "3c6445"]


def test_empty_airspace_returns_empty_list():
    session = FakeSession(FakeResponse({"time": 1671710401, "states": None}))
    client = OpenSkyClient(session=session)

    assert client.get_aircraft_in_bbox(47.0, 48.0, 5.0, 6.0) == []


def test_rate_limit_raises_opensky_error():
    client = OpenSkyClient(session=FakeSession(FakeResponse(status_code=429)))

    with pytest.raises(OpenSkyError, match="лимит"):
        client.get_aircraft_in_bbox(47.0, 48.0, 5.0, 6.0)


def test_server_error_is_wrapped_into_opensky_error():
    client = OpenSkyClient(session=FakeSession(FakeResponse(status_code=500)))

    with pytest.raises(OpenSkyError):
        client.get_aircraft_in_bbox(47.0, 48.0, 5.0, 6.0)


def test_invalid_bbox_is_rejected_before_request():
    session = FakeSession()
    client = OpenSkyClient(session=session)

    with pytest.raises(ValueError):
        client.get_aircraft_in_bbox(55.0, 47.0, 5.0, 15.0)
    assert session.calls == []
