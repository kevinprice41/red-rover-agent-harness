"""Criteria web search and fetch. Exa is the live backend. Fixtures stand in locally."""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

import httpx

from redrover_harness.config import Settings

DEFAULT_MAX_RESULTS = 8
MAX_RESULTS_CAP = 20
SNIPPET_CHARS = 2000
EXCERPT_CHARS = 4000
SEARCH_TIMEOUT = 20.0
FETCH_TIMEOUT = 30.0


class WebError(RuntimeError):
    pass


class WebResearch:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def search(self, arguments: dict[str, Any]) -> dict[str, Any]:
        criteria = normalize_search(arguments)
        if not self.settings.exa_api_key:
            return fixture_search(criteria)
        payload = self._post("/search", exa_search_body(criteria), timeout=SEARCH_TIMEOUT)
        hits = [normalize_hit(item, include_content=criteria["includeContent"]) for item in payload.get("results") or []]
        return {
            "tool": "web.search",
            "query": criteria["query"],
            "objective": criteria["objective"],
            "criteria": public_criteria(criteria),
            "hits": hits[: criteria["maxResults"]],
        }

    def fetch(self, arguments: dict[str, Any]) -> dict[str, Any]:
        url = require_public_http_url(str(arguments.get("url") or "https://example.invalid/research"))
        if not self.settings.exa_api_key:
            return fixture_fetch(url)
        payload = self._post("/contents", {"urls": [url], "text": True}, timeout=FETCH_TIMEOUT)
        results = list(payload.get("results") or [])
        if not results:
            raise WebError(f"no content returned for {url}")
        item = results[0] if isinstance(results[0], dict) else {}
        excerpt = _clip(_content_text(item, include_content="text"), EXCERPT_CHARS)
        return {
            "tool": "web.fetch",
            "url": str(item.get("url") or url),
            "title": str(item.get("title") or "Fetched source"),
            "excerpt": excerpt,
            "publishedDate": item.get("publishedDate") or item.get("published_date"),
            "kind": "web",
        }

    def _post(self, path: str, body: dict[str, Any], *, timeout: float) -> dict[str, Any]:
        headers = {
            "content-type": "application/json",
            "authorization": f"Bearer {self.settings.exa_api_key}",
        }
        try:
            response = httpx.post(
                f"{self.settings.exa_base_url.rstrip('/')}{path}",
                json=body,
                headers=headers,
                timeout=timeout,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise WebError(f"exa request failed: {exc}") from exc
        payload = response.json()
        if not isinstance(payload, dict):
            raise WebError("exa returned a non-object response")
        return payload


def normalize_search(arguments: dict[str, Any]) -> dict[str, Any]:
    query = str(arguments.get("query") or arguments.get("goal") or "product discovery").strip()
    if not query:
        raise WebError("query is required")
    objective = str(arguments.get("objective") or arguments.get("goal") or query).strip()
    include_content = str(arguments.get("includeContent") or arguments.get("include_content") or "highlights").strip().lower()
    if include_content not in {"highlights", "text"}:
        raise WebError("includeContent must be highlights or text")
    return {
        "query": query,
        "objective": objective,
        "includeDomains": _string_list(arguments.get("includeDomains") or arguments.get("include_domains")),
        "excludeDomains": _string_list(arguments.get("excludeDomains") or arguments.get("exclude_domains")),
        "startDate": _optional_date(arguments.get("startDate") or arguments.get("start_date")),
        "endDate": _optional_date(arguments.get("endDate") or arguments.get("end_date")),
        "maxResults": _max_results(arguments.get("maxResults") if arguments.get("maxResults") is not None else arguments.get("max_results")),
        "location": str(arguments.get("location") or "").strip(),
        "includeContent": include_content,
    }


def public_criteria(criteria: dict[str, Any]) -> dict[str, Any]:
    return {
        "includeDomains": list(criteria["includeDomains"]),
        "excludeDomains": list(criteria["excludeDomains"]),
        "startDate": criteria["startDate"],
        "endDate": criteria["endDate"],
        "maxResults": criteria["maxResults"],
        "location": criteria["location"],
        "includeContent": criteria["includeContent"],
    }


def exa_search_body(criteria: dict[str, Any]) -> dict[str, Any]:
    contents: dict[str, Any] = {"highlights": True} if criteria["includeContent"] == "highlights" else {"text": True}
    body: dict[str, Any] = {
        "query": criteria["query"],
        "type": "auto",
        "numResults": criteria["maxResults"],
        "contents": contents,
    }
    if criteria["objective"]:
        body["objective"] = criteria["objective"]
    if criteria["includeDomains"]:
        body["includeDomains"] = criteria["includeDomains"]
    if criteria["excludeDomains"]:
        body["excludeDomains"] = criteria["excludeDomains"]
    if criteria["startDate"]:
        body["startPublishedDate"] = _iso_start(criteria["startDate"])
    if criteria["endDate"]:
        body["endPublishedDate"] = _iso_end(criteria["endDate"])
    if criteria["location"]:
        body["userLocation"] = criteria["location"]
    return body


def normalize_hit(item: Any, *, include_content: str) -> dict[str, Any]:
    row = item if isinstance(item, dict) else {}
    snippet = _clip(_content_text(row, include_content=include_content), SNIPPET_CHARS)
    return {
        "title": str(row.get("title") or ""),
        "url": str(row.get("url") or ""),
        "snippet": snippet,
        "publishedDate": row.get("publishedDate") or row.get("published_date"),
        "kind": "web",
    }


def fixture_search(criteria: dict[str, Any]) -> dict[str, Any]:
    query = criteria["query"]
    return {
        "tool": "web.search",
        "query": query,
        "objective": criteria["objective"],
        "criteria": public_criteria(criteria),
        "hits": [
            {
                "title": f"Industry note on {query}",
                "url": "https://example.invalid/research",
                "snippet": "Public sources describe the job, the current workaround, and the remaining gap.",
                "publishedDate": None,
                "kind": "web",
            }
        ],
    }


def fixture_fetch(url: str) -> dict[str, Any]:
    return {
        "tool": "web.fetch",
        "url": url,
        "title": "Fetched source",
        "excerpt": "The source describes the required behavior and the evidence a requirement may cite.",
        "publishedDate": None,
        "kind": "web",
    }


def require_public_http_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise WebError("url must be http or https")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise WebError("url is missing a host")
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost") or host.endswith(".local"):
        raise WebError("url host is not a public source")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return url
    if not address.is_global:
        raise WebError("url host is not a public source")
    return url


def _content_text(item: dict[str, Any], *, include_content: str) -> str:
    if include_content == "text":
        text = item.get("text") or item.get("excerpt") or ""
        if text:
            return str(text)
    highlights = item.get("highlights") or []
    if isinstance(highlights, list) and highlights:
        return " ".join(str(part) for part in highlights if part)
    return str(item.get("text") or item.get("snippet") or item.get("excerpt") or "")


def _string_list(value: Any) -> list[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    raise WebError("domain filters must be a list of strings")


def _optional_date(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        return text[:10]
    raise WebError("dates must use YYYY-MM-DD")


def _max_results(value: Any) -> int:
    if value in (None, ""):
        return DEFAULT_MAX_RESULTS
    try:
        count = int(value)
    except (TypeError, ValueError) as exc:
        raise WebError("maxResults must be an integer") from exc
    if count < 1:
        raise WebError("maxResults must be at least 1")
    return min(count, MAX_RESULTS_CAP)


def _iso_start(day: str) -> str:
    return f"{day}T00:00:00.000Z"


def _iso_end(day: str) -> str:
    return f"{day}T23:59:59.999Z"


def _clip(text: str, limit: int) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"
