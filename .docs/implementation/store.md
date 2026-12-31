# Store

Run memory and evaluation memory. ClickHouse is a write-through cache in front of the same in-process maps.

## Memory run store

Thread-locked maps and lists:

- sessions by id
- turns, plans, checkpoints, facts
- runs by id
- events by run id
- event waiters

`put_checkpoint` replaces the previous row for the same run and step. `append_event` assigns `seq` when missing and wakes waiters. `wait_for_events` returns immediately if new events exist, otherwise waits up to the timeout.

Memory ping is always true. Process restart loses every record.

## ClickHouse run store

Used when backend, host, and process allow it. Client database is `agents`. Writes update memory first, then insert.

| Table | Columns written |
| --- | --- |
| `sessions` | session_id, environment_id, product_id, caller_sub, status, created_at |
| `runs` | run_id, session_id, environment_id, product_id, caller_sub, goal, generation, workflow, input, status, created_at, updated_at, plan_id, output, error |
| `turns` | turn_id, session_id, run_id, text, created_at |
| `plans` | session_id, plan_id, revision, body, created_at |
| `checkpoints` | run_id, session_id, step_id, attempt_id, status, result, created_at |
| `facts` | factId, sessionId, session_id, productId, product_id, generation, statement, citations, source, runId, run_id, created_at |
| `run_events` | run_id, seq, event_id, event_type, body, created_at |

`product_id` is copied from namespace. Dict and list values are JSON. `None` becomes empty string.

Reads of sessions, runs, turns, plans, checkpoints, and facts stay on the in-process maps. There is no hydrate of those tables at startup. `list_events` loads `run_events` from ClickHouse only when the in-process event list is empty.

A restarted control process therefore cannot see prior runs unless they are still in that process memory. Event replay can reload events for a run id after restart. Session and registry pods that open the same database still have empty run maps.

Review-profile control sets `CLICKHOUSE_USER=agents_reader`. The store inserts. Whether that user can insert is a ClickHouse grant outside this repository. Registry, session, and orchestrator use `agents_writer`. Local control also uses `agents_writer`.

Worker review and local profiles do not set `STORE_BACKEND`, so the worker process uses memory even when other processes use ClickHouse.

## Memory eval store

Definitions, cases, and fixtures are stored under `id@version` and also under bare `id`. List returns versioned rows only. Executions are keyed by `evalRunId`. Case results replace the previous row for the same case id.

## ClickHouse eval store

Database `evals`. On construction it hydrates definitions, cases, fixtures, executions, and the latest case result per execution and case. Inserts write the columns listed in `eval_store.py`. Query failure during hydrate returns no rows.

Eval process run store stays memory. Test `test_eval_process_keeps_session_store_off_agents_database` asserts `open_store` for process `eval` with ClickHouse settings returns `MemoryStore`.

## Timestamps

`utcnow()` is UTC, second precision, `Z` suffix.
