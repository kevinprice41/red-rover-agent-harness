"""Knowledge reads. The gateway is the cluster path. Local fixtures stand in."""

from __future__ import annotations

from typing import Any

import httpx

from redrover_harness.auth import allowed, allowed_collections, collection_labels, current_access
from redrover_harness.config import Settings
from redrover_harness.scope import gateway_arguments, namespace_of, normalize_scope


class GatewayError(RuntimeError):
    def __init__(self, tool: str, status: int, detail: str) -> None:
        super().__init__(f"{tool} failed: {status} {detail}")
        self.status = status


FIXTURES: dict[str, dict[str, Any]] = {
    "product-a": {
        "generation": 42,
        "projectionVersion": 42,
        "coverage": {
            "unmetRequirements": [],
            "citations": ["doc:product:product-a:FLOW-01", "doc:product:product-a:REQ-01"],
        },
        "validation": {"derived": "ready", "findings": []},
        "ontology": {
            "schemaVersion": "1.0",
            "concepts": {"RecordOwner": {"definition": "The caller who owns a product record", "stage": "discovery", "ontologyVersion": 1}},
            "classes": {
                "OwnedRequirement": {
                    "subclassOf": "Requirement",
                    "stage": "discovery",
                    "ontologyVersion": 1,
                    "cites": {"subclassOf": {"id": "Requirement", "ontologyVersion": 1, "layer": "foundation"}},
                }
            },
            "predicates": {
                "ownedBy": {
                    "domain": "Requirement",
                    "range": "RecordOwner",
                    "stage": "discovery",
                    "ontologyVersion": 1,
                    "cites": {
                        "domain": [{"id": "Requirement", "ontologyVersion": 1, "layer": "foundation"}],
                        "range": [{"id": "RecordOwner", "ontologyVersion": 1, "layer": "product"}],
                    },
                },
            },
            "shapes": {},
        },
        "ontologyObjects": {
            "concepts": {"RecordOwner": 1},
            "classes": {"OwnedRequirement": 1},
            "predicates": {"ownedBy": 1},
            "shapes": {},
        },
        "documents": {
            "doc:product:product-a:FLOW-01": {
                "id": "doc:product:product-a:FLOW-01",
                "name": "Open the record from the list",
                "markdown": "The owner continues from the record list.",
                "collection": "product-design",
            },
            "doc:product:product-a:REQ-01": {
                "id": "doc:product:product-a:REQ-01",
                "name": "Record the required behavior",
                "markdown": "Owners lose the saved state when they return.",
                "collection": "requirements",
            },
            "doc:product:product-a:ADR-01": {
                "id": "doc:product:product-a:ADR-01",
                "name": "Keep writes on the product prefix",
                "markdown": "Architecture decisions stay on the product prefix.",
                "collection": "architecture",
            },
            "doc:foundation:2026.12:ADR-OWNERSHIP": {
                "id": "doc:foundation:2026.12:ADR-OWNERSHIP",
                "name": "Owner-only record",
                "markdown": "A caller may open only a record they own.",
            },
        },
        "registry": [
            {
                "id": "doc:product:product-a:CMP-01",
                "kind": "component",
                "layer": "customer",
                "band": "solution",
                "type": "Component",
                "name": "Record card",
                "harnessId": "CMP-01",
            },
            {
                "id": "doc:foundation:2026.12:AGT-RESEARCH",
                "kind": "agent",
                "layer": "foundation",
                "band": "factory",
                "type": "Agent",
                "name": "Research agent",
                "harnessId": "research.agent",
            },
            {
                "id": "doc:foundation:2026.12:SKL-QUERY-REGISTRY",
                "kind": "skill",
                "layer": "foundation",
                "band": "factory",
                "type": "Skill",
                "name": "Query registry",
                "harnessId": "query-registry",
            },
            {
                "id": "doc:foundation:env-184:PLAT-EKS",
                "kind": "solution",
                "layer": "foundation",
                "band": "installed",
                "type": "Capability",
                "name": "Installed EKS",
                "harnessId": "PLAT-EKS",
            },
            {
                "id": "doc:foundation:env-184:TOL-BEDROCK-INVOKE",
                "kind": "tool",
                "layer": "foundation",
                "band": "installed",
                "type": "Tool",
                "name": "Invoke Bedrock",
                "harnessId": "bedrock.invoke",
            },
        ],
        "records": {
            "rec_01": {
                "id": "rec_01",
                "owner": "caller-01",
                "status": "saved",
                "step": "current",
                "productId": "product-a",
            }
        },
    },
    "product-b": {
        "generation": 7,
        "projectionVersion": 7,
        "coverage": {"unmetRequirements": ["doc:product:product-b:REQ-02"], "citations": ["doc:product:product-b:REQ-02"]},
        "validation": {"derived": "ready", "findings": []},
        "ontology": {
            "schemaVersion": "1.0",
            "concepts": {"CancelFlow": {"definition": "The product path that cancels from confirmation", "stage": "design", "ontologyVersion": 1}},
            "classes": {
                "CancelDesignFlow": {
                    "subclassOf": "DesignFlow",
                    "stage": "design",
                    "ontologyVersion": 1,
                    "cites": {"subclassOf": {"id": "DesignFlow", "ontologyVersion": 1, "layer": "foundation"}},
                }
            },
            "predicates": {},
            "shapes": {},
        },
        "ontologyObjects": {
            "concepts": {"CancelFlow": 1},
            "classes": {"CancelDesignFlow": 1},
            "predicates": {},
            "shapes": {},
        },
        "documents": {},
        "registry": [
            {
                "id": "doc:product:product-b:CMP-02",
                "kind": "component",
                "layer": "customer",
                "band": "solution",
                "type": "Component",
                "name": "Record card",
                "harnessId": "CMP-02",
            },
            {
                "id": "doc:product:product-b:AGT-02",
                "kind": "agent",
                "layer": "customer",
                "band": "solution",
                "type": "Agent",
                "name": "Product analyst",
                "harnessId": "product.analyst",
            },
            {
                "id": "doc:product:product-b:AGT-03",
                "kind": "agent",
                "layer": "customer",
                "band": "solution",
                "type": "Agent",
                "name": "Product composer",
                "harnessId": "product.composer",
            },
            {
                "id": "doc:foundation:2026.12:SKL-QUERY-REGISTRY",
                "kind": "skill",
                "layer": "foundation",
                "band": "factory",
                "type": "Skill",
                "name": "Query registry",
                "harnessId": "query-registry",
            },
            {
                "id": "doc:foundation:env-184:PLAT-EKS",
                "kind": "solution",
                "layer": "foundation",
                "band": "installed",
                "type": "Capability",
                "name": "Installed EKS",
                "harnessId": "PLAT-EKS",
            },
        ],
        "items": {
            "ITEM-01": {"id": "ITEM-01", "sku": "SKU-01", "productId": "product-b", "units": 0},
            "ITEM-02": {"id": "ITEM-02", "sku": "SKU-02", "productId": "product-b", "units": 4},
        },
        "variants": {"SKU-01": {"sku": "SKU-01", "productId": "product-b", "itemId": "ITEM-01"}},
    },
}


class Knowledge:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def current_generation(self, scope: dict[str, Any] | str, authorization: str | None = None) -> int:
        closed = normalize_scope(scope if isinstance(scope, dict) else {"namespace": scope})
        namespace = namespace_of(closed)
        if self.settings.gateway_url:
            payload = self._tool("coverage", self._gateway_payload("coverage", gateway_arguments(closed)), authorization)
            return int(payload.get("projectionVersion") or payload.get("generation") or 0)
        fixture = FIXTURES.get(namespace) or {}
        return int(fixture.get("generation") or 1)

    def call(self, tool: str, arguments: dict[str, Any], authorization: str | None = None) -> dict[str, Any]:
        prepared = self._filter_request(tool, self._prepare(arguments))
        if self.settings.gateway_url:
            payload = self._tool(tool, self._gateway_payload(tool, prepared), authorization)
            return self._filter_documents(tool, prepared, payload)
        return self._filter_documents(tool, prepared, self._fixture(tool, prepared))

    def _prepare(self, arguments: dict[str, Any]) -> dict[str, Any]:
        payload = dict(arguments)
        scope = payload.get("scope")
        if isinstance(scope, dict):
            payload = {**gateway_arguments(scope, payload), **payload}
            payload["productId"] = payload.get("productId") or namespace_of(scope)
        elif payload.get("namespace") and not payload.get("productId"):
            payload["productId"] = payload.get("namespace")
        return payload

    def _gateway_payload(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        payload = dict(arguments)
        scope = payload.get("scope")
        if isinstance(scope, dict):
            payload["productId"] = payload.get("productId") or namespace_of(scope)
            if scope.get("generation") is not None and payload.get("generation") is None:
                payload["generation"] = scope.get("generation")
            if tool in {"query_registry", "get_registry_entry"}:
                payload["scope"] = scope.get("band") or ("product" if payload.get("productId") else "foundation")
            else:
                payload.pop("scope", None)
        return payload

    def _tool(self, tool: str, arguments: dict[str, Any], authorization: str | None) -> dict[str, Any]:
        headers = {"content-type": "application/json"}
        if authorization:
            headers["authorization"] = authorization if authorization.lower().startswith("bearer ") else f"Bearer {authorization}"
        response = httpx.post(
            f"{self.settings.gateway_url.rstrip('/')}/v1/tools/{tool}",
            json=arguments,
            headers=headers,
            timeout=10.0,
        )
        if response.is_error:
            detail = response.text.strip() or response.reason_phrase
            raise GatewayError(tool, response.status_code, detail)
        return response.json()

    def _fixture(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        product_id = str(arguments.get("productId") or "")
        if tool in {"query_registry", "get_registry_entry"} and not product_id:
            fixture = {"generation": 0}
        else:
            fixture = FIXTURES.get(product_id)
            if not fixture:
                if not product_id:
                    fixture = {
                        "generation": int(arguments.get("generation") or 1),
                        "coverage": {"citations": [], "unmetRequirements": []},
                        "validation": {"derived": "ready", "findings": []},
                        "documents": {},
                        "registry": [],
                    }
                else:
                    raise KeyError(product_id)
        generation = int(arguments.get("generation") or fixture["generation"])
        if product_id and generation > int(fixture["generation"]):
            raise ValueError(f"generation {generation} is invisible")
        base = {"productId": product_id, "generation": generation, "projectionVersion": generation, "source": "fixture"}
        if tool == "get_ontology":
            extension = fixture.get("ontology") or {"schemaVersion": "1.0", "concepts": {}, "classes": {}, "predicates": {}, "shapes": {}}
            objects = fixture.get("ontologyObjects") or {"concepts": {}, "classes": {}, "predicates": {}, "shapes": {}}
            return {
                **base,
                "factoryRelease": "2026.12",
                "ontologyVersion": "1",
                "foundation": {"classes": ["Requirement", "DesignFlow", "Specification"], "predicates": ["specifies", "realizes"]},
                "foundationObjectPins": {
                    "classes": {"Requirement": 1, "DesignFlow": 1, "Specification": 1},
                    "predicates": {"specifies": 1, "realizes": 1},
                    "concepts": {},
                    "shapes": {},
                },
                "productOntology": {"objects": objects, "key": f"documentation/products/{product_id}/ontology/manifest.yaml"},
                "extension": extension,
                "concepts": [{"name": name, "layer": "product", **spec} for name, spec in (extension.get("concepts") or {}).items()],
                "classes": [
                    {"name": "Requirement", "layer": "foundation", "ontologyVersion": 1},
                    {"name": "DesignFlow", "layer": "foundation", "ontologyVersion": 1},
                    *[
                        {"name": name, "layer": "product", **spec}
                        for name, spec in (extension.get("classes") or {}).items()
                    ],
                ],
                "predicates": [
                    {"name": "specifies", "layer": "foundation", "ontologyVersion": 1, "domain": ["DesignFlow"], "range": ["Requirement"]},
                    *[
                        {"name": name, "layer": "product", **spec}
                        for name, spec in (extension.get("predicates") or {}).items()
                    ],
                ],
                "writable": ["concepts", "classes", "predicates", "shapes"],
                "immutable": ["foundation"],
            }
        if tool == "coverage":
            return {**base, **fixture["coverage"]}
        if tool == "get_validation":
            return {**base, **fixture["validation"]}
        if tool in {"get_context", "get_document"}:
            hub_id = str(arguments.get("hubId") or arguments.get("id") or "")
            documents = fixture.get("documents") or {}
            document = documents.get(hub_id)
            if not document and hub_id:
                document = next((item for key, item in documents.items() if key.endswith(f":{hub_id}")), None)
            if not document:
                return {**base, "id": hub_id, "markdown": "", "name": hub_id}
            return {**base, **document}
        if tool == "get_neighborhood":
            return {**base, "edges": []}
        if tool == "analyze_impact":
            hub_id = str(arguments.get("hubId") or arguments.get("id") or "")
            return {**base, "id": hub_id, "affected": [{"id": hub_id}] if hub_id else [], "byView": {}, "edges": []}
        if tool == "get_provenance":
            hub_id = str(arguments.get("hubId") or arguments.get("id") or "")
            return {**base, "id": hub_id, "anchor": {}, "ontology": {}, "findings": [], "evidence": []}
        if tool == "traverse":
            predicate = str(arguments.get("predicate") or "dependsOn")
            start = str(arguments.get("id") or arguments.get("hubId") or arguments.get("start") or "")
            return {**base, "predicate": predicate, "start": start, "ids": [start] if start else [], "edges": []}
        if tool == "search":
            query = str(arguments.get("query") or arguments.get("q") or "").lower()
            hits = []
            for hub_id, document in (fixture.get("documents") or {}).items():
                hay = f"{hub_id} {document.get('name') or ''} {document.get('markdown') or ''}".lower()
                if not query or query in hay:
                    hits.append({"id": hub_id, "snippet": str(document.get("markdown") or "")[:240]})
            return {**base, "hits": hits, "stage": arguments.get("stage")}
        if tool == "query_stage":
            collections = arguments.get("collections") or (arguments.get("scope") or {}).get("collections", {}).get("read") or []
            documents = [
                {"id": hub_id, "name": document.get("name"), "collection": hub_id.split(":")[-1]}
                for hub_id, document in (fixture.get("documents") or {}).items()
            ]
            return {**base, "collections": collections, "documents": documents}
        if tool == "query_registry":
            raw_scope = arguments.get("scope")
            product_id = str(arguments.get("productId") or "")
            if isinstance(raw_scope, dict):
                product_id = product_id or str(raw_scope.get("namespace") or "")
                scope = str(raw_scope.get("band") or ("product" if product_id else "foundation"))
            else:
                scope = str(raw_scope or ("product" if product_id else "foundation"))
            if scope in {"customer", "solution", "product"} and not product_id:
                raise ValueError("customer registry scope requires a namespace")
            if product_id:
                fixture = FIXTURES.get(product_id)
                if not fixture:
                    raise KeyError(product_id)
                entries = list(fixture.get("registry") or [])
                generation = int(arguments.get("generation") or fixture["generation"])
            else:
                entries = []
                seen = set()
                generation = int(arguments.get("generation") or 0)
                for item_fixture in FIXTURES.values():
                    for item in item_fixture.get("registry") or []:
                        if item.get("layer") != "foundation" or item["id"] in seen:
                            continue
                        seen.add(item["id"])
                        entries.append(item)
            kind = arguments.get("kind")
            query = str(arguments.get("query") or arguments.get("q") or "").lower()
            layer = arguments.get("layer") or ("foundation" if not product_id or scope in {"platform", "foundation"} else None)
            if layer == "platform":
                layer = "foundation"
            band = arguments.get("band") or (scope if scope in {"factory", "installed", "solution"} else None)
            if scope == "customer":
                layer = "customer"
            if kind:
                entries = [item for item in entries if item.get("kind") == kind]
            if layer:
                entries = [item for item in entries if item.get("layer") == layer]
            if band:
                entries = [item for item in entries if item.get("band") == band]
            tags = {}
            if isinstance(arguments.get("scope"), dict):
                tags = dict((arguments.get("scope") or {}).get("tags") or {})
            stage = arguments.get("stage") or tags.get("stage")
            if stage:
                entries = [item for item in entries if not item.get("stage") or item.get("stage") == stage]
            kinds = arguments.get("kinds") or ((arguments.get("scope") or {}).get("kinds") if isinstance(arguments.get("scope"), dict) else None)
            if kinds:
                entries = [item for item in entries if item.get("kind") in set(kinds)]
            if query:
                entries = [
                    item
                    for item in entries
                    if query in " ".join(str(item.get(key) or "") for key in ("id", "name", "harnessId", "kind")).lower()
                ]
            return {
                "productId": product_id or None,
                "generation": generation,
                "projectionVersion": generation,
                "source": "fixture",
                "scope": scope,
                "kind": kind,
                "stage": stage,
                "entries": entries,
            }
        if tool == "get_registry_entry":
            hub = str(arguments.get("id") or arguments.get("hubId") or "")
            product_id = str(arguments.get("productId") or "")
            pools = [FIXTURES[product_id]] if product_id and product_id in FIXTURES else list(FIXTURES.values())
            for item_fixture in pools:
                for item in item_fixture.get("registry") or []:
                    if item["id"] == hub or item["id"].endswith(f":{hub}") or item.get("harnessId") == hub:
                        if item.get("layer") == "customer" and not product_id:
                            continue
                        if item.get("layer") == "customer" and product_id and f":{product_id}:" not in item["id"]:
                            continue
                        generation = int(arguments.get("generation") or item_fixture.get("generation") or 0)
                        return {
                            "productId": product_id or None,
                            "generation": generation,
                            "projectionVersion": generation,
                            "source": "fixture",
                            **item,
                            "record": item,
                            "edges": [],
                        }
            raise KeyError(hub)
        raise ValueError(f"unsupported knowledge tool {tool}")

    def _filter_request(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        access = current_access()
        if access is None or access.unrestricted:
            return arguments
        payload = dict(arguments)
        scope = payload.get("scope") if isinstance(payload.get("scope"), dict) else {}
        namespace = str(payload.get("productId") or namespace_of(scope))
        if tool == "query_stage":
            collections = list(payload.get("collections") or [])
            payload["collections"] = allowed_collections(namespace, collections, access)
        return payload

    def _filter_documents(self, tool: str, arguments: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        access = current_access()
        if access is None or access.unrestricted or not isinstance(payload, dict):
            return payload
        namespace = str(arguments.get("productId") or payload.get("productId") or "")
        if tool == "query_stage":
            documents = []
            for item in payload.get("documents") or []:
                collection = str(item.get("collection") or "")
                if collection and not allowed(access, "read", collection_labels(namespace, collection)):
                    continue
                if not collection and not self._document_allowed(access, str(item.get("id") or ""), namespace):
                    continue
                documents.append(item)
            kept = allowed_collections(namespace, list(payload.get("collections") or []), access)
            return {**payload, "documents": documents, "collections": kept}
        if tool in {"search"}:
            hits = [
                item
                for item in payload.get("hits") or []
                if self._document_allowed(access, str(item.get("id") or ""), namespace)
            ]
            return {**payload, "hits": hits}
        if tool in {"get_document", "get_context"}:
            hub_id = str(payload.get("id") or arguments.get("hubId") or arguments.get("id") or "")
            collection = str(payload.get("collection") or arguments.get("collection") or "")
            if collection and not allowed(access, "read", collection_labels(namespace, collection)):
                return {**payload, "id": hub_id, "markdown": "", "body": "", "name": hub_id}
            if hub_id and not self._document_allowed(access, hub_id, namespace, collection):
                return {**payload, "id": hub_id, "markdown": "", "body": "", "name": hub_id}
        return payload

    def _document_allowed(self, access, hub_id: str, namespace: str, collection: str = "") -> bool:
        if collection:
            return allowed(access, "read", collection_labels(namespace, collection))
        if hub_id.startswith("doc:foundation:"):
            return allowed(access, "read", ["rr:foundation", "rr:foundation:hub", "rr:class:internal"])
        product = namespace
        parts = hub_id.split(":")
        if len(parts) >= 3 and parts[0] == "doc" and parts[1] == "product":
            product = parts[2]
        if product:
            inferred = collection or _collection_from_hub(hub_id)
            return allowed(access, "read", collection_labels(product, inferred or "document"))
        return True


def _collection_from_hub(hub_id: str) -> str:
    local = hub_id.split(":")[-1]
    prefix = local.split("-")[0]
    return {
        "REQ": "requirements",
        "ADR": "architecture",
        "FLOW": "product-design",
        "SRC": "evidence",
        "SPEC": "specifications",
        "CMP": "components",
    }.get(prefix, "")
