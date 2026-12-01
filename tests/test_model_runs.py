"""Tests for model run times (weather.model_runs) and their use on the model detail page."""

from datetime import UTC, datetime
from unittest.mock import Mock, patch

import pytest
import requests

from weather import model_runs

RUN_06Z = 1796018400  # 2026-11-30 06:00 UTC


def _response(payload):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    return response


class TestLatestRun:
    def test_reads_the_run_start_from_the_model_metadata(self):
        with patch.object(
            model_runs.upstream,
            "get_json",
            return_value={"last_run_initialisation_time": RUN_06Z},
        ) as get_json:
            run = model_runs.latest_run("gem")

        assert run == datetime(2026, 11, 30, 6, tzinfo=UTC)
        url = get_json.call_args.args[0]
        assert url == (
            "https://api.open-meteo.com/data/cmc_gem_gdps_15km/static/meta.json"
        )
        assert get_json.call_args.kwargs["ttl"] == model_runs.META_CACHE_SECONDS

    def test_unknown_model_makes_no_request(self):
        with patch.object(model_runs.upstream, "get_json") as get_json:
            assert model_runs.latest_run("NOPE") is None
        get_json.assert_not_called()

    @pytest.mark.parametrize(
        "outcome",
        [
            requests.ConnectionError("down"),
            ValueError("not json"),
            {"something_else": 1},
            {"last_run_initialisation_time": "soon"},
        ],
    )
    def test_returns_none_when_the_metadata_is_unusable(self, outcome):
        kwargs = (
            {"side_effect": outcome}
            if isinstance(outcome, Exception)
            else {"return_value": outcome}
        )
        with patch.object(model_runs.upstream, "get_json", **kwargs):
            assert model_runs.latest_run("GFS") is None

    def test_every_comparison_model_has_a_metadata_domain(self):
        from weather.api.model_comparison_api import ModelComparisonAPIView

        assert set(ModelComparisonAPIView.MODEL_CONFIGS) <= set(model_runs.META_DOMAINS)
