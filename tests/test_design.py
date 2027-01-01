import json
from types import SimpleNamespace

import pytest

from redrover_harness.auth import Caller


@pytest.mark.parametrize("component,accepted,wrong_type", [(False, True, False), (True, True, False), (True, False, False), (True, True, True)])
def test_requirement_first_design(harness, monkeypatch, component, accepted, wrong_type):
    prefix = "doc:product:product-a:"
    req, source, theme, card = [prefix + key for key in ("REQ-01", "SRC-01", "DS-01", "CMP-01")]
    rows = [(req, "requirements", "Requirement"), (source, "evidence", "SourceEvidence"),
            (theme, "design-system", "DesignSystem"), (card, "components", "Component")]
    bodies = {req: "---\nderivedFrom: [SRC-01]\n---\n## acceptance\nRestore the saved step for its owner.",
              source: "Users return to the saved step.", theme: "color.action.primary", card: "Existing card contract"}
    reads, writes = [], []
    original = harness.tools.invoke

    def invoke(capability, args, authorization=None):
        if capability == "query_stage@1":
            return {"documents": [{"id": key, "type": kind, "collection": collection} for key, collection, kind in rows]}
        if capability == "get_document@1":
            assert args["generation"] == 42 and args["productId"] == "product-a" and args["includeBody"]
            key = args["hubId"]
            reads.append(key)
            return {"record": {"id": key}, "body": bodies[key]}
        if capability == "document.propose@1":
            writes.append(args)
            return {"accepted": accepted, "reason": None if accepted else "rejected"}
        return original(capability, args, authorization)

    body = "## experience\nResume summary uses color.action.primary." if component else "## experience\nResume from the existing card."

    def complete_json(**kwargs):
        prompt = json.loads(kwargs["user"])
        assert req in prompt["readDocuments"] and theme in prompt["readDocuments"]
        needed = source if component else card
        if needed not in prompt["readDocuments"]:
            return {"question": "What should be preserved?", "readDocuments": [needed]}
        return {"documents": [{"collection": "components" if component else "product-design", "name": "Resume",
                               "body": body, "links": {"references": ["REQ-01"]} if component else {"specifies": ["REQ-01"], "uses": ["CMP-01"]}}]}

    monkeypatch.setattr(harness.tools, "invoke", invoke)
    monkeypatch.setattr(harness.worker, "models", SimpleNamespace(configured=True, complete_json=complete_json))
    caller = Caller(subject="designer", environment_id="local", scopes=frozenset({"product-a"}))
    inputs = {"requirementIds": ["REQ-01"]}
    if wrong_type:
        inputs["documentTypes"] = ["DesignFlow"]
    run = harness.control.start_run(caller, {"scope": {"namespace": "product-a"}, "generation": 42,
                                             "workflow": "factory.design@2", "goal": "Design the resume experience",
                                             "input": inputs})
    if wrong_type:
        assert run["status"] == "failed" and "documentTypes" in str(run.get("error") or "")
        assert not writes
        return
    assert run["status"] == "completed", run.get("error")
    assert reads == [req, theme, source if component else card]
    assert len(writes) == 1 and writes[0]["raw"].endswith(body + "\n")
    assert writes[0]["key"].startswith("documentation/products/product-a/")
    output = run["output"]
    assert len(output["documents"]) == int(accepted)
    assert output["steps"]["decide"]["written"][0]["accepted"] is accepted
    assert output["citations"] == reads
