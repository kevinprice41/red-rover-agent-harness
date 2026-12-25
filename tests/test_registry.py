from redrover_harness.registry import RegistryError


def test_resolve_requires_version(harness):
    try:
        harness.registry.resolve("record.read")
        raise AssertionError("unpinned name should fail")
    except RegistryError as exc:
        assert "missing a version" in str(exc)


def test_align_product_workflow(harness):
    aligned = harness.registry.align("product.review@1")
    assert aligned["workflow"]["id"] == "product.review"
    assert "record.read@1.0.0" in aligned["tools"]
    skills = [f"{item['id']}@{item['version']}" for item in aligned["skills"]]
    assert skills.index("cite-generation@1") < skills.index("owner-only-record@1")


def test_product_scope_hides_foreign_tools(harness):
    product_a = {item["id"] for item in harness.registry.list({"namespace": "product-a"})}
    assert "record.read" in product_a
    assert "item.read" not in product_a


def test_factory_stage_agents_are_published(harness):
    discovery = harness.registry.resolve("factory.discovery@1.0.0")
    design = harness.registry.resolve("factory.design@1.0.0")
    architecture = harness.registry.resolve("factory.architecture@1.0.0")
    assert discovery["stage"] == "discovery"
    assert "web.search@1" in discovery["tools"]
    assert "code.evaluate@1" in discovery["tools"]
    assert "discovery.interview@1" in discovery["tools"]
    assert "ontology.read@1" in discovery["tools"]
    assert "ontology.propose@1" in discovery["tools"]
    assert "ontology.read@1" in design["tools"]
    assert "ontology.propose@1" in architecture["tools"]
    assert design["collections"]["write"] == ["product-design", "components"]
    assert "decisions" in architecture["foundation"]
    aligned = harness.registry.align("factory.discovery@1.0.0")
    assert "web.search@1" in aligned["tools"]
    skills = [f"{item['id']}@{item['version']}" for item in aligned["skills"]]
    assert "write-requirements@1" in skills
    assert "understand-world@1" in skills
    assert "write-world@1" in skills
    assert "understand-ontology@1" in skills
    assert "extend-ontology@1" in skills
    assert "clients" in discovery["collections"]["write"]
    assert "policies" in discovery["collections"]["read"]
    assert "ontology.read@1" in aligned["tools"]
    dialed = harness.registry.dial({"namespace": "product-a", "tags": {"stage": "design"}, "refs": ["factory.design@1"]})
    assert dialed["scope"]["tags"]["stage"] == "design"
    assert "product-design" in (dialed["collections"]["write"] or harness.registry.resolve("factory.design@1.0.0")["collections"]["write"])
    visible = {item["id"] for item in harness.registry.list({"tags": {"stage": "discovery"}})}
    assert "factory.discovery" in visible
    assert "factory.design" not in visible
    assert "web.search" in visible


def test_query_registry_skill_is_published(harness):
    skill = harness.registry.resolve("query-registry@1")
    assert skill["kind"] == "skill"
    assert "registry.query" in skill["description"] or "graph registry" in skill["text"]
    tool = harness.registry.resolve("registry.query@1")
    assert tool["kind"] == "tool"
    aligned = harness.registry.align("product.review@1")
    skills = [f"{item['id']}@{item['version']}" for item in aligned["skills"]]
    assert "ask-user@1" in skills
    assert "query-registry@1" in skills
    assert "registry.query@1" in aligned["tools"]
