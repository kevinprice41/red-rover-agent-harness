#!/usr/bin/env python3
"""Open a GitOps pull request that pins the harness image digest."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(args: list[str], cwd: pathlib.Path | None = None) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def pin_images(text: str, pinned: str) -> str:
    lines = []
    replaced = 0
    for line in text.splitlines():
        if line.lstrip().startswith("image:"):
            indent = line[: len(line) - len(line.lstrip())]
            lines.append(f"{indent}image: {pinned}")
            replaced += 1
        else:
            lines.append(line)
    if replaced < 5:
        raise SystemExit(f"harness.yaml should pin five harness images, found {replaced}")
    ending = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + ending


def main() -> None:
    repo = os.environ["GITOPS_REPOSITORY"]
    client = os.environ["CLIENT_ID"]
    environment = os.environ["ENVIRONMENT_ID"]
    image = os.environ["IMAGE"]
    digest = os.environ["DIGEST"]
    env_id = f"{client}-{environment}"
    branch = f"promote-harness-{digest.replace(':', '-')[:20]}"
    pinned = f"{image}@{digest}"

    with tempfile.TemporaryDirectory() as tmp:
        dest = pathlib.Path(tmp) / "gitops"
        run(["gh", "repo", "clone", repo, str(dest)])
        manifest = dest / "platform" / "instances" / "harness.yaml"
        manifest.write_text(pin_images(manifest.read_text(), pinned))
        run(["git", "checkout", "-b", branch], cwd=dest)
        run(["git", "add", "platform/instances/harness.yaml"], cwd=dest)
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=dest, text=True)
        if not status.strip():
            print("no gitops changes")
            return
        run(["git", "commit", "-m", f"Promote harness {digest} for {env_id}"], cwd=dest)
        run(["git", "push", "-u", "origin", branch], cwd=dest)
        body = {
            "title": f"Promote harness to {env_id}",
            "body": f"Pin `{pinned}` for the control plane, registry, session service, orchestrator, and worker.",
            "head": branch,
            "base": "main",
        }
        pathlib.Path("/tmp/pr.json").write_text(json.dumps(body))
        run(["gh", "pr", "create", "--repo", repo, "--title", body["title"], "--body", body["body"], "--head", branch])


if __name__ == "__main__":
    main()
