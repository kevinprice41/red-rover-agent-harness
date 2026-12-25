"""Run workspace. Tools read and edit files here. The harness owns the boundary."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any


class WorkspaceError(ValueError):
    pass


class Workspace:
    def __init__(self) -> None:
        self._files: dict[str, dict[str, str]] = {}
        self._baseline: dict[str, dict[str, str]] = {}

    def bind(self, run_id: str, files: dict[str, str] | None = None) -> None:
        seed = {self._clean(path): str(content) for path, content in (files or {}).items()}
        if run_id not in self._files:
            self._files[run_id] = dict(seed)
            self._baseline[run_id] = dict(seed)

    def read(self, run_id: str, path: str) -> dict[str, Any]:
        files = self._files_for(run_id)
        clean = self._clean(path)
        if clean not in files:
            raise WorkspaceError(f"path {clean} is not in the workspace")
        return {"tool": "workspace.read", "path": clean, "content": files[clean]}

    def patch(self, run_id: str, path: str, content: str) -> dict[str, Any]:
        files = self._files_for(run_id)
        clean = self._clean(path)
        previous = files.get(clean)
        files[clean] = content
        return {
            "tool": "workspace.patch",
            "path": clean,
            "created": previous is None,
            "bytes": len(content.encode("utf-8")),
        }

    def diff(self, run_id: str, path: str | None = None) -> dict[str, Any]:
        files = self._files_for(run_id)
        baseline = self._baseline.get(run_id) or {}
        paths = [self._clean(path)] if path else sorted(set(files) | set(baseline))
        changes = []
        for item in paths:
            before = baseline.get(item)
            after = files.get(item)
            if before == after:
                continue
            changes.append({"path": item, "before": before, "after": after})
        return {"tool": "workspace.diff", "changes": changes}

    def verify(self, run_id: str, check: str, path: str | None = None) -> dict[str, Any]:
        files = self._files_for(run_id)
        name = (check or "present").strip() or "present"
        if name == "present":
            target = self._clean(path) if path else ""
            passed = bool(files.get(target)) if target else bool(files)
            detail = "path has content" if target else "workspace has files"
        elif name == "unchanged":
            passed = files == (self._baseline.get(run_id) or {})
            detail = "workspace matches the bound revision"
        else:
            raise WorkspaceError(f"check {name} is not registered")
        return {
            "tool": "verify.run",
            "check": name,
            "path": path,
            "outcome": "succeeded" if passed else "failed",
            "passed": passed,
            "detail": detail,
        }

    def _files_for(self, run_id: str) -> dict[str, str]:
        if run_id not in self._files:
            self.bind(run_id)
        return self._files[run_id]

    def _clean(self, path: str) -> str:
        raw = str(path or "").strip()
        if not raw:
            raise WorkspaceError("path is required")
        parsed = PurePosixPath(raw)
        if parsed.is_absolute() or ".." in parsed.parts:
            raise WorkspaceError("path must stay inside the workspace")
        return str(parsed)
