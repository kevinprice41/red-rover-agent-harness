"""Application libraries a script may import. Tokens stay inside the client."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from redrover_harness.knowledge import FIXTURES
from redrover_harness.tools import Tools


class LibraryError(RuntimeError):
    pass


class Envelope(dict):
    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc


class Libraries:
    def __init__(self, tools: Tools) -> None:
        self.tools = tools

    def bind(self, import_names: list[str], *, product_id: str, authorization: str | None) -> dict[str, Any]:
        tree: dict[str, Any] = {}
        for import_name in import_names:
            client = self._client(import_name, product_id=product_id, authorization=authorization)
            root, _, leaf = import_name.partition(".")
            if not leaf:
                tree[root] = client
                continue
            branch = tree.setdefault(root, SimpleNamespace())
            setattr(branch, leaf, client)
        return tree

    def _client(self, import_name: str, *, product_id: str, authorization: str | None) -> Any:
        if import_name == "bff.product":
            return _BffProduct(product_id)
        if import_name == "domain.inventory":
            return _DomainInventory(self.tools, product_id, authorization)
        if import_name == "web":
            return _Web(self.tools)
        raise LibraryError(f"library {import_name} is not registered on this worker")


class _BffProduct:
    def __init__(self, product_id: str) -> None:
        self.product_id = product_id

    def get_page(self, product_id: str | None = None) -> dict[str, Any]:
        product = product_id or self.product_id
        fixture = FIXTURES.get(product) or {}
        item_ids = list((fixture.get("items") or {}).keys())
        return Envelope({"product_id": product, "productId": product, "item_ids": item_ids, "itemIds": item_ids})


class _DomainInventory:
    def __init__(self, tools: Tools, product_id: str, authorization: str | None) -> None:
        self.tools = tools
        self.product_id = product_id
        self.authorization = authorization

    def read(self, item_id: str) -> dict[str, Any]:
        payload = self.tools.invoke(
            "inventory.read@1.0.0",
            {"productId": self.product_id, "itemId": item_id},
            self.authorization,
        )
        entity = payload.get("entity") or {}
        return Envelope(
            {
                "item_id": entity.get("id") or item_id,
                "itemId": entity.get("id") or item_id,
                "units": int(entity.get("units") or 0),
            }
        )

    def read_many(self, item_ids: list[str] | None = None) -> list[dict[str, Any]]:
        return [self.read(item_id=item_id) for item_id in item_ids or []]


class _Web:
    def __init__(self, tools: Tools) -> None:
        self.tools = tools

    def search(
        self,
        query: str,
        objective: str | None = None,
        include_domains: list[str] | None = None,
        exclude_domains: list[str] | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        max_results: int | None = None,
        location: str | None = None,
        include_content: str | None = None,
    ) -> list[dict[str, Any]]:
        payload = self.tools.invoke(
            "web.search@1",
            {
                "query": query,
                "objective": objective,
                "includeDomains": include_domains,
                "excludeDomains": exclude_domains,
                "startDate": start_date,
                "endDate": end_date,
                "maxResults": max_results,
                "location": location,
                "includeContent": include_content,
            },
        )
        return [Envelope(hit) for hit in payload.get("hits") or []]

    def fetch(self, url: str) -> dict[str, Any]:
        payload = self.tools.invoke("web.fetch@1", {"url": url})
        return Envelope(
            {
                "url": payload.get("url") or url,
                "title": payload.get("title") or "",
                "excerpt": payload.get("excerpt") or "",
                "publishedDate": payload.get("publishedDate"),
                "published_date": payload.get("publishedDate"),
                "kind": payload.get("kind") or "web",
            }
        )
