#!/usr/bin/env python3
"""Parse harness Kubernetes manifests and reject leftover names."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
BASE = ROOT / "deploy" / "kustomize" / "base"


def main() -> int:
    files = sorted(BASE.glob("*.yaml"))
    if not files:
        print("no base manifests", file=sys.stderr)
        return 1
    for path in files:
        text = path.read_text()
        if "kind:" not in text:
            print(f"{path} is missing kind", file=sys.stderr)
            return 1
        if "darkfield" in text.lower():
            print(f"{path} still uses a leftover name", file=sys.stderr)
            return 1
    workloads = (BASE / "workloads.yaml").read_text()
    if "semantic-gateway.foundations.svc:8080" not in workloads:
        print("workloads.yaml must call semantic-gateway.foundations.svc:8080", file=sys.stderr)
        return 1
    if "litellm.foundations.svc:4000" not in workloads:
        print("workloads.yaml must call litellm.foundations.svc:4000", file=sys.stderr)
        return 1
    dockerfile = ROOT / "docker" / "Dockerfile"
    if not dockerfile.exists():
        print("Dockerfile missing", file=sys.stderr)
        return 1
    print(f"parsed {len(files)} manifests")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
