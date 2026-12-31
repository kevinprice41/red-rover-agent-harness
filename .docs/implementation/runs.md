# Runs

Control-plane lifecycle in `src/redrover_harness/control.py`.

## Start

1. Parse scope. Authorize namespace.
2. Require a non-empty `goal`.
3. Generation is the request generation, or `knowledge.current_generation` for the namespace. A generation greater than the served generation increments `harness_runs_total{result="deny"}` and raises `generation {n} is invisible`.
4. Reuse `sessionId` after ownership and namespace checks, or open a new session.
5. Store the run as `accepted` with `run_id`, session, environment, scope, namespace, caller, goal, generation, workflow or codeMode, input, timestamps, and caller token.
6. Emit `run.accepted`. Record a session turn with the goal. Emit `plan.progress`.
7. Plan. On plan failure, mark the run `failed`, emit `run.failed`, increment `harness_runs_total{result="failed"}`, and re-raise.
8. Record the plan on the session. Mark the run `planned` with `plan_id` and skills. Emit `run.planned`. Increment `harness_runs_total{result="accept"}`. Audit `run.accept`.
9. Start a daemon thread named `run-{run_id}` that loads the latest plan and calls `orchestrator.run`.
10. HTTP returns the public run immediately. Python callers wait up to 60 seconds for a terminal status.

Unhandled exceptions on the thread mark the run `failed` and emit `run.failed`.

## Public run

The public body copies the stored run without `token`, then adds `checkpoints`, optional `plan`, and a `progress` snapshot.

Statuses written by current code: `accepted`, `planned`, `running`, `waiting`, `replanning`, `cancelling`, `cancelled`, `completed`, `failed`. Progress treats `waiting`, `completed`, `failed`, and `cancelled` as terminal for SSE and wait.

## Read, list, events

`get_run`, `events`, and `follow_events` load the run, require the same caller, and re-authorize the run scope. List returns the caller's runs, newest `created_at` first. The store list helper still names the namespace filter `product_id` and matches `namespace` or `product_id`.

## Cancel

If the run is already `completed`, `failed`, or `cancelled`, cancel returns the public run. Otherwise it writes `cancelling`, then immediately `cancelled`, emits `run.cancelled`, and audits `run.cancel`. The orchestrator checks live status between steps. A step already inside `worker.execute` is not interrupted.

## Input and gates

Input is accepted only when status is `waiting`. The statement is `statement`, `answer`, `answers.answer`, or the answers object. Empty input is 400.

The handler records a turn, writes a `caller-input` fact, merges `answers` into run input, and if `waiting.gate` is set, stores `input.gates[gate]` and `input.choices[gate]`. Status becomes `running`, `waiting` is removed, `input.received` is emitted, and the run is dispatched again.

`decide_gate` is a Python helper that calls `provide_input` with the statement. HTTP `/gates` calls `provide_input` directly.

Resume re-executes the plan from the first step. Completed checkpoints are reused unless `_needs_refresh` sees a checkpoint result that contains `answers` without answers while the run input now has answers.

## Session read

`get_session` requires the same caller and returns session, turns, plans, and facts.

## Dispatch model

Each start or resume starts a new daemon thread. There is no queue, no NATS publish, and no call to the orchestrator or worker Services. Two resumes of the same run can overlap if a client posts input twice; the second post fails if status is no longer `waiting`.
