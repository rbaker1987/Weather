import contextlib
import logging
from datetime import date as date_type
from datetime import datetime
from datetime import timezone as dt_timezone

import pytz
import requests
from astral import LocationInfo
from astral.sun import sun
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from timezonefinder import TimezoneFinder

from ..place_service import is_unsupported_place
from ..upstream import get_json
from ..utils.apparent_temperature import calculate_apparent_temperature

# Simple in-memory cache for timezone lookups keyed by rounded lat/lon
_TZ_CACHE: dict[tuple[float, float], str] = {}

GRID_CACHE_SECONDS = 24 * 60 * 60
HOURLY_CACHE_SECONDS = 10 * 60

logger = logging.getLogger("weather")


def _timezone_name(lat: float, lon: float) -> str:
    """IANA time zone name for a point (cached), or "UTC" when it is unknown."""
    key = (round(lat, 2), round(lon, 2))
    tz_name = _TZ_CACHE.get(key)
    if tz_name:
        return tz_name
    try:
        tz_name = TimezoneFinder().timezone_at(lat=lat, lng=lon) or "UTC"
    except Exception:
        return "UTC"
    _TZ_CACHE[key] = tz_name
    return tz_name


class HourlyForecastForLocationAPIView(APIView):
    """
    Returns hourly forecast for a location and date, or next N hours for lat/lon.
    GET params:
      - lat, lon: coordinates (required for next N hours)
      - date: YYYY-MM-DD (optional, for daily modal)
      - hours: int (optional, default 6)
    """

    def get(self, request: Request) -> Response:
        lat = request.GET.get("lat")
        lon = request.GET.get("lon")
        date_str = request.GET.get("date")
        hours_count = int(request.GET.get("hours", 6))

        if not lat or not lon:
            return Response(
                {"error": "lat and lon are required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            lat_f = float(lat)
            lon_f = float(lon)

            tz_name = _timezone_name(lat_f, lon_f)

            # Fetch NWS hourly forecast
            headers = {"User-Agent": "(Weather App, contact@example.com)"}

            # Get grid point
            grid_url = f"https://api.weather.gov/points/{lat_f:.4f},{lon_f:.4f}"
            grid_data = get_json(
                grid_url, headers=headers, timeout=10, ttl=GRID_CACHE_SECONDS
            )

            # Get hourly forecast URL
            hourly_forecast_url = grid_data.get("properties", {}).get("forecastHourly")
            if not hourly_forecast_url:
                return Response(
                    {"error": "Hourly forecast not available"},
                    status=status.HTTP_404_NOT_FOUND,
                )

            # Fetch hourly forecast
            hourly_data = get_json(
                hourly_forecast_url,
                headers=headers,
                timeout=10,
                ttl=HOURLY_CACHE_SECONDS,
            )

            periods = hourly_data.get("properties", {}).get("periods", [])

            # Filter by date if provided
            if date_str:
                target_date = parse_date(date_str)
                if target_date:
                    filtered_periods = [
                        p
                        for p in periods
                        if datetime.fromisoformat(
                            p["startTime"].replace("Z", "+00:00")
                        ).date()
                        == target_date
                    ]
                    periods = filtered_periods

            # Limit to requested number of hours
            periods = periods[:hours_count]

            # Build per-date sunrise/sunset map for all dates present in periods
            sun_events = {}
            unique_dates = set()
            tz = pytz.timezone(tz_name) if tz_name else pytz.UTC
            for p in periods:
                try:
                    dt = datetime.fromisoformat(p["startTime"].replace("Z", "+00:00"))
                    # Convert to local timezone to get correct date key
                    dt_local = dt.astimezone(tz)
                    unique_dates.add(dt_local.date())
                except Exception:
                    continue
            for day in sorted(unique_dates):
                sr, ss = self._compute_sunrise_sunset(day, lat_f, lon_f)
                sun_events[day.isoformat()] = {
                    "sunrise": sr.isoformat(),
                    "sunset": ss.isoformat(),
                }

            # Format for JS
            hours_data = []
            for period in periods:
                start_time = datetime.fromisoformat(
                    period["startTime"].replace("Z", "+00:00")
                )

                # Extract wind gust
                wind_gust = None
                gust_str = period.get("windGust")
                if gust_str:
                    gust_parts = gust_str.split()
                    if gust_parts:
                        try:
                            wind_gust = int(gust_parts[0])
                        except (ValueError, IndexError):
                            wind_gust = None

                # Extract precipitation probability
                precip_prob = None
                pop = period.get("probabilityOfPrecipitation")
                if isinstance(pop, dict):
                    value = pop.get("value")
                    if value is not None:
                        try:
                            precip_prob = int(value)
                        except (ValueError, TypeError):
                            precip_prob = None

                # Extract apparent temperature (feels like)
                apparent_temp = None
                app_temp = period.get("apparentTemperature")
                if isinstance(app_temp, dict):
                    value = app_temp.get("value")
                    if value is not None:
                        try:
                            # Convert from Celsius to Fahrenheit if needed
                            unit = app_temp.get("unitCode", "")
                            if "wmoUnit:degC" in unit:
                                apparent_temp = int((value * 9 / 5) + 32)
                            else:
                                apparent_temp = int(value)
                        except (ValueError, TypeError):
                            apparent_temp = None

                # Calculate apparent temperature if NWS didn't provide it
                if apparent_temp is None:
                    try:
                        temp = period.get("temperature")
                        humidity_data = period.get("relativeHumidity")
                        wind_speed_str = period.get("windSpeed", "")

                        # Extract humidity percentage
                        humidity = None
                        if isinstance(humidity_data, dict):
                            humidity = humidity_data.get("value")

                        # Extract wind speed (format: "10 mph" or "5 to 10 mph")
                        wind_speed = None
                        if wind_speed_str:
                            parts = wind_speed_str.split()
                            if parts:
                                with contextlib.suppress(ValueError, IndexError):
                                    wind_speed = int(parts[0])

                        # Calculate if we have the required data
                        if (
                            temp is not None
                            and humidity is not None
                            and wind_speed is not None
                        ):
                            apparent_temp = calculate_apparent_temperature(
                                temp_f=temp,
                                humidity_pct=humidity,
                                wind_speed_mph=wind_speed,
                            )
                    except Exception as e:
                        logger.debug(f"Could not calculate apparent temperature: {e}")

                # Determine is_daytime using that hour's date-specific sunrise/sunset
                # Use local timezone date to match sun_events keys
                start_time_local = start_time.astimezone(tz)
                day_key = start_time_local.date().isoformat()
                sr_raw = sun_events.get(day_key, {}).get("sunrise")
                ss_raw = sun_events.get(day_key, {}).get("sunset")
                if sr_raw and ss_raw:
                    sr_dt = datetime.fromisoformat(sr_raw)
                    ss_dt = datetime.fromisoformat(ss_raw)
                    is_daytime = sr_dt <= start_time < ss_dt
                else:
                    # Fallback simple rule
                    is_daytime = 6 <= start_time.hour < 18

                hours_data.append(
                    {
                        "time": start_time.strftime("%I %p").lstrip("0"),
                        "start": start_time.isoformat(),
                        "temp": period.get("temperature", "N/A"),
                        "apparentTemp": apparent_temp,
                        "condition": period.get("shortForecast", "N/A"),
                        "icon": self._get_weather_icon(
                            period.get("shortForecast", ""), is_daytime
                        ),
                        "wind": period.get("windSpeed", ""),
                        "windDir": period.get("windDirection", ""),
                        "windGust": wind_gust,
                        "pop": precip_prob,
                    }
                )

            return Response(
                {"hours": hours_data, "sun_events": sun_events, "timezone": tz_name},
                status=status.HTTP_200_OK,
            )

        except requests.RequestException as e:
            if is_unsupported_place(e):
                return Response(
                    {
                        "error": "The National Weather Service does not cover this location.",
                        "unsupported": True,
                    },
                    status=status.HTTP_404_NOT_FOUND,
                )
            logger.error(f"NWS API error: {e}")
            return Response(
                {"error": "Failed to fetch forecast data"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        except Exception as e:
            logger.error(f"Error processing hourly forecast: {e}")
            return Response(
                {"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    def _get_weather_icon(self, conditions: str, is_daytime: bool = True) -> str:
        """Return Font Awesome icon name for weather condition."""
        c = conditions.lower()
        if "storm" in c or "thunder" in c or "t-storm" in c:
            return "bolt"
        if "ice" in c or "icy" in c or "freezing" in c or "sleet" in c:
            return "cloud-meatball"  # Frozen falling precip (sleet/freezing rain)
        if "snow" in c or "flurries" in c or "blizzard" in c:
            return "snowflake"
        if "fog" in c or "mist" in c or "haze" in c:
            return "smog"
        if "rain" in c or "shower" in c or "drizzle" in c:
            return "cloud-rain"
        if "wind" in c and "cloudy" not in c:
            return "wind"
        if "partly" in c:
            return "cloud-sun" if is_daytime else "cloud-moon"
        if "sunny" in c or "clear" in c or "fair" in c:
            return "sun" if is_daytime else "moon"
        if "cloud" in c or "overcast" in c:
            return "cloud"
        return "cloud-sun" if is_daytime else "cloud-moon"

    def _compute_sunrise_sunset(
        self, date: date_type, lat: float, lon: float
    ) -> tuple[datetime, datetime]:
        """Calculate sunrise and sunset times using Astral library for accuracy.

        Returns UTC datetime objects for sunrise and sunset.
        """
        try:
            # Create location info (name doesn't matter for calculation)
            location = LocationInfo(latitude=lat, longitude=lon)

            # Ask for the events of the place's own calendar day, then return them in
            # UTC. Asking for the UTC day pairs the morning's sunrise with the previous
            # evening's sunset wherever sunset falls after 00:00 UTC (the western US
            # all year, the rest of the US in summer), so every hour read as night.
            s = sun(location.observer, date=date, tzinfo=_timezone_name(lat, lon))

            sunrise_dt = s["sunrise"].astimezone(dt_timezone.utc)
            sunset_dt = s["sunset"].astimezone(dt_timezone.utc)

            return sunrise_dt, sunset_dt

        except Exception as e:
            logger.warning(
                f"Astral sun calculation failed for {date} at lat={lat}, lon={lon}: {e}. Using fallback."
            )
            # Fallback: simple approximation (6 AM and 6 PM UTC)
            sunrise_dt = datetime(
                date.year, date.month, date.day, 6, 0, 0, tzinfo=dt_timezone.utc
            )
            sunset_dt = datetime(
                date.year, date.month, date.day, 18, 0, 0, tzinfo=dt_timezone.utc
            )
            return sunrise_dt, sunset_dt
