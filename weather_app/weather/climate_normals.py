"""Climate normals: the 1991-2020 average high, low and precipitation for a place.

Computed on demand from the Open-Meteo Archive (ERA5-based reanalysis), so they are an
average *at this location*, not NOAA's official station normals. Nothing is stored; the
small per-calendar-day result is kept in the process-local cache.

Only the weeks around the requested dates are fetched, one short request per year.
Open-Meteo counts a request by how much data it covers (every two weeks of data counts
as another call), so the whole 30-year record at once counted as ~780 calls, more than
the free per-minute limit, and left every other Open-Meteo request failing with HTTP 429
for the next minute. The windows add up to ~60 calls.

Each calendar day's value averages that day across the 30 years, then smooths over a
centered 7-day window so single noisy days do not dominate.
"""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from django.core.cache import cache

from .upstream import get_json

if TYPE_CHECKING:
    from collections.abc import Iterable

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FIRST_YEAR = 1991
LAST_YEAR = 2020
PERIOD = f"{FIRST_YEAR}-{LAST_YEAR}"
HALF_WINDOW = 3
# A calendar day needs this many years of data; Feb 29 (8 leap years) is filled from
# its neighbors by the smoothing instead.
MIN_YEARS = 20
NORMALS_CACHE_SECONDS = 7 * 24 * 60 * 60
# The most days a caller can ask for; each fetch covers this many days from the start
# date, plus the smoothing margin on both sides.
WINDOW_DAYS = 16
# Concurrent archive requests while fetching one place's yearly windows.
FETCH_WORKERS = 6
REQUEST_TIMEOUT = 20
# Nearby requests share one archive call: coordinates are rounded to this many places.
COORDINATE_PLACES = 1
_REFERENCE_YEAR = 2000  # a leap year, so every calendar day exists
_FIELDS = ("temperature_2m_max", "temperature_2m_min", "precipitation_sum")

DayKey = tuple[int, int]
Normal = dict[str, float | None]


class ClimateNormalsError(Exception):
    """Normals could not be fetched or computed."""


def _ordinal(key: DayKey) -> int:
    return date(_REFERENCE_YEAR, key[0], key[1]).toordinal()


def _key(ordinal: int) -> DayKey:
    day = date.fromordinal(ordinal)
    return (day.month, day.day)


def _mean(values: Iterable[float]) -> float | None:
    values = list(values)
    return sum(values) / len(values) if values else None


def compute_daily_normals(daily: dict[str, Any]) -> dict[DayKey, Normal]:
    """Reduce an archive ``daily`` block to smoothed {(month, day): normals}."""
    times = daily.get("time") or []
    columns = {name: daily.get(name) or [] for name in _FIELDS}
    samples: dict[DayKey, dict[str, list[float]]] = defaultdict(
        lambda: {name: [] for name in _FIELDS}
    )
    for position, text in enumerate(times):
        try:
            observed = date.fromisoformat(text)
        except ValueError:
            continue
        if not FIRST_YEAR <= observed.year <= LAST_YEAR:
            continue
        for name, values in columns.items():
            value = values[position] if position < len(values) else None
            if value is not None:
                samples[(observed.month, observed.day)][name].append(float(value))

    # Mean across years for each calendar day with enough years of data.
    raw: dict[DayKey, Normal] = {}
    for key, fields in samples.items():
        if all(len(values) >= MIN_YEARS for values in fields.values()):
            raw[key] = {name: _mean(values) for name, values in fields.items()}

    # Smooth over a centered window around every calendar day (Dec wraps into Jan).
    year_start = date(_REFERENCE_YEAR, 1, 1).toordinal()
    days_in_year = 366
    smoothed: dict[DayKey, Normal] = {}
    for offset in range(days_in_year):
        window = []
        for shift in range(-HALF_WINDOW, HALF_WINDOW + 1):
            neighbor = _key(year_start + (offset + shift) % days_in_year)
            if neighbor in raw:
                window.append(raw[neighbor])
        if window:
            smoothed[_key(year_start + offset)] = {
                name: _mean(
                    value for entry in window if (value := entry[name]) is not None
                )
                for name in _FIELDS
            }
    return smoothed


def _year_window(year: int, start: date) -> tuple[date, date]:
    """The archive dates in ``year`` that cover ``start``'s calendar window."""
    try:
        anchor = date(year, start.month, start.day)
    except ValueError:  # Feb 29 in a non-leap year
        anchor = date(year, start.month, 28)
    first = anchor - timedelta(days=HALF_WINDOW)
    return first, first + timedelta(days=WINDOW_DAYS + 2 * HALF_WINDOW - 1)


def _merge_daily(blocks: Iterable[dict[str, Any]]) -> dict[str, list[Any]]:
    merged: dict[str, list[Any]] = {"time": [], **{name: [] for name in _FIELDS}}
    for block in blocks:
        times = block.get("time") or []
        merged["time"].extend(times)
        for name in _FIELDS:
            values = list(block.get(name) or [])
            values += [None] * (len(times) - len(values))
            merged[name].extend(values[: len(times)])
    return merged


def fetch_daily_normals(
    latitude: float, longitude: float, start: date | None = None
) -> dict[DayKey, Normal]:
    """Return 1991-2020 daily normals for ``WINDOW_DAYS`` days from ``start``.

    Cached by rounded coordinates and the start's calendar day. Days outside the
    window are not in the result.
    """
    start = start or date.today()
    latitude = round(latitude, COORDINATE_PLACES)
    longitude = round(longitude, COORDINATE_PLACES)
    cache_key = (
        f"climate-daily-normals:{latitude}:{longitude}:{start.month}-{start.day}"
    )
    cached: dict[DayKey, Normal] | None = cache.get(cache_key)
    if cached is not None:
        return cached

    def fetch_year(year: int) -> dict[str, Any]:
        first, last = _year_window(year, start)
        payload = get_json(
            ARCHIVE_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "start_date": first.isoformat(),
                "end_date": last.isoformat(),
                "daily": ",".join(_FIELDS),
                "temperature_unit": "fahrenheit",
                "precipitation_unit": "inch",
                "timezone": "auto",
            },
            timeout=REQUEST_TIMEOUT,
        )
        return payload.get("daily") or {}

    try:
        with ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
            blocks = list(pool.map(fetch_year, range(FIRST_YEAR, LAST_YEAR + 1)))
    except Exception as exc:
        raise ClimateNormalsError(f"historical weather request failed: {exc}") from exc

    normals = compute_daily_normals(_merge_daily(blocks))
    wanted = {_key_for(start + timedelta(days=offset)) for offset in range(WINDOW_DAYS)}
    normals = {key: value for key, value in normals.items() if key in wanted}
    if not normals:
        raise ClimateNormalsError("historical weather response had no usable data")
    cache.set(cache_key, normals, NORMALS_CACHE_SECONDS)
    return normals


def _key_for(day: date) -> DayKey:
    return (day.month, day.day)


def normals_for_dates(
    normals: dict[DayKey, Normal], start: date, days: int
) -> list[dict[str, Any]]:
    """The normals for ``days`` consecutive dates beginning at ``start``."""
    result = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        entry = normals.get((day.month, day.day))
        if entry is None:
            continue
        result.append(
            {
                "date": day.isoformat(),
                "high": _round(entry["temperature_2m_max"]),
                "low": _round(entry["temperature_2m_min"]),
                "precipitation": _round(entry["precipitation_sum"], 2),
            }
        )
    return result


def _round(value: float | None, places: int = 1) -> float | None:
    return round(value, places) if value is not None else None
