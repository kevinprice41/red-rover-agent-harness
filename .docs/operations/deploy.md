# Deploy the harness to EKS

GitHub Actions builds the image. Git records the digest. Flux applies that record. The Kubernetes API stays private. A hosted runner never receives a kubeconfig.

![Promotion path](../visuals/deploy-path.svg)

![Restricted namespace](../visuals/namespace.svg)

## Workflows

| Workflow | When | Does |
| --- | --- | --- |
| [`ci.yaml`](../../.github/workflows/ci.yaml) | Pull request and `main` | Test, lint, manifest parse, `linux/arm64` image |
| [`promote.yaml`](../../.github/workflows/promote.yaml) | Push to `main`, version tag, or manual dispatch | Assume the environment publisher role, build `linux/arm64`, push the digest, open a GitOps pull request |
| [`release.yaml`](../../.github/workflows/release.yaml) | Tag `v*` | Test and publish the release image |

## Image contract

Node groups are Graviton. The workflow fails when the image has no `linux/arm64` digest. The tenant repository is `red-rover/<client>/<environment>/platform`. The tag is `harness-<git-sha>`. Git pins the digest on `platform/instances/harness.yaml`.

## GitHub Environment

The example environment is `acme-primary`. The job reads:

| Name | Kind | Example |
| --- | --- | --- |
| `AWS_REGION` | variable | `us-east-1` |
| `AWS_ROLE_ARN` | variable | publisher role `RedRoverGitHubImage-<client>-<environment>` |
| `ECR_REPOSITORY` | variable | `red-rover/acme/primary/platform` |
| `GITOPS_REPOSITORY` | variable | `kevinprice41/red-rover-gitops` |
| `CLIENT_ID` | variable | `acme` |
| `ENVIRONMENT_ID` | variable | `primary` |
| `GITOPS_TOKEN` | secret | token that can open a pull request on the GitOps repository |

Long-lived AWS keys stay out of GitHub secrets. The workflow uses OIDC.

## Cluster objects

GitOps namespace `agents` holds the control plane, registry, session service, orchestrator, review worker, and evaluation service. The control plane is `harness.agents.svc:8080`. Callers use `/v1/evals` on that address. The evaluation service is `eval.agents.svc:8080`. Gateway, LiteLLM, and document-hub URLs are cluster DNS.

ClickHouse users `agents_writer`, `agents_reader`, `evals_writer`, and `evals_reader` join the existing `clickhouse-users` secret. Passwords stay in Secrets Manager.

## Rollback

Rollback is a revert of the digest commit. Flux applies the previous image. Session rows already written stay in ClickHouse `agents`. Hub documents are unaffected.

## Hub catalog releases

A registry-only push to the Hub can dispatch this repository's `promote.yaml` with the target environment and exact `hub_ref`. The image build checks out that commit and stamps its resolved SHA in `HUB_CATALOG_COMMIT`. The normal promotion pull request and Flux rollout still apply. Verify `GET /catalog-receipt` on the deployed worker after rollout. Keep the previous bundle available to workers serving previously pinned plans, using persistent `REGISTRY_HISTORY_DIR` or the corresponding worker image. An unavailable digest fails closed.
