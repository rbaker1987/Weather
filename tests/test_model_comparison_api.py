"""Tests for the model comparison API."""

from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
import requests
from django.urls import reverse

from weather.api.model_comparison_api import ModelComparisonAPIView


@pytest.mark.django_db
class TestModelComparisonAPI:
    """Test the model comparison API endpoint."""

    def test_model_comparison_success(self, client):
        """Test successful model comparison request."""
        latitude = 32.4910
        longitude = -95.3954
        models = ["GFS", "ICON"]

        with patch("requests.get") as mock_get:
            # Mock successful Open-Meteo API response
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "hourly": {
                    "time": [
                        (datetime.now() + timedelta(hours=i)).isoformat()
                        for i in range(24)
                    ],
                    "temperature_2m": [70 + i * 0.5 for i in range(24)],
                    "precipitation": [0.0] * 24,
                }
            }
            mock_get.return_value = mock_response

            response = client.get(
                reverse("weather:model-comparison"),
                {
                    "latitude": latitude,
                    "longitude": longitude,
                    "models": ",".join(models),
                    "forecast_days": 7,
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert "models" in data
        assert len(data["models"]) == 2
        assert data["models"][0]["name"] in models

    def test_model_comparison_missing_params(self, client):
        """Test model comparison with missing required parameters."""
        response = client.get(
            reverse("weather:model-comparison"),
            {"latitude": 32.4910},  # Missing longitude and models
        )

        assert response.status_code == 400
        data = response.json()
        assert data["status"] == "error"

    def test_model_comparison_invalid_coordinates(self, client):
        """Test model comparison with invalid coordinates."""
        response = client.get(
            reverse("weather:model-comparison"),
            {
                "latitude": 999,  # Invalid
                "longitude": -95.3954,
                "models": "GFS",
            },
        )

        assert response.status_code == 400
        data = response.json()
        assert data["status"] == "error"

    def test_model_comparison_defaults_forecast_days(self, client):
        """Test that forecast_days defaults to 7 if not provided."""
        with patch("requests.get") as mock_get:
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "hourly": {
                    "time": [
                        (datetime.now() + timedelta(hours=i)).isoformat()
                        for i in range(168)
                    ],  # 7 days
                    "temperature_2m": [70] * 168,
                    "precipitation": [0.0] * 168,
                }
            }
            mock_get.return_value = mock_response

            response = client.get(
                reverse("weather:model-comparison"),
                {"latitude": 32.4910, "longitude": -95.3954, "models": "GFS"},
            )

        assert response.status_code == 200
        # Verify the API was called with forecast_days=7 in params
        mock_get.assert_called()
        call_kwargs = mock_get.call_args[1]
        assert call_kwargs["params"]["forecast_days"] == 7

    def test_model_comparison_api_error_handling(self, client):
        """Test model comparison handles API errors gracefully."""
        with patch("requests.get") as mock_get:
            # Simulate API error
            mock_response = Mock()
            mock_response.status_code = 500
            mock_response.json.side_effect = Exception("API Error")
            mock_response.raise_for_status.side_effect = Exception("API Error")
            mock_get.return_value = mock_response

            response = client.get(
                reverse("weather:model-comparison"),
                {"latitude": 32.4910, "longitude": -95.3954, "models": "GFS"},
            )

        # API returns 200 with error in response data
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "success"
        # Check that model has error
        assert data["models"][0]["error"] is not None

    def test_model_comparison_multiple_models(self, client):
        """Test comparing multiple weather models."""
        models = ["GFS", "ICON", "ECMWF", "GEM"]

        with (
            patch("requests.get") as mock_get,
            patch("weather.model_runs.latest_run", return_value=None),
        ):
            mock_response = Mock()
            mock_response.status_code = 200
            mock_response.json.return_value = {
                "hourly": {
                    "time": [
                        (datetime.now() + timedelta(hours=i)).isoformat()
                        for i in range(24)
                    ],
                    "temperature_2m": [70] * 24,
                    "precipitation": [0.0] * 24,
                }
            }
            mock_get.return_value = mock_response

            response = client.get(
                reverse("weather:model-comparison"),
                {
                    "latitude": 32.4910,
                    "longitude": -95.3954,
                    "models": ",".join(models),
                    "forecast_days": 5,
                },
            )

        assert response.status_code == 200
        data = response.json()
        assert len(data["models"]) == 4
        # Verify each model was requested
        assert mock_get.call_count == 4


@pytest.mark.django_db
class TestModelsView:
    """Test the models comparison page view."""

    def test_models_view_renders(self, client):
        """Test models comparison page renders."""
        response = client.get(reverse("weather:models"))
        assert response.status_code == 200

    def test_models_page_offers_a_place_search_that_reloads_it(self, client):
        html = client.get(reverse("weather:models")).content.decode()

        assert 'id="placeSearch"' in html
        assert (
            'data-place-template="/models/?latitude={lat}&longitude={lon}&name={name}"'
            in html
        )

    def test_models_page_reports_failures_in_the_page_not_a_popup(self, client):
        html = client.get(reverse("weather:models")).content.decode()

        assert 'id="modelsError"' in html
        assert "alert('Error loading model data" not in html

    def test_other_pages_search_without_a_template(self, client):
        html = client.get(reverse("weather:home")).content.decode()

        assert 'data-place-template=""' in html


@pytest.mark.django_db
class TestTempLocationView:
    """Test temporary location view."""

    def test_temp_location_success(self, client):
        """Test temporary location view with valid coordinates."""
        with patch("requests.get") as mock_get:
            # Mock NWS API responses
            mock_grid = Mock()
            mock_grid.status_code = 200
            mock_grid.json.return_value = {
                "properties": {
                    "gridId": "FWD",
                    "gridX": 100,
                    "gridY": 50,
                    "forecast": "https://api.weather.gov/gridpoints/FWD/100,50/forecast",
                    "observationStations": "https://api.weather.gov/gridpoints/FWD/100,50/stations",
                }
            }

            mock_stations = Mock()
            mock_stations.status_code = 200
            mock_stations.json.return_value = {
                "features": [{"properties": {"stationIdentifier": "KDFW"}}]
            }

            mock_obs = Mock()
            mock_obs.status_code = 200
            mock_obs.json.return_value = {
                "properties": {
                    "temperature": {"value": 21},
                    "relativeHumidity": {"value": 60},
                    "windSpeed": {"value": 10},
                    "windDirection": {"value": 180},
                    "textDescription": "Sunny",
                }
            }

            mock_forecast = Mock()
            mock_forecast.status_code = 200
            mock_forecast.json.return_value = {
                "properties": {
                    "periods": [
                        {
                            "number": 1,
                            "name": "Today",
                            "temperature": 75,
                            "temperatureUnit": "F",
                            "windSpeed": "10 mph",
                            "windDirection": "S",
                            "shortForecast": "Sunny",
                            "detailedForecast": "Sunny skies",
                            "isDaytime": True,
                        }
                    ]
                }
            }

            mock_alerts = Mock()
            mock_alerts.status_code = 200
            mock_alerts.json.return_value = {"features": []}

            mock_get.side_effect = [
                mock_grid,
                mock_stations,
                mock_obs,
                mock_forecast,
                mock_alerts,
            ]

            response = client.get(
                reverse("weather:temp-location"),
                {"latitude": 32.4910, "longitude": -95.3954},
            )

        assert response.status_code == 200
        assert "location" in response.context
        assert response.context["is_temp_location"] is True

    def test_temp_location_missing_coordinates(self, client):
        """Test temporary location view with missing coordinates."""
        response = client.get(reverse("weather:temp-location"))
        assert response.status_code == 400

    def test_temp_location_invalid_coordinates(self, client):
        """Test temporary location view with invalid coordinates."""
        response = client.get(
            reverse("weather:temp-location"), {"latitude": 999, "longitude": -95.3954}
        )
        assert response.status_code == 400
        assert "valid" in response.content.decode()
        assert "const lat = ;" not in response.content.decode()


@pytest.fixture
def view():
    return ModelComparisonAPIView()


def test_fetch_model_data_rejects_unknown_model(view):
    result = view.fetch_model_data("UNKNOWN", 30, -97, 7)

    assert result == {
        "name": "UNKNOWN",
        "data": None,
        "error": "Unknown model",
    }


def test_fetch_model_data_returns_api_error_payload(view):
    response = Mock()
    response.json.return_value = {"error": True, "reason": "Bad request"}
    response.raise_for_status.return_value = None

    with patch("weather.api.model_comparison_api.requests.get", return_value=response):
        result = view.fetch_model_data("GFS", 30, -97, 20)

    assert result["error"] == "Bad request"
    assert result["data"] is None


def test_fetch_model_data_handles_api_error_without_reason(view):
    response = Mock()
    response.json.return_value = {"error": True}
    response.raise_for_status.return_value = None

    with patch("weather.api.model_comparison_api.requests.get", return_value=response):
        result = view.fetch_model_data("GFS", 30, -97, 7)

    assert result["error"] is None


def test_fetch_model_data_handles_unexpected_error(view):
    with patch(
        "weather.api.model_comparison_api.requests.get",
        side_effect=RuntimeError("unexpected"),
    ):
        result = view.fetch_model_data("GFS", 30, -97, 7)

    assert result["error"] == "unexpected"
    assert result["skipped"] is None


def test_fetch_model_data_handles_timeout(view):
    with patch(
        "weather.api.model_comparison_api.requests.get",
        side_effect=requests.Timeout("slow"),
    ):
        result = view.fetch_model_data("GFS", 30, -97, 7)

    assert result["error"] == "Timeout"
    assert result["skipped"] is None


def test_fetch_model_data_handles_http_error(view):
    response = Mock()
    response.raise_for_status.side_effect = requests.HTTPError(
        response=Mock(status_code=503)
    )

    with patch("weather.api.model_comparison_api.requests.get", return_value=response):
        result = view.fetch_model_data("GFS", 30, -97, 7)

    assert result["error"] == "HTTP 503"


def test_fetch_all_models_preserves_requested_order(view):
    with patch.object(
        view,
        "fetch_model_data",
        side_effect=lambda model, _lat, _lon, _days: {"name": model},
    ):
        result = view.fetch_all_models(["GFS", "ICON", "RRFS"], 30, -97, 7)

    assert [item["name"] for item in result] == ["GFS", "ICON", "RRFS"]


@pytest.mark.parametrize(
    ("temperature", "expected_type", "expected_slr"),
    [
        (20, "snow", 15.0),
        (30, "sleet", 2.0),
        (35, "freezing_rain", 0.3),
        (40, "rain", 1.0),
    ],
)
def test_get_classifies_precipitation_by_surface_temperature(
    view, temperature, expected_type, expected_slr
):
    data = {
        "hourly": {
            "temperature_2m": [temperature],
            "precipitation": [1.0],
        }
    }
    with patch.object(
        view,
        "fetch_all_models",
        return_value=[{"name": "GFS", "data": data, "error": None}],
    ):
        response = view.get(
            Mock(
                query_params={
                    "latitude": "30",
                    "longitude": "-97",
                    "models": "GFS",
                    "forecast_days": "7",
                }
            )
        )

    assert response.data["models"][0]["data"]["hourly"]["precip_type"] == [
        expected_type
    ]
    assert response.data["models"][0]["data"]["hourly"]["snow_liquid_ratio"] == [
        expected_slr
    ]


def test_get_rejects_missing_models_and_invalid_forecast_days(view):
    missing_models = Mock(
        query_params={"latitude": "30", "longitude": "-97", "models": ""}
    )
    invalid_days = Mock(
        query_params={
            "latitude": "30",
            "longitude": "-97",
            "models": "GFS",
            "forecast_days": "bad",
        }
    )

    assert view.get(missing_models).status_code == 400
    assert view.get(invalid_days).status_code == 400


@pytest.mark.parametrize("forecast_days", ["0", "17"])
def test_get_rejects_forecast_days_outside_allowed_range(view, forecast_days):
    request = Mock(
        query_params={
            "latitude": "30",
            "longitude": "-97",
            "models": "GFS",
            "forecast_days": forecast_days,
        }
    )

    response = view.get(request)

    assert response.status_code == 400


def test_get_skips_model_without_data(view):
    with patch.object(
        view,
        "fetch_all_models",
        return_value=[{"name": "GFS", "data": None, "error": "unavailable"}],
    ):
        response = view.get(
            Mock(
                query_params={
                    "latitude": "30",
                    "longitude": "-97",
                    "models": "GFS",
                }
            )
        )

    assert response.status_code == 200
    assert response.data["models"][0]["data"] is None


@pytest.mark.django_db
class TestModelComparisonRequestPlan:
    """The browser asks Open-Meteo itself; the server only says what to ask for."""

    url = staticmethod(lambda: reverse("weather:model-comparison-request"))

    def test_plan_lists_each_model_with_its_query_and_run(self, client):
        run = datetime(2026, 12, 23, 12)
        with (
            patch(
                "weather.api.model_comparison_api.model_runs.latest_run",
                return_value=run,
            ),
            patch("requests.get") as get,
        ):
            response = client.get(
                self.url(),
                {
                    "latitude": "32.35",
                    "longitude": "-95.3",
                    "models": "gfs,HRRR,NAM",
                    "forecast_days": "7",
                },
            )

        body = response.json()
        assert response.status_code == 200
        assert get.call_count == 0  # no forecast data is fetched on the server
        gfs, hrrr, nam = body["models"]
        assert gfs["url"] == "https://api.open-meteo.com/v1/gfs"
        assert gfs["params"]["forecast_days"] == 7
        assert "models" not in gfs["params"]
        assert gfs["run_time"] == run.isoformat()
        assert hrrr["params"]["models"] == "ncep_hrrr_conus"
        assert hrrr["params"]["forecast_days"] == 2  # capped at the model's length
        assert nam == {"name": "NAM", "error": "Unknown model"}

    def test_plan_matches_the_server_side_query(self):
        config = ModelComparisonAPIView.MODEL_CONFIGS["NBM"]
        params = ModelComparisonAPIView.request_params(config, 32.35, -95.3, 16)
        assert params["models"] == "ncep_nbm_conus"
        assert params["forecast_days"] == 11
        assert params["hourly"].startswith("temperature_2m,")

    def test_missing_run_time_is_none(self, client):
        with patch(
            "weather.api.model_comparison_api.model_runs.latest_run",
            side_effect=RuntimeError("down"),
        ):
            response = client.get(
                self.url(),
                {"latitude": "32.35", "longitude": "-95.3", "models": "GFS"},
            )
        assert response.json()["models"][0]["run_time"] is None

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"latitude": "32", "longitude": "-95"},
            {"latitude": "x", "longitude": "-95", "models": "GFS"},
            {"latitude": "95", "longitude": "-95", "models": "GFS"},
            {
                "latitude": "32",
                "longitude": "-95",
                "models": "GFS",
                "forecast_days": "0",
            },
        ],
    )
    def test_rejects_bad_queries(self, client, params):
        response = client.get(self.url(), params)
        assert response.status_code == 400
        assert response.json()["status"] == "error"
