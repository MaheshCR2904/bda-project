"""Application entrypoint for starting the Urban Heat Intelligence FastAPI server."""

from __future__ import annotations

import argparse
import platform
import sys
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import uvicorn

from config.loader import get_settings
from config.logging_config import setup_logging


def main(argv: Sequence[str] | None = None) -> int:
    """Parse runtime arguments and launch the FastAPI server via Uvicorn."""
    settings = get_settings()
    backend_cfg = settings.get("backend", {})

    parser = argparse.ArgumentParser(
        description="Run the Urban Heat Intelligence FastAPI backend."
    )
    parser.add_argument(
        "--host",
        default=str(backend_cfg.get("host", "127.0.0.1")),
        help="Host interface to bind.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(backend_cfg.get("port", 8000)),
        help="Port to bind.",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        default=bool(backend_cfg.get("reload", False)),
        help="Enable auto-reload for development.",
    )
    args = parser.parse_args(argv)

    logger = setup_logging("urban_heat_intelligence.runner")
    logger.info(
        "Launching Uvicorn server | python=%s (%s) | host=%s | port=%s | reload=%s",
        sys.executable,
        platform.python_version(),
        args.host,
        args.port,
        args.reload,
    )

    uvicorn.run(
        "backend.app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
