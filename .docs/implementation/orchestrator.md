# Orchestrator

`Orchestrator.run` loads the pinned catalog digest, copies plan fields onto the run, and executes steps in order.

## Setup

The run receives `catalogDigest`, scope, namespace, workflow, collections, citations, skills, `planTools` from plan tools, and session facts. Status becomes `running`. If `run.accepted` or `run.planned` is missing from the event log, those events are emitted.

## Step loop

For each step:

1. Skip ids already marked skipped. Emit `step.skipped`.
2. Reload the run. If status is `cancelling` or `cancelled`, mark cancelled and return.
3. If a completed checkpoint exists and does not need refresh, reuse its result. Then check workflow gates.
4. Otherwise emit `step.started` and `step.ready`, audit `step.dispatch`, and call `worker.execute`.
5. Worker exception: checkpoint `failed` with attempt `atm_fail`, mark the run failed, emit `step.failed` and `run.failed`, return.
6. Worker `waiting`: park the run.
7. Otherwise checkpoint `completed`, store the result in `prior`, increment `harness_steps_total`, emit `step.completed`.
8. If the step type is `replan` or the result has `replan`, replan.
9. Check workflow gates after this step.
10. If the step type is `condition` and `branch` is false, skip the next step id and store `{"skipped": true, "reason": "condition"}`.

After the last step the run is `completed` with `_output`. `run.completed` is emitted. If the output has `statement`, a session fact with source `run` is written.

## Park

Waiting stores the worker result plus `stepId`, checkpoints status `waiting`, sets run `waiting`, emits `input.requested`, and audits that action.

Workflow gates are plan `gates` entries with `after` equal to the completed step id. If `run.input.gates[gate]` is empty, the orchestrator parks with source `workflow`, `gate`, prompt, questions, and choices. The checkpoint step id is `gate:{gate_id}`.

## Replan

Status becomes `replanning`. The planner is called with the same goal, scope, and generation, `workflow=None`, revision plus one, and the same plan id. Completed non-skipped step ids are removed from the new steps. If that would leave no steps, the new steps are kept. The new plan is recorded and `run` is called again.

## Output

```text
workflow, citations, selection, statement, documents, delivery, scope, stage,
collections, result, codeMode, steps
```

`selection` comes from `prior.present.selection`, else from decide, act, explain, compose, or code. `result` is the first prior step that has both `result` and `codeMode`, else `decide.result`. Citations prefer `decide.sourceCitations`, else plan citations. `steps` is the full prior map. When the deciding step has `expectedWrites`, `delivery.status` is the write-time batch status, or `not_requested` when that list is empty. Evaluation scoring later drops `steps` from the stored case output. Run status stays `completed` after refused writes.

## Checkpoint reuse

A completed checkpoint is reused on resume. Refresh happens only when the checkpoint result contains key `answers` and that value is empty while the run input now has answers. Discovery interview results include `answers`, so a resume after caller input re-runs that step.
