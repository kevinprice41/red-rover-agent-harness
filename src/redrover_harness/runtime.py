"""Assemble the in-process harness used by local mode and tests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from redrover_harness.codemode import CodeMode
from redrover_harness.config import Settings, load_settings
from redrover_harness.control import ControlPlane
from redrover_harness.eval_store import open_eval_store
from redrover_harness.evals import EvaluationService, RemoteEvaluationClient
from redrover_harness.knowledge import Knowledge
from redrover_harness.libraries import Libraries
from redrover_harness.models import Models
from redrover_harness.orchestrator import Orchestrator
from redrover_harness.planner import Planner
from redrover_harness.progress import Progress
from redrover_harness.registry import Registry
from redrover_harness.session import SessionService
from redrover_harness.store import MemoryStore, open_store
from redrover_harness.tools import Tools
from redrover_harness.worker import Worker


@dataclass
class Harness:
    settings: Settings
    store: MemoryStore
    registry: Registry
    sessions: SessionService
    knowledge: Knowledge
    tools: Tools
    planner: Planner
    worker: Worker
    orchestrator: Orchestrator
    control: ControlPlane
    codemode: CodeMode
    evals: EvaluationService | RemoteEvaluationClient
    eval_store: Any


def build_harness(settings: Settings | None = None) -> Harness:
    settings = settings or load_settings()
    store = open_store(settings)
    registry = Registry(settings)
    sessions = SessionService(store)
    knowledge = Knowledge(settings)
    tools = Tools(settings, knowledge)
    models = Models(settings)
    libraries = Libraries(tools)
    planner = Planner(registry, knowledge)
    progress = Progress(store, registry)
    codemode = CodeMode(settings, registry, libraries, models)
    codemode.progress = progress
    tools.scripts = lambda capability, arguments, authorization: codemode.run_published(
        capability,
        {
            "scope": arguments.get("scope") or {"namespace": arguments.get("namespace") or arguments.get("productId")},
            "namespace": arguments.get("namespace") or arguments.get("productId"),
            "input": arguments,
            "token": authorization,
        },
    )
    worker = Worker(settings, registry, tools, models, codemode, progress)
    orchestrator = Orchestrator(store, sessions, worker, planner, progress)
    control = ControlPlane(settings, store, registry, sessions, planner, orchestrator, knowledge, progress)
    eval_store = open_eval_store(settings)
    if settings.eval_url and settings.process == "control":
        evals: EvaluationService | RemoteEvaluationClient = RemoteEvaluationClient(settings)
    else:
        evals = EvaluationService(
            settings,
            eval_store,
            registry.digest,
            knowledge.current_generation,
            control.start_run,
            control.provide_input,
            control.get_run,
        )
    return Harness(
        settings,
        store,
        registry,
        sessions,
        knowledge,
        tools,
        planner,
        worker,
        orchestrator,
        control,
        codemode,
        evals,
        eval_store,
    )
