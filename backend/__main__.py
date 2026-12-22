"""CLI entrypoint: ``python -m backend [--port 8741] [--preview-port 8742] [--data-dir ...]``."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def default_data_dir() -> Path:
    return Path(
        os.environ.get("STUDIO_DATA_DIR", str(Path.home() / ".local/share/zaojingtai-studio"))
    ).expanduser().resolve()


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="python -m backend",
        description="造境台 Studio · 3D Game Agent Harness 后端服务",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("STUDIO_PORT", "8741")),
        help="FastAPI 主服务端口（默认 8741）",
    )
    parser.add_argument(
        "--preview-port",
        type=int,
        default=int(os.environ.get("STUDIO_PREVIEW_PORT", "8742")),
        help="隔离的静态 WebGL 预览服务端口（默认 8742）",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="数据目录（默认 ~/.local/share/zaojingtai-studio 或 STUDIO_DATA_DIR）",
    )
    args = parser.parse_args(argv)

    data_dir = (
        Path(args.data_dir).expanduser().resolve() if args.data_dir else default_data_dir()
    )
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["STUDIO_DATA_DIR"] = str(data_dir)
    os.environ["STUDIO_PREVIEW_PORT"] = str(args.preview_port)

    from .server import start_preview_server

    preview_server, preview_thread = start_preview_server(data_dir, args.preview_port)
    import uvicorn

    try:
        uvicorn.run(
            "backend.server:app",
            host="127.0.0.1",
            port=args.port,
            log_level="info",
            access_log=False,
        )
    finally:
        preview_server.should_exit = True
        preview_thread.join(timeout=3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
