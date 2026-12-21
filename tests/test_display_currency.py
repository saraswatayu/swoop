"""Display currency is independent of the point of sale and survives replay."""
import json
from datetime import date, timedelta

import pytest
from click.testing import CliRunner

import swoop
from swoop import _deals, _selection as selection, rpc
from swoop._currency import LOCALE_HEADER, country_currency
from swoop.cli import main
from swoop.models import TransportConfig
from tests.factories import FakeHTTPResponse, make_raw_result, make_simple_itinerary

DATE = "2030-01-01"


class _Client:
    """Records each request; answers every POST with an empty body."""

    def __init__(self):
        self.posts = []

    def get(self, url, **_kw):
        return FakeHTTPResponse(200, "")

    def post(self, url, **kwargs):
        self.posts.append((url, kwargs["headers"]))
        return FakeHTTPResponse(200, "[]")

    @property
    def locale(self):
        """Country and currency in the last request's locale header."""
        return json.loads(self.posts[-1][1][LOCALE_HEADER])[1:3]


@pytest.fixture
def client(monkeypatch):
    client = _Client()
    monkeypatch.setattr(rpc, "_get_client", lambda *_a: client)
    monkeypatch.setattr(rpc, "_default_country", None)
    return client


@pytest.mark.parametrize("country,currency", [
    ("GB", "GBP"), ("gb", "GBP"), ("BG", "EUR"), (None, "USD"), ("XX", "USD"),
])
def test_country_default_currency(country, currency):
    assert country_currency(country) == currency


@pytest.mark.parametrize("currency", ["us", "USDD", "123", "éur", "", "EUR\n", 123, True, [], b"USD"])
def test_invalid_currency(currency):
    with pytest.raises(ValueError, match="currency"):
        TransportConfig(currency=currency)


@pytest.mark.parametrize("country", [123, True, [], b"US"])
def test_invalid_country(country):
    with pytest.raises(ValueError, match="country"):
        TransportConfig(country=country)


@pytest.mark.parametrize("country", ["GB", None])
def test_currency_does_not_change_the_point_of_sale(client, country):
    rpc._http_post("https://example.invalid/rpc", b"", transport=TransportConfig(country=country, currency="jpy"))
    assert ("gl=GB" in client.posts[0][0]) == (country == "GB")
    assert client.locale == [country, "JPY"]


def test_no_currency_sends_no_header(client):
    rpc._http_post("https://example.invalid/rpc", b"", transport=TransportConfig(country="GB"))
    assert LOCALE_HEADER not in client.posts[0][1]


def test_set_country_applies_with_a_currency(client, monkeypatch):
    monkeypatch.setattr(rpc, "_default_country", "GB")
    rpc._http_post("https://example.invalid/rpc", b"", transport=TransportConfig(currency="EUR"))
    assert client.locale == ["GB", "EUR"]


@pytest.mark.parametrize("default,transport,expected", [
    (None, TransportConfig(), ["US", "USD"]),
    (None, TransportConfig(country="GB"), ["GB", "GBP"]),
    (None, TransportConfig(country="GB", currency="JPY"), ["GB", "JPY"]),
    ("GB", TransportConfig(), ["GB", "GBP"]),
])
def test_deals_always_ask_for_the_currency_they_are_labelled_with(client, monkeypatch, default, transport, expected):
    monkeypatch.setattr(rpc, "_default_country", default)
    _deals.fetch_deals("JFK", transport=transport, _client=client)
    assert client.locale == expected


@pytest.mark.parametrize("legs", [1, 3])
def test_selector_keeps_country_and_currency(monkeypatch, legs):
    leg = {"origin": "JFK", "destination": "LAX", "date": DATE}
    itinerary = make_simple_itinerary(**leg, booking_token="token")
    used = []

    def search(_legs, **kw):
        used.append(kw["transport"])
        return make_raw_result(itinerary)

    def book(*_a, **kw):
        used.append(kw["transport"])
        return []

    monkeypatch.setattr(selection, "_search_from_legs", search)
    monkeypatch.setattr(selection, "fetch_trip_booking_options", book)
    result = selection.search_trip_options([leg] * legs, transport=TransportConfig(country="GB", currency="JPY"))
    selector = result.results[0].selector

    used.clear()
    assert selection.price_trip_selector(selector) is not None
    assert {(t.country, t.currency) for t in used} == {("GB", "JPY")}

    used.clear()
    selection.price_trip_selector(selector, transport=TransportConfig(currency="EUR"))
    assert {(t.country, t.currency) for t in used} == {("GB", "EUR")}

    used.clear()
    selection.price_trip_selector(selector, transport=TransportConfig(country="FR"))
    assert {(t.country, t.currency) for t in used} == {("FR", "JPY")}


def test_selector_remembers_set_country(monkeypatch):
    leg = {"origin": "JFK", "destination": "LAX", "date": DATE}
    monkeypatch.setattr(rpc, "_default_country", "GB")
    selector = selection.encode_trip_selector(
        request_legs=[leg], itineraries=[make_simple_itinerary(**leg)], cabin="economy", include_basic_economy=False,
    )
    assert selection.decode_trip_selector(selector)["country"] == "GB"


@pytest.mark.parametrize("command", [
    ["search", "JFK", "LAX", DATE],
    ["search", "--leg", "JFK", "LAX", DATE],
    ["price", "JFK", "LAX", "--depart", DATE, "AA123"],
    ["price", "--leg", "JFK", "LAX", DATE, "AA123"],
    ["price", "--selector", "swoop:sel:1:x"],
    ["deals", "JFK"],
])
def test_cli_currency(monkeypatch, command):
    used = []
    for name in ("search", "search_legs", "check_price", "price_legs", "price_selector", "deals"):
        monkeypatch.setattr(swoop, name, lambda *_a, **kw: used.append(kw["transport"]))
    CliRunner().invoke(main, [*command, "--country", "GB", "--currency", "JPY", "-q"])
    assert [(t.country, t.currency) for t in used] == [("GB", "JPY")]


@pytest.mark.parametrize("command", [["search", "JFK", "LAX", DATE], ["deals", "JFK"]])
def test_cli_rejects_a_bad_currency(command):
    result = CliRunner().invoke(main, [*command, "--currency", "US"])
    assert result.exit_code == 2 and "ISO 4217" in result.output


@pytest.mark.live
def test_live_currency_independent_of_point_of_sale():
    day = (date.today() + timedelta(days=42)).isoformat()
    raw = swoop.search_raw("JFK", "LAX", day, transport=TransportConfig(country="GB", currency="JPY"))
    assert raw and {i.currency for i in raw.best + raw.other} == {"JPY"}
