"""A request that gets no usable response raises SwoopTransportError."""
import pytest
from click.testing import CliRunner

import swoop
from swoop import _deals, _explore, _selection, rpc
from swoop.cli import main
from swoop.exceptions import SwoopTransportError
from swoop.models import TransportConfig
from tests.factories import FakeHTTPResponse, make_raw_result, make_simple_itinerary


class _BrokenBody(FakeHTTPResponse):
    @property
    def text(self):
        raise RuntimeError("body cut short")

    @text.setter
    def text(self, _value):
        pass


class _Client:
    def __init__(self, reply=None):
        self.reply = reply

    def post(self, *_a, **_kw):
        if self.reply is None:
            raise RuntimeError("dns lookup failed")
        return self.reply

    get = post


@pytest.mark.parametrize("client,reason", [
    (_Client(), "dns lookup failed"), (_Client(_BrokenBody(200)), "body cut short"),
], ids=["no-reply", "broken-body"])
@pytest.mark.parametrize("send", [
    lambda c: rpc._post_with_retry(c, "https://example.invalid/rpc", b"", {}),
    lambda c: _explore._get_browser_params(c, "https://example.invalid", key="t", transport=TransportConfig()),
], ids=["rpc", "explore-page"])
def test_client_failure_is_typed(client, reason, send):
    with pytest.raises(SwoopTransportError, match=reason) as caught:
        send(client)
    assert isinstance(caught.value.__cause__, RuntimeError)


def test_deals_page_failure_is_typed():
    with pytest.raises(SwoopTransportError):
        _deals._establish_session(_Client())


def test_an_unreadable_error_page_keeps_its_http_status():
    with pytest.raises(swoop.SwoopHTTPError) as caught:
        rpc._post_with_retry(_Client(_BrokenBody(503)), "https://example.invalid/rpc", b"", {})
    assert caught.value.status_code == 503


def test_cli_prints_the_reason_without_a_traceback(monkeypatch):
    monkeypatch.setattr(rpc, "_get_client", lambda *_a, **_kw: _Client())
    result = CliRunner().invoke(main, ["search", "JFK", "LAX", "2030-01-01"])
    assert result.exit_code == 3 and "dns lookup failed" in result.output


def _three_legs():
    return [{"origin": a, "destination": b, "date": "2030-01-01"} for a, b in ("AB", "BC", "CD")]


@pytest.mark.parametrize("bad_branches,kept", [({"1"}, 1), ({"1", "2"}, None)])
def test_multi_city_survives_one_lost_branch(monkeypatch, bad_branches, kept):
    def search(legs, **_kw):
        first = legs[0].get("selected_legs")
        if first is None:
            return make_raw_result(*(make_simple_itinerary(flight_number=n) for n in "12"))
        if first[0][5] in bad_branches:
            raise SwoopTransportError("timed out")
        return make_raw_result(make_simple_itinerary(flight_number="9"))

    monkeypatch.setattr(_selection, "_search_from_legs", search)
    if kept is None:
        with pytest.raises(SwoopTransportError):
            _selection.search_trip_options(_three_legs())
    else:
        result = _selection.search_trip_options(_three_legs())
        assert len(result.results) == kept and not result.is_complete


def test_a_lost_booking_lookup_is_not_an_estimate(monkeypatch):
    def lost(*_args, **_kwargs):
        raise SwoopTransportError("dropped")

    monkeypatch.setattr(_selection, "get_trip_booking_results", lost)
    legs = [{"origin": "JFK", "destination": "LAX", "date": "2030-01-01"}]
    with pytest.raises(SwoopTransportError):
        _selection.price_selected_trip(legs, [make_simple_itinerary(date="2030-01-01")])
