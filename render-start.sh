#!/usr/bin/env bash
set -euo pipefail

cd weather_app
# One process with threads: a slow upstream call (climate data, a model fetch) no
# longer holds up every other request, and the default 30 s sync-worker timeout no
# longer kills the process mid-request. Memory stays near 110 MB of the 512 MB limit.
exec gunicorn config.wsgi:application --worker-class gthread --workers 1 --threads 4 --timeout 120
