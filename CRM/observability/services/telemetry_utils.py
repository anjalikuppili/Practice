"""
Telemetry Utilities — shared helpers for safe metric rendering,
availability classification, and severity classification across all
observability dashboards.

Design goals:
  - Prevent misleading "healthy zero" displays when exporters are down
  - Provide consistent unavailability states across all dashboards
  - Centralise severity thresholds so they are defined once
  - Keep all helpers pure functions — no Prometheus calls here
  - No external dependencies beyond the standard library
"""

# ── Sentinel value ────────────────────────────────────────────────────────────
# UNAVAILABLE is returned by service methods when a metric could not be fetched
# due to an exporter outage, timeout, or connection error — as distinct from a
# genuine zero value. Templates check `is not None` and `!= UNAVAILABLE`.
UNAVAILABLE = "unavailable"


# ── Availability states ───────────────────────────────────────────────────────
# Used to classify the state of an entire exporter or metric group.
AVAIL_OK          = "available"    # metrics fetched successfully
AVAIL_DEGRADED    = "degraded"     # some metrics missing, others present
AVAIL_UNAVAILABLE = "unavailable"  # exporter unreachable or all metrics failed


# ── Telemetry freshness ───────────────────────────────────────────────────────
# Thresholds for classifying how long a Prometheus fetch took.
# fresh:   ≤10s  — data is current
# delayed: 10–20s — Prometheus may be under load
# stale:   >20s  — data should not be trusted as current
_FRESH_THRESHOLD_S   = 10
_DELAYED_THRESHOLD_S = 20


def classify_freshness(fetch_duration_s: float) -> str:
    """
    Classify telemetry freshness based on how long the Prometheus fetch took.
    Returns: "fresh" | "delayed" | "stale"
    """
    if fetch_duration_s <= _FRESH_THRESHOLD_S:
        return "fresh"
    if fetch_duration_s <= _DELAYED_THRESHOLD_S:
        return "delayed"
    return "stale"


# ── Shared severity classifiers ───────────────────────────────────────────────
# Centralised thresholds used across multiple dashboards and services.
# All classifiers return: "normal" | "warning" | "danger" | "none"
# "none" is returned when the value is None (metric unavailable).

def classify_percentage(
    value: float | None,
    warn: float,
    danger: float,
    invert: bool = False,
) -> str:
    """
    Classify a percentage metric.

    Args:
        value:  the metric value, or None if unavailable
        warn:   threshold above which severity becomes "warning"
        danger: threshold above which severity becomes "danger"
        invert: if True, lower values are worse (e.g. cache hit rate)

    Examples:
        classify_percentage(85, warn=60, danger=80)         → "danger"
        classify_percentage(30, warn=50, danger=20, invert=True) → "warning"
        classify_percentage(None, ...)                       → "none"
    """
    if value is None:
        return "none"
    if invert:
        # Lower is worse: value < danger → danger, value < warn → warning
        if value < danger:
            return "danger"
        if value < warn:
            return "warning"
        return "normal"
    else:
        if value > danger:
            return "danger"
        if value > warn:
            return "warning"
        return "normal"


def classify_latency_ms(value: float | None, warn: int = 1000, danger: int = 3000) -> str:
    """
    Classify a latency value in milliseconds.
    Defaults match the global health strip thresholds.
    """
    if value is None:
        return "none"
    if value > danger:
        return "danger"
    if value > warn:
        return "warning"
    return "normal"


def classify_rate(value: float | None, warn: float, danger: float) -> str:
    """
    Classify a rate metric (errors/sec, failures/sec, etc.).
    Returns "none" when value is None.
    """
    if value is None:
        return "none"
    if value > danger:
        return "danger"
    if value > warn:
        return "warning"
    return "normal"


def classify_count(value: int | None, warn: int, danger: int) -> str:
    """
    Classify an integer count metric (queue length, connection count, etc.).
    Returns "none" when value is None.
    """
    if value is None:
        return "none"
    if value > danger:
        return "danger"
    if value > warn:
        return "warning"
    return "normal"


# ── Availability helpers ──────────────────────────────────────────────────────

def classify_exporter_availability(
    metrics: dict[str, object],
    required_keys: list[str],
) -> str:
    """
    Classify exporter availability based on which required metrics are present.

    Args:
        metrics:       dict of metric_name → value (None means fetch failed)
        required_keys: list of keys that must be non-None for "available"

    Returns:
        "available"   — all required keys have non-None values
        "degraded"    — some required keys are None, some are present
        "unavailable" — all required keys are None
    """
    present = [k for k in required_keys if metrics.get(k) is not None]
    if len(present) == len(required_keys):
        return AVAIL_OK
    if len(present) == 0:
        return AVAIL_UNAVAILABLE
    return AVAIL_DEGRADED


def exporter_status_badge(availability: str) -> str:
    """
    Map an availability state to a CSS severity class for the UI.
    Matches the existing normal/warning/danger/none severity system.
    """
    return {
        AVAIL_OK:          "normal",
        AVAIL_DEGRADED:    "warning",
        AVAIL_UNAVAILABLE: "danger",
    }.get(availability, "none")


# ── Safe value helpers ────────────────────────────────────────────────────────

def safe_display(value, suffix: str = "", unavailable_text: str = "--") -> str:
    """
    Safely format a metric value for display.

    Returns:
        "<value><suffix>"  if value is not None
        unavailable_text   if value is None (exporter down or metric missing)

    Examples:
        safe_display(42.3, "%")    → "42.3%"
        safe_display(None, "ms")   → "--"
        safe_display(None, "", "n/a") → "n/a"
    """
    if value is None:
        return unavailable_text
    return f"{value}{suffix}"


def safe_float(value, default: float = 0.0, decimals: int = 2) -> float:
    """
    Safely coerce a value to float, returning default on None or error.

    NOTE: Only use when 0.0 is a safe default (e.g. error rates, queue lengths).
    Do NOT use for metrics where 0 is misleading (e.g. connection counts,
    memory usage) — use None-returning methods and check in the template instead.
    """
    if value is None:
        return default
    try:
        return round(float(value), decimals)
    except (TypeError, ValueError):
        return default


def safe_int(value, default: int = 0) -> int:
    """
    Safely coerce a value to int, returning default on None or error.
    Same caveat as safe_float — only use when 0 is a safe default.
    """
    if value is None:
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def is_unavailable(value) -> bool:
    """Return True if a metric value is None (unavailable from exporter)."""
    return value is None


def unavailable_context(keys: list[str]) -> dict:
    """
    Build a context dict with all given keys set to None.
    Used to provide safe template context when an entire exporter is down,
    so templates render '--' rather than crashing on missing variables.

    Example:
        context.update(unavailable_context([
            "db_connections", "db_max_connections", "db_qps"
        ]))
    """
    return {k: None for k in keys}
