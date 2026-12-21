"""Display currency: the country default and the header that requests it."""
from __future__ import annotations

import json
from typing import Optional

LOCALE_HEADER = "x-goog-ext-259736195-jspb"

_COUNTRY_CURRENCY: dict[str, str] = {
    "US": "USD", "GB": "GBP", "CA": "CAD", "AU": "AUD", "NZ": "NZD",
    "JP": "JPY", "KR": "KRW", "CN": "CNY", "IN": "INR", "SG": "SGD",
    "HK": "HKD", "TW": "TWD", "TH": "THB", "MY": "MYR", "PH": "PHP",
    "ID": "IDR", "VN": "VND", "MX": "MXN", "BR": "BRL", "AR": "ARS",
    "CL": "CLP", "CO": "COP", "PE": "PEN", "ZA": "ZAR", "AE": "AED",
    "SA": "SAR", "IL": "ILS", "TR": "TRY", "RU": "RUB", "UA": "UAH",
    "PL": "PLN", "CZ": "CZK", "HU": "HUF", "RO": "RON", "SE": "SEK",
    "NO": "NOK", "DK": "DKK", "CH": "CHF", "EG": "EGP", "NG": "NGN",
    "KE": "KES", "PA": "USD",
    **dict.fromkeys((
        "DE", "FR", "IT", "ES", "NL", "BE", "AT", "PT", "IE", "FI", "GR",
        "LT", "LV", "EE", "SK", "SI", "LU", "MT", "CY", "HR", "BG",
    ), "EUR"),
}


def country_currency(country: Optional[str]) -> str:
    """The currency Google shows by default for a country (USD if unknown)."""
    return _COUNTRY_CURRENCY.get((country or "US").upper(), "USD")


def locale_header(country: Optional[str], currency: str) -> str:
    """Value of the locale header. A null country lets Google use the IP address."""
    return json.dumps(["en", country and country.upper(), currency, 1, None, [300], None, None, 7, []])
