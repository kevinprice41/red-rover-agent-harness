from redrover_harness.auth import Caller
from redrover_harness.planner import PlanError


def test_assistant_turn_returns_selection(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "Say where caller-01 left off on product-a",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    assert run["status"] == "completed"
    assert run["output"]["selection"] == {"component": "CMP-01", "version": "1.0.0", "entityId": "rec_01"}
    assert "price" not in (run["output"]["selection"] or {})
    assert run["plan"]["citations"]
    assert "query-registry@1" in run["plan"]["skills"]
    assert run["output"]["steps"]["registry"]["entries"]


def test_discovery_goal_runs_factory_discovery(harness):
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
    assert run["plan"]["workflow"] == "factory.discovery@1"
    assert "requirements" in (run["plan"].get("collections") or {}).get("write", [])
    assert run["waiting"]["source"] == "agent"
    resumed = harness.control.provide_input(
        caller,
        run["run_id"],
        {"answer": "The owner still cannot finish the open path.", "answers": {"answer": "The owner still cannot finish the open path."}},
    )
    assert resumed["status"] == "completed"
    assert resumed["output"]["steps"]["web"]["tool"] == "web.search"
    assert resumed["output"]["steps"]["decide"]["answers"]["answer"] == "The owner still cannot finish the open path."
    assert resumed["output"]["steps"]["interview"]["answers"]["answer"] == "The owner still cannot finish the open path."
    written = resumed["output"]["steps"]["decide"]["written"]
    assert {item["collection"] for item in written} == {
        "clients", "industries", "policies", "organizations", "groups", "users", "roles", "permissions",
        "features", "objectives", "journeys", "interactions", "preferences", "outcomes", "discovery", "evidence", "requirements",
    }
    assert all(item["localId"] for item in written)


def test_design_and_architecture_write_stage_documents(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    design = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "factory.design@1",
            "goal": "design the owner open path",
            "generation": 42,
        },
    )
    assert design["status"] == "completed"
    assert {item["collection"] for item in design["output"]["steps"]["decide"]["written"]} == {
        "product-design",
        "components",
    }
    architecture = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "factory.architecture@1",
            "goal": "architect the owner open path",
            "generation": 42,
        },
    )
    assert architecture["status"] == "completed"
    assert {item["collection"] for item in architecture["output"]["steps"]["decide"]["written"]} == {
        "architecture",
        "specifications",
        "interfaces",
        "domain",
        "services",
    }


def test_factory_plan_cites_coverage(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "goal": "implement the next ready task for product-a",
            "generation": 42,
        },
    )
    assert run["status"] == "completed"
    assert run["plan"]["workflow"] == "factory.coverage-plan@1"
    assert "doc:product:product-a:FLOW-01" in run["plan"]["citations"]
    assert "doc:foundation:2026.12:SKL-QUERY-REGISTRY" in run["plan"]["citations"]
    assert "query-registry@1" in run["plan"]["skills"]


def test_invisible_generation_fails_before_dispatch(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    try:
        harness.control.start_run(
            caller,
            {"scope": {"namespace": "product-a"}, "goal": "open", "generation": 99, "workflow": "product.review@1"},
        )
        raise AssertionError("future generation should fail")
    except PlanError as exc:
        assert "invisible" in str(exc)


def test_session_read_requires_caller(harness):
    owner = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    other = Caller(subject="caller-99", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        owner,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "open",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    try:
        harness.control.get_session(other, run["session_id"])
        raise AssertionError("another caller must be rejected")
    except Exception as exc:
        assert "another caller" in str(exc)
