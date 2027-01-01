from redrover_harness.auth import Caller
from redrover_harness.config import Settings
from redrover_harness.tools import ToolError
from redrover_harness.web import WebError, WebResearch, exa_search_body, normalize_search, require_public_http_url


def test_fixture_search_without_exa_key(harness):
    result = harness.tools.invoke("web.search@1", {"query": "owner open path", "includeDomains": ["example.com"]})
    assert result["tool"] == "web.search"
    assert result["query"] == "owner open path"
    assert result["hits"][0]["url"] == "https://example.invalid/research"
    assert result["criteria"]["includeDomains"] == ["example.com"]


def test_fixture_fetch_without_exa_key(harness):
    result = harness.tools.invoke("web.fetch@1", {"url": "https://example.invalid/research"})
    assert result["tool"] == "web.fetch"
    assert result["kind"] == "web"
    assert result["excerpt"]


def test_criteria_map_onto_exa_search_body():
    criteria = normalize_search(
        {
            "query": "reservation hold expiry",
            "objective": "Find public notes on hold expiry",
            "includeDomains": ["docs.example.com"],
            "excludeDomains": ["spam.example"],
            "startDate": "2026-01-01",
            "endDate": "2026-12-31",
            "maxResults": 50,
            "location": "US",
            "includeContent": "highlights",
        }
    )
    body = exa_search_body(criteria)
    assert body["query"] == "reservation hold expiry"
    assert body["type"] == "auto"
    assert body["objective"] == "Find public notes on hold expiry"
    assert body["includeDomains"] == ["docs.example.com"]
    assert body["excludeDomains"] == ["spam.example"]
    assert body["startPublishedDate"] == "2026-01-01T00:00:00.000Z"
    assert body["endPublishedDate"] == "2026-12-31T23:59:59.999Z"
    assert body["numResults"] == 20
    assert body["userLocation"] == "US"
    assert body["contents"] == {"highlights": True}


def test_live_search_uses_exa(monkeypatch, tmp_path):
    captured: dict[str, object] = {}

    class Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {
                "results": [
                    {
                        "title": "Hold expiry",
                        "url": "https://docs.example.com/holds",
                        "highlights": ["A hold expires at the deadline."],
                        "publishedDate": "2026-03-01",
                    }
                ]
            }

    def fake_post(url, json, headers, timeout):
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return Response()

    monkeypatch.setattr("redrover_harness.web.httpx.post", fake_post)
    settings = Settings(EXA_API_KEY="test-key", REGISTRY_DIR=tmp_path)
    result = WebResearch(settings).search(
        {
            "query": "hold expiry",
            "includeDomains": ["docs.example.com"],
            "startDate": "2026-01-01",
            "maxResults": 5,
        }
    )
    assert captured["url"] == "https://api.exa.ai/search"
    assert captured["json"]["includeDomains"] == ["docs.example.com"]
    assert captured["headers"]["authorization"] == "Bearer test-key"
    assert result["hits"][0]["url"] == "https://docs.example.com/holds"
    assert "deadline" in result["hits"][0]["snippet"]


def test_fetch_rejects_non_http_and_private_hosts(harness):
    for url in ("file:///etc/passwd", "javascript:alert(1)", "https://127.0.0.1/secret", "http://localhost/admin"):
        try:
            harness.tools.invoke("web.fetch@1", {"url": url})
            raise AssertionError(f"{url} should fail")
        except ToolError as exc:
            assert "url" in str(exc)


def test_require_public_http_url_accepts_https():
    assert require_public_http_url("https://docs.example.com/holds") == "https://docs.example.com/holds"
    try:
        require_public_http_url("ftp://docs.example.com/holds")
        raise AssertionError("ftp should fail")
    except WebError as exc:
        assert "http" in str(exc)


def test_registry_publishes_web_codemode(harness):
    item = harness.registry.resolve("research.web-compose@1.0.0")
    assert item["kind"] == "codeMode"
    assert item["apis"] == [{"library": "web@1.0.0", "contract": "web.openapi@1.0.0"}]
    library = harness.registry.resolve("web@1.0.0")
    names = {method["name"] for method in library["signatures"]["methods"]}
    assert names == {"search", "fetch"}
    discovery = harness.registry.resolve("factory.discovery@1.0.0")
    assert "research.web-compose@1.0.0" in discovery["codeMode"]
    aligned = harness.registry.align("factory.discovery@1")
    assert "web@1.0.0" in aligned["libraries"]
    assert "research.web-compose@1.0.0" in aligned["codeMode"]


def test_web_codemode_run_returns_sources(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "codeMode": "research.web-compose@1.0.0",
            "goal": "Find public sources on the owner open path",
            "generation": 42,
        },
    )
    assert run["status"] == "completed"
    sources = run["output"]["result"]["sources"]
    assert sources
    assert sources[0]["kind"] == "web"
    assert sources[0]["url"].startswith("https://")
    assert run["output"]["steps"]["code"]["codeMode"] == "research.web-compose@1.0.0"


def test_published_collect_web_sources_script(harness):
    result = harness.codemode.run_published(
        "collect_web_sources@1.0.0",
        {
            "scope": {"namespace": "product-a"},
            "namespace": "product-a",
            "input": {"query": "owner open path"},
            "token": None,
        },
    )
    assert result["result"]["sources"][0]["kind"] == "web"


def test_discovery_run_still_searches_the_web(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "goal": "discover requirements for the owner open path",
            "generation": 42,
        },
    )
    assert run["status"] == "waiting"
    resumed = harness.control.provide_input(
        caller,
        run["run_id"],
        {"answer": "The owner still cannot finish the open path.", "answers": {"answer": "The owner still cannot finish the open path."}},
    )
    assert resumed["status"] == "completed"
    assert resumed["plan"]["workflow"] == "factory.discovery@1"
    assert resumed["output"]["steps"]["web"]["tool"] == "web.search"
    assert resumed["output"]["steps"]["web"]["hits"]
    written = resumed["output"]["steps"]["decide"]["written"]
    assert {item["collection"] for item in written} == {
        "clients", "industries", "policies", "organizations", "groups", "users", "roles", "permissions",
        "features", "objectives", "journeys", "interactions", "preferences", "outcomes", "discovery", "evidence", "requirements",
    }
