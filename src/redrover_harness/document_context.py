"""Read selected stage documents and only the supporting sources needed by the agent."""

from __future__ import annotations

import json
from typing import Any

import yaml

from redrover_harness.scope import gateway_arguments, namespace_of


class DocumentContext:
    def __init__(self, contract, tools, run, prior):
        self.contract = contract
        self.tools = tools
        self.run = run
        self.namespace = namespace_of(run["scope"])
        self.rows = {row["id"]: row for row in prior.get("stage", {}).get("documents", [])}
        self.required = [key for key, row in self.rows.items() if row.get("type") == contract["requiredType"]]
        self.sources: dict[str, str] = {}
        self.available = {
            key for key, row in self.rows.items() if row.get("collection") in contract["relatedCollections"]
        }

    def select(self):
        payload = self.run.get("input") or {}
        field = self.contract["selectionInput"]
        answers = payload.get("answers") or {}
        explicit = payload.get(field) or answers.get(field)
        if not explicit:
            attached = payload.get("hubIds") or []
            explicit = [key for key in attached if isinstance(key, str) and self.qualify(key) in self.required]
        if not explicit and answers.get("answer"):
            possible = str(answers["answer"]).strip().split()
            if possible and all(self.qualify(item) in self.required for item in possible):
                explicit = possible
        if isinstance(explicit, str):
            explicit = explicit.replace(",", " ").split()
        if explicit:
            if not isinstance(explicit, list) or not all(isinstance(item, str) for item in explicit):
                raise ValueError(f"{field} must contain document IDs")
            selected = [self.qualify(item) for item in explicit]
            if any(item not in self.required for item in selected):
                raise ValueError("Selected requirement is unavailable in the pinned product generation")
        elif payload.get("standaloneBrief") is True:
            selected = []
        elif len(self.required) == 1:
            selected = self.required
        else:
            return False
        for key in selected:
            self.read(key)
            envelope = self.sources[key].split("---", 2)
            meta = yaml.safe_load(envelope[1]) if len(envelope) == 3 else {}
            for predicate in self.contract["linkPredicates"]:
                links = (meta or {}).get(predicate) or []
                for target in links if isinstance(links, list) else [links]:
                    linked = self.qualify(str(target))
                    if self.rows.get(linked, {}).get("collection") in self.contract["linkedCollections"]:
                        self.available.add(linked)
        for key, row in self.rows.items():
            if row.get("type") in self.contract["automaticTypes"]:
                self.read(key)
        return True

    def qualify(self, key):
        return key if key.startswith("doc:") else f"doc:product:{self.namespace}:{key}"

    def read(self, key):
        if key in self.sources:
            return
        args = gateway_arguments(self.run["scope"])
        args.update(productId=self.namespace, generation=self.run["generation"], hubId=key, includeBody=True)
        response = self.tools.invoke("get_document@1", args, self.run.get("token"))
        found = (response.get("record") or response).get("id")
        body = response.get("body") or response.get("markdown")
        if found != key or not isinstance(body, str) or not body.strip():
            raise ValueError(f"Document body unavailable for {key}")
        self.sources[key] = body

    def complete(self, complete_json, prompt: dict[str, Any]):
        for _ in range(len(self.available) + 1):
            prompt["readDocuments"] = self.sources
            prompt["availableReads"] = [
                self.rows[key] for key in sorted(self.available - self.sources.keys())
            ]
            parsed = complete_json(json.dumps(prompt, default=str))
            requests = parsed.get("readDocuments")
            if requests is None:
                return parsed
            if not isinstance(requests, list) or not requests or not parsed.get("question"):
                raise ValueError("Document requests require IDs and a design question")
            if any(not isinstance(key, str) or key not in self.available or key in self.sources for key in requests):
                raise ValueError("Document request is outside the available pinned sources")
            for key in requests:
                self.read(key)
        raise ValueError("Document request limit exceeded")
