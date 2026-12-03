"""Tests for the Django entry points: manage.py, ASGI and WSGI."""

import runpy
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = ROOT / "weather_app"


def test_manage_py_executes_django_entrypoint(monkeypatch):
    # Keep the real truststore (a dev dependency) out of the test session's SSL setup.
    monkeypatch.setenv("WEATHER_TRUSTSTORE", "0")
    manage_py = APP_ROOT / "manage.py"

    with patch("django.core.management.execute_from_command_line") as execute:
        runpy.run_path(str(manage_py), run_name="__main__")

    execute.assert_called_once()
    assert execute.call_args[0][0]


def test_config_asgi_module_sets_application():
    asgi_path = APP_ROOT / "config" / "asgi.py"

    with patch("django.core.asgi.get_asgi_application", return_value="asgi-app"):
        namespace = runpy.run_path(str(asgi_path), run_name="__main__")

    assert namespace["application"] == "asgi-app"


def test_config_wsgi_module_sets_application():
    wsgi_path = APP_ROOT / "config" / "wsgi.py"

    with patch("django.core.wsgi.get_wsgi_application", return_value="wsgi-app"):
        namespace = runpy.run_path(str(wsgi_path), run_name="__main__")

    assert namespace["application"] == "wsgi-app"


def _manage_namespace():
    return runpy.run_path(str(APP_ROOT / "manage.py"), run_name="manage")


def test_manage_py_uses_the_os_trust_store_when_truststore_is_installed(monkeypatch):
    fake = SimpleNamespace(inject_into_ssl=Mock())
    monkeypatch.setitem(sys.modules, "truststore", fake)
    monkeypatch.delenv("WEATHER_TRUSTSTORE", raising=False)

    assert _manage_namespace()["use_os_trust_store"]() is True
    fake.inject_into_ssl.assert_called_once_with()


def test_manage_py_trust_store_can_be_turned_off(monkeypatch):
    fake = SimpleNamespace(inject_into_ssl=Mock())
    monkeypatch.setitem(sys.modules, "truststore", fake)
    monkeypatch.setenv("WEATHER_TRUSTSTORE", "0")

    assert _manage_namespace()["use_os_trust_store"]() is False
    fake.inject_into_ssl.assert_not_called()


def test_manage_py_runs_without_truststore(monkeypatch):
    # A None entry in sys.modules makes the import raise ImportError.
    monkeypatch.setitem(sys.modules, "truststore", None)
    monkeypatch.delenv("WEATHER_TRUSTSTORE", raising=False)

    assert _manage_namespace()["use_os_trust_store"]() is False
