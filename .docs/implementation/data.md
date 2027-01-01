# Data

Record shapes as stored and returned. See [store.md](store.md) for tables.

```mermaid
erDiagram
  SESSION ||--o{ TURN : has
  SESSION ||--o{ PLAN : records
  SESSION ||--o{ FACT : has
  RUN }o--|| SESSION : belongs_to
  RUN ||--o{ EVENT : emits
  RUN ||--o{ CHECKPOINT : has
  RUN }o--o| PLAN : pins
  EVAL_EXECUTION ||--o{ CASE_RESULT : produces
  EVAL_DEFINITION ||--o{ EVAL_CASE : references
  EVAL_CASE }o--o{ EVAL_FIXTURE : uses
  CASE_RESULT }o--o| RUN : drives
```

## Scope

Closed scope fields: `namespace`, `corpus`, `generation`, `kinds`, `collections.read`, `collections.write`, `refs`, `query`, `band`, `layer`, `tags`.

Gateway arguments copy namespace to `productId`. The harness HTTP contract rejects `productId` on the request body.

## Session

`session_id`, `environment_id`, `scope`, `namespace`, `product_id`, `caller_sub`, `status`, `created_at`.

## Run

Created with `run_id`, `session_id`, `environment_id`, `scope`, `namespace`, `caller_sub`, `goal`, `generation`, `workflow`, `codeMode`, `input`, `status`, timestamps, and `token`. Optional `requiresDelivery` names a source run. `input.documentTypes` selects generic factory writes.

After planning: `plan_id`, `skills`. During execution: `catalogDigest`, `collections`, `citations`, `planTools`, `facts`, `waiting`, `progress`, `output`, `error`.

A factory decide step stores `expectedWrites` and `written`. Written rows may include `preview`, `accepted`, `versionId`, and `receiptMismatch`. Completed factory output may include `delivery.status` as the write-time snapshot.

Public run omits `token` and adds checkpoints, plan, and progress. ClickHouse `runs` columns stay as they are. Current reads use the process map.

## Plan

`planId`, `revision`, `goal`, `scope`, `generation`, `projectionVersion`, `workflow`, `recipe`, `produced`, `steps`, `skills`, `citations`, `tools`, `codeMode`, `contracts`, `libraries`, `scripts`, `collections`, `queries`, `gates`, `stage`, `catalogDigest`.

Each step has `id`, `type`, `capability`, and optional `predicate`, `gate`, `prompt`, `after`, `choices`.

## Checkpoint

`run_id`, `session_id`, `step_id`, `attempt_id`, `status`, `result`, `created_at`.

## Event

`id` (`evt_NN`), `type`, `runId`, `at`, `planId`, `revision`, `seq`, plus narration fields. Progress drops `token`, `authorization`, `prompt`, `completion`, `source`, and `result`.

Current event types include `run.accepted`, `plan.progress`, `run.planned`, `run.failed`, `run.cancelled`, `run.completed`, `run.replanning`, `step.started`, `step.ready`, `step.completed`, `step.failed`, `step.skipped`, `step.progress`, `tool.started`, `tool.completed`, `script.started`, `script.completed`, `model.started`, `model.thought`, `model.completed`, `input.requested`, `input.received`.

## Fact

`factId`, `sessionId`, `session_id`, `scope`, `namespace`, `product_id`, `generation`, `statement`, `citations`, `source`, `runId`, `run_id`, `created_at`.

## Progress snapshot

`revision`, `stepCount`, `completedCount`, `currentStep`, and per-step `id`, `type`, `capability`, `status`. Step status is the checkpoint status, or `running` / `waiting` for the current step, else `pending`.

## Registry capability

Required: `id`, `kind`, `version`. Common fields: `scope`, `name`, `description`, `match`, `steps`, `tools`, `skills`, `collections`, `writes`, `stage`, `apis`, `libraries`, `sourceFile`, `planStep`, `planOrder`, `modelAlias`, `documentContext`, `authoredDocuments`, `documentPredicates`, `outputSchema`, `labels`. Loaded extras: `digest`, `sourceDigest`, `signatures`, `openapiDigest`, computed `labels`.

Kinds used by align: `workflow`, `agent`, `codeMode`, `tool`, `script`, `skill`, `library`, `contract`.

## Evaluation

Definition: `id`, `version`, `kind`, `name`, `scope`, `target`, `cases`, `modelAlias`, `pass`, `digest`.

Case: `id`, `version`, `kind`, `scope`, `run`, `fixtures`, `callerInput`, `assertions`, optional `outputSchema`.

Fixture: `id`, `version`, `kind`, `expected`.

Execution: `evalRunId`, evaluation ref, scope, namespace, generation, pins, status, caller, environment, timestamps, candidate, metrics, optional error.

Case result: `caseId`, `case`, `runId`, `status`, `passed`, `assertions`, `output` without `steps`, metrics, `created_at`.

## Identifiers

Process-local counters: `ses`, `run`, `pln`, `fct`, `atm`, `trn`, `evr`, `evt`. Format `{prefix}_{n:02d}`. Restart resets the counters. `new_uuid` exists and is unused by the run path. Factory document local ids use uuid5.
