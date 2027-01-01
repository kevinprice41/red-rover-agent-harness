# Flows

Current flows as implemented.

## Authenticate a caller

```mermaid
sequenceDiagram
  participant Client
  participant HTTP as process app
  participant Auth as authenticate
  participant JWKS as JWKS
  participant RBAC as RBAC
  Client->>HTTP: Authorization Bearer
  alt REQUIRE_AUTH false
    HTTP->>Auth: local unrestricted caller
  else REQUIRE_AUTH true
    HTTP->>Auth: verify token
    Auth->>JWKS: RS256 key
    Auth->>RBAC: subject access
    Auth-->>HTTP: Caller
  end
  HTTP->>HTTP: bind access
```

Local default and the local Kubernetes profile keep `REQUIRE_AUTH=false`. Review-profile processes set `REQUIRE_AUTH=true`.

## Start and execute a run

```mermaid
sequenceDiagram
  participant Client
  participant HTTP as control_app
  participant CP as ControlPlane
  participant PL as Planner
  participant REG as Registry
  participant KN as Knowledge
  participant OR as Orchestrator
  participant WK as Worker
  participant ST as Store
  Client->>HTTP: POST /v1/runs
  HTTP->>CP: start_run wait false
  CP->>CP: authorize namespace and run labels
  CP->>ST: put_run accepted
  CP->>PL: plan
  PL->>REG: refresh, pin, dial, align, intersect access
  PL->>KN: coverage and query_registry with caller token
  CP->>ST: put_run planned
  CP-->>Client: 202 run snapshot
  CP->>CP: daemon thread
  CP->>OR: run
  loop each step
    OR->>WK: execute
    WK->>REG: pin catalogDigest
    OR->>ST: checkpoint and put_run
  end
  Client->>HTTP: GET /v1/runs/{id}/events
```

Cancel is checked between steps. A running step is not interrupted.

## Factory document delivery

```mermaid
sequenceDiagram
  participant Caller
  participant Control as harness control
  participant Worker
  participant Hub as document-hub
  participant Graph as semantic-gateway

  Caller->>Control: POST /v1/runs documentTypes Requirement
  Control->>Worker: decide
  Worker->>Hub: PUT documentation/products/{namespace}/requirements/{id}.md
  Hub-->>Worker: key, versionId, document.id
  Control-->>Caller: completed, delivery pending
  Caller->>Control: GET /v1/runs/{id}/delivery?generation=
  Control->>Graph: get_document
  Graph-->>Control: record.anchor
  Control-->>Caller: verified or pending
```

A generic factory run without `documentTypes` previews drafts and reports `not_requested`. A consumer may pass `requiresDelivery` and plan only after the source batch verifies at the consumer generation.

## Wait for input or a gate

```mermaid
flowchart TD
  Step[Worker.execute]
  Step --> Tool[tool]
  Step --> Code[code]
  Step --> Agent[agent]
  Step --> Think[think]
  Step --> Cond[condition]
  Step --> Replan[replan]
  Tool --> Need{needsInput or unanswered gate?}
  Code --> Need
  Agent --> Need
  Think --> Need
  Cond --> Need
  Need -->|yes| Wait[status waiting]
  Need -->|no| Next[checkpoint and continue]
  Wait --> Input[POST input or gates]
  Input --> Dispatch[dispatch again]
  Replan --> NewPlan[planner revision plus one]
```

Discovery currently waits on the agent step until the caller posts an answer. Product review with `recordId` completes without asking. A workflow gate parks after the named step until `input.gates` contains that gate id.

## Code mode

```mermaid
flowchart LR
  Align[align codeMode]
  Source{LiteLLM configured?}
  Model[generate source]
  Fixture[fixture script]
  Sandbox[AST check and exec]
  Align --> Source
  Source -->|yes and Bedrock on| Model
  Source -->|no| Fixture
  Model -->|local failure| Fixture
  Model --> Sandbox
  Fixture --> Sandbox
```

When model generation is refused because Bedrock is off, the step fails. Local model failure falls back to the fixture script.

## Evaluations

```mermaid
flowchart LR
  subgraph control_pod
    C[control_app]
    RC[RemoteEvaluationClient]
  end
  subgraph eval_pod
    E[eval_app]
    ES[EvaluationService]
  end
  C -->|EVAL_URL| E
  E -->|HARNESS_URL /v1/runs| C
```

On process `all` or local control without `EVAL_URL`, evaluation cases run in the same process. On the review profile, control proxies to eval, and eval posts case runs back to control.

## Process split

```text
Kubernetes review: harness control | registry | session | orchestrator | worker | eval
Kubernetes local:  harness control | registry | session | orchestrator | worker
Run path:          plan and execute live in the control process
                   registry, session, and worker expose HTTP subsets
                   those subsets authenticate when REQUIRE_AUTH=true
                   orchestrator process serves probes
                   eval scores cases and calls control when HARNESS_URL is set
```

## Image and promotion

```mermaid
flowchart TD
  Hub[hub corpus/registry]
  CI[ci.yaml]
  Rel[release.yaml]
  Pro[promote.yaml]
  ECR[tenant ECR]
  GitOps[red-rover-gitops PR]
  Hub --> CI
  Hub --> Rel
  Hub --> Pro
  Rel --> ECR
  Pro --> ECR
  Pro --> GitOps
```

CI builds `linux/arm64` and does not push. Release pushes `harness-<tag>` and `harness-<sha>`. Promote pushes `harness-<sha>-<hubCommit>`, reads the digest, fails on CRITICAL or HIGH scan counts, and opens a GitOps pull request.

Local `scripts/local-build.sh` builds `red-rover/harness:local`, imports it into k3d cluster `red-rover`, applies `deploy/local`, and restarts the five local Deployments.
