"""Tests for the meteogram page (/weather/<lat>,<lon>/meteogram/) and links to it."""

from unittest.mock import patch

import pytest
from django.urls import reverse

from weather import meteogram

COORDS = "32.35,-95.3"


def _url(coords=COORDS):
    return reverse("weather:meteogram-page", kwargs={"coords": coords})


@pytest.mark.django_db
class TestMeteogramPage:
    def test_renders_the_pickers_without_calling_upstream(self, client):
        with patch("requests.get") as get:
            response = client.get(_url(), {"name": "Tyler, TX"})

        get.assert_not_called()
        assert response.status_code == 200
        assert response.context["models"] == list(meteogram.MODELS)
        assert response.context["initial_model"] == "GFS"
        assert response.context["autoload"] is False
        html = response.content.decode()
        assert 'data-api-url="/api/meteogram/"' in html
        assert 'data-runs-url="/api/meteogram/runs/"' in html
        assert 'data-autoload=""' in html
        assert "plotly.js/3.0.1/plotly-cartesian.min.js" in html
        assert "weather/js/meteogram.js" in html
        assert "Tyler, TX" in html

    def test_a_shared_link_preselects_the_model_and_run_and_loads(self, client):
        response = client.get(_url(), {"model": "hrrr", "run": "2026-11-30T12:00Z"})

        assert response.context["initial_model"] == "HRRR"
        assert response.context["autoload"] is True
        html = response.content.decode()
        assert '<option value="HRRR" selected>' in html
        assert 'data-initial-run="2026-11-30T12:00Z"' in html
        assert 'data-autoload="1"' in html

    def test_an_unknown_model_falls_back_to_gfs_without_loading(self, client):
        response = client.get(_url(), {"model": "NAM"})

        assert response.context["initial_model"] == "GFS"
        assert response.context["autoload"] is False

    def test_invalid_coordinates_show_the_error_page(self, client):
        response = client.get(_url("95.0,10.0"))

        assert response.status_code == 400
        assert "weather/place_error.html" in [t.name for t in response.templates]

    def test_the_place_name_is_escaped(self, client):
        response = client.get(_url(), {"name": "<script>alert(1)</script>"})

        html = response.content.decode()
        assert "<script>alert(1)</script>" not in html
        assert "&lt;script&gt;" in html

    def test_the_initial_run_is_escaped_in_its_attribute(self, client):
        response = client.get(_url(), {"run": '"><script>alert(1)</script>'})

        html = response.content.decode()
        assert '"><script>alert(1)</script>' not in html
        assert 'data-initial-run="&quot;&gt;&lt;script&gt;' in html

    def test_model_names_are_trimmed_and_case_insensitive(self, client):
        response = client.get(_url(), {"model": " rrfs-na "})

        assert response.context["initial_model"] == "RRFS-NA"
        assert response.context["autoload"] is True

    def test_plotly_is_loaded_with_an_integrity_hash(self, client):
        html = client.get(_url()).content.decode()

        assert 'integrity="sha512-' in html
        assert 'crossorigin="anonymous"' in html

    def test_earlier_runs_are_off_until_chosen(self, client):
        html = client.get(_url()).content.decode()

        assert 'id="meteogramTrend"' in html
        assert '<option value="0" selected>Off</option>' in html
        assert '<option value="4">Last 4</option>' in html

    def test_without_a_name_the_coordinates_label_the_place(self, client):
        response = client.get(_url())

        assert response.context["location"].display_name == "32.35, -95.30"


@pytest.mark.django_db
class TestMeteogramStartPage:
    def test_offers_a_place_search_that_opens_the_meteogram(self, client):
        with patch("requests.get") as get:
            response = client.get(reverse("weather:meteogram-start"))

        get.assert_not_called()
        assert response.status_code == 200
        html = response.content.decode()
        assert 'id="placeSearch"' in html
        assert 'data-place-suffix="meteogram/"' in html
        assert 'id="lastPlaceMeteogram"' in html

    def test_the_home_page_search_still_opens_the_forecast(self, client):
        html = client.get(reverse("weather:home")).content.decode()

        assert 'data-place-suffix=""' in html


@pytest.mark.django_db
class TestLinks:
    def test_the_place_page_links_to_its_meteogram(self, client):
        response = client.get(
            reverse("weather:place", kwargs={"coords": COORDS}), {"name": "Tyler, TX"}
        )

        html = response.content.decode()
        assert "/weather/32.350000,-95.300000/meteogram/?name=Tyler%2C%20TX" in html

    def test_the_navigation_has_a_meteogram_link(self, client):
        response = client.get(reverse("weather:home"))

        html = response.content.decode()
        # Without a saved place (read in the browser) it opens the start page.
        assert 'id="navMeteogram" href="/meteogram/"' in html
        assert "weather/js/last_place.js" in html
