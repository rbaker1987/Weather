"""Tests for model run times (weather.model_runs) and their use on the model detail page."""

from datetime import UTC, datetime
from unittest.mock import Mock, patch

import pytest
import requests
from django.urls import reverse

from weather import model_runs

RUN_PREV_18Z = 1795975200  # 2026-11-29 18:00 UTC
RUN_06Z = 1796018400  # 2026-11-30 06:00 UTC
RUN_13Z = 1796043600  # 2026-11-30 13:00 UTC


def _response(payload):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = payload
    return response


def _fake_get(run_seconds):
    """Route meta.json requests to a run time and forecast requests to local-midnight data."""

    def fake_get(url, params=None, headers=None, timeout=None):
        if url.endswith("/static/meta.json"):
            if run_seconds is None:
                raise requests.ConnectionError("meta down")
            return _response({"last_run_initialisation_time": run_seconds})
        # Open-Meteo starts the series at local midnight, not at the run start.
        return _response(
            {
                "timezone": "America/Chicago",
                "hourly": {
                    "time": ["2026-11-30T00:00", "2026-11-30T01:00"],
                    "temperature_2m": [40, 39],
                },
            }
        )

    return fake_get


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

    def test_every_detail_page_model_has_a_metadata_domain(self):
        from weather.views import ModelDetailView

        assert set(ModelDetailView.MODEL_CONFIGS) <= set(model_runs.META_DOMAINS)


class TestParseRunTime:
    def test_parses_an_aware_iso_string(self):
        assert model_runs.parse_run_time("2026-11-30T06:00:00+00:00") == datetime(
            2026, 11, 30, 6, tzinfo=UTC
        )

    @pytest.mark.parametrize("value", [None, 123, "", "garbage", "2026-11-30T06:00"])
    def test_rejects_missing_invalid_or_naive_values(self, value):
        assert model_runs.parse_run_time(value) is None


@pytest.mark.django_db
class TestModelDetailRunTime:
    url = staticmethod(
        lambda model: reverse("weather:model-detail", kwargs={"model_name": model})
    )
    params = {"latitude": "32.35", "longitude": "-95.3", "forecast_days": "2"}

    def test_run_time_comes_from_metadata_not_the_first_timestamp(self, client):
        # The series starts at Chicago midnight (06Z), but the run behind it is 18Z
        # the evening before; the old code reported 06Z.
        with patch("requests.get", side_effect=_fake_get(RUN_PREV_18Z)):
            response = client.get(self.url("ICON"), self.params)

        assert response.status_code == 200
        assert response.context["run_time"] == datetime(2026, 11, 29, 18, tzinfo=UTC)
        assert response.context["cycle"] == "18Z"
        assert response.context["data"]["run_time"] == "2026-11-29T18:00:00+00:00"
        assert "Model Run: 2026-11-29 18Z" in response.content.decode()

    def test_hourly_models_keep_their_exact_run_hour(self, client):
        with patch("requests.get", side_effect=_fake_get(RUN_13Z)):
            response = client.get(self.url("HRRR"), self.params)

        assert response.context["run_time"] == datetime(2026, 11, 30, 13, tzinfo=UTC)
        assert response.context["cycle"] == "13Z"

    def test_cache_hit_reports_the_run_that_produced_the_data(self, client):
        with patch("requests.get", side_effect=_fake_get(RUN_PREV_18Z)):
            client.get(self.url("GFS"), self.params)
        # A newer run appears upstream, but the cached page data is still the 18Z run,
        # so the page must use the stored run time, not refetch or look it up again.
        with (
            patch("requests.get", side_effect=_fake_get(RUN_13Z)) as second,
            patch.object(model_runs, "latest_run") as lookup,
        ):
            response = client.get(self.url("GFS"), self.params)

        second.assert_not_called()
        lookup.assert_not_called()
        assert response.context["run_time"] == datetime(2026, 11, 29, 18, tzinfo=UTC)
        assert response.context["cycle"] == "18Z"

    def test_unusable_metadata_is_not_cached(self, client):
        with patch(
            "requests.get", return_value=_response({"error": True, "reason": "x"})
        ) as get:
            assert model_runs.latest_run("HRRR") is None
            assert model_runs.latest_run("HRRR") is None

        assert get.call_count == 2

    def test_page_renders_without_a_run_time_when_metadata_fails(self, client):
        with patch("requests.get", side_effect=_fake_get(None)):
            response = client.get(self.url("ECMWF"), self.params)

        assert response.status_code == 200
        assert response.context["data"] is not None
        assert response.context["run_time"] is None
        assert response.context["cycle"] is None
        assert "Model Run:" not in response.content.decode()
