#!/bin/sh
# Build the harness image and deploy the five harness processes on the local cluster.
set -eu

ROOT="$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)"
CLUSTER_NAME="${CLUSTER_NAME:-red-rover}"
IMAGE="${IMAGE:-red-rover/harness:local}"

registry_dir="${REGISTRY_DIR:-${HUB_CORPUS:-$ROOT/../red-rover-hub/corpus}/registry}"
docker build --build-context "hub-registry=$registry_dir" -f "$ROOT/docker/Dockerfile" -t "$IMAGE" "$ROOT"
docker save "$IMAGE" | docker exec -i "k3d-${CLUSTER_NAME}-server-0" ctr --namespace k8s.io images import -
kubectl apply -k "$ROOT/deploy/local"
# The local tag does not change, so imported image layers stay unused until the pods restart.
kubectl -n foundations rollout restart deployment/harness deployment/registry deployment/session deployment/orchestrator deployment/worker
kubectl -n foundations rollout status deployment/harness --timeout=180s
kubectl -n foundations rollout status deployment/registry --timeout=180s
kubectl -n foundations rollout status deployment/session --timeout=180s
kubectl -n foundations rollout status deployment/orchestrator --timeout=180s
kubectl -n foundations rollout status deployment/worker --timeout=180s
