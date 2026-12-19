"""Command line for the harness processes."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from redrover_harness.config import load_settings
from redrover_harness.http import control_app, orchestrator_app, registry_app, session_app, worker_app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="red-rover-harness")
    parser.add_argument("process", choices=["all", "control", "registry", "session", "orchestrator", "worker"])
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args(argv)
    settings = load_settings()
    settings.process = args.process
    host = args.host or settings.listen_host
    port = args.port or settings.listen_port
    apps = {
        "all": control_app,
        "control": control_app,
        "registry": registry_app,
        "session": session_app,
        "orchestrator": orchestrator_app,
        "worker": worker_app,
    }
    uvicorn.run(apps[args.process](settings), host=host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
