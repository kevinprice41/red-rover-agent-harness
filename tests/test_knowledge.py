def test_fixture_query_registry_lists_components(harness):
    result = harness.knowledge.call("query_registry", {"scope": {"namespace": "product-a"}, "generation": 42, "kind": "component"})
    assert result["entries"]
    assert result["entries"][0]["harnessId"] == "CMP-01"


def test_registry_query_tool_reads_graph_fixture(harness):
    result = harness.tools.invoke(
        "registry.query@1",
        {"scope": {"namespace": "product-b"}, "generation": 7, "kind": "skill"},
    )
    assert any(item["harnessId"] == "query-registry" for item in result["entries"])


def test_ontology_read_returns_product_extension(harness):
    result = harness.tools.invoke("ontology.read@1", {"scope": {"namespace": "product-a"}, "generation": 42})
    assert result["tool"] == "ontology.read"
    assert result["immutable"] == ["foundation"]
    assert any(item["name"] == "RecordOwner" for item in result["concepts"])
    assert result["productOntology"]["objects"]["concepts"]["RecordOwner"] == 1
    owned = next(item for item in result["predicates"] if item["name"] == "ownedBy")
    assert owned["cites"]["range"][0]["ontologyVersion"] == 1


def test_ontology_propose_refuses_foundation(harness):
    result = harness.tools.invoke(
        "ontology.propose@1",
        {
            "scope": {"namespace": "product-a"},
            "key": "documentation/foundation/2026.12/ontology/types.yaml",
            "raw": "classes: {}",
        },
    )
    assert result["accepted"] is False
    assert "immutable" in result["reason"].lower()
