"""OTLP export when OTEL_EXPORTER_OTLP_ENDPOINT is set. Tokens and prompts stay out."""

from __future__ import annotations

import logging
import os
from typing import Any

_READY = False
_BLOCKED = {"token", "authorization", "prompt", "completion", "password"}


def setup_telemetry(service_name: str) -> None:
    global _READY
    if _READY:
        return
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if not endpoint:
        return
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    resource = Resource.create({"service.name": os.environ.get("OTEL_SERVICE_NAME") or service_name})
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True))
    )
    trace.set_tracer_provider(tracer_provider)

    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=endpoint, insecure=True))
    )
    set_logger_provider(logger_provider)
    handler = LoggingHandler(level=logging.INFO, logger_provider=logger_provider)
    root = logging.getLogger()
    root.addHandler(handler)
    if root.level == logging.NOTSET:
        root.setLevel(logging.INFO)
    _READY = True


def instrument_app(app: Any) -> None:
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip():
        return
    setup_telemetry(os.environ.get("OTEL_SERVICE_NAME") or "harness")
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="healthz,readyz,metrics")


def emit_otlp_log(record: dict[str, Any]) -> None:
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip():
        return
    setup_telemetry(os.environ.get("OTEL_SERVICE_NAME") or "harness")
    extra = {}
    for key, value in record.items():
        if key in _BLOCKED or value is None or value == "":
            continue
        extra[key] = value if isinstance(value, (str, int, float, bool)) else str(value)
    logging.getLogger("redrover.audit").info(str(record.get("red-rover.action") or "audit"), extra=extra)
