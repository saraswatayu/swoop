"""Public results-page source, used when Google rejects a signature-free RPC
or when the caller asks for it (``search_raw(page_only=True)``).

Google sometimes answers an RPC with a bare gRPC status instead of data. The
public search and deals pages embed the same payload the RPC returns, so a
rejected call loads the matching page once and reads it from there.

A page is accepted only if the request it says it ran equals ours; Google
otherwise fills gaps itself (the deals page guesses an origin from the IP). A
bot check, an unexpected page or a filter a page URL cannot carry re-raises the
original rejection. swoop does not try to get past a bot check.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import urllib.parse
from typing import Any

from . import flights_pb2 as PB
from .decoder import _safe_get
from .exceptions import SwoopHTTPError, SwoopParseError, SwoopRateLimitError, SwoopUpstreamError
from .models import TransportConfig
from .rpc import _apply_country, _get_client, _transport_errors

logger = logging.getLogger(__name__)

SEARCH_PAGE_URL = "https://www.google.com/travel/flights/search"

_REQUEST_RE = re.compile(r"'ds:1'\s*:\s*\{id:'\w+',request:")
_DATA_RE = re.compile(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:", re.S)
_PASSENGER_TYPES = (
    PB.Passenger.ADULT,
    PB.Passenger.CHILD,
    PB.Passenger.INFANT_IN_SEAT,
    PB.Passenger.INFANT_ON_LAP,
)
_WINDOW_FIELDS = ("earliest_departure", "latest_departure", "earliest_arrival", "latest_arrival")


def _airports(endpoint: Any) -> list[str]:
    """Codes in an RPC airport set: ``[[[code, 0], ...]]``."""
    return [airport[0] for airport in _safe_get(endpoint, [0]) or []]


def _tfs_from_filters(filters: list[Any]) -> str:
    """Translate an RPC filter block into the page's ``tfs`` parameter."""
    info = PB.Info()
    info.trip = filters[2]
    info.seat = filters[5]
    for passenger_type, count in zip(_PASSENGER_TYPES, filters[6]):
        info.passengers.extend([passenger_type] * count)
    if filters[28]:
        info.exclude_basic_economy = True
    if filters[10]:
        info.bags.carry_on, info.bags.checked = filters[10]

    for segment in filters[13]:
        leg = info.data.add()
        leg.date = segment[6]
        for codes, endpoint in ((_airports(segment[0]), "from_flight"), (_airports(segment[1]), "to_flight")):
            if len(codes) > 1:
                raise SwoopParseError("page URLs carry one airport per endpoint")
            if codes:
                getattr(leg, endpoint).airport = codes[0]
        for name, hour in zip(_WINDOW_FIELDS, segment[2] or []):
            if hour is not None:
                setattr(leg, name, hour)
        if segment[3]:
            leg.max_stops = segment[3] - 1  # the RPC counts from 1; 0 means any
        leg.airlines.extend(segment[4] or [])
        for name, path in (("max_duration", [7, 0]), ("min_layover", [11]), ("max_layover", [12])):
            minutes = _safe_get(segment, path)
            if minutes is not None:
                setattr(leg, name, minutes)
        for origin, date, destination, _, airline, number in _safe_get(segment, [8]) or []:
            flight = leg.selected_flights.add()
            flight.from_airport, flight.date, flight.to_airport = origin, date, destination
            flight.airline, flight.flight_number = airline, number
    return base64.b64encode(info.SerializeToString()).decode()


def _comparable(filters: Any) -> Any:
    """The parts of a filter block that decide which flights come back."""
    return [
        _safe_get(filters, [2]),
        _safe_get(filters, [5]),
        _safe_get(filters, [6]),
        bool(_safe_get(filters, [28])),
        _safe_get(filters, [10]) or [0, 0],
        [
            [
                _airports(_safe_get(segment, [0])),
                _airports(_safe_get(segment, [1])),
                [hour for hour in enumerate(_safe_get(segment, [2]) or []) if hour[1] is not None],
                _safe_get(segment, [3]) or 0,
                sorted(_safe_get(segment, [4]) or []),
                _safe_get(segment, [6]),
                _safe_get(segment, [7]) or [],
                _safe_get(segment, [8]) or [],
                _safe_get(segment, [11]),
                _safe_get(segment, [12]),
            ]
            for segment in _safe_get(filters, [13]) or []
        ],
    ]


def _json_after(pattern: re.Pattern[str], html: str) -> Any:
    match = pattern.search(html)
    if match is None:
        raise SwoopParseError("page carries no flight data")
    try:
        return json.JSONDecoder().raw_decode(html, match.end())[0]
    except ValueError as exc:
        raise SwoopParseError(f"page data is not valid JSON: {exc}") from exc


def load(page_url: str, filters: list[Any], *, client: Any = None, transport: TransportConfig) -> list[Any]:
    """Return the payload for ``filters`` from the public page."""
    if client is None:
        client = _get_client(transport.proxy, transport.impersonate)
    params = {"tfs": _tfs_from_filters(filters), "hl": "en"}
    if transport.currency:
        params["curr"] = transport.currency
    with _transport_errors():
        response = client.get(
            _apply_country(f"{page_url}?{urllib.parse.urlencode(params)}", transport.country),
            headers={"accept": "text/html", "accept-language": "en-US,en;q=0.9"},
            timeout=transport.timeout,
        )
    if response.status_code == 429:
        raise SwoopRateLimitError()
    if response.status_code != 200:
        raise SwoopHTTPError(response.status_code)

    landed = urllib.parse.urlsplit(response.url).path
    if landed != urllib.parse.urlsplit(page_url).path:
        raise SwoopParseError(f"Google sent {landed} instead (bot check, consent page or unsupported client)")

    ran = _comparable(_safe_get(_json_after(_REQUEST_RE, response.text), [1]))
    if ran != _comparable(filters):
        raise SwoopParseError(f"page ran a different search from the one requested: {ran}")
    data = _json_after(_DATA_RE, response.text)
    # A rejection has the gRPC code where a result has its session block.
    if not isinstance(data, list) or not data or isinstance(data[0], int):
        raise SwoopParseError("page carries an error instead of flight data")
    return data


def load_after_rejection(
    page_url: str,
    filters: list[Any],
    *,
    rejection: SwoopUpstreamError,
    transport: TransportConfig,
    client: Any = None,
) -> list[Any]:
    """Return the payload for ``filters`` from the public page, or re-raise ``rejection``."""
    try:
        data = load(page_url, filters, client=client, transport=transport)
    except SwoopRateLimitError:
        raise
    except Exception as exc:
        logger.warning("Page fallback failed: %s", exc)
        raise rejection from exc
    logger.info("RPC rejected (%s); served from %s", rejection.grpc_code, page_url)
    return data
