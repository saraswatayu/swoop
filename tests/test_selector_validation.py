"""A damaged selector raises ValueError before any request is sent."""
import base64
import json

import pytest

from swoop import _selection as selection
from tests.factories import make_raw_result, make_simple_itinerary

LEG = {"origin": "JFK", "destination": "LAX", "date": "2030-01-01"}


def _encode(payload):
    return selection.SELECTOR_PREFIX + selection._encode_payload(payload)


def _payload(legs=1, **itinerary):
    selector = selection.encode_trip_selector(
        request_legs=[LEG] * legs,
        itineraries=[make_simple_itinerary(**{**LEG, **itinerary})] * legs,
        cabin="economy",
        include_basic_economy=False,
    )
    encoded = selector[len(selection.SELECTOR_PREFIX):]
    return json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))


@pytest.mark.parametrize("path,value", [
    (("currency",), 123), (("currency",), "USDD"), (("country",), []),
    (("cabin",), []), (("sort",), "3"), (("include_basic_economy",), 1),
    (("passengers",), None), (("passengers", "adults"), 0),
    (("passengers", "children"), []), (("passengers", "infants_on_lap"), -1),
    (("query_legs",), None), (("query_legs",), []), (("query_legs",), [None]), (("query_legs",), [{}]),
    (("query_legs", 0, "origin"), 1), (("query_legs", 0, "date"), "tomorrow"),
    (("query_legs", 0, "airlines"), [1]), (("query_legs", 0, "airlines"), 3),
    (("query_legs", 0, "earliest_departure"), {}), (("query_legs", 0, "latest_departure"), 25),
    (("query_legs", 0, "earliest_arrival"), -1), (("query_legs", 0, "latest_arrival"), "18"),
    (("query_legs", 0, "max_stops"), "1"), (("query_legs", 0, "max_stops"), -1),
    (("query_legs", 0, "max_stops"), True),
    (("selected_legs",), None), (("selected_legs",), []), (("selected_legs",), [[], []]), (("selected_legs",), [None]),
    (("selected_legs",), [[["JFK"]]]), (("selected_legs", 0, 0, 0), {}), (("selected_legs", 0, 0, 4), []),
])
def test_damaged_field(monkeypatch, path, value):
    monkeypatch.setattr(selection, "_search_from_legs", lambda *_a, **_kw: pytest.fail("sent a request"))
    payload = target = _payload()
    for part in path[:-1]:
        target = target[part]
    target[path[-1]] = value
    with pytest.raises(ValueError):
        selection.resolve_trip_selector(_encode(payload))
    assert selection.price_trip_selector(_encode(payload)) is None


@pytest.mark.parametrize("value", [None, 42, [], b"swoop:sel:1:"])
def test_not_a_string(value):
    with pytest.raises(ValueError):
        selection.resolve_trip_selector(value)


@pytest.mark.parametrize("unlisted", ["ZZX", "NYC"])
def test_airports_missing_from_our_list(monkeypatch, unlisted):
    leg = {**LEG, "destination": unlisted}
    itinerary = make_simple_itinerary(**leg, airline="ZZZ")
    payload = _payload(destination=unlisted, airline="ZZZ")
    payload["query_legs"] = [leg]
    monkeypatch.setattr(selection, "_search_from_legs", lambda *_a, **_kw: make_raw_result(itinerary))
    assert selection.resolve_trip_selector(_encode(payload))[2] == [itinerary]


def test_long_trip(monkeypatch):
    itinerary = make_simple_itinerary(**LEG)
    monkeypatch.setattr(selection, "_search_from_legs", lambda *_a, **_kw: make_raw_result(itinerary))
    assert len(selection.resolve_trip_selector(_encode(_payload(legs=7)))[2]) == 7
