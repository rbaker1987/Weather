"""RRFS replaced NAM upstream on 2026-11-03; the app offers RRFS and RRFS-NA instead."""

from unittest.mock import Mock, patch

import pytest

from weather import forecast_verification, model_runs
from weather.api.model_comparison_api import ModelComparisonAPIView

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
            forecast_verification.MODELS,
            model_runs.META_DOMAINS,
        ):
            assert "NAM" not in models

    @pytest.mark.parametrize(("name", "model_id"), RRFS_IDS.items())
    def test_rrfs_models_use_the_open_meteo_rrfs_domains(self, name, model_id):
        assert ModelComparisonAPIView.MODEL_CONFIGS[name]["models"] == model_id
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
