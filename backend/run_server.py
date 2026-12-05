"""Windows-safe FastAPI server runner guaranteeing SelectorEventLoop for psycopg."""

from __future__ import annotations

import argparse
import asyncio
import selectors
import sys

import uvicorn


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run PROJECT ECHO FastAPI backend")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8000, help="Bind port")
    return parser.parse_args()


def main() -> None:
    """Start uvicorn inside a SelectorEventLoop on Windows for async psycopg."""
    args = _parse_args()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    config = uvicorn.Config(
        "main:app",
        host=args.host,
        port=args.port,
        loop="asyncio",
    )
    server = uvicorn.Server(config)

    if sys.platform == "win32":
        with asyncio.Runner(
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector())
        ) as runner:
            runner.run(server.serve())
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
