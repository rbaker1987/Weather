"""Model pages: the models comparison page and the model-run meteogram."""

from typing import Any
from urllib.parse import urlencode

from django.urls import reverse
from django.views.generic import RedirectView, TemplateView

from .. import meteogram
from ..place_service import build_place, validate_coordinates
from .place import PlacePageMixin


class ModelsView(TemplateView):
    """View for comparing weather models (place chosen by URL or map picker)."""

    template_name = "weather/models.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["page_title"] = "Weather Models"
        return context


class MeteogramStartView(TemplateView):
    """Pick a place for its meteogram: /meteogram/ (the nav link without a saved place)."""

    template_name = "weather/meteogram_start.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["page_title"] = "Model meteogram"
        return context


class MeteogramView(PlacePageMixin, TemplateView):
    """One model run at a place as a meteogram: /weather/<lat>,<lon>/meteogram/.

    The page itself makes no upstream call; it loads the run from ``/api/meteogram/``
    when the user presses Run, or right away when the URL already names a model.
    """

    template_name = "weather/meteogram.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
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


class ModelDetailRedirectView(RedirectView):
    """The old per-model page (/models/<name>/) now lives on the meteogram.

    Keeps old links and bookmarks working: with coordinates it opens that place's
    meteogram for the model (NAM, retired upstream on 2026-11-03, maps to RRFS); without
    usable coordinates it opens the meteogram start page.
    """

    permanent = True

    def get_redirect_url(self, *args: Any, **kwargs: Any) -> str:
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
