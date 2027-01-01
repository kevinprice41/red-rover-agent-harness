# Session

`SessionService` writes through the run store. Workers and the planner do not open HTTP sessions. Control calls this service in process.

## Open

A new session gets `ses_NN`, environment id, closed scope, namespace, `product_id` equal to namespace, caller subject, status `open`, and `created_at`.

## Require

Missing session is `KeyError`. Another caller is `SessionError` `session belongs to another caller`. A supplied namespace that differs from the session namespace or `product_id` is `session belongs to another scope`.

## Turns

Each start and each input records a turn: `trn_NN`, session, run, text, timestamp. Start uses the goal. Input uses the caller statement.

## Plans

Each successful plan, including replan, appends a plan row: session, `planId`, revision, body, timestamp. `latest_plan` returns the highest revision for that plan id.

## Checkpoints

One checkpoint per run and step. A later write replaces the earlier row for that pair. Fields: run, session, step, attempt, status, result, timestamp. Status values written: `completed`, `waiting`, `failed`.

## Facts

Facts get `fct_NN` and both camelCase and snake_case ids. Source values written by current code: `caller-input` on input, `run` when a completed output has `statement`. Citations on a run fact are the plan citations. Generation is the run generation.

Discovery wait does not write a fact until input arrives. Tests assert facts are empty while the run is waiting.

## Session HTTP

Control `GET /v1/sessions/{id}` authenticates and returns session, turns, plans, and facts.

The session process returns the same plus `checkpoints: []`. It authenticates when `REQUIRE_AUTH=true`, requires the same caller, and authorizes `read` on the session scope. It reads the session process store. On the review profile that store is ClickHouse `agents` with user `agents_writer`. Control writes the same database, but `ClickHouseStore` does not hydrate sessions at startup. Session reads stay on that process's in-memory map. A session written by control is therefore not visible on the session process unless that process wrote it. The session process does not receive writes from control over HTTP. See [store.md](store.md).
