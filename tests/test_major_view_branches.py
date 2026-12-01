"""Tests for major remaining view branches."""

from unittest.mock import patch

import pytest
from django.urls import reverse


@pytest.mark.django_db
class TestTempLocationShell:
    def test_temp_location_renders_without_calling_upstreams(self, client):
        with patch("requests.get", side_effect=AssertionError("no upstream")):
            response = client.get(
                reverse("weather:temp-location"),
                {"latitude": "30", "longitude": "-97"},
            )

        assert response.status_code == 200
        assert response.context["is_temp_location"] is True
        assert "/panel/forecast/" in response.content.decode()
