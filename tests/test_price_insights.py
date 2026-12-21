"""Price insights (``data[5]``), which Google sends only on the public page."""
import pytest

import swoop
from swoop import PriceInsightPoint, PriceInsights, SearchResult
from swoop.decoder import decode_result

# Seattle to Honolulu, December 2026, with a shortened history. Google's own
# label was "Prices are currently high": 318 is above the 170-280 band.
HIGH = [
    5, [None, 318], [None, 221], [None, -98], [None, 170], [None, 280], 1, None, None, None,
    [[[1797753600000, 177], [1797840000000, 318]]], None, "Honolulu",
]


def _insights(block):
    return decode_result([None] * 5 + [block]).price_insights


def test_every_field():
    assert _insights(HIGH) == PriceInsights(
        price_level=5,
        current_price=318,
        typical_price=221,
        typical_low=170,
        typical_high=280,
        destination_city="Honolulu",
        history=[PriceInsightPoint("2026-12-20", 177), PriceInsightPoint("2026-12-21", 318)],
    )


@pytest.mark.parametrize("block", [None, "nope", [], [None, 1, 2], [None] * 10 + [[3]]])
def test_nothing_usable(block):
    assert _insights(block) is None


def test_malformed_days_are_skipped():
    days = [None, [None, 100], "x", [1], [1234, "no"], [10**18, 9], [1797840000000, 150]]
    assert _insights([1] + [None] * 9 + [[days]]).history == [PriceInsightPoint("2026-12-21", 150)]


@pytest.mark.parametrize("airport,midnight,date", [  # the last day of live searches, 2026-12-21 22:50 UTC
    ("HNL", 1797847200000, "2026-12-21"),
    ("LAX", 1797840000000, "2026-12-21"),
    ("LHR", 1797811200000, "2026-12-21"),
    ("CDG", 1797807600000, "2026-12-21"),
    ("DEL", 1797877800000, "2026-12-22"),
    ("AKL", 1797850800000, "2026-12-22"),
])
def test_day_is_the_date_at_the_departure_airport(airport, midnight, date):
    assert _insights([None] * 10 + [[[[midnight, 1]]]]).history[0].date == date


def test_filtering_by_flight_number_keeps_the_rest(monkeypatch):
    insights = PriceInsights(current_price=318)
    monkeypatch.setattr(
        swoop, "_search_with_normalized_legs", lambda *_a, **_kw: SearchResult(price_insights=insights, is_complete=False)
    )
    result = swoop.search("SEA", "HNL", "2030-01-01", flight_number="AS1")
    assert result.price_insights == insights and not result.is_complete
