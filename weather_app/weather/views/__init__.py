"""Web views (HTML pages), grouped by page; API views live in ``weather.api``."""

from .models import (
    MeteogramStartView,
    MeteogramView,
    ModelDetailRedirectView,
    ModelsView,
)
from .pages import HomeView, RegionalReportView
from .place import PlacePanelView, PlaceView, TempLocationView

__all__ = [
    "HomeView",
    "MeteogramStartView",
    "MeteogramView",
    "ModelDetailRedirectView",
    "ModelsView",
    "PlacePanelView",
    "PlaceView",
    "RegionalReportView",
    "TempLocationView",
]
