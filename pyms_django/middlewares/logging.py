"""Request logging and OpenTelemetry metrics middleware for pyms-django-chassis."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import threading
import time
from typing import TYPE_CHECKING, Any, Final

from django.conf import settings
from django.http import QueryDict

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.http import HttpRequest, HttpResponse

logger = logging.getLogger(__name__)

EXCLUDED_PATHS: Final[list[str]] = [
    "health-check",
    "version",
    "redoc",
    "static",
    "dependencies",
]

MASK: Final[str] = "***"
SENSITIVE_NAMES: Final[re.Pattern[str]] = re.compile(
    r"passw|passwd|pwd|secret|token|authorization|cookie|api[-_]?key|session|credential|signature",
    re.IGNORECASE,
)


def _redact(value: Any, extra: set[str]) -> Any:  # noqa: ANN401
    """Recursively mask sensitive keys in dicts and lists."""
    if isinstance(value, dict):
        return {
            key: MASK if SENSITIVE_NAMES.search(str(key)) or str(key).lower() in extra else _redact(item, extra)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item, extra) for item in value]
    return value


def _safe_url(request: HttpRequest) -> str:
    """Absolute URL with sensitive query parameters masked."""
    url = request.build_absolute_uri()
    if not request.META.get("QUERY_STRING"):
        return url
    query = QueryDict(request.META["QUERY_STRING"], mutable=True)
    for key in list(query):
        if SENSITIVE_NAMES.search(key):
            query.setlist(key, [MASK])
    return f"{url.split('?', 1)[0]}?{query.urlencode(safe='*')}"


def _get_counter() -> object | None:
    """Create an OpenTelemetry HTTP response status counter, or return ``None``.

    Returns:
        An OpenTelemetry ``Counter`` instrument, or ``None`` if the SDK is not installed.
    """
    try:
        from opentelemetry import metrics

        meter = metrics.get_meter(__name__)
        return meter.create_counter(
            name="microservice_http_response_status",
            description="HTTP response status counter",
        )
    except ImportError:
        return None


def _get_histogram() -> object | None:
    """Create an OpenTelemetry HTTP request latency histogram, or return ``None``.

    Returns:
        An OpenTelemetry ``Histogram`` instrument, or ``None`` if the SDK is not installed.
    """
    try:
        from opentelemetry import metrics

        meter = metrics.get_meter(__name__)
        return meter.create_histogram(
            name="microservice_http_request_latency",
            description="HTTP request latency in milliseconds",
            unit="ms",
        )
    except ImportError:
        return None


class RequestLoggingMiddleware:
    """Middleware that logs requests/responses and records OpenTelemetry metrics."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response
        self._counter = _get_counter()
        self._histogram = _get_histogram()

    def _should_skip(self, path: str) -> bool:
        """Return ``True`` if the request path should be excluded from logging.

        Args:
            path: The request path to check.

        Returns:
            ``True`` when *path* contains any of the ``EXCLUDED_PATHS`` segments.
        """
        return any(excluded in path for excluded in EXCLUDED_PATHS)

    def _get_request_payload(self, request: HttpRequest) -> dict[str, Any] | str:
        """Extract the request body, masking secrets and ``DISABLED_PAYLOAD_LOGGING`` fields.

        Args:
            request: The incoming HTTP request.

        Returns:
            Parsed JSON payload dict with sensitive fields masked, or an empty string.
        """
        disabled_logging: dict[str, list[str]] = getattr(settings, "DISABLED_PAYLOAD_LOGGING", {})
        disabled_fields = {name.lower() for name in disabled_logging.get(request.path, [])}

        try:
            body = request.body.decode("utf-8")
            if body:
                return _redact(json.loads(body), disabled_fields)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return ""
        return ""

    def _get_request_headers(self, request: HttpRequest) -> dict[str, str]:
        """Extract HTTP headers from the request META dict.

        Args:
            request: The incoming HTTP request.

        Returns:
            Dictionary of header names to their values.
        """
        headers: dict[str, str] = {}
        for key, value in request.META.items():
            if key.startswith("HTTP_"):
                header_name = key[5:].replace("_", "-").title()
                headers[header_name] = value
            elif key in ("CONTENT_TYPE", "CONTENT_LENGTH"):
                headers[key.replace("_", "-").title()] = value
        return _redact(headers, set())

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if self._should_skip(request.path):
            return self.get_response(request)

        start_time = time.monotonic()

        # Log REQUEST
        logger.info(
            "REQUEST",
            extra={
                "url": _safe_url(request),
                "method": request.method,
                "headers": self._get_request_headers(request),
                "payload": self._get_request_payload(request),
            },
        )

        response = self.get_response(request)

        # Calculate response time
        elapsed_ms = (time.monotonic() - start_time) * 1000

        # Log RESPONSE
        log_data: dict[str, Any] = {
            "url": _safe_url(request),
            "method": request.method,
            "status_code": response.status_code,
            "response_time_ms": round(elapsed_ms, 2),
        }

        if response.status_code >= 500:
            logger.error("RESPONSE", extra=log_data)
        else:
            logger.info("RESPONSE", extra=log_data)

        # Record metrics
        metric_attrs = {
            "endpoint": request.path,
            "method": request.method or "",
            "status": str(response.status_code),
            "worker_id": str(os.getpid()),
            "thread_id": str(threading.current_thread().ident),
        }

        if self._counter:
            with contextlib.suppress(Exception):
                self._counter.add(1, metric_attrs)

        if self._histogram:
            with contextlib.suppress(Exception):
                self._histogram.record(elapsed_ms, metric_attrs)

        return response
