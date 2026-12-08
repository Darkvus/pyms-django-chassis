"""Regression tests for 1.0.1."""

from __future__ import annotations

import json
import logging
from unittest.mock import MagicMock

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.http import HttpResponse
from django.test import RequestFactory, override_settings

from pyms_django.base.checks import check_multitenancy
from pyms_django.middlewares.logging import RequestLoggingMiddleware
from pyms_django.models import AllItemsQuerySet
from pyms_django.settings.multitenant import configure_multitenancy


def test_credentials_never_reach_the_logs(caplog: pytest.LogCaptureFixture) -> None:
    request = RequestFactory().post(
        "/api/login/?access_token=SECRET1&page=2",
        data=json.dumps({"user": "ana", "password": "SECRET2", "nested": [{"api_key": "SECRET3"}]}),
        content_type="application/json",
        HTTP_AUTHORIZATION="Bearer SECRET4",
        HTTP_COOKIE="sessionid=SECRET5",
        HTTP_X_API_KEY="SECRET6",
    )
    logger = logging.getLogger("pyms_django")
    logger.addHandler(caplog.handler)
    try:
        RequestLoggingMiddleware(MagicMock(return_value=HttpResponse("OK")))(request)
    finally:
        logger.removeHandler(caplog.handler)

    logged = " ".join(str(record.__dict__) for record in caplog.records)
    assert "SECRET" not in logged
    assert "ana" in logged
    assert "page=2" in logged


def _settings() -> dict:
    return {
        "INSTALLED_APPS": ["django.contrib.contenttypes", "django.contrib.auth", "rest_framework", "apps.orders"],
        "TENANT_APPS": ["apps.orders"],
        "MIDDLEWARE": ["a.Middleware"],
        "DATABASE_ROUTERS": ["a.Router"],
        "DATABASES": {"default": {"ENGINE": "django.db.backends.postgresql"}},
    }


def test_configure_multitenancy_applies_django_tenants() -> None:
    pytest.importorskip("django_tenants")
    settings = _settings()
    configure_multitenancy(settings)
    configure_multitenancy(settings)

    assert settings["DATABASES"]["default"]["ENGINE"] == "django_tenants.postgresql_backend"
    assert settings["MIDDLEWARE"] == ["django_tenants.middleware.main.TenantMainMiddleware", "a.Middleware"]
    assert settings["DATABASE_ROUTERS"][0] == "django_tenants.routers.TenantSyncRouter"
    assert "apps.orders" not in settings["SHARED_APPS"]
    assert "django.contrib.auth" in settings["TENANT_APPS"]
    assert len(settings["INSTALLED_APPS"]) == len(set(settings["INSTALLED_APPS"]))


def test_configure_multitenancy_without_extra_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "django_tenants", None)
    with pytest.raises(ImproperlyConfigured):
        configure_multitenancy(_settings())


def test_check_flags_unconfigured_multitenancy() -> None:
    assert check_multitenancy() == []
    with override_settings(MULTITENANT=True):
        assert [error.id for error in check_multitenancy()] == ["pyms_django.E001"]


def test_all_objects_offers_hard_delete() -> None:
    assert hasattr(AllItemsQuerySet, "hard_delete")
