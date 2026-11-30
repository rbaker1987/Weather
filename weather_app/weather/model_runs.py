"""Start time of each model's latest run, from Open-Meteo's per-model metadata.

Open-Meteo's forecast responses start at local midnight, not at the run start, so the
run time cannot be read from the first hourly timestamp. Each model domain publishes a
small ``meta.json`` whose ``last_run_initialisation_time`` (Unix seconds, UTC) is the
start of the newest run it serves.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import requests

from . import upstream

logger = logging.getLogger(__name__)

META_URL = "https://api.open-meteo.com/data/{domain}/static/meta.json"
# Short: it is read right after a fresh forecast fetch, and an older cached copy would
# label new data with the previous run (HRRR and NBM run hourly).
META_CACHE_SECONDS = 60

# The Open-Meteo domain behind each model name the app shows. Checked 2026-11-30: the
# GEM domains moved to the "_15km" / "_10km" names (the old ones stopped in May 2026).
META_DOMAINS = {
    "GFS": "ncep_gfs025",
    "ICON": "dwd_icon",
    "ECMWF": "ecmwf_ifs025",
    "AIFS": "ecmwf_aifs025_single",
    "GEM": "cmc_gem_gdps_15km",
    "HRRR": "ncep_hrrr_conus",
    "RRFS": "ncep_rrfs_conus",
    "RRFS-NA": "ncep_rrfs_north_america",
    "RGEM": "cmc_gem_rdps_10km",
    "NBM": "ncep_nbm_conus",
}


def _has_run_time(meta: object) -> bool:
    return isinstance(meta, dict) and "last_run_initialisation_time" in meta


def latest_run(model_name: str) -> datetime | None:
    """Return the UTC start of ``model_name``'s latest run, or ``None`` if unknown."""
    domain = META_DOMAINS.get(model_name.upper())
    if domain is None:
        return None
    try:
        meta = upstream.get_json(
            META_URL.format(domain=domain),
            timeout=5,
            ttl=META_CACHE_SECONDS,
            cacheable=_has_run_time,
        )
        return datetime.fromtimestamp(int(meta["last_run_initialisation_time"]), UTC)
    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
        OverflowError,
        OSError,
    ) as exc:
        logger.warning("Could not read the latest %s run time: %s", model_name, exc)
        return None


def parse_run_time(value: object) -> datetime | None:
    """Parse a run time stored as an ISO string (as cached), or return ``None``."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None
