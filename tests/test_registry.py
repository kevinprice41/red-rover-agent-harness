from redrover_harness.registry import RegistryError


def test_resolve_requires_version(harness):
    try:
        harness.registry.resolve("draft.read")
        raise AssertionError("unpinned name should fail")
    except RegistryError as exc:
        assert "missing a version" in str(exc)


def test_align_intake_workflow(harness):
    aligned = harness.registry.align("intake.recovery-review@1")
    assert aligned["workflow"]["id"] == "intake.recovery-review"
    assert "draft.read@1.0.0" in aligned["tools"]
    skills = [f"{item['id']}@{item['version']}" for item in aligned["skills"]]
    assert skills.index("cite-generation@1") < skills.index("owner-only-resume@1")


def test_product_scope_hides_foreign_tools(harness):
    intake = {item["id"] for item in harness.registry.list(product_id="intake-recovery")}
    assert "draft.read" in intake
    assert "offer.read" not in intake
