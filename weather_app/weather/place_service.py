"""On-demand weather for a point, fetched from NWS with no database access.

A "place" is just coordinates plus an optional display name. Nothing here
reads or writes the database, so it works with a disposable cache and carries
the place entirely in the request URL.
"""

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, tzinfo
from itertools import groupby
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import requests
from django.utils import timezone
from timezonefinder import TimezoneFinder

from .upstream import get_json

logger = logging.getLogger("weather")

NWS_HEADERS = {"User-Agent": "(Weather App, contact@example.com)"}
NWS_TIMEOUT = 10
MAX_DAILY_PERIODS = 14
# Cache lifetimes (seconds): grid lookups never change, the rest follow NWS cadence.
TTL_GRID = 24 * 60 * 60
TTL_FORECAST = 10 * 60
TTL_OBSERVATION = 5 * 60
TTL_ALERTS = 2 * 60
# Alerts without their own polygon cover whole NWS zones; zone outlines rarely change.
TTL_ZONE = 24 * 60 * 60
MAX_ALERT_ZONES = 12
NWS_ZONE_PREFIX = "https://api.weather.gov/zones/"
# The NWS MRMS radar layer covers the contiguous US: (south, north, west, east).
RADAR_BOUNDS = (20.0, 55.0, -130.0, -60.0)
_COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
_timezone_finder: TimezoneFinder | None = None


def validate_coordinates(lat: Any, lon: Any) -> tuple[float, float]:
    """Return (latitude, longitude) floats, or raise ValueError if invalid."""
    try:
        latitude = float(lat)
        longitude = float(lon)
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid coordinates") from exc
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Coordinates out of range")
    return latitude, longitude


def in_radar_coverage(latitude: float, longitude: float) -> bool:
    """True when the NWS MRMS radar layer has data for this point."""
    south, north, west, east = RADAR_BOUNDS
    return south <= latitude <= north and west <= longitude <= east


def parse_wind_speed(wind_speed_str: str | None) -> int:
    """Extract a numeric wind speed from text like '10 to 15 mph' or '10 mph'."""
    numbers = re.findall(r"\d+", str(wind_speed_str or ""))
    if not numbers:
        return 0
    if len(numbers) > 1:
        return int((int(numbers[0]) + int(numbers[1])) / 2)
    return int(numbers[0])


def _timezone_for(latitude: float, longitude: float) -> tzinfo:
    global _timezone_finder
    try:
        if _timezone_finder is None:
            _timezone_finder = TimezoneFinder()
        name = _timezone_finder.timezone_at(lat=latitude, lng=longitude)
        return ZoneInfo(name) if name else timezone.get_current_timezone()
    except Exception:
        return timezone.get_current_timezone()


def build_place(
    latitude: float, longitude: float, name: str | None = None
) -> SimpleNamespace:
    """Create a template-compatible stand-in for a Location (no database row)."""
    label = name or f"{latitude:.2f}, {longitude:.2f}"
    place = SimpleNamespace(
        id=None,
        name=label,
        display_name=label,
        latitude=latitude,
        longitude=longitude,
        zip_code=None,
        nws_office="",
        grid_x=None,
        grid_y=None,
        last_forecast_update=None,
        last_observation_time=None,
        current_temp=None,
        current_conditions="",
        current_humidity=None,
        current_wind_speed=None,
        current_wind_gust=None,
        current_wind_direction="",
        current_apparent_temp=None,
        is_current_location=False,
    )
    place.alerts = SimpleNamespace(filter=lambda **_kwargs: [])
    return place


def _get_json(url: str, ttl: int = 0) -> Any:
    return get_json(url, headers=NWS_HEADERS, timeout=NWS_TIMEOUT, ttl=ttl)


def _celsius_to_fahrenheit(value: float) -> int:
    return int(value * 9 / 5 + 32)


def _apply_observation(place: SimpleNamespace, props: dict[str, Any]) -> None:
    """Copy a latest-observation payload onto the place's current_* fields."""
    temp_c = (props.get("temperature") or {}).get("value")
    place.current_temp = _celsius_to_fahrenheit(temp_c) if temp_c is not None else None
    place.current_conditions = props.get("textDescription") or "Unknown"

    humidity = (props.get("relativeHumidity") or {}).get("value")
    place.current_humidity = int(humidity) if humidity is not None else None

    wind_kmh = (props.get("windSpeed") or {}).get("value")
    place.current_wind_speed = int(wind_kmh * 0.621371) if wind_kmh is not None else 0
    gust_kmh = (props.get("windGust") or {}).get("value")
    place.current_wind_gust = int(gust_kmh * 0.621371) if gust_kmh is not None else None

    degrees = (props.get("windDirection") or {}).get("value")
    place.current_wind_direction = (
        _COMPASS[int((float(degrees) + 22.5) / 45) % 8] if degrees is not None else ""
    )

    for key in ("heatIndex", "windChill"):
        apparent_c = (props.get(key) or {}).get("value")
        if apparent_c is not None:
            place.current_apparent_temp = _celsius_to_fahrenheit(apparent_c)
            break

    stamp = props.get("timestamp")
    place.last_observation_time = (
        datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        if stamp
        else timezone.now()
    )


def _fetch_current_conditions(
    place: SimpleNamespace, properties: dict[str, Any]
) -> None:
    stations_url = properties.get("observationStations")
    if not stations_url:
        return
    stations = _get_json(stations_url, TTL_GRID).get("features", [])
    if not stations:
        return
    station_id = stations[0].get("properties", {}).get("stationIdentifier")
    if not station_id:
        return
    observation = _get_json(
        f"https://api.weather.gov/stations/{station_id}/observations/latest",
        TTL_OBSERVATION,
    )
    _apply_observation(place, observation.get("properties", {}))


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _daily_periods(forecast_url: str, tz: tzinfo) -> list[SimpleNamespace]:
    periods = (
        _get_json(forecast_url, TTL_FORECAST).get("properties", {}).get("periods", [])
    )
    daily: list[SimpleNamespace] = []
    for period in periods[:MAX_DAILY_PERIODS]:
        start = _parse_iso(period["startTime"]).astimezone(tz)
        end = _parse_iso(period["endTime"]).astimezone(tz)
        is_daytime = period.get("isDaytime", True)
        # A night period that starts after midnight belongs to the previous day.
        if is_daytime or start.hour >= 18:
            forecast_date = start.date()
        else:
            forecast_date = (start - timedelta(days=1)).date()
        daily.append(
            SimpleNamespace(
                forecast_date=forecast_date,
                period_start=start,
                period_end=end,
                is_daytime=is_daytime,
                temperature=period.get("temperature"),
                temperature_unit=period.get("temperatureUnit", "F"),
                wind_speed=parse_wind_speed(period.get("windSpeed", "")),
                wind_direction=period.get("windDirection", ""),
                short_forecast=period.get("shortForecast", ""),
                detailed_forecast=period.get("detailedForecast", ""),
                precipitation_probability=(
                    period.get("probabilityOfPrecipitation") or {}
                ).get("value"),
            )
        )
    return daily


def _group_by_day(daily: list[SimpleNamespace]) -> list[dict[str, Any]]:
    grouped = []
    for day, group in groupby(daily, key=lambda f: f.forecast_date):
        periods = list(group)
        grouped.append(
            {
                "date": day,
                "day": next((p for p in periods if p.is_daytime), None),
                "night": next((p for p in periods if not p.is_daytime), None),
            }
        )
    return grouped


def _alerts_url(latitude: float, longitude: float) -> str:
    return f"https://api.weather.gov/alerts/active?point={latitude},{longitude}"


# What each NWS alert level asks of the reader, keyed by the last word of the event name.
ALERT_LEVELS = {
    "warning": "Warning: the hazard is happening or about to. Take action now.",
    "watch": "Watch: conditions favor this hazard. Be prepared to act.",
    "advisory": "Advisory: less serious, but it can still cause trouble. Use caution.",
}


def alert_level_note(event: str) -> str:
    """One line on what an alert's level (warning, watch, advisory) asks of the reader."""
    words = event.split()
    return ALERT_LEVELS.get(words[-1].lower(), "") if words else ""


def _fetch_alerts(latitude: float, longitude: float) -> list[SimpleNamespace]:
    features = _get_json(_alerts_url(latitude, longitude), TTL_ALERTS).get(
        "features", []
    )
    alerts = []
    for feature in features:
        props = feature.get("properties", {})
        onset, expires = props.get("onset"), props.get("expires")
        alerts.append(
            SimpleNamespace(
                event=props.get("event", "Unknown"),
                level_note=alert_level_note(props.get("event") or ""),
                headline=props.get("headline", ""),
                description=props.get("description") or "",
                instruction=props.get("instruction") or "",
                severity=(props.get("severity") or "unknown").lower(),
                urgency=(props.get("urgency") or "unknown").lower(),
                onset=_parse_iso(onset) if onset else None,
                expires=_parse_iso(expires) if expires else None,
            )
        )
    return alerts


def _zone_geometry(url: str) -> dict[str, Any] | None:
    """Outline of one NWS forecast zone, or None if it cannot be loaded."""
    try:
        geometry: dict[str, Any] | None = _get_json(url, TTL_ZONE).get("geometry")
    except (requests.RequestException, ValueError) as exc:
        logger.info("Alert zone %s unavailable: %s", url, exc)
        return None
    return geometry


def fetch_alert_shapes(latitude: float, longitude: float) -> dict[str, Any]:
    """Active alerts at a point as a GeoJSON FeatureCollection for the radar map.

    Reads the same cached alerts response as the alerts panel. An alert with its own
    polygon (warnings, mostly) uses it; one issued for whole zones (watches,
    advisories) is drawn with the outlines of its affected zones, at most
    ``MAX_ALERT_ZONES`` of them per request. Only NWS zone URLs are fetched.
    """
    features = _get_json(_alerts_url(latitude, longitude), TTL_ALERTS).get(
        "features", []
    )
    shapes: list[dict[str, Any]] = []
    wanted: list[tuple[dict[str, Any], str]] = []
    skipped = 0
    for feature in features:
        props = feature.get("properties") or {}
        info = {
            "event": props.get("event", "Unknown"),
            "headline": props.get("headline", ""),
            "severity": (props.get("severity") or "unknown").lower(),
            "expires": props.get("expires"),
        }
        if feature.get("geometry"):
            shapes.append(
                {"type": "Feature", "geometry": feature["geometry"], "properties": info}
            )
            continue
        for zone in props.get("affectedZones") or []:
            if not str(zone).startswith(NWS_ZONE_PREFIX):
                continue
            if len(wanted) >= MAX_ALERT_ZONES:
                skipped += 1
                continue
            wanted.append((info, zone))
    if wanted:
        with ThreadPoolExecutor(max_workers=6) as pool:
            outlines = list(pool.map(_zone_geometry, [zone for _, zone in wanted]))
        for (info, _zone), geometry in zip(wanted, outlines, strict=True):
            if geometry:
                shapes.append(
                    {"type": "Feature", "geometry": geometry, "properties": info}
                )
            else:
                skipped += 1
    return {"type": "FeatureCollection", "features": shapes, "skipped_zones": skipped}


def grid_properties(latitude: float, longitude: float) -> dict[str, Any]:
    """NWS grid metadata for a point (cached; raises ``requests`` errors)."""
    data: dict[str, Any] = _get_json(
        f"https://api.weather.gov/points/{latitude},{longitude}", TTL_GRID
    ).get("properties", {})
    return data


def _iso(value: date | None) -> str | None:
    return value.isoformat() if value else None


def fetch_current_panel(latitude: float, longitude: float) -> dict[str, Any]:
    """Current conditions plus NWS grid info for one panel, as plain data."""
    properties = grid_properties(latitude, longitude)
    place = build_place(latitude, longitude)
    _fetch_current_conditions(place, properties)
    return {
        "office": properties.get("gridId", ""),
        "grid_x": properties.get("gridX"),
        "grid_y": properties.get("gridY"),
        "temperature": place.current_temp,
        "apparent_temperature": place.current_apparent_temp,
        "conditions": place.current_conditions,
        "humidity": place.current_humidity,
        "wind_speed": place.current_wind_speed,
        "wind_gust": place.current_wind_gust,
        "wind_direction": place.current_wind_direction,
        "observed_at": _iso(place.last_observation_time),
    }


def _period_data(period: SimpleNamespace) -> dict[str, Any]:
    return {
        "start": _iso(period.period_start),
        "end": _iso(period.period_end),
        "is_daytime": period.is_daytime,
        "temperature": period.temperature,
        "temperature_unit": period.temperature_unit,
        "wind_speed": period.wind_speed,
        "wind_direction": period.wind_direction,
        "short_forecast": period.short_forecast,
        "detailed_forecast": period.detailed_forecast,
        "precipitation_probability": period.precipitation_probability,
    }


def fetch_forecast_panel(latitude: float, longitude: float) -> list[dict[str, Any]]:
    """Daily forecast for one panel: a list of {date, day, night} dicts."""
    forecast_url = grid_properties(latitude, longitude).get("forecast")
    if not forecast_url:
        return []
    daily = _daily_periods(forecast_url, _timezone_for(latitude, longitude))
    return [
        {
            "date": group["date"].isoformat(),
            "day": _period_data(group["day"]) if group["day"] else None,
            "night": _period_data(group["night"]) if group["night"] else None,
        }
        for group in _group_by_day(daily)
    ]


def fetch_alerts_panel(latitude: float, longitude: float) -> list[dict[str, Any]]:
    """Active NWS alerts for one panel, as plain data."""
    return [
        {
            "event": alert.event,
            "headline": alert.headline,
            "description": alert.description,
            "instruction": alert.instruction,
            "level_note": alert.level_note,
            "severity": alert.severity,
            "urgency": alert.urgency,
            "onset": _iso(alert.onset),
            "expires": _iso(alert.expires),
        }
        for alert in _fetch_alerts(latitude, longitude)
    ]


def is_unsupported_place(exc: BaseException) -> bool:
    """True when the NWS answered 404, which means the point is outside its coverage."""
    return (
        isinstance(exc, requests.HTTPError)
        and exc.response is not None
        and exc.response.status_code == 404
    )


PANELS = ("alerts", "current", "forecast")


def panel_context(panel: str, latitude: float, longitude: float) -> dict[str, Any]:
    """Template context for one place-page panel (raises on upstream failure)."""
    if panel == "alerts":
        return {"active_alerts": _fetch_alerts(latitude, longitude)}

    place = build_place(latitude, longitude)
    properties = grid_properties(latitude, longitude)
    if panel == "current":
        _fetch_current_conditions(place, properties)
        place.nws_office = properties.get("gridId", "")
        return {"location": place}

    forecast_url = properties.get("forecast")
    daily = (
        _daily_periods(forecast_url, _timezone_for(latitude, longitude))
        if forecast_url
        else []
    )
    place.last_forecast_update = timezone.now()
    return {"location": place, "daily_forecasts": _group_by_day(daily)}
