"""RRFS replaced NAM upstream on 2026-11-03; the app offers RRFS and RRFS-NA instead."""

from unittest.mock import Mock, patch

import pytest
from django.urls import reverse

from weather import forecast_verification, model_runs
from weather.api.model_comparison_api import ModelComparisonAPIView
from weather.views import ModelDetailView

RRFS_IDS = {"RRFS": "ncep_rrfs_conus", "RRFS-NA": "ncep_rrfs_north_america"}


def _ok(payload):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    return response


class TestModelLists:
    def test_nam_is_gone_from_every_model_list(self):
        for models in (
            ModelComparisonAPIView.MODEL_CONFIGS,
            ModelDetailView.MODEL_CONFIGS,
            forecast_verification.MODELS,
            model_runs.META_DOMAINS,
        ):
            assert "NAM" not in models

    @pytest.mark.parametrize(("name", "model_id"), RRFS_IDS.items())
    def test_rrfs_models_use_the_open_meteo_rrfs_domains(self, name, model_id):
        assert ModelComparisonAPIView.MODEL_CONFIGS[name]["models"] == model_id
        assert ModelDetailView.MODEL_CONFIGS[name]["models"] == model_id
        assert forecast_verification.MODELS[name] == model_id
        assert model_runs.META_DOMAINS[name] == model_id


class TestComparisonFetch:
    @pytest.mark.parametrize(("name", "model_id"), RRFS_IDS.items())
    def test_requests_the_rrfs_model_capped_at_its_84_hour_range(self, name, model_id):
        payload = {"hourly": {"time": ["2026-11-30T00:00"], "temperature_2m": [50]}}
        with patch(
            "weather.api.model_comparison_api.requests.get", return_value=_ok(payload)
        ) as get:
            result = ModelComparisonAPIView().fetch_model_data(name, 32.35, -95.3, 10)

        assert result["data"] == payload
        params = get.call_args.kwargs["params"]
        assert params["models"] == model_id
        assert params["forecast_days"] == 4


@pytest.mark.django_db
class TestDetailPages:
    @pytest.mark.parametrize("path_name", ["NAM", "nam"])
    def test_old_nam_links_redirect_to_rrfs_with_the_query(self, client, path_name):
        response = client.get(
            f"{reverse('weather:models')}{path_name}/?latitude=32.35&longitude=-95.3"
        )

        assert response.status_code == 301
        assert response["Location"] == (
            reverse("weather:model-detail", kwargs={"model_name": "RRFS"})
            + "?latitude=32.35&longitude=-95.3"
        )

    def test_rrfs_na_detail_page_renders_with_its_run_time(self, client):
        def fake_get(url, params=None, headers=None, timeout=None):
            if url.endswith("/static/meta.json"):
                assert "ncep_rrfs_north_america" in url
                return _ok({"last_run_initialisation_time": 1796018400})  # 06Z
            assert params["models"] == "ncep_rrfs_north_america"
            return _ok(
                {
                    "timezone": "America/Anchorage",
                    "hourly": {
                        "time": ["2026-11-30T00:00", "2026-11-30T01:00"],
                        "temperature_2m": [10, 9],
                    },
                }
            )

        with patch("requests.get", side_effect=fake_get):
            response = client.get(
                reverse("weather:model-detail", kwargs={"model_name": "rrfs-na"}),
                {"latitude": "61.2", "longitude": "-149.9", "forecast_days": "2"},
            )

        assert response.status_code == 200
        assert response.context["cycle"] == "06Z"
        assert "RRFS-NA" in response.context["available_models"]
