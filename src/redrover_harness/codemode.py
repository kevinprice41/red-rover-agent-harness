"""Pin a codeMode item, generate a script, and run it against the named APIs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from redrover_harness.config import Settings
from redrover_harness.libraries import Libraries
from redrover_harness.models import ModelError, Models
from redrover_harness.registry import Registry, RegistryError
from redrover_harness.scope import namespace_of
from redrover_harness.scripts import ScriptError, execute_script, source_digest

FIXTURE_SCRIPT = '''
def run(input):
    page = bff.product.get_page(product_id=input.product_id)
    rows = domain.inventory.read_many(item_ids=page.item_ids)
    return {"itemIds": [row.item_id for row in rows if row.units == 0]}
'''.strip()

WEB_FIXTURE_SCRIPT = '''
def run(input):
    query = input.goal or input.get("query") or "product discovery"
    hits = web.search(
        query=query,
        include_domains=input.get("include_domains") or input.get("includeDomains"),
        start_date=input.get("start_date") or input.get("startDate"),
        max_results=input.get("max_results") or input.get("maxResults") or 8,
    )
    sources = []
    for hit in hits:
        url = hit.url
        if not url:
            continue
        page = web.fetch(url=url)
        sources.append({"title": page.title, "url": page.url, "excerpt": page.excerpt, "kind": "web"})
    return {"sources": sources}
'''.strip()

FIXTURE_SCRIPTS = {
    "product.inventory-compose": FIXTURE_SCRIPT,
    "research.web-compose": WEB_FIXTURE_SCRIPT,
}


class CodeModeError(RuntimeError):
    pass


class CodeMode:
    def __init__(self, settings: Settings, registry: Registry, libraries: Libraries, models: Models) -> None:
        self.settings = settings
        self.registry = registry
        self.libraries = libraries
        self.models = models
        self.progress = None

    def run_item(self, ref: str, run: dict[str, Any], prior: dict[str, Any], *, generate: bool = True) -> dict[str, Any]:
        item = self.registry.resolve(ref)
        if item.get("kind") != "codeMode":
            raise CodeModeError(f"{ref} is not a codeMode item")
        aligned = self.registry.align_codemode(ref)
        payload = dict(run.get("input") or {})
        namespace = namespace_of(run.get("scope")) or str(run.get("namespace") or run.get("product_id") or "")
        payload["scope"] = run.get("scope") or {"namespace": namespace}
        payload["namespace"] = namespace
        payload["product_id"] = namespace
        payload["productId"] = namespace
        payload["generation"] = run["generation"]
        payload["goal"] = run.get("goal")
        payload["prior"] = prior
        source = self._source(item, aligned, run, generate=generate)
        allowed = {str(api["library"]).split("@", 1)[0] for api in item.get("apis") or []}
        bound = self.libraries.bind(sorted(allowed), product_id=namespace, authorization=run.get("token"))
        try:
            result = execute_script(source, bound, payload, allowed | {"redrover.script"})
        except ScriptError as exc:
            raise CodeModeError(str(exc)) from exc
        self._check_output(item.get("outputSchema") or {}, result)
        return {
            "codeMode": f"{item['id']}@{item['version']}",
            "apis": [api["library"] for api in item.get("apis") or []],
            "skills": [f"{skill['id']}@{skill['version']}" for skill in aligned["skills"]],
            "sourceDigest": source_digest(source),
            "source": source,
            "result": result,
        }

    def run_published(self, ref: str, run: dict[str, Any]) -> dict[str, Any]:
        script = self.registry.resolve(ref)
        if script.get("kind") != "script":
            raise CodeModeError(f"{ref} is not a script")
        source = self._published_source(script)
        allowed = {str(item).split("@", 1)[0] for item in script.get("libraries") or []}
        payload = dict(run.get("input") or {})
        namespace = namespace_of(run.get("scope")) or str(run.get("namespace") or run.get("product_id") or "")
        payload["scope"] = run.get("scope") or {"namespace": namespace}
        payload["namespace"] = namespace
        payload["product_id"] = namespace
        payload["productId"] = namespace
        bound = self.libraries.bind(sorted(allowed), product_id=namespace, authorization=run.get("token"))
        try:
            result = execute_script(source, bound, payload, allowed | {"redrover.script"})
        except ScriptError as exc:
            raise CodeModeError(str(exc)) from exc
        return {
            "script": f"{script['id']}@{script['version']}",
            "libraries": sorted(allowed),
            "sourceDigest": source_digest(source),
            "result": result,
            **(result if isinstance(result, dict) else {"value": result}),
        }

    def _source(self, item: dict[str, Any], aligned: dict[str, Any], run: dict[str, Any], *, generate: bool) -> str:
        fixture = FIXTURE_SCRIPTS.get(str(item.get("id") or ""), FIXTURE_SCRIPT)
        if not generate:
            return fixture
        if self.models.configured:
            if not self.settings.bedrock_enabled:
                raise CodeModeError("bedrock is off; code-mode script generation is refused")
            try:
                alias = str(item.get("modelAlias") or self.settings.litellm_model)
                if self.progress:
                    self.progress.emit(run, "model.started", text=f"Asking the {alias} model to generate the script.")
                parsed = self.models.complete_json(
                    alias=alias,
                    system=(
                        "You generate one Python script for a Red Rover codeMode item. "
                        'Return JSON {"source": "<python>"}. '
                        "Import only the named libraries. Define run(input) and return the output schema."
                    ),
                    user=json.dumps(
                        {
                            "goal": run.get("goal"),
                            "codeMode": item,
                            "signatures": aligned.get("signatures") or [],
                            "skills": aligned.get("skills") or [],
                            "input": run.get("input") or {},
                        },
                        default=str,
                    ),
                    on_thought=lambda delta: self.progress.emit(run, "model.thought", text="Thinking through the script.", thought=delta)
                    if self.progress
                    else None,
                    reasoning=alias == "reasoning",
                )
                if self.progress:
                    self.progress.emit(run, "model.completed", text="The model finished the script.")
                source = str(parsed.get("source") or "").strip()
                if not source:
                    raise CodeModeError("model did not return script source")
                return source
            except (CodeModeError, ModelError):
                if self.settings.environment_id != "local":
                    raise
        return fixture

    def _published_source(self, script: dict[str, Any]) -> str:
        relative = str(script.get("sourceFile") or "")
        if not relative:
            raise CodeModeError(f"script {script['id']} has no sourceFile")
        path = Path(self.settings.registry_dir) / relative
        if not path.exists():
            raise CodeModeError(f"script source {relative} is missing")
        return path.read_text(encoding="utf-8")

    def _check_output(self, schema: dict[str, Any], result: Any) -> None:
        if not schema:
            return
        if not isinstance(result, dict):
            raise CodeModeError("script result must be an object")
        for key in schema:
            if key not in result:
                raise CodeModeError(f"script result is missing {key}")


def require_codemode(registry: Registry, ref: str) -> dict[str, Any]:
    try:
        item = registry.resolve(ref)
    except RegistryError as exc:
        raise CodeModeError(str(exc)) from exc
    if item.get("kind") != "codeMode":
        raise CodeModeError(f"{ref} is not a codeMode item")
    return item
