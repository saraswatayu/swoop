"""Choosing a trip one flight at a time: search_next_leg and flights left open."""
from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

import swoop
import swoop._selection as selection
from swoop.cli import main
from swoop.exceptions import SwoopUpstreamError
from swoop.models import Passengers, TransportConfig
from tests.factories import make_raw_result, make_simple_itinerary

ROUTE = [("JFK", "LAX", "2030-01-01"), ("LAX", "JFK", "2030-01-08"), ("JFK", "MIA", "2030-01-12")]


def _flight(leg, number, price):
    origin, destination, date = ROUTE[leg]
    return make_simple_itinerary(
        origin=origin, destination=destination, date=date, flight_number=number, price=price
    )


OUT = _flight(0, "1", 300)
# Google sorts by departure time, so the first return is not the cheapest.
RETURNS = [_flight(1, "20", 450), _flight(1, "21", 300)]
LAST = [_flight(2, "30", 500), _flight(2, "31", 480)]


def _numbers(legs):
    return [leg.itinerary.segments[0].flight_number for leg in legs]


def _selector(*chosen, legs=2, **kwargs):
    return selection.encode_trip_selector(
        request_legs=[
            {"origin": origin, "destination": destination, "date": date}
            for origin, destination, date in ROUTE[:legs]
        ],
        itineraries=list(chosen),
        cabin="economy",
        passengers=Passengers(adults=2),
        include_basic_economy=False,
        **kwargs,
    )


@pytest.fixture
def google(monkeypatch):
    """Serve one list per leg and record the flights and settings of each search."""

    class Google:
        def __init__(self):
            self.lists = [make_raw_result(OUT), make_raw_result(*RETURNS), make_raw_result(*LAST)]
            self.searches = []

        def search(self, legs, **kwargs):
            chosen = [leg["selected_legs"][0][5] for leg in legs if leg.get("selected_legs")]
            self.searches.append((chosen, kwargs))
            return self.lists[len(chosen)]

    fake = Google()
    monkeypatch.setattr(selection, "_search_from_legs", fake.search)
    return fake


class TestSearchNextLeg:
    def test_lists_the_returns_for_the_chosen_outbound(self, google):
        result = swoop.search_next_leg(_selector(OUT))

        assert [option.price for option in result.results] == [450, 300]
        assert [_numbers(option.legs) for option in result.results] == [["1", "20"], ["1", "21"]]
        assert result.is_complete
        assert google.searches[-1][0] == ["1"]
        assert google.searches[-1][1]["passengers"].adults == 2

    def test_a_result_prices_the_exact_trip(self, google):
        option = swoop.search_next_leg(_selector(OUT)).results[0]
        _, _, resolved, _ = selection.resolve_trip_selector(option.selector)
        assert resolved == [OUT, RETURNS[0]]

    def test_multi_city_goes_one_leg_at_a_time(self, google):
        second = swoop.search_next_leg(_selector(OUT, legs=3))
        third = swoop.search_next_leg(second.results[1].selector)
        assert _numbers(third.results[0].legs) == ["1", "21", "30"]
        assert google.searches[-1][0] == ["1", "21"]
        assert all(kwargs.get("every_flight", True) for _, kwargs in google.searches)

    def test_only_the_multi_city_beam_uses_the_short_list(self, google):
        legs = [swoop.SearchLeg(from_airport=o, to_airport=d, date=date) for o, d, date in ROUTE]
        swoop.search_legs(legs[:2])
        swoop.search_legs(legs)
        lists = [kwargs["every_flight"] for _, kwargs in google.searches]
        assert lists[0] is True and len(lists) > 3 and not any(lists[1:])

    def test_country_and_currency_of_the_selector_are_kept(self, google):
        selector = _selector(OUT, transport=TransportConfig(country="de", currency="EUR"))
        swoop.search_next_leg(selector, transport=TransportConfig(timeout=5))
        transport = google.searches[-1][1]["transport"]
        assert (transport.country, transport.currency, transport.timeout) == ("de", "EUR", 5)

    @pytest.mark.parametrize("selector,message", [
        ("damaged", "selector"),
        (_selector(OUT, RETURNS[0]), "already names every flight"),
    ])
    def test_unusable_selector_costs_no_request(self, google, selector, message):
        with pytest.raises(ValueError, match=message):
            swoop.search_next_leg(selector)
        assert google.searches == []

    def test_flight_no_longer_on_sale(self, google):
        assert swoop.search_next_leg(_selector(_flight(0, "9", 200))).results == []

    def test_short_list_is_marked_incomplete(self, google):
        google.lists[1]._rejection = SwoopUpstreamError(13)
        assert not swoop.search_next_leg(_selector(OUT)).is_complete


class TestMissingFromTheShortList:
    """The page lists some flights only, so a missing one may still be on sale."""

    @pytest.fixture(autouse=True)
    def short_list(self, google):
        google.lists[0]._rejection = SwoopUpstreamError(13)

    @pytest.mark.parametrize("call", [
        lambda: swoop.search_next_leg(_selector(_flight(0, "9", 200))),
        lambda: swoop.price_selector(_selector(_flight(0, "9", 200))),
        lambda: swoop.check_price("DL9", origin="JFK", destination="LAX", date=ROUTE[0][2]),
    ], ids=["search_next_leg", "price_selector", "check_price"])
    def test_raises_the_rejection(self, call):
        with pytest.raises(SwoopUpstreamError):
            call()


    def test_cli_search_for_one_flight_says_why(self):
        result = CliRunner().invoke(main, ["search", *ROUTE[0], "--flight", "DL9", "-q"])
        assert result.exit_code == 1
        assert "may still be on sale" in result.output


class TestOpenFlight:
    def test_cheapest_return_is_priced(self, google, monkeypatch):
        monkeypatch.setattr(selection, "get_trip_booking_results", lambda *_a, **_kw: [])
        price = swoop.price_selector(_selector(OUT))
        assert price is not None and price.price == 300
        assert _numbers(price.resolved_legs) == ["1", "21"]
        assert [leg.selection for leg in price.resolved_legs] == ["explicit", "auto"]

    def test_each_pick_leads_to_the_next_search(self, google):
        _, _, resolved, calls = selection.resolve_trip_selector(_selector(OUT, legs=3))
        assert resolved == [OUT, RETURNS[1], LAST[1]]
        assert [chosen for chosen, _ in google.searches] == [[], ["1"], ["1", "21"]]
        assert calls == 3

    def test_no_return_left(self, google):
        google.lists[1] = make_raw_result()
        assert swoop.price_selector(_selector(OUT)) is None


class TestNextCommand:
    def test_table(self, google):
        result = CliRunner().invoke(main, ["next", _selector(OUT), "-q", "--limit", "1", "--show-price-commands"])
        assert result.exit_code == 0, result.output
        assert "JFK -> LAX (return Tue Jan 8, 2030)" in result.output
        assert "1 of 2 results" in result.output
        assert "450" in result.output
        assert "swoop price --selector" in result.output

    def test_open_jaw_is_not_called_a_return(self, google):
        selector = selection.encode_trip_selector(
            request_legs=[
                {"origin": "JFK", "destination": "LAX", "date": "2030-01-01"},
                {"origin": "LAX", "destination": "SFO", "date": "2030-01-08"},
            ],
            itineraries=[OUT], cabin="economy", include_basic_economy=False,
        )
        query = json.loads(CliRunner().invoke(main, ["next", selector, "-o", "json", "-q"]).stdout)["query"]
        assert query["return_date"] is None
        assert [(leg["origin"], leg["destination"]) for leg in query["legs"]] == [("JFK", "LAX"), ("LAX", "SFO")]

    @pytest.mark.parametrize("chosen,code,message", [
        ((OUT, RETURNS[0]), 2, "already names every flight"),
        ((_flight(0, "9", 200),), 1, "no longer be on sale"),
    ])
    def test_errors(self, google, chosen, code, message):
        result = CliRunner().invoke(main, ["next", _selector(*chosen), "-q"])
        assert (result.exit_code, message in result.output) == (code, True)
