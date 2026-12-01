"""Django REST Framework views for weather API."""

import logging
from urllib.parse import urlencode

from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from django.views.generic import RedirectView, TemplateView

from . import meteogram
from .place_service import (
    PANELS,
    build_place,
    in_radar_coverage,
    is_unsupported_place,
    panel_context,
    validate_coordinates,
)
from .regional_pages import ReportUnavailableError, build_report

logger = logging.getLogger("weather")


# =============================================================================
# Django Web Interface Views
# =============================================================================


class HomeView(TemplateView):
    """Home page: use my location or enter a location (nothing is stored)."""

    template_name = "weather/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = "Weather"
        return context


class RegionalReportView(TemplateView):
    """A regional report (East Texas, NM Mountains) written elsewhere each morning.

    The text is read on demand from the ralphs-weather-pages data file (see
    ``regional_pages``); if it cannot be loaded the page says so with a 503.
    """

    template_name = "weather/regional/report.html"
    slug = ""
    page_title = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            context["report"] = build_report(self.slug)
        except ReportUnavailableError as exc:
            logger.warning("Regional report %s unavailable: %s", self.slug, exc)
            context["report"] = None
        context["page_title"] = self.page_title
        context["theme"] = "et" if self.slug == "east-texas" else "nm"
        return context

    def render_to_response(self, context, **response_kwargs):
        if context["report"] is None:
            response_kwargs["status"] = 503
        return super().render_to_response(context, **response_kwargs)


class ModelsView(TemplateView):
    """View for comparing weather models (place chosen by URL or map picker)."""

    template_name = "weather/models.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = "Weather Models"
        return context


def _place_context(context, lat, lon, name=None):
    """Fill ``context`` for location_detail.html from coordinates in the request.

    No database rows are created and no upstream call is made here: the place is a
    stand-in object built from the URL, and each panel loads its own data afterwards
    (see ``PlacePanelView``).
    """
    try:
        latitude, longitude = validate_coordinates(lat, lon)
    except ValueError:
        context["error"] = "Latitude and longitude are required and must be valid"
        context["page_title"] = "Weather"
        return context

    place = build_place(latitude, longitude, name)
    context["location"] = place
    context["latitude"] = latitude
    context["longitude"] = longitude
    context["panel_coords"] = f"{latitude:.6f},{longitude:.6f}"
    context["radar_supported"] = in_radar_coverage(latitude, longitude)
    context["page_title"] = f"Weather - {place.display_name}"
    context["is_temp_location"] = True
    return context


class PlacePageMixin:
    """Show a plain error page, not a broken forecast page, for unusable coordinates."""

    def render_to_response(self, context, **response_kwargs):
        if context.get("error"):
            response_kwargs["status"] = 400
            self.template_name = "weather/place_error.html"
        return super().render_to_response(context, **response_kwargs)


class TempLocationView(PlacePageMixin, TemplateView):
    """Forecast for map-selected coordinates (?latitude=&longitude=)."""

    template_name = "weather/location_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        return _place_context(
            context,
            self.request.GET.get("latitude"),
            self.request.GET.get("longitude"),
            self.request.GET.get("name"),
        )


class PlaceView(PlacePageMixin, TemplateView):
    """Forecast for a place carried in the URL: /weather/<lat>,<lon>/?name=."""

    template_name = "weather/location_detail.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lat, _, lon = kwargs["coords"].partition(",")
        return _place_context(context, lat, lon, self.request.GET.get("name"))


class MeteogramStartView(TemplateView):
    """Pick a place for its meteogram: /meteogram/ (the nav link without a saved place)."""

    template_name = "weather/meteogram_start.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = "Model meteogram"
        return context


class MeteogramView(PlacePageMixin, TemplateView):
    """One model run at a place as a meteogram: /weather/<lat>,<lon>/meteogram/.

    The page itself makes no upstream call; it loads the run from ``/api/meteogram/``
    when the user presses Run, or right away when the URL already names a model.
    """

    template_name = "weather/meteogram.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lat, _, lon = kwargs["coords"].partition(",")
        try:
            latitude, longitude = validate_coordinates(lat, lon)
        except ValueError:
            context["error"] = "Latitude and longitude are required and must be valid"
            context["page_title"] = "Meteogram"
            return context

        place = build_place(latitude, longitude, self.request.GET.get("name"))
        requested = (self.request.GET.get("model") or "").strip().upper()
        context.update(
            {
                "location": place,
                "latitude": latitude,
                "longitude": longitude,
                "place_coords": f"{latitude:.6f},{longitude:.6f}",
                "models": list(meteogram.MODELS),
                "initial_model": requested if requested in meteogram.MODELS else "GFS",
                "autoload": requested in meteogram.MODELS,
                "initial_run": self.request.GET.get("run", ""),
                "page_title": f"Meteogram - {place.display_name}",
            }
        )
        return context


class PlacePanelView(View):
    """One panel of the place page (alerts, current conditions or forecast) as HTML.

    The place page loads each panel separately so its first paint never waits on an
    upstream call, and one failing upstream only affects its own panel.
    """

    def get(self, request, coords, panel):
        if panel not in PANELS:
            raise Http404("Unknown panel")
        lat, _, lon = coords.partition(",")
        try:
            latitude, longitude = validate_coordinates(lat, lon)
        except ValueError:
            return HttpResponse("Invalid coordinates", status=400)

        try:
            context = panel_context(panel, latitude, longitude)
        except Exception as exc:
            logger.warning("Place panel %s failed: %s", panel, exc)
            unsupported = is_unsupported_place(exc)
            message = (
                "The National Weather Service does not cover this location."
                if unsupported
                else "This section is unavailable right now."
            )
            response = render(
                request,
                "weather/panels/error.html",
                {"message": message, "retryable": not unsupported},
                status=404 if unsupported else 502,
            )
        else:
            response = render(request, f"weather/panels/{panel}.html", context)
        response["X-Place-Panel"] = (
            "1"  # lets the page tell fragments from proxy error pages
        )
        return response


class ModelDetailRedirectView(RedirectView):
    """The old per-model page (/models/<name>/) now lives on the meteogram.

    Keeps old links and bookmarks working: with coordinates it opens that place's
    meteogram for the model (NAM, retired upstream on 2026-11-03, maps to RRFS); without
    usable coordinates it opens the meteogram start page.
    """

    permanent = True

    def get_redirect_url(self, *args, **kwargs):
        name = str(kwargs.get("model_name", "")).strip().upper()
        name = {"NAM": "RRFS"}.get(name, name)
        try:
            lat, lon = validate_coordinates(
                self.request.GET.get("latitude"), self.request.GET.get("longitude")
            )
        except ValueError:
            return reverse("weather:meteogram-start")
        url = reverse(
            "weather:meteogram-page", kwargs={"coords": f"{lat:.4f},{lon:.4f}"}
        )
        if name in meteogram.MODELS:
            return f"{url}?{urlencode({'model': name})}"
        return url
