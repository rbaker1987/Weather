"""One model run at one place, shaped for a meteogram.

Past runs come from Open-Meteo's Single Runs API (``run=``, the run's UTC start), whose
hourly series starts at the run start. The newest run is often not archived yet, so it
comes from the forecast API instead (which also has more pressure levels); hours before
the run start are dropped there, because the forecast API fills them from older runs.

Facts checked against Open-Meteo on 2026-11-30:

- Archived runs: every 6 hours for most models, 00Z and 12Z for GEM, every 3 hours for
  HRRR and NBM (which run hourly; only their latest hourly run is offered). The archive
  can lag the newest run by one cycle and has occasional gaps.
- Archive starts: 2026-04-02 for most models, RGEM 2026-04-04, GEM 2026-08-19, RRFS
  2026-09-27.
- Run length varies by cycle (ICON 180 h at 00/12Z but 120 h at 06/18Z), so trailing
  empty hours are trimmed rather than assumed.
- The archive keeps 10 pressure levels (1000 to 200 hPa); NBM has none.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import requests
from django.core.cache import cache

from . import model_runs, upstream

logger = logging.getLogger(__name__)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
SINGLE_RUNS_URL = "https://single-runs-api.open-meteo.com/v1/forecast"
LATEST_CACHE_SECONDS = 10 * 60
PAST_RUN_CACHE_SECONDS = 24 * 60 * 60
RUNS_LOOKBACK = timedelta(days=7)
TIMEOUT = 30
METERS_TO_FEET = 3.28084

SURFACE_FIELDS = (
    "temperature_2m",
    "dew_point_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "precipitation",
    "rain",
    "showers",
    "snowfall",
    "weather_code",
    "cloud_cover",
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
    "pressure_msl",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "cape",
    "lifted_index",
    "freezing_level_height",
)
LEVELS = (1000, 975, 950, 925, 900, 850, 800, 700, 600, 500, 400, 300, 250, 200)
LEVEL_FIELDS = ("temperature", "relative_humidity", "wind_speed", "wind_direction")


@dataclass(frozen=True)
class MeteogramModel:
    name: str
    model_id: str  # Open-Meteo model id, the same on both APIs
    cycle_hours: int  # hours between archived runs, counted from 00Z
    forecast_hours: int  # length of the longest run
    archive_start: date


MODELS = {
    model.name: model
    for model in (
        MeteogramModel("GFS", "gfs_global", 6, 384, date(2026, 4, 2)),
        MeteogramModel("ICON", "icon_global", 6, 180, date(2026, 4, 2)),
        MeteogramModel("ECMWF", "ecmwf_ifs025", 6, 360, date(2026, 4, 2)),
        MeteogramModel("AIFS", "ecmwf_aifs025_single", 6, 360, date(2026, 4, 2)),
        MeteogramModel("GEM", "gem_global", 12, 240, date(2026, 8, 19)),
        MeteogramModel("RGEM", "cmc_gem_rdps", 6, 84, date(2026, 4, 4)),
        MeteogramModel("HRRR", "ncep_hrrr_conus", 3, 48, date(2026, 4, 2)),
        MeteogramModel("RRFS", "ncep_rrfs_conus", 6, 84, date(2026, 9, 27)),
        MeteogramModel("RRFS-NA", "ncep_rrfs_north_america", 6, 84, date(2026, 9, 27)),
        MeteogramModel("NBM", "ncep_nbm_conus", 3, 264, date(2026, 4, 2)),
    )
}


class MeteogramError(Exception):
    """Base error; ``status`` is the HTTP status the API should answer with.

    ``user_message`` is written here for the user and never holds upstream error text,
    so the API returns it instead of the exception's string form.
    """

    status = 502

    def __init__(self, user_message: str):
        super().__init__(user_message)
        self.user_message = user_message


class InvalidRequestError(MeteogramError):
    status = 400


class RunUnavailableError(MeteogramError):
    status = 404


class UpstreamError(MeteogramError):
    status = 502


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%MZ")


def get_model(name: object) -> MeteogramModel:
    model = MODELS.get(str(name or "").strip().upper())
    if model is None:
        raise InvalidRequestError(f"model must be one of: {', '.join(MODELS)}")
    return model


def parse_run(value: object) -> datetime | None:
    """Parse a run start (UTC), or return ``None`` for the latest run.

    Accepts ``2026-11-30T12:00``, ``2026-11-30T12``, an optional ``Z`` or offset, and
    ``latest`` or an empty value.
    """
    text = str(value or "").strip()
    if text.lower() in ("", "latest"):
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1]
    if len(text) == 13:  # 2026-11-30T12
        text += ":00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise InvalidRequestError("run must look like 2026-11-30T12:00 (UTC)") from exc
    parsed = (
        parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    )
    if parsed.minute or parsed.second or parsed.microsecond:
        raise InvalidRequestError("run must start on the hour")
    return parsed


def resolve_run(
    model: MeteogramModel, requested: datetime | None, now: datetime
) -> tuple[datetime, bool]:
    """Return ``(run start, is_latest)`` or raise if the run cannot exist."""
    latest = model_runs.latest_run(model.name)
    if requested is None:
        if latest is None:
            raise UpstreamError(f"The latest {model.name} run time is unavailable")
        return latest, True
    if requested > now:
        raise InvalidRequestError("run is in the future")
    if latest is not None and requested == latest:
        return latest, True
    if requested.date() < model.archive_start:
        raise RunUnavailableError(
            f"The {model.name} archive starts on {model.archive_start.isoformat()}"
        )
    if requested.hour % model.cycle_hours:
        raise InvalidRequestError(
            f"{model.name} runs are kept every {model.cycle_hours} hours from 00Z"
        )
    if latest is not None and requested > latest:
        raise RunUnavailableError(
            f"This {model.name} run is not out yet; the latest is {_iso(latest)}"
        )
    return requested, False


def _request_params(
    model: MeteogramModel, run: datetime, latest: bool, lat: float, lon: float
) -> tuple[str, dict[str, Any]]:
    hourly = list(SURFACE_FIELDS) + [
        f"{field}_{level}hPa" for level in LEVELS for field in LEVEL_FIELDS
    ]
    params: dict[str, Any] = {
        "latitude": lat,
        "longitude": lon,
        "models": model.model_id,
        "hourly": ",".join(hourly),
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timeformat": "unixtime",
        "timezone": "auto",
    }
    days = math.ceil((model.forecast_hours + 1) / 24)
    if latest:
        # The series starts at local midnight; one past day covers a run that began
        # before it (places east of UTC).
        params |= {"past_days": 1, "forecast_days": min(16, days + 1)}
        return FORECAST_URL, params
    params |= {"run": run.strftime("%Y-%m-%dT%H:%M"), "forecast_days": min(16, days)}
    return SINGLE_RUNS_URL, params


def _upstream_reason(exc: requests.HTTPError) -> str:
    try:
        return str(exc.response.json().get("reason") or "")
    except (AttributeError, ValueError):
        return ""


def _fetch(
    model: MeteogramModel, run: datetime, latest: bool, lat: float, lon: float
) -> dict[str, Any]:
    url, params = _request_params(model, run, latest, lat, lon)
    try:
        payload = upstream.get_json(url, params=params, timeout=TIMEOUT)
    except requests.HTTPError as exc:
        reason = _upstream_reason(exc).lower()
        if "not available" in reason:
            raise RunUnavailableError(
                f"Open-Meteo has no {model.name} {_iso(run)} run in its archive "
                "(it may not be archived yet, or the archive has a gap)"
            ) from exc
        if "no data is available for this location" in reason:
            raise RunUnavailableError(
                f"{model.name} does not cover this location"
            ) from exc
        logger.warning("Meteogram upstream error for %s: %s", model.name, exc)
        raise UpstreamError("The model data service returned an error") from exc
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Meteogram fetch failed for %s: %s", model.name, exc)
        raise UpstreamError("The model data service is unavailable") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("hourly"), dict):
        raise UpstreamError("The model data service returned no hourly data")
    return payload


def _has_data(values: list[Any]) -> bool:
    return any(value is not None for value in values)


def shape(
    payload: dict[str, Any], model: MeteogramModel, run: datetime, latest: bool
) -> dict[str, Any]:
    """Cut the upstream series to this run and drop fields without data."""
    hourly = payload["hourly"]
    units = payload.get("hourly_units") or {}
    times = hourly.get("time") or []
    start = int(run.timestamp())
    end = start + model.forecast_hours * 3600
    keep = [i for i, t in enumerate(times) if start <= t <= end]

    series = {
        key: [values[i] if i < len(values) else None for i in keep]
        for key, values in hourly.items()
        if key != "time" and isinstance(values, list)
    }
    last = max(
        (
            i
            for values in series.values()
            for i, v in enumerate(values)
            if v is not None
        ),
        default=-1,
    )
    if last < 0:
        raise RunUnavailableError(
            f"{model.name} has no data here for the {_iso(run)} run"
        )
    keep = keep[: last + 1]
    series = {key: values[: last + 1] for key, values in series.items()}

    surface = {
        field: series[field]
        for field in SURFACE_FIELDS
        if field in series and _has_data(series[field])
    }
    surface_units = {field: units.get(field) for field in surface}
    if "freezing_level_height" in surface:
        surface["freezing_level_height"] = [
            None if v is None else round(v * METERS_TO_FEET)
            for v in surface["freezing_level_height"]
        ]
        surface_units["freezing_level_height"] = "ft"

    profiles: dict[str, dict[str, list[Any]]] = {}
    level_units: dict[str, Any] = {}
    levels = []
    for level in LEVELS:
        found = False
        for field in LEVEL_FIELDS:
            key = f"{field}_{level}hPa"
            if key in series and _has_data(series[key]):
                profiles.setdefault(field, {})[str(level)] = series[key]
                level_units.setdefault(field, units.get(key))
                found = True
        if found:
            levels.append(level)

    elevation = payload.get("elevation")
    return {
        "model": model.name,
        "model_id": model.model_id,
        "run": _iso(run),
        "latest": latest,
        "source": "forecast" if latest else "archive",
        "latitude": payload.get("latitude"),
        "longitude": payload.get("longitude"),
        "elevation_ft": None
        if elevation is None
        else round(elevation * METERS_TO_FEET),
        "timezone": payload.get("timezone"),
        "timezone_abbreviation": payload.get("timezone_abbreviation"),
        "utc_offset_seconds": payload.get("utc_offset_seconds"),
        "times": [_iso(datetime.fromtimestamp(times[i], UTC)) for i in keep],
        "hours": [(times[i] - start) // 3600 for i in keep],
        "surface": surface,
        "levels": levels,
        "profiles": profiles,
        "units": {"surface": surface_units, "levels": level_units},
        "missing": [field for field in SURFACE_FIELDS if field not in surface],
    }


def get_meteogram(
    model_name: object,
    lat: float,
    lon: float,
    run_value: object = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return one run of one model at one place, ready for the meteogram page."""
    model = get_model(model_name)
    run, latest = resolve_run(model, parse_run(run_value), now or datetime.now(UTC))
    lat, lon = round(lat, 4), round(lon, 4)
    key = f"meteogram:v1:{model.name}:{_iso(run)}:{lat}:{lon}"
    cached: dict[str, Any] | None = cache.get(key)
    if cached is not None:
        return cached
    result = shape(_fetch(model, run, latest, lat, lon), model, run, latest)
    cache.set(key, result, LATEST_CACHE_SECONDS if latest else PAST_RUN_CACHE_SECONDS)
    return result


def plan_request(
    model_name: object,
    lat: float,
    lon: float,
    run_value: object = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """The Open-Meteo request for one run, for the visitor's browser to send.

    Open-Meteo limits free use by the address a request comes from, and the server's
    address is shared with other apps on the host, so the page fetches the data itself
    and shapes it the way ``shape`` does. Only the run lookup (a small metadata read)
    happens here.
    """
    model = get_model(model_name)
    run, latest = resolve_run(model, parse_run(run_value), now or datetime.now(UTC))
    url, params = _request_params(model, run, latest, round(lat, 4), round(lon, 4))
    return {
        "model": model.name,
        "model_id": model.model_id,
        "run": _iso(run),
        "latest": latest,
        "forecast_hours": model.forecast_hours,
        "url": url,
        "params": params,
    }


def list_runs(model_name: object, *, now: datetime | None = None) -> dict[str, Any]:
    """Runs of the last 7 days, newest first; the newest may not be archived yet."""
    model = get_model(model_name)
    now = now or datetime.now(UTC)
    latest = model_runs.latest_run(model.name)
    anchor = latest or now
    step = model.cycle_hours * 3600
    moment = datetime.fromtimestamp(int(anchor.timestamp()) // step * step, UTC)
    oldest = anchor - RUNS_LOOKBACK
    runs = [latest] if latest is not None else []
    while moment >= oldest and moment.date() >= model.archive_start:
        if moment != latest:
            runs.append(moment)
        moment -= timedelta(seconds=step)
    return {
        "model": model.name,
        "cycle_hours": model.cycle_hours,
        "forecast_hours": model.forecast_hours,
        "archive_start": model.archive_start.isoformat(),
        "latest": None if latest is None else _iso(latest),
        "runs": [{"run": _iso(run), "latest": run == latest} for run in runs],
    }
