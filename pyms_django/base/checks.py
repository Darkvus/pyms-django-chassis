"""System checks for pyms-django-chassis."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.checks import Error, register

from pyms_django.settings.multitenant import TENANT_BACKEND


@register()
def check_multitenancy(**_kwargs: Any) -> list[Error]:  # noqa: ANN401
    """Fail loudly when ``MULTITENANT`` is on but django-tenants is not configured."""
    if not getattr(settings, "MULTITENANT", False):
        return []
    configured = (
        "django_tenants" in settings.INSTALLED_APPS and settings.DATABASES["default"]["ENGINE"] == TENANT_BACKEND
    )
    if configured:
        return []
    return [
        Error(
            "MULTITENANT is True but django-tenants is not configured: tenants are NOT isolated.",
            hint="Call configure_multitenancy(globals()) at the end of your settings.",
            id="pyms_django.E001",
        )
    ]
