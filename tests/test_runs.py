from redrover_harness.auth import Caller
from redrover_harness.planner import PlanError


def test_assistant_turn_returns_selection(harness):
    caller = Caller(subject="usr_17", environment_id="local", products=frozenset({"intake-recovery"}))
    run = harness.control.start_run(
        caller,
        {
            "productId": "intake-recovery",
            "workflow": "intake.recovery-review@1",
            "goal": "Say where usr_17 left off on intake-recovery",
            "generation": 42,
            "input": {"draftId": "drf_01"},
        },
    )
    assert run["status"] == "completed"
    assert run["output"]["selection"] == {"component": "RecoveryCard", "version": "1.0.0", "entityId": "drf_01"}
    assert "price" not in (run["output"]["selection"] or {})
    assert run["plan"]["citations"]


def test_factory_plan_cites_coverage(harness):
    caller = Caller(subject="factory", environment_id="local", products=frozenset({"intake-recovery"}))
    run = harness.control.start_run(
        caller,
        {
            "productId": "intake-recovery",
            "goal": "implement the next ready task for intake-recovery",
            "generation": 42,
        },
    )
    assert run["status"] == "completed"
    assert run["plan"]["workflow"] == "factory.coverage-plan@1"
    assert "doc:product:intake-recovery:FLOW-03" in run["plan"]["citations"]


def test_invisible_generation_fails_before_dispatch(harness):
    caller = Caller(subject="usr_17", environment_id="local", products=frozenset({"intake-recovery"}))
    try:
        harness.control.start_run(
            caller,
            {"productId": "intake-recovery", "goal": "resume", "generation": 99, "workflow": "intake.recovery-review@1"},
        )
        raise AssertionError("future generation should fail")
    except PlanError as exc:
        assert "invisible" in str(exc)


def test_session_read_requires_caller(harness):
    owner = Caller(subject="usr_17", environment_id="local", products=frozenset({"intake-recovery"}))
    other = Caller(subject="usr_99", environment_id="local", products=frozenset({"intake-recovery"}))
    run = harness.control.start_run(
        owner,
        {
            "productId": "intake-recovery",
            "workflow": "intake.recovery-review@1",
            "goal": "resume",
            "generation": 42,
            "input": {"draftId": "drf_01"},
        },
    )
    try:
        harness.control.get_session(other, run["session_id"])
        raise AssertionError("another caller must be rejected")
    except Exception as exc:
        assert "another caller" in str(exc)
