"""Protobuf roundtrip tests.

Verify that ItinerarySummary can encode and decode without data loss. These tests protect against protobuf schema drift.
"""

import base64

import pytest

from swoop.builders import ItinerarySummary, SearchLeg
from swoop import flights_pb2 as PB


class TestItinerarySummaryRoundtrip:
    """ItinerarySummary b64 encode -> from_b64 -> verify.

    ItinerarySummary.price stores the raw protobuf value (no conversion).
    The authoritative price comes from Itinerary.direct_price.
    """

    def test_basic_roundtrip(self):
        pb = PB.ItinerarySummary()
        pb.flights = "test-flight-data"
        pb.price.price = 35000
        pb.price.currency = "USD"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.flights == "test-flight-data"
        assert decoded.price == 35000  # raw protobuf value
        assert decoded.currency == "USD"

    def test_zero_price(self):
        pb = PB.ItinerarySummary()
        pb.flights = "zero"
        pb.price.price = 0
        pb.price.currency = "USD"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.price == 0

    def test_high_price(self):
        pb = PB.ItinerarySummary()
        pb.flights = "expensive"
        pb.price.price = 999900
        pb.price.currency = "USD"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.price == 999900  # raw protobuf value

    def test_non_usd_currency(self):
        pb = PB.ItinerarySummary()
        pb.flights = "intl"
        pb.price.price = 50000
        pb.price.currency = "EUR"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.currency == "EUR"
        assert decoded.price == 50000

    def test_gbp_currency(self):
        pb = PB.ItinerarySummary()
        pb.flights = "gbp-flight"
        pb.price.price = 15000
        pb.price.currency = "GBP"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.currency == "GBP"
        assert decoded.price == 15000

    def test_jpy_currency(self):
        pb = PB.ItinerarySummary()
        pb.flights = "jpy-flight"
        pb.price.price = 15000
        pb.price.currency = "JPY"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.currency == "JPY"
        assert decoded.price == 15000

    def test_inr_currency(self):
        pb = PB.ItinerarySummary()
        pb.flights = "inr-flight"
        pb.price.price = 8500
        pb.price.currency = "INR"
        b64 = base64.b64encode(pb.SerializeToString()).decode()

        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.currency == "INR"
        assert decoded.price == 8500

    def test_invalid_b64_returns_defaults(self):
        decoded = ItinerarySummary.from_b64("not-valid-base64!!!")
        assert decoded.flights == ""
        assert decoded.price == 0
        assert decoded.currency == ""

    def test_empty_string_returns_defaults(self):
        decoded = ItinerarySummary.from_b64("")
        assert decoded.price == 0

    def test_empty_protobuf_returns_defaults(self):
        b64 = base64.b64encode(b"").decode()
        decoded = ItinerarySummary.from_b64(b64)
        assert decoded.flights == ""
        assert decoded.price == 0


class TestSearchLegValidation:
    """SearchLeg validation."""

    def test_invalid_airline_code_raises(self):
        with pytest.raises(ValueError, match="Invalid airline code"):
            SearchLeg(date="2026-06-15", from_airport="JFK", to_airport="LAX", airlines=["DELTA"])

    def test_alliance_accepted(self):
        leg = SearchLeg(
            date="2026-06-15",
            from_airport="JFK",
            to_airport="LAX",
            airlines=["STAR_ALLIANCE"],
        )
        assert leg.airlines == ["STAR_ALLIANCE"]

    def test_airport_uppercased(self):
        leg = SearchLeg(date="2026-06-15", from_airport="jfk", to_airport="lax")
        assert leg.from_airport == "JFK"
        assert leg.to_airport == "LAX"
