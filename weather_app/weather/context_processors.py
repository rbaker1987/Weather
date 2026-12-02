"""
Context processors for making settings available in templates.
"""

from typing import Any

from django.conf import settings
from django.http import HttpRequest


def settings_context(_request: HttpRequest) -> dict[str, Any]:
    """
    Add selected settings to template context.
    """
    return {
        "OPENWEATHERMAP_API_KEY": settings.OPENWEATHERMAP_API_KEY,
    }
