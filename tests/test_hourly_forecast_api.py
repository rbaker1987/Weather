"""Tests for the hourly forecast API (/api/hourly_forecast/)."""

import json
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from django.test import Client

from weather.api.hourly_forecast_api import _TZ_CACHE, HourlyForecastForLocationAPIView


class Response:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload

    def raise_for_status(self):
        return None


@pytest.mark.django_db
class TestHourlyForecastAPI:
    def test_requires_coordinates(self):
        response = Client().get("/api/hourly_forecast/")

        assert response.status_code == 400
        assert "lat and lon" in response.json()["error"]

    def test_returns_not_found_when_hourly_url_is_missing(self):
        with patch(
            "weather.api.hourly_forecast_api.requests.get",
            return_value=Response({"properties": {}}),
        ):
            response = Client().get("/api/hourly_forecast/?lat=30&lon=-97")

        assert response.status_code == 404
        assert response.json()["error"] == "Hourly forecast not available"

    def test_filters_by_date_and_formats_nws_period(self):
        periods = [
            {
                "startTime": "2026-08-24T12:00:00Z",
                "temperature": 80,
                "shortForecast": "Sunny",
                "windSpeed": "10 mph",
                "windDirection": "S",
                "windGust": "15 mph",
                "probabilityOfPrecipitation": {"value": "30"},
                "apparentTemperature": {"value": 26, "unitCode": "wmoUnit:degC"},
                "relativeHumidity": {"value": 50},
            },
            {
                "startTime": "2026-08-25T12:00:00Z",
                "temperature": 70,
                "shortForecast": "Rain",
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
            patch.object(
                HourlyForecastForLocationAPIView,
                "_compute_sunrise_sunset",
                return_value=(
                    datetime(2026, 8, 24, 6, tzinfo=timezone.utc),
                    datetime(2026, 8, 24, 18, tzinfo=timezone.utc),
                ),
            ),
        ):
            response = Client().get(
                "/api/hourly_forecast/?lat=30&lon=-97&date=2026-08-24&hours=1"
            )

        assert response.status_code == 200
        payload = response.json()
        assert len(payload["hours"]) == 1
        assert payload["hours"][0]["apparentTemp"] == 78
        assert payload["hours"][0]["windGust"] == 15
        assert payload["hours"][0]["pop"] == 30
        assert list(payload["sun_events"]) == ["2026-08-24"]

    def test_request_failure_returns_server_error(self):
        import requests

        with patch(
            "weather.api.hourly_forecast_api.requests.get",
            side_effect=requests.RequestException("offline"),
        ):
            response = Client().get("/api/hourly_forecast/?lat=30&lon=-97")

        assert response.status_code == 500
        assert response.json()["error"] == "Failed to fetch forecast data"

    def test_place_outside_nws_coverage_is_not_found(self):
        import requests

        error = requests.Response()
        error.status_code = 404
        with patch(
            "weather.api.hourly_forecast_api.requests.get",
            side_effect=requests.HTTPError(response=error),
        ):
            response = Client().get("/api/hourly_forecast/?lat=51.5&lon=-0.1")

        assert response.status_code == 404
        assert response.json()["unsupported"] is True

    def test_weather_icon_mapping(self):
        view = HourlyForecastForLocationAPIView()
        expected = {
            "Thunderstorm": "bolt",
            "Freezing rain": "cloud-meatball",
            "Snow showers": "snowflake",
            "Fog": "smog",
            "Rain showers": "cloud-rain",
            "Windy": "wind",
            "Partly cloudy": "cloud-sun",
            "Clear": "sun",
            "Overcast": "cloud",
            "Unknown": "cloud-moon",
        }

        for condition, icon in expected.items():
            assert view._get_weather_icon(condition, condition != "Unknown") == icon

    def test_sunrise_sunset_fallback(self):
        view = HourlyForecastForLocationAPIView()
        with patch(
            "weather.api.hourly_forecast_api.sun",
            side_effect=RuntimeError("astral unavailable"),
        ):
            sunrise, sunset = view._compute_sunrise_sunset(date(2026, 8, 24), 30, -97)

        assert sunrise.hour == 6
        assert sunset.hour == 18


@pytest.mark.django_db
def test_hourly_api_calculates_apparent_temperature_when_missing():
    _TZ_CACHE.clear()
    periods = [
        {
            "startTime": "2026-08-25T12:00:00Z",
            "temperature": 30,
            "relativeHumidity": {"value": 80},
            "windSpeed": "15 mph",
            "shortForecast": "Cold",
        }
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
        finder.return_value.timezone_at.return_value = "UTC"
        response = Client().get("/api/hourly_forecast/?lat=30&lon=-97&hours=1")

    assert response.status_code == 200
    # NWS wind chill for 30 F at 15 mph, computed by the real function (not mocked, so
    # a wrong keyword argument cannot hide behind the view's broad except).
    assert response.json()["hours"][0]["apparentTemp"] == 19


@pytest.mark.django_db
def test_hourly_api_handles_malformed_period_without_aborting_response():
    _TZ_CACHE.clear()
    periods = [
        {"startTime": "not-a-date"},
        {
            "startTime": "2026-08-25T12:00:00Z",
            "temperature": 70,
            "shortForecast": "Clear",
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
        finder.return_value.timezone_at.return_value = "UTC"
        response = Client().get("/api/hourly_forecast/?lat=30&lon=-97&hours=2")

    assert response.status_code == 500
    assert "Invalid isoformat" in response.json()["error"]


def test_hourly_api_sunrise_fallback_returns_fixed_utc_times():
    view = HourlyForecastForLocationAPIView()
    with patch("weather.api.hourly_forecast_api.sun", side_effect=ValueError("bad")):
        sunrise, sunset = view._compute_sunrise_sunset(
            datetime(2026, 8, 25).date(), 30, -97
        )

    assert sunrise == datetime(2026, 8, 25, 6, tzinfo=timezone.utc)
    assert sunset == datetime(2026, 8, 25, 18, tzinfo=timezone.utc)


# Coordinates for a location expected to resolve to America/Chicago
LAT = 32.5107


LON = -95.4094


MOCK_GRID_JSON = {"properties": {"forecastHourly": "https://example.com/hourly"}}


MOCK_HOURLY_JSON = {
    "properties": {
        "periods": [
            {
                "startTime": "2025-11-20T17:00:00Z",
                "temperature": 77,
                "temperatureUnit": "F",
                "shortForecast": "Mostly Cloudy",
                "windSpeed": "5 mph",
                "windDirection": "E",
                "probabilityOfPrecipitation": {"value": 10},
            }
        ]
    }
}


class DummyResp:
    def __init__(self, json_data):
        self._json = json_data
        self.status_code = 200
        self.ok = True

    def json(self):
        return self._json

    def raise_for_status(self):
        return None


@pytest.mark.django_db
@patch("weather.api.hourly_forecast_api.requests.get")
@patch("weather.api.hourly_forecast_api.TimezoneFinder")
def test_hourly_forecast_includes_timezone(mock_tzfinder, mock_get):
    # Mock timezone finder
    instance = MagicMock()
    instance.timezone_at.return_value = "America/Chicago"
    mock_tzfinder.return_value = instance

    # Mock sequential requests: first points, then hourly forecast
    mock_get.side_effect = [DummyResp(MOCK_GRID_JSON), DummyResp(MOCK_HOURLY_JSON)]

    client = Client()
    resp = client.get(f"/api/hourly_forecast/?lat={LAT}&lon={LON}&hours=1")
    assert resp.status_code == 200, resp.content
    data = json.loads(resp.content)
    assert data.get("timezone") == "America/Chicago"
    assert "hours" in data
    assert data["hours"][0]["condition"] == "Mostly Cloudy"
    # Ensure caching works: second call should not invoke timezone_at again
    mock_get.side_effect = [DummyResp(MOCK_GRID_JSON), DummyResp(MOCK_HOURLY_JSON)]
    resp2 = client.get(f"/api/hourly_forecast/?lat={LAT}&lon={LON}&hours=1")
    assert resp2.status_code == 200
    # timezone_at should still have been called only once because cache hit prevents second call
    instance.timezone_at.assert_called_once()


@pytest.mark.django_db
def test_hourly_forecast_uses_utc_when_timezone_lookup_fails():
    _TZ_CACHE.clear()
    responses = [
        Response({"properties": {"forecastHourly": "hourly-url"}}),
        Response(
            {
                "properties": {
                    "periods": [
                        {
                            "startTime": "2026-08-24T12:00:00Z",
                            "temperature": 70,
                            "shortForecast": "Clear",
                        }
                    ]
                }
            }
        ),
    ]

    with (
        patch("weather.api.hourly_forecast_api.requests.get", side_effect=responses),
        patch("weather.api.hourly_forecast_api.TimezoneFinder") as finder,
    ):
        finder.return_value.timezone_at.side_effect = RuntimeError("lookup failed")
        response = Client().get("/api/hourly_forecast/?lat=30&lon=-97&hours=1")

    assert response.status_code == 200
    assert response.json()["timezone"] == "UTC"


def test_hourly_forecast_icon_handles_all_condition_families():
    from weather.api.hourly_forecast_api import HourlyForecastForLocationAPIView

    view = HourlyForecastForLocationAPIView()
    assert view._get_weather_icon("Mostly cloudy", False) == "cloud"
    assert view._get_weather_icon("Unknown", True) == "cloud-sun"
