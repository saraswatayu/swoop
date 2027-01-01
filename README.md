# swoop

[![PyPI](https://img.shields.io/pypi/v/swoop-flights)](https://pypi.org/project/swoop-flights/)
[![Python](https://img.shields.io/pypi/pyversions/swoop-flights)](https://pypi.org/project/swoop-flights/)
[![License](https://img.shields.io/github/license/saraswatayu/swoop)](https://github.com/saraswatayu/swoop/blob/main/LICENSE)
[![CI](https://github.com/saraswatayu/swoop/actions/workflows/ci.yml/badge.svg)](https://github.com/saraswatayu/swoop/actions/workflows/ci.yml)

Search Google Flights programmatically. Real prices, typed results, no API key.

```python
from swoop import search

results = search("JFK", "LAX", "2027-06-15")
for option in results.results[:3]:
    print(f"${option.price} — {', '.join(option.legs[0].itinerary.airline_names)}")
```

> [!NOTE]
> swoop is not affiliated with Google. It calls undocumented RPC endpoints that can change without notice.

swoop calls Google Flights' internal `GetShoppingResults` and `GetBookingResults` RPC endpoints, the same ones the web app uses when you search for flights. Requests use TLS fingerprint impersonation via [primp](https://github.com/deedy5/primp) to match a real browser session. Responses are deeply nested lists (matching an internal protobuf schema) decoded into typed Python dataclasses.

[Perch](https://perchtravel.com) uses swoop in production to monitor booked flights for price drops, saving users an average of $247 per trip.

**[Landing Page](https://ayushsaraswat.com/projects/swoop)** · **[How I Built This](https://ayushsaraswat.com/writing/reverse-engineering-google-flights)**

---

## Install

```bash
pip install swoop-flights

# With CLI (adds `swoop` command)
pip install swoop-flights[cli]
```

## CLI

<p align="center">
  <img src="docs/screenshot.svg" alt="swoop search JFK LAX 2026-06-15" width="750">
</p>

```bash
# Search flights
swoop search JFK LAX 2027-06-15

# Nonstop, sorted by price
swoop search JFK LAX 2027-06-15 --nonstop --sort cheapest

# Roundtrip, business class
swoop search JFK LAX 2027-06-15 -r 2027-06-22 --cabin business

# Official multi-city search
swoop search --leg JFK LAX 2027-06-15 --leg LAX SFO 2027-06-18 --leg SFO SEA 2027-06-21

# Bookable fare for a known flight
swoop price JFK LAX --depart 2027-06-15 DL2300

# Show copy/paste price commands for displayed rows
swoop search JFK LAX 2027-06-15 --show-price-commands

# Choose a return flight: list the returns for one outbound
SELECTOR=$(swoop search JFK LAX 2027-06-15 -r 2027-06-22 -o json -q | jq -r '.results[0].selector')
swoop next "$SELECTOR"

# Script-stable pricing via selector
SELECTOR=$(swoop search JFK LAX 2027-06-15 -o json -q | jq -r '.results[0].selector')
swoop price --selector "$SELECTOR"
```

<details>
<summary>More CLI Examples</summary>

```bash
# Roundtrip shorthand pricing
swoop price JFK LAX --depart 2027-06-15 DL2300 --return 2027-06-22 DL2301

# Explicit leg pricing (supports 3+ legs)
swoop price --leg JFK LAX 2027-06-15 DL2300 --leg LAX SFO 2027-06-18 UA544 --leg SFO SEA 2027-06-21 AS331

# CSV for spreadsheets
swoop search JFK LAX 2027-06-15 -o csv -q > flights.csv

# Price CSV (one row per booking option, with seller and booking_url)
swoop price JFK LAX --depart 2027-06-15 DL2300 -o csv -q > fares.csv

# Search JSON for piping
swoop search JFK LAX 2027-06-15 -o json -q | jq '.results[0] | {selector, price, legs}'

# Filter by airline and time window
swoop search JFK LAX 2027-06-15 -a DL -a UA --depart-after 8 --depart-before 14

# Surface RPC debug logging on stderr (URLs, response sizes, retries)
swoop search JFK LAX 2027-06-15 --verbose

# Discover deals from an airport
swoop deals JFK

# Multi-origin (NYC) — single call, mixed origins
swoop deals JFK,LGA,EWR

# Parallel per-origin fetch, deduped by trip identity
swoop deals JFK,LGA,EWR --per-origin

# Europe-only summer deals, 5-10 day trips, under $700, 40%+ off
swoop deals JFK --region europe \
    --depart-window 2027-06-01,2027-08-31 \
    --trip-length 5-10 --max-price 700 --min-discount 40

# Delta-only deals
swoop deals JFK -a DL
```

</details>

Run `swoop search --help` for all options.

> [!TIP]
> Search shows shopping totals for browsing. Use `--show-price-commands` for copy/paste `swoop price --selector ...` commands in human output, or use `selector` from JSON with `swoop price --selector ...` in scripts.

### Shell Completion

```bash
# bash (~/.bashrc)
eval "$(_SWOOP_COMPLETE=bash_source swoop)"

# zsh (~/.zshrc)
eval "$(_SWOOP_COMPLETE=zsh_source swoop)"

# fish (~/.config/fish/config.fish)
_SWOOP_COMPLETE=fish_source swoop | source
```

After reloading your shell, `swoop <TAB>`, `swoop search --<TAB>`, and `-o <TAB>` will autocomplete.

## Python API

### One-Way Search

```python
from swoop import search

results = search("SFO", "JFK", "2027-06-15")

for option in results.results[:3]:
    print(f"${option.price}")
    for leg in option.legs:
        itinerary = leg.itinerary
        if itinerary is None:
            continue
        print(f"  {leg.origin} -> {leg.destination}")
        print(f"  {itinerary.airline_names}, {itinerary.stop_count} stops")
        print(f"  {itinerary.travel_time} min")

print(results.is_complete)
```

A one-way or round-trip search returns every flight Google lists. When Google rejects the request, swoop reads the public page instead, which has a short list with the same prices; `is_complete` is then `False`.

`search()` and `search_legs()` return shopping totals. Use `check_price()`, `price_legs()`, or `price_selector()` when you need the bookable fare for one chosen itinerary.

Each price-check call costs ~2 RPCs (one search, one booking lookup) — including one-way trips, so `PriceResult.booking_options` is populated and `booking_url` is available. For high-volume scoring of many fares, expect rate-limit pressure to scale accordingly; increase `retries` or pace your calls.

<details>
<summary>More Examples</summary>

### Price Check for a Specific Flight

```python
from swoop import check_price

result = check_price("DL2300", origin="JFK", destination="LAX", date="2027-06-15")
if result:
    print(f"${result.price}")

result = check_price(
    "DL2300", origin="JFK", destination="LAX", date="2027-06-15",
    return_flight_number="DL2301", return_date="2027-06-22",
)
if result:
    print(f"${result.price} roundtrip — {result.fare_brand}")
    for leg in result.resolved_legs:
        print(f"  {leg.flight_summary} {leg.origin}->{leg.destination} ({leg.selection})")
```

### Price a Chosen Search Result by Selector

```python
from swoop import price_selector, search

results = search("JFK", "LAX", "2027-06-15")
option = results.results[0]

price = price_selector(option.selector)
if price:
    print(f"${price.price} — {price.fare_brand}")
```

### Leg-Based Search and Pricing

```python
from swoop import SearchLeg, SelectedLeg, price_legs, search_legs

# Search with explicit legs (official entrypoint for multi-city)
results = search_legs([
    SearchLeg(date="2027-06-15", from_airport="JFK", to_airport="LAX"),
    SearchLeg(date="2027-06-18", from_airport="LAX", to_airport="SFO"),
    SearchLeg(date="2027-06-21", from_airport="SFO", to_airport="SEA"),
])

for option in results.results:
    print(option.selector, option.price)
    for leg in option.legs:
        print(f"  {leg.origin}->{leg.destination}")

# Price with explicit legs
result = price_legs([
    SelectedLeg(flight_number="DL2300", origin="JFK", destination="LAX", date="2027-06-15"),
    SelectedLeg(flight_number="UA544", origin="LAX", destination="SFO", date="2027-06-18"),
    SelectedLeg(flight_number="AS331", origin="SFO", destination="SEA", date="2027-06-21"),
])
```

### Roundtrip Search

```python
from swoop import price_selector, search, search_next_leg

outbound = search("SFO", "JFK", "2027-06-15", return_date="2027-06-22")
for option in outbound.results:
    print(option.price)  # roundtrip total with the cheapest return

# Choose an outbound flight, then see every return for it.
returns = search_next_leg(outbound.results[0].selector)
for option in returns.results:
    print(option.price, option.legs[1].itinerary)

price = price_selector(returns.results[0].selector)
```

`price_selector()` on an outbound result prices the cheapest return.

### Cabin Class and Filters

```python
from swoop import search, SORT_CHEAPEST

results = search(
    "LAX", "NRT", "2027-06-15",
    cabin="business",       # economy, premium-economy, business, first
    max_stops=0,            # nonstop only
    sort=SORT_CHEAPEST,     # cheapest first
    airlines=["NH", "JL"],  # filter to specific carriers
    earliest_departure=8,   # depart after 8am
    latest_departure=14,    # depart before 2pm
)
```

### Bags, Travel Time and Layovers

```python
from swoop import Passengers, price_selector, search

results = search(
    "JFK", "LAX", "2027-06-15",
    passengers=Passengers(adults=2, carry_on_bags=2, checked_bags=1),
    max_duration=600,  # at most 10 hours of travel each way
    min_layover=60,
    max_layover=180,
)
price = price_selector(results.results[0].selector)  # includes the same bags
```

Bag counts are for the whole party, at most one of each kind per seat, because Google ignores any more. The limits are in minutes and keep nonstop flights. On the command line, use `--carry-on`, `--checked-bags`, `--max-duration`, `--min-layover` and `--max-layover`.

### Country and Currency

```python
from swoop import search, TransportConfig

# Fares as sold in Britain, shown in Japanese yen.
results = search("JFK", "LAX", "2027-06-15", transport=TransportConfig(country="GB", currency="JPY"))
```

Without `currency`, Google uses the country's own. A selector remembers both settings, so `price_selector()` prices the trip the same way. On the command line, `search`, `price` and `deals` take `--country GB --currency JPY`.

### Price Insights

```python
insights = search("JFK", "LAX", "2027-06-15").price_insights
if insights:
    print(f"${insights.current_price} now; typical is ${insights.typical_low}-{insights.typical_high}")
    for day in insights.history:  # about 60 days, ending today
        print(day.date, day.price)
```

The prices are for the whole party. Google sends them only on its public page. swoop reads that page when Google rejects the normal request, so expect `None` on many searches.

### Booking Details (Fare Options)

```python
from swoop import search, get_booking_results

results = search("JFK", "LAX", "2027-06-15")
option = results.results[0]
itinerary = option.legs[0].itinerary

# Get fare tiers — just pass the itinerary
options = get_booking_results(itinerary)

for opt in options:
    label = opt.seller_name or "airline-direct"
    print(f"${opt.price} — {opt.brand_label} ({opt.fare_family}) via {label}")
    if opt.booking_url:
        print(f"  book at: {opt.booking_url}")
```

Each `BookingOption` is a booking *channel*, not just a fare tier: the
operating airline (`is_airline_direct`) plus any OTAs Google offers (Expedia,
FlightHub, …), each with its own `seller_code` and `booking_url`. If every
option shares one seller, the itinerary is *either* genuinely airline-direct
*or* its OTAs are gated behind Google's session-trust signals (signed-in
account, residential IP, a BotGuard request signature) that swoop does not
send. swoop returns what an unauthenticated client sees, which is the same
list a signed-out browser gets — so one seller does not always mean "no OTAs
exist." See
[`examples/booking_options.py`](examples/booking_options.py) for splitting
channels and where OTAs show up.

### Deals Discovery

`deals()` is the third primitive: instead of "what flights from A to B?"
(`search()`) or "how much for this exact flight?" (`check_price()`),
it answers **"where's cheap from here right now?"**

```python
from swoop import deals, search_deal, price_deal, Region

# Top 30 deals from JFK (excluding basic economy by default)
result = deals("JFK")
for deal in result.deals[:5]:
    print(f"{deal.destination_city:25s} ${deal.price}  {deal.discount_pct}% off")

# Filter by region, budget, trip length, discount
result = deals(
    "JFK",
    region=Region.EUROPE,
    max_price=700,
    trip_length=(5, 10),
    min_discount_pct=40,
    depart_window=("2027-06-01", "2027-08-31"),
)

# Multi-origin (NYC). Default: one RPC call. per_origin=True parallelizes
# and merges by fingerprint (cheaper variant wins on collision).
nyc = deals(["JFK", "LGA", "EWR"], per_origin=True)

# Bridge to swoop's existing pricing flow — no field-shuffling.
top = nyc.deals[0]
itineraries = search_deal(top)            # search() with the deal's route + dates + carriers
bookable = price_deal(top)                # cheapest matching itinerary, priced
```

Deals discovery is **roundtrip-only** — that's an upstream Google
Flights product constraint, not a swoop limitation. The server ignores
date and time-window slots in the payload; swoop applies those filters
client-side over the 30 deals returned. For one-way exploration, use
`search()` with an explicit destination.

### Watching Deals Over Time

```python
from swoop import deals, watch_deals, Region

# First run: every deal goes into diff.new and the cache is created.
# Subsequent runs: diff.new / diff.gone / diff.price_changes / diff.unchanged.
result = deals("JFK", region=Region.EUROPE, max_price=700)
diff = watch_deals(result, cache_path=".swoop-deals-cache.json")

for change in diff.price_changes:
    if change.delta < -50:          # $50+ drop from prior run
        d = change.current
        print(f"Price drop! {d.origin}->{d.destination}: "
              f"${change.prior.price} -> ${d.price}")

for new_deal in diff.new:
    print(f"New deal: {new_deal.destination_city} ${new_deal.price}")
```

`Deal.fingerprint` (origin + destination + dates + sorted airlines)
identifies "the same trip" across runs — a price drop on the same trip
shows up as a `PriceChange` rather than a new+gone pair.
`examples/deals_watcher.py` is a runnable CLI version.

</details>

> [!TIP]
> Google rate-limits aggressively. Requests retry an HTTP 429 twice, with exponential backoff and jitter. `TransportConfig(timeout=90, retries=2)` sets the limits; `timeout` covers one request with all its retries and waits, so raise both together.

### Destination Discovery (explore)

`explore()` is the fourth primitive. Where `search()` answers "what flights from
A to B?", `check_price()` answers "how much for this exact flight?", and
`deals()` answers "where's cheap right now?", `explore()` answers
**"where could I go from here?"** — destination inspiration with images,
coordinates, and Google's suggested dates, one-way or roundtrip.

```python
from swoop import explore, price_explore, price_explore_all, Region

# Destinations you could fly to from JFK (roundtrip; one_way=True for one-way).
# Narrow client-side with the same filters deals() exposes:
result = explore("JFK", region=Region.EUROPE, trip_length=(5, 10))
for d in result.destinations[:5]:
    print(f"{d.destination_name:20} {d.destination}  {d.departure_date}  {d.price}")

# Get a bookable price for a chosen destination:
priced = price_explore(result.destinations[0])
if priced:
    print(f"${priced.price}")

# Or price a whole page of destinations concurrently (order-preserving;
# None where a destination can't be priced):
prices = price_explore_all(result.destinations[:10])
```

> [!NOTE]
> `price` is the fare on Google's Explore map. About a third of destinations have
> none. About one fare in ten lands at a different airport, sometimes hours away;
> `price_airport` names it. `price_explore()` (or `price_explore_all()` for many
> at once) finds a bookable price to `destination`. `currency` says what each
> fare is in; `TransportConfig(currency=...)` has no effect here. The filters
> narrow the set client-side, and `trip_length` is roundtrip-only.

CLI: `swoop explore JFK` (add `--one-way`, `--region europe`, `--trip-length 5-10`, `--destination LIS`, `-o json -q | jq`).

### Runnable Examples

Real-world patterns are in [`examples/`](examples/):

- [`examples/price_drop_watcher.py`](examples/price_drop_watcher.py) — Watch a known flight for price drops on a schedule (the pattern Perch uses to save users ~$247/trip).
- [`examples/multi_city_finder.py`](examples/multi_city_finder.py) — Multi-city / open-jaw search with beam-search tuning knobs.
- [`examples/deals_watcher.py`](examples/deals_watcher.py) — Watch deals from an airport and print what is new or has changed price.
- [`examples/booking_options.py`](examples/booking_options.py) — List every place that sells an itinerary, and the cheapest one.

## How It Works

swoop reverse-engineers the `FlightsFrontendService` RPC interface that powers Google Flights. Search parameters are encoded as nested JSON arrays matching Google's internal protobuf schema, then sent as HTTP POST requests. The HTTP client uses TLS fingerprint impersonation (via [primp](https://github.com/deedy5/primp)) so requests are indistinguishable from a real Chrome session.

Responses arrive as deeply nested list structures, no field names, just positional indices. swoop's decoder walks these structures and maps them to typed Python dataclasses (`Itinerary`, `Segment`, `Layover`, `CarbonEmissions`, etc.) with named attributes.

```
                                    ┌─────────────────────────────────────┐
                                    │         Google Flights              │
                                    │    FlightsFrontendService RPC       │
                                    └──────────┬──────────────────────────┘
                                               │
                                    protobuf response
                                    (nested arrays, no field names)
                                               │
┌──────────────┐   HTTP POST    ┌──────────────▼──────────────┐   typed    ┌──────────────────┐
│  search()    │──────────────▶ │     TLS fingerprint         │──────────▶│  Itinerary       │
│  price()     │  JSON-in-JSON  │     impersonation (primp)   │  Python   │  Segment         │
│  check_price │  URL-encoded   │                             │  dataclass│  Layover         │
└──────────────┘                └─────────────────────────────┘           │  CarbonEmissions │
                                                                          └──────────────────┘
```

For the full reverse-engineering story (744 lines of handmade schema, binary protobuf decoding, cabin class debugging), read **[How I Built This](https://ayushsaraswat.com/writing/reverse-engineering-google-flights)**.

<details>
<summary>API Reference</summary>

### `search(origin, destination, date, **kwargs)`

Search Google Flights and return a `SearchResult`.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `origin` | `str` | required | Origin IATA code |
| `destination` | `str` | required | Destination IATA code |
| `date` | `str` | required | Departure date (`YYYY-MM-DD`) |
| `return_date` | `str \| None` | `None` | Return date for roundtrip |
| `cabin` | `str` | `"economy"` | `economy`, `premium-economy`, `business`, `first` |
| `passengers` | `Passengers` | `Passengers()` | `Passengers(adults=1, children=0, infants_in_seat=0, infants_on_lap=0, carry_on_bags=0, checked_bags=0)` |
| `max_stops` | `int \| None` | `None` | `None`=any, `0`=nonstop, `1`=1 stop, `2`=2 stops |
| `sort` | `int` | `SORT_DEPARTURE_TIME` | Sort order constant |
| `airlines` | `list[str] \| None` | `None` | Filter by airline codes |
| `flight_number` | `str \| None` | `None` | Filter to a specific flight number; carrier is also added to the first-leg airline filter |
| `include_basic_economy` | `bool` | `False` | Include basic economy fares (excluded by default so prices reflect Main Cabin) |
| `earliest_departure`, `latest_departure` | `int \| None` | `None` | Departure hours: `0`–`23` and `1`–`24` |
| `earliest_arrival`, `latest_arrival` | `int \| None` | `None` | Arrival hours: `0`–`23` and `1`–`24` |
| `return_earliest_departure`, `return_latest_departure` | `int \| None` | `None` | Departure hours for the return flight |
| `max_duration` | `int \| None` | `None` | Longest travel time each way, in minutes |
| `min_layover`, `max_layover` | `int \| None` | `None` | Shortest and longest layover, in minutes; nonstop flights stay in the results |
| `transport` | `TransportConfig` | `TransportConfig()` | `TransportConfig(timeout=90, retries=2, country=None, currency=None, proxy=None, impersonate=None)` |
| `max_results` | `int \| None` | `None` | Max trip combinations for beam search (multi-leg only) |
| `beam_width` | `int \| None` | `None` | Candidate prefixes per stage (multi-leg only) |
| `time_budget` | `int \| None` | `None` | Seconds before beam search stops exploring (multi-leg only) |

Returns `SearchResult`. Empty results mean no matches were found; with `flight_number` and `is_complete=False`, the flight may still be on sale. Prices in search results are shopping totals.

### `search_legs(legs, **kwargs)`

Search one or more explicit legs and return a trip-level `SearchResult`. This is the public multi-city entrypoint.

### `search_next_leg(selector, *, transport=TransportConfig())`

List every flight you can take after the ones in a selector, such as the returns for a chosen outbound flight. Returns a `SearchResult`; each price is the trip total. The result is empty if the chosen flight is no longer listed. Raises `ValueError` if the selector already names every flight.

### `price_legs(legs, **kwargs)`

Price one or more explicit legs and return `PriceResult | None`.

### `price_selector(selector, **kwargs)`

Price a selected trip row by opaque selector and return `PriceResult | None`. If the selector leaves a flight open, the cheapest one is priced and its `ResolvedLeg.selection` is `"auto"`.

### `search_raw(origin, destination, date, **kwargs)`

Low-level single-pass search escape hatch. Returns `RawSearchResult` with raw `best` and `other` itinerary buckets from one RPC pass.

Pass `page_only=True` to read the public results page and skip the RPC. Use it for repeated checks of a known flight: Google often rejects the RPC, and this sends one request instead of two. The page has only Google's short list, so narrow the search with `airlines` and `max_stops`. A bot check raises `SwoopParseError`. Wait before you try again, because more requests can extend a block.

### `check_price(flight_number, *, origin, destination, date, **kwargs)`

Look up the current bookable fare for a specific flight. Optimized for the "what does flight X cost?" use case.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `flight_number` | `str` | required | Flight number (e.g. `"DL2300"`) |
| `origin` | `str` | required | Origin IATA code |
| `destination` | `str` | required | Destination IATA code |
| `date` | `str` | required | Departure date (`YYYY-MM-DD`) |
| `return_flight_number` | `str \| None` | `None` | Return flight number for roundtrip |
| `return_date` | `str \| None` | `None` | Return date for roundtrip |
| `cabin` | `str` | `"economy"` | Cabin class |
| `passengers` | `Passengers` | `Passengers()` | `Passengers(adults=1, children=0, infants_in_seat=0, infants_on_lap=0, carry_on_bags=0, checked_bags=0)` |
| `max_stops` | `int \| None` | `None` | `None`=any, `0`=nonstop, `1`=1 stop, `2`=2 stops |
| `include_basic_economy` | `bool` | `False` | Include basic economy fares |
| `transport` | `TransportConfig` | `TransportConfig()` | `TransportConfig(timeout=90, retries=2, country=None, currency=None, proxy=None, impersonate=None)` |

Returns `PriceResult | None`. `PriceResult` has `price`, `currency`, `fare_brand`, `is_basic_economy`, `is_estimate`, `booking_options`, `itinerary`, `resolved_legs`, `rpc_calls`.

### `get_booking_results(itinerary_or_token, **kwargs)`

Get fare options for a specific itinerary. Pass an `Itinerary` object directly, or a booking token string with explicit `origin`, `destination`, `date`, and `selected_legs`. Returns `list[BookingOption]` with `price`, `brand_label`, `brand_code`, `is_basic`, `fare_family`, `rebookability_signal`, plus seller fields `seller_name`, `seller_code`, `booking_url`, `logo_url`, and `is_airline_direct` for routing users to the actual booking page.

### `set_country(country_code)`

Set the default country code for all subsequent requests. Controls point of sale, currency, and available fares. Pass `None` to clear.

### `set_proxy(proxy_url)`

Set the default proxy URL for all subsequent requests. Pass `None` to clear.

### Result Types

- **`PriceResult`** — `price: int`, `currency: str | None`, `fare_brand: str | None`, `is_basic_economy: bool`, `is_estimate: bool`, `booking_options: list[BookingOption]`, `itinerary: Itinerary | None`, `resolved_legs: list[ResolvedLeg]`, `rpc_calls: int`
- **`ResolvedLeg`** — `flight_summary: str`, `origin: str`, `destination: str`, `date: str`, `itinerary: Itinerary | None`, `selection: str`
- **`SelectedLeg`** — `flight_number: str`, `origin: str`, `destination: str`, `date: str`
- **`SearchLeg`** — `date: str`, `from_airport: str`, `to_airport: str`, `max_stops: int | None`, `airlines: list[str] | None`, `max_duration: int | None`, `min_layover: int | None`, `max_layover: int | None`
- **`SearchResult`** — `results: list[TripOption]`, `price_range: PriceRange | None`, `price_insights: PriceInsights | None`, `is_complete: bool`, `currency: str | None`
- **`TripOption`** — `selector: str`, `price: int | None`, `currency: str | None`, `legs: list[TripLeg]`
- **`TripLeg`** — `origin: str`, `destination: str`, `date: str`, `itinerary: Itinerary | None`
- **`RawSearchResult`** — low-level `best: list[Itinerary]`, `other: list[Itinerary]`, `price_range: PriceRange | None`, `price_insights: PriceInsights | None`
- **`PriceInsights`** — `price_level: int | None`, `current_price`, `typical_price`, `typical_low`, `typical_high`, `destination_city: str | None`, `history: list[PriceInsightPoint]`
- **`Itinerary`** — Full itinerary with `price`, `flights`, `layovers`, `travel_time`, `booking_token`, `carbon_emissions`
- **`Segment`** — Segment details: `airline`, `flight_number`, `aircraft`, `legroom`, `co2_grams`, `amenities`, `cabin_class` (can be lower than the cabin you searched)
- **`Layover`** — Stop info: `minutes`, airports, `is_overnight`
- **`CarbonEmissions`** — `this_flight_grams`, `typical_for_route_grams`, `difference_percent`

### Constants

| Constant | Value | Description |
|----------|-------|-------------|
| `SORT_TOP` | `1` | Google's default ranking |
| `SORT_CHEAPEST` | `2` | Cheapest first |
| `SORT_DEPARTURE_TIME` | `3` | By departure time |
| `SORT_ARRIVAL_TIME` | `4` | By arrival time |
| `SORT_DURATION` | `5` | Shortest first |

### Error Handling

All exceptions inherit from `SwoopError`. Catch `SwoopTransportError` when no response arrives (timeout, DNS, dropped connection), `SwoopRateLimitError` for HTTP 429, `SwoopHTTPError` for other HTTP failures, `SwoopParseError` for response decoding issues, and `SwoopUpstreamError` for a structured upstream rejection (Google answers HTTP 200 with a gRPC `ErrorResponse` envelope) — distinct from a genuinely empty result, which returns empty rather than raising. When Google rejects a `search()` or `deals()` call, swoop first tries the public Google Flights page, which carries the same data (a shorter list for `search()`); bookable prices, `explore()` and searches with 3 or more legs have no such page and raise. On a priced result, `PriceResult.is_estimate` is `True` when the price is a search-derived shopping estimate rather than a confirmed bookable fare.

</details>

## Roadmap

swoop is flights-forward. Adjacent Google Travel surfaces (e.g. hotels) ship when there's demand and a maintainer — **[vote on what's next →](https://github.com/saraswatayu/swoop/issues?q=is%3Aissue+is%3Aopen+label%3Aroadmap+sort%3Areactions-%2B1-desc)**.

## Contributing

Issues and pull requests welcome at [github.com/saraswatayu/swoop](https://github.com/saraswatayu/swoop/issues).

Testing notes:

- Push and PR CI runs the deterministic offline suite only: `python -m pytest tests/ -v -m 'not live'`
- Benchmarks are opt-in and stay skipped in normal runs unless you pass `--run-benchmarks` (or use `--benchmark-only`).
- Live Google canaries run separately in the `live-canary` workflow on a weekly schedule or by manual dispatch.
- Mutation testing is available by manual dispatch in the `mutation` workflow and is scoped to `_selection`, `_booking`, `decoder`, and `rpc`.
- Real-world bugs should be added to the incident regression bank in [`tests/incidents/manifest.json`](tests/incidents/manifest.json) with a linked regression test or sanitized fixture.
- When a live canary finds a useful new payload shape, promote it manually into `tests/fixtures/contract_corpus_manifest.json` and the tracked fixture corpus after review.

## License

MIT
