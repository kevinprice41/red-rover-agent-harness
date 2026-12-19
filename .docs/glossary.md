# Glossary

| Term | Meaning |
| --- | --- |
| Agent | A registry object with one responsibility and a closed tool set |
| Align | Resolve a workflow’s skills, tools, and agents into one closed set of pinned versions |
| Capability | A tool, script, agent, workflow, or skill the registry can publish |
| Checkpoint | The stored result of one step, written before the worker acks |
| Control plane | The authenticated `/v1` entry. Cluster service `harness.agents.svc:8080` |
| Execution plan | The pinned steps, generation, and citations for one run |
| Factory workflow | A hub document such as `WF-ENHANCEMENT`. Context for the planner. Not dispatched |
| Generation | The published hub projection the run pins as `projectionVersion` |
| Harness workflow | A registry object such as `intake.recovery-review@1`. The object the orchestrator executes |
| Human gate | A `condition` that waits until an owner decision is recorded as a session fact |
| Run | One job for one caller, one product, and one generation |
| Selection | `{ component, version, entityId }`. The BFF loads props |
| Session fact | A statement a run recorded. True of the session only, until a hub write publishes |
| Skill | Instruction text attached to a tool, agent, or workflow. Not a Loom edge |
