"""API endpoint for fetching weather model comparison data."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from weather import model_runs
from weather.upstream import get_json

logger = logging.getLogger("weather")

MODEL_CACHE_SECONDS = 10 * 60


def parse_comparison_query(
    request: Request,
) -> tuple[float, float, list[str], int] | Response:
    """Validate ``latitude``, ``longitude``, ``models`` and ``forecast_days``."""
    lat_param = request.query_params.get("latitude")
    lon_param = request.query_params.get("longitude")
    models_param = request.query_params.get("models", "")
    days_param = request.query_params.get("forecast_days", "7")

    if not lat_param or not lon_param:
        return Response(
            {
                "status": "error",
                "error": "latitude and longitude parameters are required",
            },
            status=400,
        )
    if not models_param:
        return Response(
            {"status": "error", "error": "models parameter is required"}, status=400
        )
    try:
        lat = float(lat_param)
        lon = float(lon_param)
        forecast_days = int(days_param)
        models = [m.strip().upper() for m in models_param.split(",") if m.strip()]
    except (ValueError, TypeError):
        return Response(
            {
                "status": "error",
                "error": "Invalid latitude, longitude, or forecast_days",
            },
            status=400,
        )
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return Response(
            {"status": "error", "error": "Invalid latitude or longitude range"},
            status=400,
        )
    if not (1 <= forecast_days <= 16):
        return Response(
            {"status": "error", "error": "forecast_days must be between 1 and 16"},
            status=400,
        )
    return lat, lon, models, forecast_days


class ModelComparisonAPIView(APIView):
    """API view to fetch weather model data from Open-Meteo."""

    permission_classes = []  # Public endpoint

    # Model configurations with their endpoints and parameters
    MODEL_CONFIGS: dict[str, dict[str, Any]] = {
        "GFS": {
            "url": "https://api.open-meteo.com/v1/gfs",
            "max_days": 16,
        },
        "ICON": {
            "url": "https://api.open-meteo.com/v1/dwd-icon",
            "max_days": 7,
        },
        "ECMWF": {
            "url": "https://api.open-meteo.com/v1/ecmwf",
            "max_days": 10,
        },
        "AIFS": {
            "url": "https://api.open-meteo.com/v1/forecast",
            "max_days": 10,
            "models": "ecmwf_aifs025",
        },
        "GEM": {
            "url": "https://api.open-meteo.com/v1/gem",
            "max_days": 10,
        },
        "HRRR": {
            "url": "https://api.open-meteo.com/v1/forecast",
            "max_days": 2,
            "models": "ncep_hrrr_conus",
        },
        # RRFS replaced NAM on 2026-11-03: 84 h from the 00/06/12/18Z runs.
        "RRFS": {
            "url": "https://api.open-meteo.com/v1/forecast",
            "max_days": 4,
            "models": "ncep_rrfs_conus",
        },
        "RRFS-NA": {
            "url": "https://api.open-meteo.com/v1/forecast",
            "max_days": 4,
            "models": "ncep_rrfs_north_america",
        },
        "RGEM": {
            "url": "https://api.open-meteo.com/v1/gem",
            "max_days": 2,
            "models": "cmc_gem_rdps",
        },
        "NBM": {
            "url": "https://api.open-meteo.com/v1/gfs",
            "max_days": 11,
            "models": "ncep_nbm_conus",
        },
    }

    @staticmethod
    def request_params(
        config: dict[str, Any], lat: float, lon: float, forecast_days: int
    ) -> dict[str, Any]:
        """The Open-Meteo query for one model."""
        params: dict[str, Any] = {
            "latitude": lat,
            "longitude": lon,
            "hourly": "temperature_2m,temperature_925hPa,temperature_850hPa,precipitation",
            "temperature_unit": "fahrenheit",
            "precipitation_unit": "mm",
            "timezone": "auto",
            "forecast_days": min(forecast_days, config["max_days"]),
        }
        if "models" in config:
            params["models"] = config["models"]
        return params

    def fetch_model_data(
        self,
        model_name: str,
        lat: float,
        lon: float,
        forecast_days: int,
    ) -> dict:
        """Fetch data for a single model."""
        config = self.MODEL_CONFIGS.get(model_name)
        if not config:
            return {"name": model_name, "data": None, "error": "Unknown model"}

        # Skip if location outside declared bounding box (region-limited model)
        bb = config.get("bounding_box")
        if bb and not (
            bb["min_lat"] <= lat <= bb["max_lat"]
            and bb["min_lon"] <= lon <= bb["max_lon"]
        ):
            return {
                "name": model_name,
                "data": None,
                "error": None,
                "skipped": "Outside domain",
            }

        params = self.request_params(config, lat, lon, forecast_days)

        # Add cache-busting headers to ensure latest data
        headers = {
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
        }

        # Open-Meteo's series starts at local midnight, not at the run start, so the run
        # comes from the model's metadata. Keying the cache by run means cached data is
        # never labeled with a newer run, and a new run is fetched as soon as it appears.
        try:
            run = model_runs.latest_run(model_name)
        except Exception as exc:  # a missing label must not cost the model's data
            logger.warning(f"Run time lookup failed for {model_name}: {exc}")
            run = None
        run_time = run.isoformat() if run else None

        try:
            data = get_json(
                config["url"],
                params=params,
                headers=headers,
                timeout=10.0,
                ttl=MODEL_CACHE_SECONDS,
                cacheable=lambda payload: "error" not in payload,
                cache_salt=run_time or "",
            )

            # Check for API errors
            if "error" in data:
                logger.warning(
                    f"API error for {model_name}: {data.get('reason', 'Unknown')}"
                )
                return {"name": model_name, "data": None, "error": data.get("reason")}

            return {
                "name": model_name,
                "data": data,
                "error": None,
                "skipped": None,
                "run_time": run_time,
            }

        except requests.Timeout:
            logger.error(f"Timeout fetching {model_name} data")
            return {
                "name": model_name,
                "data": None,
                "error": "Timeout",
                "skipped": None,
            }
        except requests.HTTPError as e:
            logger.error(f"HTTP error fetching {model_name}: {e}")
            return {
                "name": model_name,
                "data": None,
                "error": f"HTTP {e.response.status_code}",
                "skipped": None,
            }
        except Exception as e:
            logger.error(f"Error fetching {model_name} data: {e}")
            return {"name": model_name, "data": None, "error": str(e), "skipped": None}

    def fetch_all_models(
        self, models: list[str], lat: float, lon: float, forecast_days: int
    ) -> list[dict]:
        """Fetch data for specified models."""
        if not models:
            return []
        # Each model is an independent upstream call; run them concurrently.
        with ThreadPoolExecutor(max_workers=len(models)) as pool:
            return list(
                pool.map(
                    lambda name: self.fetch_model_data(name, lat, lon, forecast_days),
                    models,
                )
            )

    def get(self, request: Request) -> Response:
        """Handle GET request for model comparison data."""
        parsed = parse_comparison_query(request)
        if isinstance(parsed, Response):
            return parsed
        lat, lon, models, forecast_days = parsed

        # Fetch all model data
        try:
            results = self.fetch_all_models(models, lat, lon, forecast_days)

            # Apply precipitation classification to each model using simple temperature logic
            for result in results:
                if result.get("data") and result.get("data", {}).get("hourly"):
                    hourly = result["data"]["hourly"]
                    temps = hourly.get("temperature_2m", [])
                    precips = hourly.get("precipitation", [])

                    if temps and precips:
                        precip_types = []
                        slrs = []

                        # Simple temperature-based classification for each hour
                        for i in range(len(precips)):
                            temp_f = temps[i] if i < len(temps) else None

                            # Classify based on temperature
                            if temp_f is not None:
                                if temp_f < 28:  # -2.2°C
                                    ptype = "snow"
                                    slr = 15.0
                                elif temp_f < 32:  # 0°C
                                    ptype = "sleet"
                                    slr = 2.0
                                elif temp_f < 37:  # 2.8°C
                                    ptype = "freezing_rain"
                                    slr = 0.3
                                else:
                                    ptype = "rain"
                                    slr = 1.0
                            else:
                                ptype = "rain"
                                slr = 1.0

                            precip_types.append(ptype)
                            slrs.append(slr)

                        # Add to hourly data
                        result["data"]["hourly"]["precip_type"] = precip_types
                        result["data"]["hourly"]["snow_liquid_ratio"] = slrs

            return Response({"status": "success", "models": results})
        except Exception as e:
            logger.error(f"Error fetching model data: {e}")
            import traceback

            traceback.print_exc()
            return Response(
                {"status": "error", "error": "Failed to fetch model data"}, status=500
            )


def _run_time(model_name: str) -> str | None:
    try:
        run = model_runs.latest_run(model_name)
    except Exception as exc:  # a missing label must not cost the model's data
        logger.warning(f"Run time lookup failed for {model_name}: {exc}")
        return None
    return run.isoformat() if run else None


class ModelComparisonRequestAPIView(APIView):
    """GET /api/model-comparison/request/?latitude=&longitude=&models=&forecast_days=

    Returns each model's Open-Meteo URL, parameters and latest run time, so the
    visitor's browser fetches the forecasts from its own address. Open-Meteo limits
    free use by address, and the server's address is shared with other apps on the
    host, so server-side fetches were often refused (HTTP 429).
    """

    permission_classes = []  # Public endpoint

    def get(self, request: Request) -> Response:
        parsed = parse_comparison_query(request)
        if isinstance(parsed, Response):
            return parsed
        lat, lon, models, forecast_days = parsed
        configs = ModelComparisonAPIView.MODEL_CONFIGS
        known = [name for name in models if name in configs]
        with ThreadPoolExecutor(max_workers=max(1, len(known))) as pool:
            run_times = dict(zip(known, pool.map(_run_time, known), strict=True))

        plans: list[dict[str, Any]] = []
        for name in models:
            config = configs.get(name)
            if config is None:
                plans.append({"name": name, "error": "Unknown model"})
                continue
            plans.append(
                {
                    "name": name,
                    "url": config["url"],
                    "params": ModelComparisonAPIView.request_params(
                        config, lat, lon, forecast_days
                    ),
                    "run_time": run_times.get(name),
                    "error": None,
                }
            )
        return Response({"status": "success", "models": plans})
