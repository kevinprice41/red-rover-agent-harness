"""Assemble the in-process harness used by local mode and tests."""

from __future__ import annotations

from dataclasses import dataclass

from redrover_harness.config import Settings, load_settings
from redrover_harness.control import ControlPlane
from redrover_harness.knowledge import Knowledge
from redrover_harness.orchestrator import Orchestrator
from redrover_harness.planner import Planner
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


def build_harness(settings: Settings | None = None) -> Harness:
    settings = settings or load_settings()
    store = open_store(settings)
    registry = Registry(settings)
    sessions = SessionService(store)
    knowledge = Knowledge(settings)
    tools = Tools(settings, knowledge)
    planner = Planner(registry, knowledge)
    worker = Worker(settings, registry, tools)
    orchestrator = Orchestrator(store, sessions, worker)
    control = ControlPlane(settings, store, registry, sessions, planner, orchestrator, knowledge)
    return Harness(settings, store, registry, sessions, knowledge, tools, planner, worker, orchestrator, control)
