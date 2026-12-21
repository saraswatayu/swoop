"""Minimal type stubs for the generated ``flights_pb2`` module.

The generated ``flights_pb2.py`` is excluded from pyright analysis
(see ``[tool.pyright].exclude`` in ``pyproject.toml``), but excluding
it also means call sites like ``swoop/_page.py`` had no type info
for ``PB.Passenger.ADULT``, ``PB.Info()`` etc. — a typo only surfaced
at runtime as ``AttributeError``.

Cover what ``swoop/_page.py`` and ``swoop/builders.py`` touch. The stubs reflect
``swoop/flights.proto`` (7 messages, 3 enums); regenerating
``flights_pb2.py`` does not require touching this file unless the
schema changes.
"""

from typing import Any, List

class Passenger:
    UNKNOWN_PASSENGER: int
    ADULT: int
    CHILD: int
    INFANT_IN_SEAT: int
    INFANT_ON_LAP: int

class Trip:
    UNKNOWN_TRIP: int
    ROUND_TRIP: int
    ONE_WAY: int
    MULTI_CITY: int

class Seat:
    UNKNOWN_SEAT: int
    ECONOMY: int
    PREMIUM_ECONOMY: int
    BUSINESS: int
    FIRST: int

class Airport:
    airport: str
    def __init__(self) -> None: ...

class SelectedFlight:
    from_airport: str
    date: str
    to_airport: str
    airline: str
    flight_number: str
    def __init__(self) -> None: ...

class FlightData:
    date: str
    selected_flights: Any  # repeated SelectedFlight; needs .add()
    from_flight: Airport
    to_flight: Airport
    max_stops: int
    airlines: List[str]
    earliest_departure: int
    latest_departure: int
    earliest_arrival: int
    latest_arrival: int
    max_duration: int
    min_layover: int
    max_layover: int
    def __init__(self) -> None: ...

class Bags:
    carry_on: int
    checked: int
    def __init__(self) -> None: ...

class Info:
    data: Any  # repeated FlightData; needs .add()
    seat: int
    passengers: List[int]
    bags: Bags
    trip: int
    exclude_basic_economy: bool
    def __init__(self) -> None: ...
    def SerializeToString(self) -> bytes: ...

class Price:
    price: int
    currency: str
    def __init__(self) -> None: ...

class ItinerarySummary:
    flights: str
    price: Price
    def __init__(self) -> None: ...
    def ParseFromString(self, data: bytes) -> None: ...
