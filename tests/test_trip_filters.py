"""Bags, travel-time limits and layover limits, from the caller to the request."""
from __future__ import annotations

import pytest

import swoop
import swoop._selection as selection
from swoop import Passengers, SearchLeg, rpc
from tests.factories import FakeHTTPResponse, decode_f_req, encode_rpc_outer, make_raw_result, make_simple_itinerary

DATE, RETURN = "2030-01-01", "2030-01-08"
LIMITS = {"max_duration": 600, "min_layover": 45, "max_layover": 180}
FLIGHT = make_simple_itinerary(date=DATE)


@pytest.fixture
def searches(monkeypatch):
    """Record the filter block of every search instead of sending it."""
    blocks = []

    def record(legs, **kwargs):
        for name in ("transport", "retain_raw"):
            kwargs.pop(name)
        blocks.append(rpc._build_filters_from_legs(legs, **kwargs)[1])
        return make_raw_result(FLIGHT)

    monkeypatch.setattr(selection, "_search_from_legs", record)
    return blocks


def _limits(segment):
    return segment[7], segment[9:13]


class TestRequest:
    def test_search_limits_both_directions(self, searches):
        swoop.search("JFK", "LAX", DATE, return_date=RETURN, passengers=Passengers(carry_on_bags=1), **LIMITS)
        assert searches[0][10] == [1, 0]
        assert [_limits(segment) for segment in searches[0][13]] == [([600], [None, None, 45, 180])] * 2

    def test_each_search_leg_has_its_own(self, searches):
        swoop.search_legs([
            SearchLeg(date=DATE, from_airport="JFK", to_airport="LAX", **LIMITS),
            SearchLeg(date=RETURN, from_airport="LAX", to_airport="JFK"),
        ])
        first, second = searches[0][13]
        assert _limits(first) == ([600], [None, None, 45, 180])
        assert _limits(second) == (None, [None] * 4)

    def test_no_bags_sends_nothing(self, searches):
        swoop.search("JFK", "LAX", DATE)
        assert searches[0][10] is None

    def test_bookable_prices_ask_for_the_same_bags_and_limits(self, searches, monkeypatch):
        sent = []

        def post(_url, content, **_kwargs):
            sent.append(decode_f_req(content.decode().removeprefix("f.req="))[1])
            return FakeHTTPResponse(200, encode_rpc_outer([]))

        monkeypatch.setattr(rpc, "_http_post", post)
        party = Passengers(adults=2, checked_bags=2)
        option = swoop.search("JFK", "LAX", DATE, passengers=party, **LIMITS).results[0]
        swoop.price_selector(option.selector)
        swoop.get_booking_results(FLIGHT, passengers=party)

        assert searches[1] == searches[0]
        assert [block[10] for block in sent] == [[0, 2], [0, 2]]
        assert _limits(sent[0][13][0]) == ([600], [None, None, 45, 180])


class TestValidation:
    @pytest.mark.parametrize("bags", [
        {"carry_on_bags": 2}, {"checked_bags": 2}, {"checked_bags": -1}, {"carry_on_bags": True},
        {"checked_bags": "1"}, {"checked_bags": 1.0}, {"adults": 0, "carry_on_bags": 1},
        {"infants_on_lap": 1, "checked_bags": 2},
    ])
    def test_bags_google_would_cut_silently(self, bags):
        with pytest.raises(ValueError, match="one per seat"):
            Passengers(**bags)

    def test_one_bag_of_each_kind_per_seat(self):
        Passengers(adults=1, children=1, infants_in_seat=1, carry_on_bags=3, checked_bags=3)

    @pytest.mark.parametrize("limits", [
        {"max_duration": 0}, {"max_layover": -5}, {"min_layover": "60"}, {"max_duration": True},
        {"min_layover": 90, "max_layover": 60},
    ])
    def test_limits_that_no_trip_can_meet(self, searches, limits):
        with pytest.raises(ValueError, match="layover|max_duration"):
            swoop.search("JFK", "LAX", DATE, **limits)
        with pytest.raises(ValueError, match="layover|max_duration"):
            swoop.search_legs([SearchLeg(date=DATE, from_airport="JFK", to_airport="LAX", **limits)])
        assert searches == []

    @pytest.mark.parametrize("call", [swoop.deals, swoop.explore])
    def test_endpoints_that_ignore_bags_refuse_them(self, call):
        with pytest.raises(ValueError, match="bags"):
            call("JFK", passengers=Passengers(checked_bags=1))

    @pytest.mark.parametrize("damage", [
        {"max_duration": "x"}, {"min_layover": 90, "max_layover": 60},
    ])
    def test_damaged_selector(self, searches, damage):
        selector = selection.encode_trip_selector(
            request_legs=[{"origin": "JFK", "destination": "LAX", "date": DATE, **damage}],
            itineraries=[FLIGHT], cabin="economy", include_basic_economy=False,
        )
        assert swoop.price_selector(selector) is None
        assert searches == []
