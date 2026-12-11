"""The place page (/weather/<lat>,<lon>/) and its separately loaded panels."""

import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView

from ..place_service import (
    PANELS,
    build_place,
    in_radar_coverage,
    is_unsupported_place,
    panel_context,
    validate_coordinates,
)

logger = logging.getLogger("weather")

# The mixin goes in front of TemplateView; tell mypy what it extends.
if TYPE_CHECKING:
    _MixinBase = TemplateView
else:
    _MixinBase = object


def _place_context(
    context: dict[str, Any], lat: Any, lon: Any, name: str | None = None
) -> dict[str, Any]:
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
    query = urlencode({"latitude": f"{latitude:.6f}", "longitude": f"{longitude:.6f}"})
    context["alert_shapes_url"] = (
        f"{reverse('weather:place-panel', kwargs={'panel': 'alert-shapes'})}?{query}"
    )
    context["page_title"] = f"Weather - {place.display_name}"
    context["is_temp_location"] = True
    return context


class PlacePageMixin(_MixinBase):
    """Show a plain error page, not a broken forecast page, for unusable coordinates."""

    def render_to_response(
        self, context: dict[str, Any], **response_kwargs: Any
    ) -> HttpResponse:
        if context.get("error"):
            response_kwargs["status"] = 400
            self.template_name = "weather/place_error.html"
        response: HttpResponse = super().render_to_response(context, **response_kwargs)
        return response


class TempLocationView(PlacePageMixin, TemplateView):
    """Forecast for map-selected coordinates (?latitude=&longitude=)."""

    template_name = "weather/location_detail.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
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

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        lat, _, lon = kwargs["coords"].partition(",")
        return _place_context(context, lat, lon, self.request.GET.get("name"))


class PlacePanelView(View):
    """One panel of the place page (alerts, current conditions or forecast) as HTML.

    The place page loads each panel separately so its first paint never waits on an
    upstream call, and one failing upstream only affects its own panel.
    """

    def get(self, request: HttpRequest, coords: str, panel: str) -> HttpResponse:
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
            if unsupported:
                # The page swaps every NWS section for one notice when it sees this.
                response["X-Place-Unsupported"] = "1"
        else:
            response = render(request, f"weather/panels/{panel}.html", context)
        response["X-Place-Panel"] = (
            "1"  # lets the page tell fragments from proxy error pages
        )
        return response
