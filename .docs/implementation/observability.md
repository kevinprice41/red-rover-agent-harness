# Observability

Progress events, audit, metrics, and optional OTLP.

## Progress stream

`Progress.emit` appends a caller-facing event to the run store. Thoughts are redacted with a bearer, authorization, or api-key pattern and capped at 8192 characters. Thoughts stay on the event stream. Audit drops thought, prompt, completion, and token fields.

Step narration uses capability `progressText`, else `description`, else a type template. Completion text summarizes hits, registry entries, documents, sources, item ids, or selection.

`GET /v1/runs/{id}` includes a progress snapshot. `GET /v1/runs/{id}/events` streams the stored events.

## Audit

`emit_audit` writes one JSON line to stdout, keeps an in-process list, and optionally emits an OTLP log. Attribute keys are prefixed `red-rover.` unless already prefixed. Token, authorization, prompt, and completion are dropped.

Actions currently emitted:

| Action | When |
| --- | --- |
| `run.accept` | Plan pinned |
| `run.cancel` | Cancel |
| `input.received` | Caller input |
| `input.requested` | Run parked |
| `step.dispatch` | Before worker execute |
| `tool.call` | After a tool or published script |
| `script.run` | After a code step |
| `eval.publish` | Definition published |
| `eval.accept` | Evaluation started |
| `eval.case.start` | Case run started |
| `eval.score` | Case scored |
| `eval.complete` | Evaluation finished |
| `eval.cancel` | Evaluation cancelled |

The in-process list is process memory. Restart clears it. Tests read it through `list_audit`.

## Metrics

| Metric | Labels |
| --- | --- |
| `harness_http_requests_total` | process, path, status. Incremented on health and ready only |
| `harness_ready` | process |
| `harness_runs_total` | result `deny`, `failed`, `accept` |
| `harness_steps_total` | type, status |
| `harness_run_duration_seconds` | declared. No source module observes it |

`/metrics` returns the Prometheus client payload.

## OTLP

When `OTEL_EXPORTER_OTLP_ENDPOINT` is set, telemetry installs a tracer provider, logger provider, and FastAPI instrumentation. Health, ready, and metrics URLs are excluded. Export is gRPC and insecure. Service name is `OTEL_SERVICE_NAME` or `harness-<process>` from the CLI, or `harness` from later setup.

Local manifests set the collector gateway in namespace `observability` on 4317. Review manifests in this repository do not set OTLP variables.

Audit OTLP logs drop token, authorization, prompt, completion, and password keys.
