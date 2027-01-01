# Runs

Control-plane lifecycle in `src/redrover_harness/control.py`.

## Start

1. Bind caller access. Parse scope. Authorize namespace. Authorize `run` on the scope labels. A named workflow or codeMode is authorized for `run` on that capability's labels.
2. Require a non-empty `goal`.
3. Generation is the request generation, or `knowledge.current_generation` for the namespace, with the caller token forwarded. A generation greater than the served generation increments `harness_runs_total{result="deny"}` and raises `generation {n} is invisible`.
4. Optional `requiresDelivery` names a source run. The same caller and namespace must own that run, and its declared batch must verify at the consumer generation. Otherwise start fails with 400. Design and Architecture do not add this dependency on their own.
5. Reuse `sessionId` after ownership and namespace checks, or open a new session.
6. Store the run as `accepted` with `run_id`, session, environment, scope, namespace, caller, goal, generation, workflow or codeMode, input, timestamps, caller token, and optional `requiresDelivery`.
7. Emit `run.accepted`. Record a session turn with the goal. Emit `plan.progress`.
8. Plan with the caller token. After a goal-selected plan, authorize `run` on the planned workflow labels. `AuthError` marks the run `failed` with `caller access does not cover the requested labels`, emits `run.failed`, increments `harness_runs_total{result="deny"}`, and re-raises. Other plan failure marks the run `failed`, emits `run.failed`, increments `harness_runs_total{result="failed"}`, and re-raises.
9. Record the plan on the session. Mark the run `planned` with `plan_id` and skills. Emit `run.planned`. Increment `harness_runs_total{result="accept"}`. Audit `run.accept`.
10. Start a daemon thread named `run-{run_id}` that loads the latest plan and calls `orchestrator.run`.
11. HTTP returns the public run immediately. Python callers wait up to 60 seconds for a terminal status.

Unhandled exceptions on the thread mark the run `failed` and emit `run.failed`.

## Public run

The public body copies the stored run without `token`, then adds `checkpoints`, optional `plan`, and a `progress` snapshot.

Statuses written by current code: `accepted`, `planned`, `running`, `waiting`, `replanning`, `cancelling`, `cancelled`, `completed`, `failed`. Progress treats `waiting`, `completed`, `failed`, and `cancelled` as terminal for SSE and wait.

## Read, list, events

`get_run`, `events`, and `follow_events` load the run, require the same caller, re-authorize the run scope, and authorize `read` on the scope labels. List returns the caller's runs, newest `created_at` first. The store list helper still names the namespace filter `product_id` and matches `namespace` or `product_id`.

## Delivery

`GET /v1/runs/{run_id}/delivery?generation=` requires a generation later than the run pin. The caller must own the run. Control binds current access, then reads Graph `get_document` with the caller token for each written id. The read never repeats a Hub write and does not move the run pin.

Write-time `output.delivery.status` is `not_requested`, `rejected`, `unverified`, `mismatch`, or `pending`. Only the later Graph read can return `verified`. A completed run can still have refused or pending delivery.

## Cancel

If the run is already `completed`, `failed`, or `cancelled`, cancel returns the public run. Otherwise it writes `cancelling`, then immediately `cancelled`, emits `run.cancelled`, and audits `run.cancel`. The orchestrator checks live status between steps. A step already inside `worker.execute` is not interrupted.

## Input and gates

Input is accepted only when status is `waiting`. The statement is `statement`, `answer`, `answers.answer`, or the answers object. Empty input is 400. Resume may add answers. It may not add or change `input.documentTypes`.

The handler records a turn, writes a `caller-input` fact, merges `answers` into run input, and if `waiting.gate` is set, stores `input.gates[gate]` and `input.choices[gate]`. Status becomes `running`, `waiting` is removed, `input.received` is emitted, and the run is dispatched again.

`decide_gate` is a Python helper that calls `provide_input` with the statement. HTTP `/gates` calls `provide_input` directly.

Resume re-executes the plan from the first step. Completed checkpoints are reused unless `_needs_refresh` sees a checkpoint result that contains `answers` without answers while the run input now has answers.

## Session read

`get_session` requires the same caller, authorizes `read` on the session scope labels, and returns session, turns, plans, and facts.

## Dispatch model

Each start or resume starts a new daemon thread. There is no queue, no NATS publish, and no call to the orchestrator or worker Services. Two resumes of the same run can overlap if a client posts input twice; the second post fails if status is no longer `waiting`.
