import time
from pathlib import Path
from typing import Any

import pytest

from redrover_harness.config import Settings
from redrover_harness.runtime import build_harness

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        ENVIRONMENT_ID="local",
        REGISTRY_DIR=ROOT / "registry",
        EVAL_DIR=ROOT / "evals",
        STORE_BACKEND="memory",
        REQUIRE_AUTH=False,
        EXA_API_KEY="",
        DOCS_ROOT=ROOT / ".docs",
        WEB_ROOT=ROOT / "app" / "dist" / "web",
    )


@pytest.fixture
def harness(settings: Settings):
    return build_harness(settings)


def wait_http_run(client: Any, run_id: str, timeout: float = 10.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < deadline:
        response = client.get(f"/v1/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last.get("status") in {"waiting", "completed", "failed", "cancelled"}:
            return last
        time.sleep(0.02)
    raise AssertionError(f"run {run_id} did not settle: {last}")
