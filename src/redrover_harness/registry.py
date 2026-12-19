"""Capability registry. Publication is immutable. A run pins versions."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from redrover_harness.config import Settings


class RegistryError(ValueError):
    pass


class Registry:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.capabilities: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        loaded: dict[str, dict[str, Any]] = {}
        root = Path(self.settings.registry_dir)
        if not root.exists():
            self.capabilities = loaded
            return
        for path in sorted(root.rglob("*.json")):
            doc = json.loads(path.read_text(encoding="utf-8"))
            cap_id = str(doc["id"])
            version = str(doc["version"])
            key = f"{cap_id}@{version}"
            doc["digest"] = _digest(doc)
            loaded[key] = doc
            loaded.setdefault(cap_id, doc)
        self._refuse_skill_cycles(loaded)
        self.capabilities = loaded

    def ping(self) -> bool:
        return bool(self.capabilities)

    def list(self, product_id: str | None = None, kind: str | None = None) -> list[dict[str, Any]]:
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        for key, doc in self.capabilities.items():
            if "@" not in key:
                continue
            if key in seen:
                continue
            seen.add(key)
            if kind and doc.get("kind") != kind:
                continue
            scope = str(doc.get("productScope") or "")
            if product_id and scope and scope != product_id:
                continue
            items.append(_public(doc))
        return sorted(items, key=lambda item: (item["kind"], item["id"], item["version"]))

    def get(self, ref: str) -> dict[str, Any]:
        doc = self.capabilities.get(ref)
        if not doc:
            raise RegistryError(f"unresolved capability {ref}")
        return doc

    def resolve(self, ref: str) -> dict[str, Any]:
        if "@" not in ref:
            raise RegistryError(f"capability {ref} is missing a version")
        return _public(self.get(ref))

    def search(self, query: str, product_id: str | None = None) -> list[dict[str, Any]]:
        needle = query.lower().strip()
        hits = []
        for item in self.list(product_id=product_id):
            hay = " ".join(
                [
                    item["id"],
                    item.get("name") or "",
                    item.get("description") or "",
                    " ".join(item.get("tools") or []),
                ]
            ).lower()
            if not needle or needle in hay:
                hits.append(item)
        return hits

    def align(self, workflow_ref: str) -> dict[str, Any]:
        if "@" not in workflow_ref:
            raise RegistryError(f"capability {workflow_ref} is missing a version")
        workflow = self.get(workflow_ref)
        if workflow.get("kind") != "workflow":
            raise RegistryError(f"{workflow_ref} is not a workflow")
        pinned: list[str] = [f"{workflow['id']}@{workflow['version']}"]
        skills = list(workflow.get("skills") or [])
        tools: list[str] = []
        agents: list[str] = []
        for step in workflow.get("steps") or []:
            cap = str(step["capability"])
            if "@" not in cap:
                raise RegistryError(f"capability {cap} is missing a version")
            resolved = self.resolve(cap)
            pinned.append(f"{resolved['id']}@{resolved['version']}")
            if resolved["kind"] == "agent":
                agents.append(f"{resolved['id']}@{resolved['version']}")
                for tool in resolved.get("tools") or []:
                    self.resolve(tool)
                    tools.append(tool)
                skills.extend(resolved.get("skills") or [])
            elif resolved["kind"] in {"tool", "script"}:
                tools.append(f"{resolved['id']}@{resolved['version']}")
                skills.extend(resolved.get("skills") or [])
        skill_docs = self._expand_skills(skills)
        return {
            "workflow": _public(workflow),
            "pinned": sorted(set(pinned)),
            "tools": sorted(set(tools)),
            "agents": sorted(set(agents)),
            "skills": skill_docs,
        }

    def digest(self) -> str:
        payload = json.dumps(self.list(), sort_keys=True).encode("utf-8")
        return "sha256:" + hashlib.sha256(payload).hexdigest()

    def _expand_skills(self, refs: list[str]) -> list[dict[str, Any]]:
        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()

        def walk(ref: str, stack: tuple[str, ...]) -> None:
            if ref in stack:
                raise RegistryError(f"skill cycle at {ref}")
            doc = self.get(ref)
            if doc.get("kind") != "skill":
                raise RegistryError(f"{ref} is not a skill")
            key = f"{doc['id']}@{doc['version']}"
            for child in doc.get("references") or []:
                walk(child, stack + (key,))
            if key not in seen:
                seen.add(key)
                ordered.append(_public(doc))

        for ref in refs:
            walk(ref, ())
        return ordered

    def _refuse_skill_cycles(self, loaded: dict[str, dict[str, Any]]) -> None:
        skills = [doc for key, doc in loaded.items() if "@" in key and doc.get("kind") == "skill"]
        registry = Registry.__new__(Registry)
        registry.capabilities = loaded
        registry.settings = self.settings
        for skill in skills:
            registry._expand_skills([f"{skill['id']}@{skill['version']}"])


def _digest(doc: dict[str, Any]) -> str:
    body = {key: value for key, value in doc.items() if key != "digest"}
    payload = json.dumps(body, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _public(doc: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in doc.items() if key != "path"}
