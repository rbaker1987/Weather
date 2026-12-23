"""Tests for the model-run meteogram service and API (canned upstream responses)."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock, patch

import pytest
import requests
from django.urls import reverse

from weather import meteogram
from weather.api import meteogram_api

NOW = datetime(2026, 11, 30, 21, tzinfo=UTC)
RUN_12Z = datetime(2026, 11, 30, 12, tzinfo=UTC)
RUN_00Z = datetime(2026, 11, 30, 0, tzinfo=UTC)
HOUR = 3600


def _payload(start, hours, **series):
    """An Open-Meteo style hourly payload starting at ``start`` (unix times)."""
    base = int(start.timestamp())
    hourly = {"time": [base + i * HOUR for i in range(hours)]}
    hourly.update(series)
    return {
        "latitude": 32.36,
        "longitude": -95.31,
        "elevation": 166.0,
        "timezone": "America/Chicago",
        "timezone_abbreviation": "CST",
        "utc_offset_seconds": -21600,
        "hourly_units": {
            "temperature_2m": "°F",
            "freezing_level_height": "m",
            "temperature_850hPa": "°F",
            "wind_speed_850hPa": "mp/h",
        },
        "hourly": hourly,
    }


def _http_error(reason=None, json_fails=False):
    response = Mock()
    if json_fails:
        response.json.side_effect = ValueError("not json")
    else:
        response.json.return_value = {"error": True, "reason": reason}
    return requests.HTTPError(response=response)


@pytest.fixture
def latest_12z():
    with patch.object(
        meteogram.model_runs, "latest_run", return_value=RUN_12Z
    ) as latest:
        yield latest


class TestParsing:
    def test_model_names_are_case_insensitive(self):
        assert meteogram.get_model(" rrfs-na ").model_id == "ncep_rrfs_north_america"

    @pytest.mark.parametrize("value", [None, "NAM", ""])
    def test_unknown_model_is_rejected(self, value):
        with pytest.raises(meteogram.InvalidRequestError, match="model must be"):
            meteogram.get_model(value)

    @pytest.mark.parametrize("value", [None, "", "latest", " LATEST "])
    def test_missing_run_means_latest(self, value):
        assert meteogram.parse_run(value) is None

    @pytest.mark.parametrize(
        "value",
        [
            "2026-11-30T12:00",
            "2026-11-30T12:00Z",
            "2026-11-30T12",
            "2026-11-30T06:00-06:00",
        ],
    )
    def test_run_formats(self, value):
        assert meteogram.parse_run(value) == RUN_12Z

    @pytest.mark.parametrize(
        ("value", "message"),
        [("garbage", "must look like"), ("2026-11-30T12:30", "on the hour")],
    )
    def test_bad_runs_are_rejected(self, value, message):
        with pytest.raises(meteogram.InvalidRequestError, match=message):
            meteogram.parse_run(value)


class TestResolveRun:
    gfs = meteogram.MODELS["GFS"]

    def test_no_run_means_the_latest(self, latest_12z):
        assert meteogram.resolve_run(self.gfs, None, NOW) == (RUN_12Z, True)

    def test_unknown_latest_run_is_an_upstream_error(self):
        with (
            patch.object(meteogram.model_runs, "latest_run", return_value=None),
            pytest.raises(meteogram.UpstreamError),
        ):
            meteogram.resolve_run(self.gfs, None, NOW)

    def test_the_latest_run_by_its_time_is_still_the_latest(self, latest_12z):
        assert meteogram.resolve_run(self.gfs, RUN_12Z, NOW) == (RUN_12Z, True)

    def test_an_off_cycle_latest_run_is_allowed(self):
        hrrr = meteogram.MODELS["HRRR"]
        run_19z = datetime(2026, 11, 30, 19, tzinfo=UTC)
        with patch.object(meteogram.model_runs, "latest_run", return_value=run_19z):
            assert meteogram.resolve_run(hrrr, run_19z, NOW) == (run_19z, True)

    def test_a_past_run_comes_from_the_archive(self, latest_12z):
        assert meteogram.resolve_run(self.gfs, RUN_00Z, NOW) == (RUN_00Z, False)

    def test_future_run(self, latest_12z):
        with pytest.raises(meteogram.InvalidRequestError, match="future"):
            meteogram.resolve_run(self.gfs, NOW + timedelta(hours=3), NOW)

    def test_run_before_the_archive(self, latest_12z):
        with pytest.raises(meteogram.RunUnavailableError, match="starts on 2026-04-02"):
            meteogram.resolve_run(self.gfs, datetime(2026, 4, 1, tzinfo=UTC), NOW)

    def test_off_cycle_past_run(self, latest_12z):
        with pytest.raises(meteogram.InvalidRequestError, match="every 6 hours"):
            meteogram.resolve_run(self.gfs, RUN_00Z + timedelta(hours=3), NOW)

    def test_run_newer_than_the_latest(self, latest_12z):
        with pytest.raises(meteogram.RunUnavailableError, match="not out yet"):
            meteogram.resolve_run(self.gfs, RUN_12Z + timedelta(hours=6), NOW)


class TestRequestParams:
    def test_latest_run_uses_the_forecast_api_with_a_past_day(self):
        url, params = meteogram._request_params(
            meteogram.MODELS["RRFS"], RUN_12Z, True, 32.35, -95.3
        )
        assert url == meteogram.FORECAST_URL
        assert params["models"] == "ncep_rrfs_conus"
        assert params["past_days"] == 1
        assert params["forecast_days"] == 5  # 84 h spans 4 days, plus the past day
        assert "run" not in params
        assert params["temperature_unit"] == "fahrenheit"
        assert params["wind_speed_unit"] == "mph"
        assert params["precipitation_unit"] == "inch"
        assert "temperature_850hPa" in params["hourly"].split(",")

    def test_past_run_uses_the_single_runs_api(self):
        url, params = meteogram._request_params(
            meteogram.MODELS["GFS"], RUN_00Z, False, 32.35, -95.3
        )
        assert url == meteogram.SINGLE_RUNS_URL
        assert params["run"] == "2026-11-30T00:00"
        assert params["forecast_days"] == 16  # capped
        assert "past_days" not in params


class TestShape:
    hrrr = meteogram.MODELS["HRRR"]

    def test_cuts_the_series_to_the_run_and_drops_empty_fields(self):
        # The forecast API starts at local midnight (06Z); the run starts at 12Z.
        hours = 20
        temps = [float(i) for i in range(hours)]
        temps[-2:] = [None, None]  # the run ended
        payload = _payload(
            RUN_12Z - timedelta(hours=6),
            hours,
            temperature_2m=temps,
            lifted_index=[None] * hours,
            freezing_level_height=[1000.0] * (hours - 2) + [None, None],
            temperature_850hPa=[30.0] * (hours - 2) + [None, None],
            wind_speed_850hPa=[None] * hours,
            relative_humidity_925hPa=[None] * hours,
        )

        result = meteogram.shape(payload, self.hrrr, RUN_12Z, True)

        assert result["run"] == "2026-11-30T12:00Z"
        assert result["source"] == "forecast"
        assert result["times"][0] == "2026-11-30T12:00Z"
        assert result["hours"] == list(range(12))
        assert result["surface"]["temperature_2m"] == temps[6:18]
        assert "lifted_index" not in result["surface"]
        assert "lifted_index" in result["missing"]
        assert result["surface"]["freezing_level_height"][0] == 3281
        assert result["units"]["surface"] == {
            "temperature_2m": "°F",
            "freezing_level_height": "ft",
        }
        assert result["levels"] == [850]
        assert result["profiles"] == {"temperature": {"850": [30.0] * 12}}
        assert result["units"]["levels"] == {"temperature": "°F"}
        assert result["elevation_ft"] == 545
        assert result["timezone"] == "America/Chicago"

    def test_series_is_capped_at_the_model_run_length(self):
        hours = self.hrrr.forecast_hours + 10
        payload = _payload(RUN_12Z, hours, temperature_2m=[50.0] * hours)

        result = meteogram.shape(payload, self.hrrr, RUN_12Z, False)

        assert result["hours"][-1] == self.hrrr.forecast_hours
        assert result["source"] == "archive"

    def test_short_series_are_padded_not_misaligned(self):
        payload = _payload(RUN_12Z, 3, temperature_2m=[50.0, 51.0], cape=[1, 2, 3])

        result = meteogram.shape(payload, self.hrrr, RUN_12Z, False)

        assert result["surface"]["temperature_2m"] == [50.0, 51.0, None]

    def test_a_run_without_any_data_is_unavailable(self):
        payload = _payload(RUN_12Z, 3, temperature_2m=[None] * 3)
        payload["elevation"] = None

        with pytest.raises(meteogram.RunUnavailableError, match="no data here"):
            meteogram.shape(payload, self.hrrr, RUN_12Z, False)


class TestFetch:
    gfs = meteogram.MODELS["GFS"]

    @pytest.mark.parametrize(
        ("error", "expected", "message"),
        [
            (
                _http_error("The requested model run is not available."),
                meteogram.RunUnavailableError,
                "no GFS 2026-11-30T00:00Z run in its archive",
            ),
            (
                _http_error("No data is available for this location"),
                meteogram.RunUnavailableError,
                "does not cover this location",
            ),
            (_http_error("Parameter x is invalid"), meteogram.UpstreamError, "error"),
            (_http_error(json_fails=True), meteogram.UpstreamError, "error"),
            (requests.Timeout("slow"), meteogram.UpstreamError, "unavailable"),
            (ValueError("bad json"), meteogram.UpstreamError, "unavailable"),
        ],
    )
    def test_upstream_failures(self, error, expected, message):
        with (
            patch.object(meteogram.upstream, "get_json", side_effect=error),
            pytest.raises(expected, match=message),
        ):
            meteogram._fetch(self.gfs, RUN_00Z, False, 32.35, -95.3)

    @pytest.mark.parametrize("payload", [[], {"hourly": None}])
    def test_payload_without_hourly_data(self, payload):
        with (
            patch.object(meteogram.upstream, "get_json", return_value=payload),
            pytest.raises(meteogram.UpstreamError, match="no hourly data"),
        ):
            meteogram._fetch(self.gfs, RUN_00Z, False, 32.35, -95.3)


class TestGetMeteogram:
    def test_fetches_once_then_serves_from_the_cache(self, latest_12z):
        payload = _payload(RUN_00Z, 4, temperature_2m=[40.0, 41.0, 42.0, 43.0])
        with patch.object(
            meteogram.upstream, "get_json", return_value=payload
        ) as get_json:
            first = meteogram.get_meteogram(
                "gfs", 32.35, -95.3, "2026-11-30T00", now=NOW
            )
            second = meteogram.get_meteogram(
                "GFS", 32.350001, -95.3, "2026-11-30T00:00Z", now=NOW
            )

        assert get_json.call_count == 1
        assert first == second
        assert first["latest"] is False

    def test_a_new_latest_run_is_never_served_from_the_older_cache(self):
        older = _payload(RUN_00Z, 2, temperature_2m=[40.0, 41.0])
        newer = _payload(RUN_12Z, 2, temperature_2m=[50.0, 51.0])
        with (
            patch.object(
                meteogram.model_runs, "latest_run", side_effect=[RUN_00Z, RUN_12Z]
            ),
            patch.object(meteogram.upstream, "get_json", side_effect=[older, newer]),
        ):
            first = meteogram.get_meteogram("GFS", 32.35, -95.3, now=NOW)
            second = meteogram.get_meteogram("GFS", 32.35, -95.3, now=NOW)

        assert (first["run"], second["run"]) == (
            "2026-11-30T00:00Z",
            "2026-11-30T12:00Z",
        )
        assert second["surface"]["temperature_2m"] == [50.0, 51.0]


class TestListRuns:
    def test_hourly_model_lists_its_latest_run_then_archived_cycles(self):
        run_19z = datetime(2026, 11, 30, 19, tzinfo=UTC)
        with patch.object(meteogram.model_runs, "latest_run", return_value=run_19z):
            result = meteogram.list_runs("HRRR", now=NOW)

        runs = [r["run"] for r in result["runs"]]
        assert runs[:3] == [
            "2026-11-30T19:00Z",
            "2026-11-30T18:00Z",
            "2026-11-30T15:00Z",
        ]
        assert runs[-1] == "2026-11-23T21:00Z"  # 7 days back
        assert [r["latest"] for r in result["runs"][:2]] == [True, False]
        assert result["latest"] == "2026-11-30T19:00Z"
        assert result["cycle_hours"] == 3

    def test_runs_stop_at_the_archive_start(self):
        model = meteogram.MODELS["RRFS"]
        latest = datetime.combine(model.archive_start, datetime.min.time(), UTC)
        latest += timedelta(days=1, hours=6)
        with patch.object(meteogram.model_runs, "latest_run", return_value=latest):
            result = meteogram.list_runs("RRFS", now=latest + timedelta(hours=3))

        assert len(result["runs"]) == 6  # 06Z next day back to 00Z on the first day
        assert result["runs"][-1]["run"].startswith(model.archive_start.isoformat())

    def test_without_a_latest_run_the_list_is_anchored_at_now(self):
        with patch.object(meteogram.model_runs, "latest_run", return_value=None):
            result = meteogram.list_runs("GEM", now=NOW)

        assert result["latest"] is None
        assert result["runs"][0] == {"run": "2026-11-30T12:00Z", "latest": False}
        assert all(r["run"][11:13] in ("00", "12") for r in result["runs"])


@pytest.mark.django_db
class TestAPI:
    url = staticmethod(lambda: reverse("weather:meteogram"))
    params = {"latitude": "32.35", "longitude": "-95.3", "model": "GFS"}

    def test_success(self, client, latest_12z):
        payload = _payload(RUN_12Z, 2, temperature_2m=[40.0, 41.0])
        with patch.object(meteogram.upstream, "get_json", return_value=payload):
            response = client.get(self.url(), self.params)

        body = response.json()
        assert response.status_code == 200
        assert body["status"] == "success"
        assert body["run"] == "2026-11-30T12:00Z"
        assert body["latest"] is True

    def test_bad_coordinates(self, client):
        response = client.get(self.url(), {"latitude": "x", "model": "GFS"})
        assert response.status_code == 400

    @pytest.mark.parametrize(
        ("params", "status"),
        [
            ({"model": "NAM"}, 400),
            ({"run": "2026-01-01T00:00"}, 404),
        ],
    )
    def test_errors_map_to_status_codes(self, client, latest_12z, params, status):
        response = client.get(self.url(), {**self.params, **params})
        assert response.status_code == status
        assert response.json()["status"] == "error"

    def test_error_body_carries_the_user_message(self, client, latest_12z):
        response = client.get(self.url(), {**self.params, "run": "2026-01-01T00:00"})
        assert response.json()["error"] == "The GFS archive starts on 2026-04-02"

    def test_upstream_failure_is_502(self, client, latest_12z):
        with patch.object(
            meteogram.upstream, "get_json", side_effect=requests.ConnectionError()
        ):
            response = client.get(self.url(), self.params)
        assert response.status_code == 502

    def test_runs_endpoint(self, client, latest_12z):
        response = client.get(reverse("weather:meteogram-runs"), {"model": "ecmwf"})

        body = response.json()
        assert response.status_code == 200
        assert body["model"] == "ECMWF"
        assert body["runs"][0] == {"run": "2026-11-30T12:00Z", "latest": True}

    def test_runs_endpoint_rejects_unknown_models(self, client):
        response = client.get(reverse("weather:meteogram-runs"), {"model": "NAM"})
        assert response.status_code == 400

    def test_requests_are_rate_limited(self, client, monkeypatch, latest_12z):
        monkeypatch.setattr(meteogram_api.MeteogramThrottle, "rate", "1/minute")
        payload = _payload(RUN_12Z, 2, temperature_2m=[40.0, 41.0])
        with patch.object(meteogram.upstream, "get_json", return_value=payload):
            assert client.get(self.url(), self.params).status_code == 200
            assert client.get(self.url(), self.params).status_code == 429


class TestRequestPlan:
    url = staticmethod(lambda: reverse("weather:meteogram-request"))
    params = {"latitude": "32.35", "longitude": "-95.3", "model": "GFS"}

    def test_latest_run_plan_makes_no_data_call(self, client, latest_12z):
        with patch.object(meteogram.upstream, "get_json") as get:
            response = client.get(self.url(), self.params)

        body = response.json()
        assert response.status_code == 200
        assert get.call_count == 0  # the browser fetches the data itself
        assert body["status"] == "success"
        assert body["run"] == "2026-11-30T12:00Z"
        assert body["latest"] is True
        assert body["forecast_hours"] == 384
        assert body["url"] == meteogram.FORECAST_URL
        assert body["params"]["models"] == "gfs_global"
        assert body["params"]["latitude"] == 32.35

    def test_past_run_plan_points_at_the_archive(self, client, latest_12z):
        response = client.get(self.url(), {**self.params, "run": "2026-11-30T00:00"})

        body = response.json()
        assert body["latest"] is False
        assert body["url"] == meteogram.SINGLE_RUNS_URL
        assert body["params"]["run"] == "2026-11-30T00:00"

    def test_plan_matches_the_server_request(self, latest_12z):
        plan = meteogram.plan_request("gfs", 32.35, -95.3, None, now=NOW)
        url, params = meteogram._request_params(
            meteogram.MODELS["GFS"], RUN_12Z, True, 32.35, -95.3
        )
        assert (plan["url"], plan["params"]) == (url, params)

    @pytest.mark.parametrize(
        ("params", "status"),
        [
            ({"model": "NAM"}, 400),
            ({"run": "2026-01-01T00:00"}, 404),
            ({"latitude": "x"}, 400),
        ],
    )
    def test_errors_map_to_status_codes(self, client, latest_12z, params, status):
        response = client.get(self.url(), {**self.params, **params})
        assert response.status_code == status
        assert response.json()["status"] == "error"


def test_every_meteogram_model_has_a_run_time_source():
    assert set(meteogram.MODELS) <= set(meteogram.model_runs.META_DOMAINS)


def test_archive_starts_are_real_dates():
    assert all(isinstance(m.archive_start, date) for m in meteogram.MODELS.values())
