# Changelog

## 1.0.1

### Security
- `RequestLoggingMiddleware` no longer logs credentials: `Authorization`, `Cookie`, API keys,
  passwords and tokens are masked in headers, query strings and (nested) JSON bodies.

### Fixed
- `MULTITENANT = True` had no effect, so projects silently ran without tenant isolation.
- `Model.all_objects` querysets now provide `hard_delete()`.

### Upgrading
Multi-tenant projects must call `configure_multitenancy(globals())` at the end of their settings.
`manage.py check` now fails (`pyms_django.E001`) if `MULTITENANT` is on but not configured.
