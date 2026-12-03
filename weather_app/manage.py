#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys


def use_os_trust_store():
    """Verify TLS with the operating system's certificates when truststore is installed.

    On some Windows machines Python's bundled certificates cannot verify the upstream
    weather APIs although the system can (curl works), so live calls from runserver
    fail. truststore is a dev dependency only: production (gunicorn) never runs this,
    and it is a no-op where truststore is missing. Set WEATHER_TRUSTSTORE=0 to skip it.
    """
    if os.environ.get("WEATHER_TRUSTSTORE", "1") == "0":
        return False
    try:
        import truststore
    except ImportError:
        return False
    truststore.inject_into_ssl()
    return True


def main():
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    use_os_trust_store()
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
