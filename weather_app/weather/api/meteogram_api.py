"""API endpoints for the model-run meteogram: one run's data, and the recent runs."""

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from weather import meteogram
from weather.place_service import validate_coordinates


class MeteogramThrottle(AnonRateThrottle):
    # A cold request is one large upstream call that counts as several against the
    # free tier, so keep it modest; repeat views of a run are served from the cache.
    scope = "meteogram"
    rate = "60/hour"


class MeteogramRunsThrottle(AnonRateThrottle):
    # Cheap (one small cached metadata read), but the page asks on every model change.
    scope = "meteogram_runs"
    rate = "240/hour"


def _error(exc: meteogram.MeteogramError) -> Response:
    return Response({"status": "error", "error": exc.user_message}, status=exc.status)


class MeteogramAPIView(APIView):
    """GET /api/meteogram/?latitude=&longitude=&model=GFS&run=2026-11-30T12:00

    ``run`` is the run's UTC start; leave it out (or pass ``latest``) for the newest run.
    """

    permission_classes = []  # Public endpoint
    throttle_classes = [MeteogramThrottle]

    def get(self, request: Request) -> Response:
        try:
            lat, lon = validate_coordinates(
                request.query_params.get("latitude"),
                request.query_params.get("longitude"),
            )
        except ValueError:
            return Response(
                {"status": "error", "error": "Valid latitude and longitude required"},
                status=400,
            )
        try:
            data = meteogram.get_meteogram(
                request.query_params.get("model"),
                lat,
                lon,
                request.query_params.get("run"),
            )
        except meteogram.MeteogramError as exc:
            return _error(exc)
        return Response({"status": "success", **data})


class MeteogramRequestThrottle(AnonRateThrottle):
    # Cheap (a cached metadata read); the browser then fetches the run itself.
    scope = "meteogram_request"
    rate = "240/hour"


class MeteogramRequestAPIView(APIView):
    """GET /api/meteogram/request/?latitude=&longitude=&model=GFS&run=...

    Returns the Open-Meteo URL and parameters for the run, so the visitor's browser
    fetches the data from its own address instead of the server's shared one.
    """

    permission_classes = []  # Public endpoint
    throttle_classes = [MeteogramRequestThrottle]

    def get(self, request: Request) -> Response:
        try:
            lat, lon = validate_coordinates(
                request.query_params.get("latitude"),
                request.query_params.get("longitude"),
            )
        except ValueError:
            return Response(
                {"status": "error", "error": "Valid latitude and longitude required"},
                status=400,
            )
        try:
            data = meteogram.plan_request(
                request.query_params.get("model"),
                lat,
                lon,
                request.query_params.get("run"),
            )
        except meteogram.MeteogramError as exc:
            return _error(exc)
        return Response({"status": "success", **data})


class MeteogramRunsAPIView(APIView):
    """GET /api/meteogram/runs/?model=GFS: the last 7 days of runs, newest first."""

    permission_classes = []  # Public endpoint
    throttle_classes = [MeteogramRunsThrottle]

    def get(self, request: Request) -> Response:
        try:
            data = meteogram.list_runs(request.query_params.get("model"))
        except meteogram.MeteogramError as exc:
            return _error(exc)
        return Response({"status": "success", **data})
