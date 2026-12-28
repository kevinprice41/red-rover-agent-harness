# Verify factory document delivery before the next run

**Proposal for Kevin Price · 28 December 2026 · Red Rover Agent Harness**

A Discovery run for Product A reached `completed` after Hub refused all 17 proposals. An operator could start Design believing that the requirement was available. **Keep the lifecycle status, show delivery separately, and require an independent read before starting a run that depends on those drafts.**

The main design decision is how to handle a generic factory run that names no intended output. I recommend a preview with zero Hub writes. Correcting the storage path alone would turn a permission list into a batch of real writes.

## What happened

The example was a signed-in applicant resuming their own saved application. The operator ran three workflows with Codex CLI, a filesystem Hub and in-memory Graph. These are the captured worker outcomes from 27 December. Each row counts proposals from `output.steps.decide.written`. The aggregate `output.documents` also contains prior reads.

| Workflow | Run status | Attempted | Accepted | HTTP 403 |
| --- | --- | ---: | ---: | ---: |
| Discovery @1 | completed | 17 | 0 | 17 |
| Design @2 | completed | 1 | 1 | 0 |
| Architecture @1 | completed | 5 | 0 | 5 |
| **Total** | | **23** | **1** | **22** |

The operator submitted five of the six resulting drafts manually and corrected eight references before Graph published generation 6. The first and corrected architecture decisions shared the same ID and key. Their version prefixes were `b608f8f7562c` and `e75a0a3d3c40`. Only the latter matched generation 6. Compare full versions in code.

This was one supervised exercise. We did not declare an exact target list in advance. The 23 attempts measure worker activity. They do not establish that 23 documents should have been written.

## Why it happened

1. [The generic producer](https://github.com/kevinprice41/red-rover-agent-harness/blob/24d165aabd2067c66c872823bb2106ad62b3688c/src/redrover_harness/factory_docs.py#L106-L164) iterates every write specification. Discovery has [17 permitted collections](https://github.com/kevinprice41/red-rover-hub/blob/559f38b40892d7f2ff0d05f52a4c655963be687e/corpus/registry/agents/factory.discovery.json). Its logical corpus is `product`. It also used that word as the folder name.
2. [Hub's product write check](https://github.com/kevinprice41/red-rover-hub/blob/559f38b40892d7f2ff0d05f52a4c655963be687e/app/src/server/service.ts#L185-L221) rejects the singular path before writing. [The authored Design path](https://github.com/kevinprice41/red-rover-agent-harness/blob/24d165aabd2067c66c872823bb2106ad62b3688c/src/redrover_harness/factory_docs.py#L166) already uses the plural folder and run-specific IDs.
3. [The orchestrator](https://github.com/kevinprice41/red-rover-agent-harness/blob/24d165aabd2067c66c872823bb2106ad62b3688c/src/redrover_harness/orchestrator.py#L159-L169) records a finished workflow. The [Discovery wait case](https://github.com/kevinprice41/red-rover-agent-harness/blob/24d165aabd2067c66c872823bb2106ad62b3688c/evals/cases/eval.factory.discovery.wait.json) checks pause and resume, tool choice, generation pinning and direct graph writes. It has no assertion for Hub acceptance. In controlled replay it passed with refusals and with no receipts.

| Field | Example |
| --- | --- |
| Logical ID | `doc:product:product-a:REQ-02` |
| Refused path | `documentation/product/product-a/requirements/REQ-02.md` |
| Hub path | `documentation/products/product-a/requirements/REQ-02.md` |

## Reproduce from the original checkout

Use Python 3.12 with Harness development dependencies installed and sibling checkouts of [Harness at 24d165a](https://github.com/kevinprice41/red-rover-agent-harness/tree/24d165aabd2067c66c872823bb2106ad62b3688c) and [Hub at 559f38b](https://github.com/kevinprice41/red-rover-hub/tree/559f38b40892d7f2ff0d05f52a4c655963be687e). Run this from the Harness root. It copies the registry, clears service configuration inside the Python process and leaves Hub disconnected. It demonstrates the completion and target-selection problem without issuing a live write. The original revision ignores the proposed `documentTypes` input.

```bash
PYTHONPATH=src python - <<'PY'

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copytree
from unittest.mock import patch
import os

from redrover_harness.auth import Caller
from redrover_harness.config import Settings
from redrover_harness.runtime import build_harness

with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
    registry = copytree(Path("../red-rover-hub/corpus/registry"), Path(tmp) / "registry")
    h = build_harness(Settings(_env_file=None, REGISTRY_DIR=registry, BEDROCK_ENABLED=False))
    user = Caller(subject="reviewer", environment_id="local", scopes=frozenset({"product-a"}))
    run = h.control.start_run(user, {
        "scope": {"namespace": "product-a"}, "generation": 42,
        "workflow": "factory.discovery@1", "goal": "Discover owner access",
        "input": {"documentTypes": ["Requirement"]},
    })
    assert run["status"] == "waiting", run.get("error")
    run = h.control.provide_input(user, run["run_id"], {"answer": "Only the owner may resume."})
    rows = run["output"]["steps"]["decide"]["written"]
    print(run["status"], Counter(r["accepted"] for r in rows))
    print(rows[0]["key"], run["output"].get("delivery"))
PY
```

On the original revision the final lines show `completed Counter({False: 17})`, a singular path under `clients`, and no delivery status. On the proposed branch they show `completed Counter({False: 1})`, a plural path under `requirements`, and `rejected`. Hub is deliberately absent in both runs. The integration check below exercises the actual 403 and successful publication.

## Proposed contract

**Select before writing.** For a generic factory step, pass `"input": {"documentTypes": ["Requirement"]}` when creating the run. A type selects one entry from the pinned agent contract. The caller supplies no storage key, prefix or collection. Unknown or repeated generic types stop the batch. Resume cannot change the selection. Generic runs without a selection produce preview rows marked `preview: true` and send no writes. Existing authored Design runs can still supply an explicit draft batch. If types were requested, the authored batch must match them before the first write.

**Check acceptance.** Use the existing authored writer for both paths. Prepare the IDs and keys before dispatch, preserve the agent stage, and pass the caller's authorization to Hub. Keep `expectedWrites` and `written` on the deciding step. Require one matching Hub receipt per target with a positive outcome, document ID, key and version. Hold the batch on a partial result. A timeout has an unknown outcome. Do not resubmit automatically.

**Check publication.** The run keeps its original input generation. A caller who owns the run can request `GET /v1/runs/{run_id}/delivery?generation=2` with a specific later generation. The control plane uses the caller's current authority and [Graph's get_document](https://github.com/kevinprice41/red-rover-graph/blob/76c150ed6e35a3738683210cc5c5b6f8c9dd9341/src/redrover_graph/gateway.py#L70-L102) for each receipt. It checks the generation, scoped ID, anchor key and full version. The read endpoint never repeats a proposal or changes the original run.

| Status | Meaning and operator action |
| --- | --- |
| `not_requested` | Generic preview. Start an explicitly scoped run if drafts are needed. |
| `rejected` | A write was refused. Inspect the step and reconcile any successful writes before retrying. |
| `unverified` | Evidence is missing or unusable. Resolve the uncertainty before proceeding. |
| `mismatch` | The target set or a published identity or version differs. Inspect the conflicting record. |
| `pending` | Receipts are present. Wait for the expected snapshot and repeat the read. |
| `verified` | All targets matched at the requested generation. Only the independent read can establish this. |

**Gate the handoff.** A consuming request can supply top-level `"requiresDelivery": "run_01"` using the actual source run ID. Before planning, Harness checks the same caller and namespace and verifies the upstream batch at the consuming run's pin. An unresolved dependency blocks that request. Callers must declare the dependency. The initial `output.delivery` remains a snapshot of write time.

**Keep the wait test.** Add this optional assertion to a case that requests one requirement. The evaluator computes the expected run-owned ID from the declared prefix and run metadata. For multiple targets, list them in producer order. Acceptance alone cannot verify publication.

```json
{
  "kind": "writesAccepted",
  "step": "decide",
  "targets": [{"collection": "requirements", "prefix": "REQ"}]
}
```

## Validate the implementation

Use the proposed Harness changes on top of `24d165a`. For the integration check, install both Python projects' dependencies in the test environment, use [Graph at 76c150e](https://github.com/kevinprice41/red-rover-graph/tree/76c150ed6e35a3738683210cc5c5b6f8c9dd9341), and build Hub's server with Node and npm. Start from fresh sibling checkouts with the original Product A sample.

```bash
export REGISTRY_DIR="$PWD/../red-rover-hub/corpus/registry"
python -m pytest -q
ruff check src tests scripts
python scripts/check-manifests.py
(cd ../red-rover-hub/app && npm ci && ./node_modules/.bin/tsc -p tsconfig.server.json)
PYTHONPATH=src:../red-rover-graph/src python scripts/check-document-delivery.py ../red-rover-hub
```

The script copies the corpus to a temporary directory. It sends a singular key to the Hub handler and requires HTTP 403. It then uses the local filesystem Hub, projector and in-memory Graph through in-process adapters. Design uses a scripted response. The script checks that each batch is held before publication, reads it again after publication and counts the actual writes.

| Local check on 28 December | Result |
| --- | --- |
| Original Harness suite | 61 passed |
| Proposed Harness suite | 102 passed, including wait compatibility, rejection, missing evidence, wrong targets, duplicate writes, stale reads and dependent-run blocking |
| Discovery → generation 2 | One requirement verified |
| Design → generation 3 | One flow verified |
| Architecture → generation 4 | One decision and one specification verified |
| Repository checks | Ruff passed and two manifests parsed. Three pre-existing line wraps were fixed separately. |

This four-document test uses explicit targets. It does not replay the original six drafts or establish model quality, application behavior, production authorization, restart recovery or exactly-once writes. The delivery endpoint covers the factory `decide` step. Partial batches can leave accepted documents in Hub. The next operational test should interrupt publication and verify recovery without overwriting or duplicating a draft.

**Review recommendation.** Agree on preview-by-default for generic runs and identify which consumers must pass `requiresDelivery`. Keep those two migration decisions visible before enabling the change for existing callers.
