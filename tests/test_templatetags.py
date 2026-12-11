"""Tests for the template tags and filters (ui_tags, text_filters)."""

from dataclasses import dataclass

import pytest

from weather.templatetags.text_filters import nws_paragraphs, truncate_smart
from weather.templatetags.ui_tags import (
    condition_icon,
    is_mixed_precip,
    is_snow_precip,
    needs_chance_layout,
    pop_icon,
    round_pop,
    should_show_feels_like,
    temp_bg_class,
)


class TestConditionIcon:
    """Test condition_icon template filter."""

    def test_none_returns_default(self):
        """Test that None returns default cloud-sun icon."""
        assert condition_icon(None) == "cloud-sun"

    def test_empty_string_returns_default(self):
        """Test that empty string returns default icon."""
        assert condition_icon("") == "cloud-sun"

    def test_storm_keywords(self):
        """Test storm-related keywords return bolt icon."""
        assert condition_icon("Thunderstorm") == "bolt"
        assert condition_icon("T-Storm") == "bolt"
        assert condition_icon("storm") == "bolt"

    def test_ice_keywords(self):
        """Test ice-related keywords return cloud-meatball icon."""
        assert condition_icon("Icy conditions") == "cloud-meatball"
        assert condition_icon("Freezing rain") == "cloud-meatball"
        assert condition_icon("Sleet") == "cloud-meatball"

    def test_snow_keywords(self):
        """Test snow-related keywords return snowflake icon."""
        assert condition_icon("Snow") == "snowflake"
        assert condition_icon("Flurries") == "snowflake"
        assert condition_icon("Blizzard") == "snowflake"

    def test_fog_keywords(self):
        """Test fog-related keywords return smog icon."""
        assert condition_icon("Fog") == "smog"
        assert condition_icon("Mist") == "smog"
        assert condition_icon("Haze") == "smog"

    def test_rain_keywords(self):
        """Test rain-related keywords return cloud-rain icon."""
        assert condition_icon("Rain") == "cloud-rain"
        assert condition_icon("Shower") == "cloud-rain"
        assert condition_icon("Drizzle") == "cloud-rain"

    def test_wind_keyword(self):
        """Test wind keyword returns wind icon."""
        assert condition_icon("Windy") == "wind"

    def test_windy_and_cloudy_returns_wind_icon(self):
        """Test that 'windy and cloudy' returns wind icon (wind has priority)."""
        assert condition_icon("Windy and cloudy") == "wind"

    def test_partly_keyword(self):
        """Test partly keyword returns cloud-sun icon."""
        assert condition_icon("Partly cloudy") == "cloud-sun"

    def test_sunny_keywords(self):
        """Test sunny/clear/fair keywords return sun icon."""
        assert condition_icon("Sunny") == "sun"
        assert condition_icon("Clear") == "sun"
        assert condition_icon("Fair") == "sun"

    def test_cloudy_keywords(self):
        """Test cloudy/overcast keywords return cloud icon."""
        assert condition_icon("Cloudy") == "cloud"
        assert condition_icon("Overcast") == "cloud"

    def test_unknown_condition_returns_default(self):
        """Test unknown conditions return default icon."""
        assert condition_icon("Unknown weather") == "cloud-sun"

    def test_case_insensitive(self):
        """Test that matching is case-insensitive."""
        assert condition_icon("THUNDERSTORM") == "bolt"
        assert condition_icon("RaIn") == "cloud-rain"


class TestTempBgClass:
    """Test temp_bg_class template filter."""

    def test_valid_integer(self):
        """Test valid integer returns correct class."""
        assert temp_bg_class(75) == "temp-bg-75"

    def test_valid_string_integer(self):
        """Test valid string integer returns correct class."""
        assert temp_bg_class("85") == "temp-bg-85"

    def test_negative_temperature(self):
        """Test negative temperature works."""
        assert temp_bg_class(-10) == "temp-bg--10"

    def test_zero_temperature(self):
        """Test zero temperature works."""
        assert temp_bg_class(0) == "temp-bg-0"

    def test_none_returns_empty(self):
        """Test None returns empty string."""
        assert temp_bg_class(None) == ""

    def test_invalid_string_returns_empty(self):
        """Test invalid string returns empty string."""
        assert temp_bg_class("not a number") == ""

    def test_float_converts_to_int(self):
        """Test float is converted to int."""
        assert temp_bg_class(75.8) == "temp-bg-75"

    def test_empty_string_returns_empty(self):
        """Test empty string returns empty string."""
        assert temp_bg_class("") == ""


@dataclass
class Forecast:
    short_forecast: str
    precipitation_probability: object = None
    is_daytime: bool = True
    temperature: object = 70
    apparent_temperature: object = 70


@pytest.mark.parametrize(
    ("condition", "pop", "daytime", "expected"),
    [
        ("Thunderstorm", 50, True, "bolt"),
        ("Snow", 50, True, "snowflake"),
        ("Rain", 50, True, "tint"),
        ("Snow", 20, True, "cloud-snow"),
        ("Rain", 20, True, "cloud-rain"),
        ("Partly cloudy", 5, False, "cloud-moon"),
        ("Clear", 5, False, "moon"),
        ("Cloudy", 5, True, "cloud"),
    ],
)
def test_condition_icon_uses_probability_and_daylight_branches(
    condition, pop, daytime, expected
):
    assert condition_icon(Forecast(condition, pop, daytime), "night") == expected


def test_condition_icon_accepts_text_and_boolean_period_type():
    assert condition_icon("Partly cloudy", False) == "cloud-moon"
    assert condition_icon(None, False) == "cloud-moon"


@pytest.mark.parametrize(
    ("actual", "apparent", "expected"),
    [(70, 70, False), (70, 64, True), (None, 60, False), ("bad", 60, False)],
)
def test_should_show_feels_like_accepts_separate_values(actual, apparent, expected):
    assert should_show_feels_like(actual, apparent) is expected


def test_should_show_feels_like_accepts_forecast_object():
    assert should_show_feels_like(
        Forecast("Sunny", temperature=70, apparent_temperature=60)
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, None), (14, 10), (15, 20), (26, 30), ("bad", "bad")],
)
def test_round_pop_handles_values(value, expected):
    assert round_pop(value) == expected


def test_pop_icon_is_constant():
    assert pop_icon(80, "Rain") == "tint"


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Forecast("Snow", 20), "snow"), (Forecast("Thunderstorm", 20), "storm")],
)
def test_needs_chance_layout_for_snow_and_storm(value, expected):
    assert needs_chance_layout(value) == expected


def test_needs_chance_layout_handles_invalid_inputs():
    assert needs_chance_layout("Snow") == ""
    assert needs_chance_layout(Forecast("Snow", "bad")) == ""
    assert needs_chance_layout(Forecast("Snow")) == ""


def test_needs_chance_layout_returns_empty_for_non_chance_precip():
    assert needs_chance_layout(Forecast("Cloudy", 20)) == ""


def test_precipitation_filters_handle_objects_and_none():
    assert is_snow_precip(Forecast("Light snow", 30)) is True
    assert is_snow_precip(None) is False
    assert is_mixed_precip(Forecast("Rain and snow", 50)) is False
    assert is_mixed_precip(None) is False


@pytest.mark.parametrize(
    ("text", "max_length", "expected"),
    [
        ("", 10, ""),
        ("Short text", 20, "Short text"),
        ("First sentence. Second sentence.", 20, "First sentence."),
        ("A reasonably long phrase without punctuation", 20, "A reasonably long..."),
        ("Supercalifragilisticexpialidocious", 10, "Supercalif..."),
    ],
)
def test_truncate_smart_handles_input_and_truncation_branches(
    text, max_length, expected
):
    assert truncate_smart(text, max_length) == expected


def test_truncate_smart_keeps_multiple_sentences_when_they_fit():
    text = "Sunny today. Clear tonight."

    assert truncate_smart(text, 30) == text


def test_nws_paragraphs_joins_wrapped_lines_and_splits_on_blank_lines():
    text = "* WHAT...Gusts\r\nto 50 mph.\r\n\r\n\n\n* WHERE...Cleveland."

    assert nws_paragraphs(text) == ["* WHAT...Gusts to 50 mph.", "* WHERE...Cleveland."]


@pytest.mark.parametrize("text", [None, "", "   "])
def test_nws_paragraphs_of_nothing_is_empty(text):
    assert nws_paragraphs(text) == []
