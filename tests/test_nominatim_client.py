import pytest
import requests

from src.nominatim_client import NOMINATIM_SEARCH_URL, NominatimClient, NominatimError, parse_country
from tests.fakes import FakeResponse, FakeSession

GERMANY_ITEM = {
    "lat": "51.1642292",
    "lon": "10.4541194",
    "boundingbox": ["47.2701114", "55.0815", "5.8663425", "15.0419319"],
    "address": {"country": "Germany", "country_code": "de"},
}


def test_parse_country_reads_bbox_in_nominatim_order():
    country = parse_country("Germany", GERMANY_ITEM)

    assert country.name == "Germany"
    assert country.code == "DE"
    assert country.latitude == pytest.approx(51.1642292)
    assert country.min_lat == pytest.approx(47.2701114)
    assert country.max_lat == pytest.approx(55.0815)
    assert country.min_lon == pytest.approx(5.8663425)
    assert country.max_lon == pytest.approx(15.0419319)


def test_parse_country_without_country_code_raises():
    item = {**GERMANY_ITEM, "address": {}}

    with pytest.raises(NominatimError, match="код страны"):
        parse_country("Germany", item)


def test_parse_country_with_broken_bbox_raises():
    item = {**GERMANY_ITEM, "boundingbox": ["47.2", "55.0"]}

    with pytest.raises(NominatimError):
        parse_country("Germany", item)


def test_get_country_sends_expected_request_and_user_agent():
    session = FakeSession(FakeResponse([GERMANY_ITEM]))
    client = NominatimClient("my-agent/1.0", session=session, sleep=lambda _: None)

    country = client.get_country("Germany")

    call = session.calls[0]
    assert call["url"] == NOMINATIM_SEARCH_URL
    assert call["params"]["q"] == "Germany"
    assert call["params"]["featuretype"] == "country"
    assert call["headers"]["User-Agent"] == "my-agent/1.0"
    assert country.code == "DE"


def test_get_country_unknown_name_raises():
    client = NominatimClient("ua", session=FakeSession(FakeResponse([])), sleep=lambda _: None)

    with pytest.raises(NominatimError, match="не найдена"):
        client.get_country("Atlantis")


def test_get_country_http_error_is_raised():
    client = NominatimClient(
        "ua", session=FakeSession(FakeResponse(status_code=503)), sleep=lambda _: None
    )

    with pytest.raises(requests.HTTPError):
        client.get_country("Germany")


def test_client_waits_between_consecutive_requests():
    sleeps: list[float] = []
    session = FakeSession(FakeResponse([GERMANY_ITEM]), FakeResponse([GERMANY_ITEM]))
    client = NominatimClient(
        "ua", session=session, min_interval=1.0, sleep=sleeps.append, clock=lambda: 100.0
    )

    client.get_country("Germany")
    client.get_country("Germany")

    # Первый запрос идет сразу, второй — только через секунду после предыдущего.
    assert sleeps == [1.0]


def test_empty_country_name_is_rejected():
    client = NominatimClient("ua", session=FakeSession(), sleep=lambda _: None)

    with pytest.raises(ValueError):
        client.get_country("   ")
