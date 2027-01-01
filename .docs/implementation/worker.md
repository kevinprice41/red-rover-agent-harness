# Worker

`Worker.execute` pins `run.catalogDigest`, allocates `atm_NN`, and dispatches on step type. Unknown type is an error. Result `needsInput` becomes status `waiting`.

## Tool steps

Arguments start as run input, then gateway scope fields, namespace, generation, and run id. Prior step results fill `recordId`, `sku`, `itemId`, and `entityId` when `load`, `resolve`, or `read` ran. Step `present` copies `decide.selection`. `get_context` and `get_document` default `hubId` from input or the first citation. Stage, registry, and search tools default collections and workflow stage. Search and `web.search` default the query to the goal. `discovery.interview` copies caller answers.

If the plan has `planTools`, the capability must be on that allow-list by full ref or by id. Otherwise the step fails with `{capability} is outside the plan allow-list`.

Resolved kind `script` runs `codemode.run_published`. Other tools call `tools.invoke` with the run token. Audit `tool.call` records decision `allow`.

## Code steps

`codemode.run_item` generates or loads a script, runs it, and returns source digest and result. Audit `script.run`.

## Agent steps

The agent document supplies tools, codeMode, skills, collections, writes, model alias, optional `documentContext`, and optional `authoredDocuments`.

Document context requires `get_document@1` on the agent and on the plan. If prior has no `stage`, `query_stage@1` is also required and is invoked. `DocumentContext.select()` may park the run asking for requirement ids.

If the agent names codeMode and does not write, the first codeMode item runs and the agent returns that result.

If `BEDROCK_ENABLED` is false and the agent has `modelAlias` and does not write, the step is refused.

When LiteLLM is configured, the worker asks for JSON. Alias `reasoning` sets `reasoning_effort=medium`. Document-context agents may request more reads. Authored-document agents require `document.propose@1` on the agent and on the plan, then write through `propose_authored_documents`. Model `needsInput` parks the run unless caller answers already exist.

If the model call fails, write agents may continue without a model unless they author documents. Non-write agents re-raise.

Without a model, authored-document agents fail. Local fallback may park when skill `ask-user` is present and either a prior result has empty `answers` or a named tool has `collectsCallerInput`. Otherwise the worker picks the first registry entry whose kind is in scope kinds, default `component`, and returns a selection of component, version `1.0.0`, and entity id from prior load or input.

Write agents call `propose_documents` when `document.propose@1` is on the agent and on the plan allow-list. Both write paths store `expectedWrites` and `written`. `documents` keeps only rows with `accepted is True`. Preview rows stay on `written`. Discovery without `documentTypes` previews clients through requirements after the interview answer.

## Think steps

Refused when Bedrock is disabled. With a model, the default LiteLLM alias is used. Without a model, the thought is the goal.

## Condition steps

If the step has `gate` and that gate id is not in `run.input.gates`, the worker parks with source `workflow`. Otherwise it evaluates `predicate`:

| Predicate | Result |
| --- | --- |
| empty, `true`, `True` | true |
| `false`, `False` | false |
| `outcome=<value>` | last prior `outcome` equals value |
| `passed=true` or `passed=false` | last prior `passed` matches |
| anything else | true |

## Replan steps

Return `{"replan": true}`. The orchestrator performs the replan.

## Skills loaded for prompts

Always try `ask-user@1`, then run skills, then agent skills. Only kind `skill` is kept. The system prompt asks for JSON, tells the model to request input when facts are missing, and includes skill text.

## Progress

Tool, script, and model activity emit `tool.started`, `tool.completed`, `script.started`, `script.completed`, `model.started`, `model.thought`, and `model.completed` when Progress is attached.
