"""Capability registry. Publication is immutable. A run pins versions from a dialed scope."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from redrover_harness.config import Settings
from redrover_harness.contracts import ContractError, emit_library, load_openapi
from redrover_harness.scope import namespace_of, normalize_scope

PLATFORM_SKILLS = ["ask-user@1"]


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
            if not isinstance(doc, dict) or "id" not in doc or "kind" not in doc or "version" not in doc:
                continue
            if "scope" not in doc and "productScope" in doc:
                doc["scope"] = doc.get("productScope") or ""
            cap_id = str(doc["id"])
            version = str(doc["version"])
            key = f"{cap_id}@{version}"
            doc["digest"] = _digest(doc)
            loaded[key] = doc
            loaded.setdefault(cap_id, doc)
        self.capabilities = loaded
        self._emit_libraries(root)
        self._refuse_skill_cycles(loaded)
        self._validate_codemode()

    def ping(self) -> bool:
        return bool(self.capabilities)

    def list(
        self,
        scope: dict[str, Any] | None = None,
        kind: str | None = None,
        *,
        include_all: bool = False,
    ) -> list[dict[str, Any]]:
        closed = normalize_scope(scope)
        if kind and kind not in closed["kinds"]:
            closed = {**closed, "kinds": [*closed["kinds"], kind]}
        seen: set[str] = set()
        items: list[dict[str, Any]] = []
        allowed_ids = None if include_all else self._dial_ids(closed)
        for key, doc in self.capabilities.items():
            if "@" not in key or key in seen:
                continue
            seen.add(key)
            if include_all:
                if kind and doc.get("kind") != kind:
                    continue
                if not self._matches_filters(doc, closed):
                    continue
            elif not self._visible(doc, closed, allowed_ids):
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

    def search(self, query: str, scope: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        closed = normalize_scope(scope)
        needle = (query or closed.get("query") or "").strip()
        hits = []
        for item in self.list(closed):
            if not needle or _score(needle, item) > 0:
                hits.append({**item, "score": _score(needle, item) if needle else 0})
        hits.sort(key=lambda item: (-int(item.get("score") or 0), item["kind"], item["id"], item["version"]))
        return hits

    def align(self, ref: str) -> dict[str, Any]:
        if "@" not in ref:
            raise RegistryError(f"capability {ref} is missing a version")
        doc = self.get(ref)
        if doc.get("kind") == "codeMode":
            return self.align_codemode(ref)
        if doc.get("kind") == "agent":
            return self.align_agent(ref)
        if doc.get("kind") != "workflow":
            raise RegistryError(f"{ref} is not a workflow, agent, or codeMode item")
        return self._align_workflow(ref)

    def dial(self, scope: dict[str, Any] | None = None, ref: str | None = None) -> dict[str, Any]:
        closed = normalize_scope(scope)
        target = ref or (closed["refs"][0] if closed["refs"] else None)
        visible = self.list(closed)
        aligned = None
        collections = {
            "read": list(closed["collections"]["read"]),
            "write": list(closed["collections"]["write"]),
            "foundation": [],
        }
        if target:
            if "@" not in target:
                raise RegistryError(f"capability {target} is missing a version")
            aligned = self.align(target)
            resolved = self.resolve(target)
            item_collections = resolved.get("collections") or {}
            collections = {
                "read": list(item_collections.get("read") or collections["read"]),
                "write": list(item_collections.get("write") or collections["write"]),
                "foundation": list(resolved.get("foundation") or []),
            }
            pinned = set(aligned.get("pinned") or [])
            visible = [item for item in visible if f"{item['id']}@{item['version']}" in pinned or item["id"] in {p.split("@", 1)[0] for p in pinned}]
            if not visible:
                visible = [resolved]
        queries = self._queries(closed, collections, aligned)
        return {
            "scope": closed,
            "ref": target,
            "collections": collections,
            "aligned": aligned,
            "visible": visible,
            "queries": queries,
        }

    def align_agent(self, ref: str) -> dict[str, Any]:
        agent = self.resolve(ref)
        if agent.get("kind") != "agent":
            raise RegistryError(f"{ref} is not an agent")
        pinned = [f"{agent['id']}@{agent['version']}"]
        tools: list[str] = []
        libraries: list[str] = []
        contracts: list[str] = []
        scripts: list[str] = []
        code_modes: list[str] = []
        skills = self._with_platform_skills(list(agent.get("skills") or []))
        for tool in agent.get("tools") or []:
            resolved = self.resolve(tool)
            pinned.append(tool)
            if resolved.get("kind") == "script":
                scripts.append(tool)
                tools.append(tool)
                for library_ref in resolved.get("libraries") or []:
                    library = self.resolve(library_ref)
                    libraries.append(library_ref)
                    contracts.append(str(library.get("contract") or ""))
                    pinned.append(library_ref)
                skills.extend(resolved.get("skills") or [])
            else:
                tools.append(tool)
                skills.extend(resolved.get("skills") or [])
        for code_ref in agent.get("codeMode") or []:
            aligned = self.align_codemode(code_ref)
            code_modes.append(code_ref)
            pinned.extend(aligned["pinned"])
            libraries.extend(aligned["libraries"])
            contracts.extend(aligned["contracts"])
            skills.extend(f"{skill['id']}@{skill['version']}" for skill in aligned["skills"])
        skill_docs = self._expand_skills(skills)
        return {
            "workflow": {
                "id": agent["id"],
                "version": agent["version"],
                "kind": "agent",
                "collections": agent.get("collections") or {},
                "steps": [{"id": "act", "type": "agent", "capability": f"{agent['id']}@{agent['version']}"}],
            },
            "pinned": sorted(set(pinned)),
            "tools": sorted(set(tools)),
            "agents": [f"{agent['id']}@{agent['version']}"],
            "libraries": sorted(set(item for item in libraries if item)),
            "contracts": sorted(set(item for item in contracts if item)),
            "scripts": sorted(set(scripts)),
            "codeMode": sorted(set(code_modes)),
            "skills": skill_docs,
        }

    def align_codemode(self, ref: str) -> dict[str, Any]:
        item = self.resolve(ref)
        if item.get("kind") != "codeMode":
            raise RegistryError(f"{ref} is not a codeMode item")
        pinned = [f"{item['id']}@{item['version']}"]
        libraries: list[str] = []
        contracts: list[str] = []
        signatures: list[dict[str, Any]] = []
        for api in item.get("apis") or []:
            library_ref = str(api.get("library") or "")
            contract_ref = str(api.get("contract") or "")
            library = self.resolve(library_ref)
            contract = self.resolve(contract_ref)
            if library.get("kind") != "library":
                raise RegistryError(f"{library_ref} is not a library")
            if contract.get("kind") != "contract":
                raise RegistryError(f"{contract_ref} is not a contract")
            if str(library.get("contract") or "") != contract_ref:
                raise RegistryError(f"{library_ref} does not match contract {contract_ref}")
            pinned.extend([library_ref, contract_ref])
            libraries.append(library_ref)
            contracts.append(contract_ref)
            signatures.append(library.get("signatures") or {})
        skills = self._expand_skills(self._with_platform_skills(list(item.get("skills") or [])))
        pinned.extend(f"{skill['id']}@{skill['version']}" for skill in skills)
        return {
            "codeMode": item,
            "workflow": {
                "id": item["id"],
                "version": item["version"],
                "kind": "codeMode",
                "steps": [{"id": "code", "type": "code", "capability": f"{item['id']}@{item['version']}"}],
            },
            "pinned": sorted(set(pinned)),
            "tools": [],
            "agents": [],
            "libraries": sorted(set(libraries)),
            "contracts": sorted(set(contracts)),
            "scripts": [],
            "signatures": signatures,
            "skills": skills,
        }

    def digest(self) -> str:
        payload = json.dumps(self.list(include_all=True), sort_keys=True).encode("utf-8")
        return "sha256:" + hashlib.sha256(payload).hexdigest()

    def contract_digests(self) -> list[str]:
        return sorted({str(item.get("openapiDigest") or item.get("digest")) for item in self.list(kind="contract", include_all=True)})

    def namespaces(self) -> list[str]:
        found = {str(item.get("scope") or "") for item in self.list(include_all=True) if item.get("scope")}
        return sorted(found)

    def _align_workflow(self, workflow_ref: str) -> dict[str, Any]:
        workflow = self.get(workflow_ref)
        pinned: list[str] = [f"{workflow['id']}@{workflow['version']}"]
        skills = self._with_platform_skills(list(workflow.get("skills") or []))
        tools: list[str] = []
        agents: list[str] = []
        libraries: list[str] = []
        contracts: list[str] = []
        scripts: list[str] = []
        code_modes: list[str] = []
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
                for code_ref in resolved.get("codeMode") or []:
                    aligned = self.align_codemode(code_ref)
                    code_modes.append(code_ref)
                    pinned.extend(aligned["pinned"])
                    libraries.extend(aligned["libraries"])
                    contracts.extend(aligned["contracts"])
                    skills.extend(f"{skill['id']}@{skill['version']}" for skill in aligned["skills"])
            elif resolved["kind"] == "codeMode":
                aligned = self.align_codemode(cap)
                code_modes.append(cap)
                pinned.extend(aligned["pinned"])
                libraries.extend(aligned["libraries"])
                contracts.extend(aligned["contracts"])
                skills.extend(f"{skill['id']}@{skill['version']}" for skill in aligned["skills"])
            elif resolved["kind"] == "script":
                scripts.append(f"{resolved['id']}@{resolved['version']}")
                tools.append(f"{resolved['id']}@{resolved['version']}")
                for library_ref in resolved.get("libraries") or []:
                    library = self.resolve(library_ref)
                    libraries.append(library_ref)
                    contracts.append(str(library.get("contract") or ""))
                    pinned.append(library_ref)
                skills.extend(resolved.get("skills") or [])
            elif resolved["kind"] == "tool":
                tools.append(f"{resolved['id']}@{resolved['version']}")
                skills.extend(resolved.get("skills") or [])
            else:
                raise RegistryError(f"{cap} cannot be a workflow step")
        skill_docs = self._expand_skills(skills)
        return {
            "workflow": _public(workflow),
            "pinned": sorted(set(pinned)),
            "tools": sorted(set(tools)),
            "agents": sorted(set(agents)),
            "libraries": sorted(set(item for item in libraries if item)),
            "contracts": sorted(set(item for item in contracts if item)),
            "scripts": sorted(set(scripts)),
            "codeMode": sorted(set(code_modes)),
            "skills": skill_docs,
        }

    def _emit_libraries(self, root: Path) -> None:
        for key, doc in list(self.capabilities.items()):
            if "@" not in key or doc.get("kind") != "library":
                continue
            contract = self.get(str(doc.get("contract") or ""))
            try:
                openapi = load_openapi(root, str(contract.get("openapi") or ""))
                signatures = emit_library(openapi, library_id=f"{doc['id']}@{doc['version']}", import_name=str(doc.get("importName") or doc["id"]))
            except ContractError as exc:
                raise RegistryError(str(exc)) from exc
            doc["signatures"] = signatures
            doc["openapiDigest"] = signatures["digest"]
            contract["openapiDigest"] = "sha256:" + hashlib.sha256(json.dumps(openapi, sort_keys=True).encode("utf-8")).hexdigest()

    def _validate_codemode(self) -> None:
        for item in self.list(kind="codeMode", include_all=True):
            self.align_codemode(f"{item['id']}@{item['version']}")

    def _with_platform_skills(self, refs: list[str]) -> list[str]:
        ordered = list(PLATFORM_SKILLS)
        for ref in refs:
            if ref not in ordered:
                ordered.append(ref)
        return ordered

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

    def _visible(self, doc: dict[str, Any], scope: dict[str, Any], allowed_ids: set[str] | None) -> bool:
        item_scope = str(doc.get("scope") or doc.get("productScope") or "")
        namespace = namespace_of(scope)
        if namespace and item_scope and item_scope != namespace:
            return False
        if not namespace and item_scope:
            return False
        kinds = set(scope.get("kinds") or [])
        if kinds and str(doc.get("kind") or "") not in kinds:
            if not allowed_ids or str(doc.get("id") or "") not in allowed_ids:
                return False
        if not self._matches_filters(doc, scope):
            return False
        pinned_kinds = {"skill", "tool", "contract", "library"}
        if (
            allowed_ids is not None
            and str(doc.get("id") or "") not in allowed_ids
            and str(doc.get("kind") or "") not in pinned_kinds
        ):
            if scope.get("refs"):
                return False
        return True

    def _matches_filters(self, doc: dict[str, Any], scope: dict[str, Any]) -> bool:
        kinds = set(scope.get("kinds") or [])
        if kinds and str(doc.get("kind") or "") not in kinds:
            return False
        tags = scope.get("tags") or {}
        for key, value in tags.items():
            if value in (None, "", []):
                continue
            record = doc.get(key)
            if record in (None, "", []):
                continue
            if isinstance(value, list):
                if record not in value and str(record) not in {str(item) for item in value}:
                    return False
            elif str(record) != str(value):
                return False
        reads = set((scope.get("collections") or {}).get("read") or [])
        writes = set((scope.get("collections") or {}).get("write") or [])
        wanted = reads | writes
        if wanted:
            collections = doc.get("collections") or {}
            have = set(collections.get("read") or []) | set(collections.get("write") or [])
            if have and have.isdisjoint(wanted) and str(doc.get("kind") or "") in {"agent", "workflow"}:
                return False
        return True

    def _dial_ids(self, scope: dict[str, Any]) -> set[str] | None:
        refs = list(scope.get("refs") or [])
        if not refs:
            return None
        ids: set[str] = set()
        for ref in refs:
            try:
                aligned = self.align(ref if "@" in ref else ref)
            except RegistryError:
                ids.add(str(ref).split("@", 1)[0])
                continue
            for pin in aligned.get("pinned") or []:
                ids.add(str(pin).split("@", 1)[0])
            workflow = aligned.get("workflow") or {}
            if workflow.get("id"):
                ids.add(str(workflow["id"]))
        return ids

    def _queries(self, scope: dict[str, Any], collections: dict[str, Any], aligned: dict[str, Any] | None) -> list[dict[str, Any]]:
        queries = [
            {"tool": "query_registry", "scope": scope},
            {"tool": "search", "scope": scope, "collections": collections.get("read") or []},
        ]
        if collections.get("read"):
            queries.append({"tool": "get_document", "collections": collections.get("read")})
        if aligned:
            queries.append({"tool": "align", "pinned": aligned.get("pinned") or []})
        return queries

    def _refuse_skill_cycles(self, loaded: dict[str, dict[str, Any]]) -> None:
        skills = [doc for key, doc in loaded.items() if "@" in key and doc.get("kind") == "skill"]
        registry = Registry.__new__(Registry)
        registry.capabilities = loaded
        registry.settings = self.settings
        for skill in skills:
            registry._expand_skills([f"{skill['id']}@{skill['version']}"])


def _digest(doc: dict[str, Any]) -> str:
    body = {key: value for key, value in doc.items() if key not in {"digest", "signatures", "openapiDigest"}}
    payload = json.dumps(body, sort_keys=True).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def _public(doc: dict[str, Any]) -> dict[str, Any]:
    public = {key: value for key, value in doc.items() if key not in {"path", "productScope"}}
    if "scope" not in public:
        public["scope"] = doc.get("productScope") or ""
    return public


def _tokens(text: str) -> set[str]:
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {token for token in cleaned.split() if len(token) > 2}


def _score(query: str, item: dict[str, Any]) -> int:
    needles = _tokens(query)
    hay = _tokens(
        " ".join(
            [
                str(item.get("id") or ""),
                str(item.get("name") or ""),
                str(item.get("description") or ""),
                " ".join(str(part) for part in item.get("match") or []),
                " ".join(str(part) for part in item.get("tools") or []),
                " ".join(str(part) for part in item.get("skills") or []),
                " ".join(str(part) for part in item.get("codeMode") or []),
            ]
        )
    )
    score = 0
    for needle in needles:
        if needle in hay:
            score += 3
            continue
        if any(token.startswith(needle) or needle.startswith(token) for token in hay if len(token) > 3):
            score += 2
    return score
