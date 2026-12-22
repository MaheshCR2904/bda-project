"""Application entrypoint for starting the Urban Heat Intelligence FastAPI server."""

from __future__ import annotations

import argparse
from typing import Sequence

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
        "Launching Uvicorn server | host=%s | port=%s | reload=%s",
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
