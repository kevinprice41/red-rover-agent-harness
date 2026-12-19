from pathlib import Path

import pytest

from redrover_harness.config import Settings
from redrover_harness.runtime import build_harness

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        ENVIRONMENT_ID="local",
        REGISTRY_DIR=ROOT / "registry",
        STORE_BACKEND="memory",
        REQUIRE_AUTH=False,
        DOCS_ROOT=ROOT / ".docs",
        WEB_ROOT=ROOT / "app" / "dist" / "web",
    )


@pytest.fixture
def harness(settings: Settings):
    return build_harness(settings)
