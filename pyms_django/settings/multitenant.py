"""Schema-based multi-tenancy configuration for projects using the chassis."""

from __future__ import annotations

from typing import Any, Final

from django.core.exceptions import ImproperlyConfigured

TENANT_BACKEND: Final[str] = "django_tenants.postgresql_backend"
TENANT_MIDDLEWARE: Final[str] = "django_tenants.middleware.main.TenantMainMiddleware"
TENANT_ROUTER: Final[str] = "django_tenants.routers.TenantSyncRouter"
PER_TENANT_APPS: Final[list[str]] = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
]


def configure_multitenancy(settings: dict[str, Any]) -> None:
    """Apply django-tenants to a settings module.

    Call it at the **end** of the project settings, after ``INSTALLED_APPS`` and
    ``TENANT_APPS`` are final::

        MULTITENANT = True
        TENANT_APPS = ["apps.orders"]
        configure_multitenancy(globals())

    Users, sessions and content types are created in every tenant schema, so
    accounts are isolated between tenants. Calling it twice is harmless.

    Args:
        settings: The ``globals()`` of the settings module, modified in place.

    Raises:
        ImproperlyConfigured: If ``django-tenants`` is not installed.
    """
    try:
        import django_tenants  # noqa: F401
    except ImportError as exc:
        msg = "MULTITENANT requires the 'tenant' extra: pip install 'pyms-django-chassis[tenant]'"
        raise ImproperlyConfigured(msg) from exc

    local_tenant_apps = [app for app in settings.get("TENANT_APPS", []) if app not in PER_TENANT_APPS]
    shared = ["django_tenants", "pyms_django.tenants"]
    shared += [app for app in settings["INSTALLED_APPS"] if app not in shared and app not in local_tenant_apps]
    tenant = [*PER_TENANT_APPS, *local_tenant_apps]

    settings["MULTITENANT"] = True
    settings["SHARED_APPS"] = shared
    settings["TENANT_APPS"] = tenant
    settings["INSTALLED_APPS"] = [*shared, *(app for app in tenant if app not in shared)]
    settings["TENANT_MODEL"] = "tenants.Tenant"
    settings["TENANT_DOMAIN_MODEL"] = "tenants.Domain"
    settings["MIDDLEWARE"] = [TENANT_MIDDLEWARE, *(m for m in settings["MIDDLEWARE"] if m != TENANT_MIDDLEWARE)]
    settings["DATABASE_ROUTERS"] = [
        TENANT_ROUTER,
        *(r for r in settings.get("DATABASE_ROUTERS", []) if r != TENANT_ROUTER),
    ]
    for database in settings["DATABASES"].values():
        if "postgis" in database["ENGINE"]:
            settings["ORIGINAL_BACKEND"] = database["ENGINE"]
        database["ENGINE"] = TENANT_BACKEND
