"""Prometheus metrics for the harness processes."""

from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

REQUESTS = Counter("harness_http_requests_total", "HTTP requests", ["process", "path", "status"])
READY = Gauge("harness_ready", "Process readiness", ["process"])
RUNS = Counter("harness_runs_total", "Runs accepted or denied", ["result"])
STEPS = Counter("harness_steps_total", "Step outcomes", ["type", "status"])
RUN_DURATION = Histogram("harness_run_duration_seconds", "Run duration")


def metrics_payload() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
