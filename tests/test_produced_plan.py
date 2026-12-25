from redrover_harness.auth import Caller


def test_goal_only_plan_is_produced(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "goal": "discover requirements for the owner open path",
            "generation": 42,
        },
    )
    assert run["plan"]["produced"] is True
    assert run["plan"]["recipe"] == "factory.discovery@1"
    assert run["plan"]["workflow"] == "factory.discovery@1"
    tool_ids = {step["capability"].split("@", 1)[0] for step in run["plan"]["steps"]}
    assert "workspace.read" not in tool_ids
    assert "verify.run" not in tool_ids


def test_assistant_plan_does_not_gain_workspace_tools(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "open",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    assert run["status"] == "completed"
    tool_ids = {step["capability"].split("@", 1)[0] for step in run["plan"]["steps"]}
    assert "workspace.patch" not in tool_ids
    assert "workspace.read" not in {item.split("@", 1)[0] for item in run["plan"]["tools"]}


def test_workspace_agent_plan_includes_named_tools(harness):
    caller = Caller(subject="factory", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "goal": "patch workspace file",
            "generation": 42,
            "input": {
                "path": "README.md",
                "content": "opened",
                "workspace": {"README.md": "draft"},
                "check": "present",
            },
        },
    )
    assert run["plan"]["recipe"] == "workspace.agent@1.0.0"
    capabilities = [step["capability"] for step in run["plan"]["steps"]]
    assert capabilities[:4] == ["workspace.read@1", "workspace.patch@1", "workspace.diff@1", "verify.run@1"]
    assert run["status"] == "completed"
    assert run["output"]["steps"]["workspace_read"]["content"] == "draft"
    assert run["output"]["steps"]["workspace_patch"]["path"] == "README.md"
    assert run["output"]["steps"]["verify_run"]["passed"] is True


def test_workspace_tools_are_registry_components(harness):
    visible = {item["id"] for item in harness.registry.list({"namespace": "product-a"})}
    assert "workspace.read" in visible
    assert "verify.run" in visible
    assistant = harness.registry.resolve("product.assistant@1.0.0")
    assert "workspace.read@1" not in assistant["tools"]
    agent = harness.registry.resolve("workspace.agent@1.0.0")
    assert "workspace.patch@1" in agent["tools"]


def test_plan_allow_list_refuses_a_tool_the_agent_did_not_name(harness):
    caller = Caller(subject="caller-01", environment_id="local", scopes=frozenset({"product-a"}))
    run = harness.control.start_run(
        caller,
        {
            "scope": {"namespace": "product-a"},
            "workflow": "product.review@1",
            "goal": "open",
            "generation": 42,
            "input": {"recordId": "rec_01"},
        },
    )
    plan = dict(run["plan"])
    plan["steps"] = [{"id": "edit", "type": "tool", "capability": "workspace.patch@1"}, *plan["steps"]]
    stored = harness.store.get_run(run["run_id"])
    stored["status"] = "planned"
    stored["input"] = {"recordId": "rec_01", "path": "README.md", "content": "no"}
    failed = harness.orchestrator.run(stored, plan)
    assert failed["status"] == "failed"
    assert "allow-list" in str(failed.get("error") or "")
