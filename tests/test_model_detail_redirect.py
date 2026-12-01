"""The old per-model page (/models/<name>/) redirects to the meteogram (M5)."""

from unittest.mock import patch

import pytest
from django.urls import reverse

TYLER = {"latitude": "32.35", "longitude": "-95.3", "forecast_days": "7"}


def _old(model):
    return reverse("weather:model-detail", kwargs={"model_name": model})


def _meteogram(coords="32.3500,-95.3000"):
    return reverse("weather:meteogram-page", kwargs={"coords": coords})


@pytest.mark.django_db
class TestModelDetailRedirect:
    @pytest.mark.parametrize(
        ("old", "model"),
        [("GFS", "GFS"), ("hrrr", "HRRR"), ("RRFS-NA", "RRFS-NA"), ("NAM", "RRFS")],
    )
    def test_old_links_open_the_meteogram_for_that_model(self, client, old, model):
        with patch("requests.get") as get:
            response = client.get(_old(old), TYLER)

        get.assert_not_called()
        assert response.status_code == 301
        assert response["Location"] == f"{_meteogram()}?model={model}"

    def test_an_unknown_model_opens_the_place_without_choosing_one(self, client):
        response = client.get(_old("NOPE"), TYLER)

        assert response.status_code == 301
        assert response["Location"] == _meteogram()

    @pytest.mark.parametrize(
        "params",
        [{}, {"latitude": "x", "longitude": "1"}, {"latitude": "95", "longitude": "0"}],
    )
    def test_without_usable_coordinates_it_opens_the_start_page(self, client, params):
        response = client.get(_old("GFS"), params)

        assert response.status_code == 301
        assert response["Location"] == reverse("weather:meteogram-start")

    def test_the_redirect_lands_on_a_working_page(self, client):
        response = client.get(_old("ECMWF"), TYLER, follow=True)

        assert response.status_code == 200
        assert response.context["initial_model"] == "ECMWF"
        assert response.context["autoload"] is True
