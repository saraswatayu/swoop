"""Rejected RPCs: bare status detection and the public-page fallback."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import urllib.parse

import pytest

import swoop
from swoop import _deals, _explore, _page, rpc
from swoop import flights_pb2 as PB
from swoop._booking import parse_booking_payload
from swoop.decoder import detect_error_envelope
from swoop.exceptions import (
    SwoopParseError,
    SwoopRateLimitError,
    SwoopTransportError,
    SwoopUpstreamError,
)
from swoop.models import Passengers, TransportConfig
from tests.factories import FakeHTTPResponse, make_bare_error_response, make_page_html

FIXTURES = Path(__file__).parent / "fixtures" / "responses"
DATE, RETURN = "2030-01-01", "2030-01-08"


def _shopping_data():
    return json.loads((FIXTURES / "shopping_oneway.json").read_text())


def _filters(legs, **kwargs):
    return rpc._build_filters_from_legs(legs, **kwargs)[1]


def _oneway(**kwargs):
    return [rpc._normalize_rpc_leg("JFK", "LAX", DATE, **kwargs)]


class _Page:
    """Stands in for the HTTP client and records the page URL requested."""

    def __init__(self, html="", status=200, url=None):
        self.html, self.status, self.final_url, self.requested = html, status, url, []

    def get(self, url, **_kw):
        self.requested.append(url)
        response = FakeHTTPResponse(self.status, self.html)
        response.url = self.final_url or url
        return response

    def info(self):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.requested[0]).query)
        info = PB.Info()
        info.ParseFromString(base64.b64decode(query["tfs"][0]))
        return info


@pytest.fixture
def rejected_rpc(monkeypatch):
    """Every RPC is refused with a bare status; the page is whatever we install."""
    monkeypatch.setattr(
        rpc, "_http_post", lambda *a, **kw: FakeHTTPResponse(200, make_bare_error_response(9))
    )

    def install(page):
        monkeypatch.setattr(_page, "_get_client", lambda *a, **kw: page)
        return page

    return install


class TestBareStatus:
    @pytest.mark.parametrize("code", [9, 13])
    def test_detected(self, code):
        assert detect_error_envelope(["wrb.fr", None, None, None, None, [code]]) == (code, None)

    @pytest.mark.parametrize("frame", [
        ["wrb.fr", None, None, None, None, [0]],
        ["wrb.fr", None, None, None, None, [True]],
        ["wrb.fr", None, None, None, None, []],
        ["wrb.fr", None, "{}", None, None, [9]],
        ["di", 63],
        ["af.httprm", 62, "-1", 10, None, [9]],
    ])
    def test_not_an_error(self, frame):
        assert detect_error_envelope(frame) is None

    @pytest.mark.parametrize("parse", [
        rpc._parse_rpc_response,
        parse_booking_payload,
        _deals._parse_streaming_response,
        _explore._extract_inner,
    ])
    def test_every_parser_raises(self, parse):
        with pytest.raises(SwoopUpstreamError) as excinfo:
            parse(make_bare_error_response(9))
        assert excinfo.value.grpc_code == 9
        assert "FAILED_PRECONDITION" in str(excinfo.value)


class TestTfsEncoding:
    def test_every_filter_reaches_the_url(self, rejected_rpc):
        selected = [["JFK", DATE, "LAX", None, "B6", "623"]]
        legs = [
            rpc._normalize_rpc_leg(
                "JFK", "LAX", DATE, max_stops=0, airlines=["B6", "AA"],
                earliest_departure=8, latest_departure=12,
                earliest_arrival=9, latest_arrival=20, selected_legs=selected,
                max_duration=600, min_layover=45, max_layover=180,
            ),
            rpc._normalize_rpc_leg("LAX", "JFK", RETURN),
        ]
        party = Passengers(adults=2, children=1, infants_in_seat=1, infants_on_lap=1, checked_bags=2)
        filters = _filters(legs, cabin="business", passengers=party, exclude_basic_economy=True)
        page = rejected_rpc(_Page(make_page_html(filters, _shopping_data())))

        rpc._search_from_legs(
            legs, cabin="business", passengers=party, exclude_basic_economy=True,
            transport=TransportConfig(country="gb"),
        )

        assert "gl=GB" in page.requested[0]
        info = page.info()
        assert (info.trip, info.seat, info.exclude_basic_economy) == (1, 3, True)
        assert list(info.passengers) == [1, 1, 2, 3, 4]
        out, back = info.data
        assert (out.date, out.from_flight.airport, out.to_flight.airport) == (DATE, "JFK", "LAX")
        assert (out.max_stops, list(out.airlines)) == (0, ["AA", "B6"])
        assert (out.earliest_departure, out.latest_departure) == (8, 12)
        assert (out.earliest_arrival, out.latest_arrival) == (9, 20)
        assert (out.max_duration, out.min_layover, out.max_layover) == (600, 45, 180)
        assert (info.bags.carry_on, info.bags.checked) == (0, 2)
        flight = out.selected_flights[0]
        assert (flight.from_airport, flight.date, flight.to_airport) == ("JFK", DATE, "LAX")
        assert (flight.airline, flight.flight_number) == ("B6", "623")
        assert not back.HasField("max_stops")
        assert not back.HasField("earliest_departure")
        assert not back.selected_flights


class TestSearchFallback:
    def test_search_returns_page_results(self, rejected_rpc):
        filters = _filters(_oneway(), exclude_basic_economy=True)
        rejected_rpc(_Page(make_page_html(filters, _shopping_data())))
        result = swoop.search("JFK", "LAX", DATE)
        assert result.results
        assert all(option.selector for option in result.results)
        assert not result.is_complete  # the page carries Google's short list

    @pytest.mark.parametrize("sort,key", [
        (rpc.SORT_CHEAPEST, lambda i: i.price),
        (rpc.SORT_DEPARTURE_TIME, lambda i: (i.departure_date, i.departure_time)),
        (rpc.SORT_ARRIVAL_TIME, lambda i: (i.arrival_date, i.arrival_time)),
        (rpc.SORT_DURATION, lambda i: i.travel_time),
    ])
    def test_requested_sort_is_applied(self, rejected_rpc, sort, key):
        rejected_rpc(_Page(make_page_html(_filters(_oneway()), _shopping_data())))
        result = rpc._search_from_legs(_oneway(), sort=sort)
        assert result.best == []
        keys = [key(i) for i in result.other]
        assert len(keys) > 1 and keys == sorted(keys)

    def test_price_insights_reach_search(self, rejected_rpc):
        data = [*_shopping_data(), None, [3, [None, 209]]]  # the fixture stops at [3]
        rejected_rpc(_Page(make_page_html(_filters(_oneway(), exclude_basic_economy=True), data)))
        assert swoop.search("JFK", "LAX", DATE).price_insights.current_price == 209

    @pytest.mark.parametrize("currency,expected", [("jpy", ["JPY"]), (None, None)])
    def test_requested_currency_reaches_the_page(self, rejected_rpc, currency, expected):
        page = rejected_rpc(_Page(make_page_html(_filters(_oneway()), _shopping_data())))
        rpc.search_raw("JFK", "LAX", DATE, transport=TransportConfig(currency=currency))
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(page.requested[0]).query)
        assert query.get("curr") == expected

    def test_page_is_not_loaded_when_rpc_works(self, monkeypatch):
        body = ")]}'" + json.dumps([["wrb.fr", None, json.dumps(_shopping_data())]])
        monkeypatch.setattr(rpc, "_http_post", lambda *a, **kw: FakeHTTPResponse(200, body))
        result = swoop.search("JFK", "LAX", DATE)  # conftest client raises on GET
        assert result.results and result.is_complete

    @pytest.mark.parametrize("page", [
        _Page("<title>Verifying...</title>", url="https://www.google.com/sgsync?url=x"),
        _Page("<html></html>", url="https://www.google.com/travel/flights/unsupported"),
        _Page("", status=503),
        _Page(make_page_html(_filters(_oneway()), [13, None, [["x.ErrorResponse"]]])),
        _Page(make_page_html(_filters(_oneway()), None)),
        _Page(make_page_html([], _shopping_data())),
        # The page ran a different search: another date, then a dropped filter.
        _Page(make_page_html(
            _filters([rpc._normalize_rpc_leg("JFK", "LAX", RETURN)]), _shopping_data())),
        _Page(make_page_html(_filters(_oneway(max_stops=0)), _shopping_data())),
        _Page(make_page_html(_filters(_oneway(max_duration=600)), _shopping_data())),
        _Page(make_page_html(_filters(_oneway(max_layover=90)), _shopping_data())),
        _Page(make_page_html(_filters(_oneway(), passengers=Passengers(checked_bags=1)), _shopping_data())),
    ], ids=["bot-check", "unsupported", "http-503", "error-payload", "null-payload",
            "blank-request", "other-date", "other-stops", "other-duration", "other-layover", "other-bags"])
    def test_unusable_page_raises_the_original_rejection(self, rejected_rpc, page):
        rejected_rpc(page)
        with pytest.raises(SwoopUpstreamError) as excinfo:
            rpc._search_from_legs(_oneway())
        assert excinfo.value.grpc_code == 9
        assert len(page.requested) == 1  # no retry against a bot check

    def test_error_names_the_page_google_sent(self, rejected_rpc):
        rejected_rpc(_Page(url="https://www.google.com/sgsync?url=x"))
        with pytest.raises(SwoopUpstreamError) as excinfo:
            rpc._search_from_legs(_oneway())
        assert "/sgsync" in str(excinfo.value.__cause__)

    def test_page_only_skips_the_rpc(self, monkeypatch):
        def no_rpc(*a, **kw):
            raise AssertionError("page_only must not call the RPC")

        page = _Page(make_page_html(_filters(_oneway()), _shopping_data()))
        monkeypatch.setattr(rpc, "_http_post", no_rpc)
        monkeypatch.setattr(_page, "_get_client", lambda *a, **kw: page)
        result = rpc.search_raw("JFK", "LAX", DATE, page_only=True)
        times = [(i.departure_date, i.departure_time) for i in result.other]
        assert times and times == sorted(times)
        assert len(page.requested) == 1

    def test_page_only_raises_on_a_bot_check_without_retrying(self, monkeypatch):
        page = _Page(url="https://www.google.com/sgsync?url=x")
        monkeypatch.setattr(_page, "_get_client", lambda *a, **kw: page)
        with pytest.raises(SwoopParseError, match="/sgsync"):
            rpc.search_raw("JFK", "LAX", DATE, page_only=True)
        assert len(page.requested) == 1

    def test_page_only_does_not_report_blank_lists_as_no_flights(self, monkeypatch):
        data = _shopping_data()
        data[2] = data[3] = None
        page = _Page(make_page_html(_filters(_oneway()), data))
        monkeypatch.setattr(_page, "_get_client", lambda *a, **kw: page)
        with pytest.raises(SwoopParseError, match="no flights"):
            rpc.search_raw("JFK", "LAX", DATE, page_only=True)

    def test_page_only_reports_a_timeout_as_a_transport_error(self, monkeypatch):
        class Hangs:
            def get(self, *a, **kw):
                raise TimeoutError("operation timed out")

        monkeypatch.setattr(_page, "_get_client", lambda *a, **kw: Hangs())
        with pytest.raises(SwoopTransportError):
            rpc.search_raw("JFK", "LAX", DATE, page_only=True)

    def test_empty_page_is_not_reported_as_no_flights(self, rejected_rpc):
        data = _shopping_data()
        data[2] = data[3] = None  # the shell Google sends for multi-city trips
        rejected_rpc(_Page(make_page_html(_filters(_oneway()), data)))
        with pytest.raises(SwoopUpstreamError):
            rpc._search_from_legs(_oneway())

    def test_page_rate_limit_propagates(self, rejected_rpc):
        rejected_rpc(_Page("", status=429))
        with pytest.raises(SwoopRateLimitError):
            rpc._search_from_legs(_oneway())

    def test_booking_lookup_never_uses_a_page(self, rejected_rpc):
        page = rejected_rpc(_Page())
        with pytest.raises(SwoopUpstreamError):
            rpc.get_trip_booking_results("token", _oneway())
        assert page.requested == []


class TestDealsFallback:
    def _data(self):
        text = (FIXTURES / "deals_streaming.txt").read_text()
        items = _deals._parse_streaming_response(text)
        return [None, None, None, [None] * 9 + [items]]

    def _client(self, page):
        page.post = lambda *a, **kw: FakeHTTPResponse(200, make_bare_error_response(9))
        return page

    def _filters(self, origin):
        return _deals._build_deals_request(origin)[1]

    def test_deals_come_from_the_page(self):
        page = self._client(_Page(make_page_html(self._filters("JFK"), self._data())))
        result = _deals.fetch_deals("JFK", _client=page)
        assert result.deals
        page.requested = page.requested[1:]  # drop the session GET
        out, back = page.info().data
        assert out.from_flight.airport == back.to_flight.airport == "JFK"
        assert not out.HasField("to_flight") and not back.HasField("from_flight")

    @pytest.mark.parametrize("transport,expected", [
        (TransportConfig(), "USD"),
        (TransportConfig(country="GB"), "GBP"),
        (TransportConfig(country="GB", currency="JPY"), "JPY"),
    ])
    def test_page_is_asked_for_the_currency_on_the_label(self, transport, expected):
        # Without curr= Google picks the currency from the IP address.
        page = self._client(_Page(make_page_html(self._filters("JFK"), self._data())))
        result = _deals.fetch_deals("JFK", transport=transport, _client=page)
        assert f"curr={expected}" in page.requested[-1]
        assert {deal.currency for deal in result.deals} == {expected}

    def test_empty_page_is_not_reported_as_zero_deals(self):
        page = self._client(_Page(make_page_html(self._filters("JFK"), [None] * 4)))
        with pytest.raises(SwoopUpstreamError):
            _deals.fetch_deals("JFK", _client=page)

    def test_other_origin_raises(self):
        # Without a matching origin Google guesses one from the IP address.
        page = self._client(_Page(make_page_html(self._filters("MIA"), self._data())))
        with pytest.raises(SwoopUpstreamError):
            _deals.fetch_deals("JFK", _client=page)

    def test_multi_origin_is_not_narrowed_to_one(self):
        page = self._client(_Page(make_page_html(self._filters("JFK"), self._data())))
        with pytest.raises(SwoopUpstreamError):
            _deals.fetch_deals(["JFK", "EWR"], _client=page)
        assert len(page.requested) == 1  # session GET only
