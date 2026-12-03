"""Sunrise and sunset in the hourly API belong to the place's own calendar day."""

from datetime import date, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.test import Client

from weather.api.hourly_forecast_api import (
    _TZ_CACHE,
    HourlyForecastForLocationAPIView,
    _timezone_name,
)

LOS_ANGELES = (34.05, -118.25)
TYLER = (32.35, -95.30)


class Response:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload

    def raise_for_status(self):
        return None


@pytest.fixture(autouse=True)
def _clear_timezone_cache():
    _TZ_CACHE.clear()
    yield
    _TZ_CACHE.clear()


def _sun_times(day, lat, lon, tz_name):
    with patch("weather.api.hourly_forecast_api.TimezoneFinder") as finder:
        finder.return_value.timezone_at.return_value = tz_name
        return HourlyForecastForLocationAPIView()._compute_sunrise_sunset(day, lat, lon)


@pytest.mark.parametrize(
    ("day", "place", "tz_name"),
    [
        # Sunset is after 00:00 UTC: Los Angeles in winter, Tyler in summer.
        (date(2026, 12, 3), LOS_ANGELES, "America/Los_Angeles"),
        (date(2026, 6, 21), TYLER, "America/Chicago"),
        # Sunset is before 00:00 UTC, which already worked.
        (date(2026, 12, 3), TYLER, "America/Chicago"),
    ],
)
def test_sunrise_and_sunset_fall_on_the_local_day(day, place, tz_name):
    sunrise, sunset = _sun_times(day, *place, tz_name)

    local = ZoneInfo(tz_name)
    assert sunrise.tzinfo == timezone.utc
    assert sunset.tzinfo == timezone.utc
    assert sunrise.astimezone(local).date() == day
    assert sunset.astimezone(local).date() == day
    assert 5 <= sunrise.astimezone(local).hour <= 8
    assert 16 <= sunset.astimezone(local).hour <= 21
    assert timedelta(hours=9) < sunset - sunrise < timedelta(hours=15)


@pytest.mark.django_db
def test_summer_afternoon_hours_are_daytime():
    periods = [
        {
            "startTime": "2026-06-21T12:00:00-05:00",
            "temperature": 92,
            "shortForecast": "Sunny",
            "windSpeed": "5 mph",
        },
        {
            "startTime": "2026-06-21T22:00:00-05:00",
            "temperature": 78,
            "shortForecast": "Clear",
            "windSpeed": "5 mph",
        },
    ]
    with (
        patch(
            "weather.api.hourly_forecast_api.requests.get",
            side_effect=[
                Response({"properties": {"forecastHourly": "hourly-url"}}),
                Response({"properties": {"periods": periods}}),
            ],
        ),
        patch("weather.api.hourly_forecast_api.TimezoneFinder") as finder,
    ):
        finder.return_value.timezone_at.return_value = "America/Chicago"
        response = Client().get(f"/api/hourly_forecast/?lat={TYLER[0]}&lon={TYLER[1]}")

    assert response.status_code == 200
    payload = response.json()
    assert [hour["icon"] for hour in payload["hours"]] == ["sun", "moon"]
    events = payload["sun_events"]["2026-06-21"]
    assert events["sunrise"] < events["sunset"]


def test_timezone_name_is_cached_and_falls_back_to_utc():
    with patch("weather.api.hourly_forecast_api.TimezoneFinder") as finder:
        finder.return_value.timezone_at.return_value = "America/Denver"
        assert _timezone_name(36.29, -105.62) == "America/Denver"
        assert _timezone_name(36.291, -105.619) == "America/Denver"
        finder.return_value.timezone_at.assert_called_once()

        finder.return_value.timezone_at.side_effect = RuntimeError("lookup failed")
        assert _timezone_name(0.5, 0.5) == "UTC"
        assert (0.5, 0.5) not in _TZ_CACHE
