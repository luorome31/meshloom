import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from . import build, services
from .engine import Engine


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(
        prog="python -m harness", description="造境台 · Godot 3D 本地工作台"
    )
    parser.add_argument(
        "--root", default=os.environ.get("HARNESS_HOME", "~/.local/share/zaojingtai")
    )
    sub = parser.add_subparsers(dest="command", required=True)
    server = sub.add_parser("serve")
    server.add_argument("--port", type=int, default=8741)
    server.add_argument("--game-port", type=int, default=8742)
    sub.add_parser("list")
    sub.add_parser("check")
    sub.add_parser("settings").add_argument(
        "--file", type=Path, help="私有 JSON 配置文件，仅提供要修改的字段"
    )
    create = sub.add_parser("create")
    create.add_argument("image", type=Path)
    create.add_argument("prompt")
    create.add_argument("--limits", type=json.loads)
    for name in "status plan save cancel confirm edit resume stop restore_snapshot limits reconcile settle rollback export resolve accept download".split():
        p = sub.add_parser(name)
        p.add_argument("id")
        if name == "restore_snapshot":
            p.add_argument("run")
        if name == "confirm":
            p.add_argument("--model", type=Path, help="离线复用已有 GLB")
        if name == "plan":
            p.add_argument("--prompt")
        if name in ("save", "confirm"):
            p.add_argument("--plan", type=Path, required=name == "save")
        if name == "edit":
            p.add_argument("instruction")
            p.add_argument("--image", type=Path)
        if name == "limits":
            p.add_argument("limits", type=json.loads)
        if name == "settle":
            p.add_argument("op")
            p.add_argument("amount", type=float)
        if name in ("rollback", "accept", "download"):
            p.add_argument("version", type=int)
        if name == "resolve":
            p.add_argument("choice", choices=["mine", "ai", "cancel"])
        if name == "accept":
            p.add_argument("--passed", action=argparse.BooleanOptionalAction, required=True)
        if name == "download":
            p.add_argument("kind", choices=["source", "web"])
            p.add_argument("output", type=Path)
    args = vars(parser.parse_args())
    root = Path(args.pop("root")).expanduser().resolve()
    cmd = args.pop("command")
    e = Engine(root, "http://127.0.0.1:" + str(args.get("game_port", 8742)))
    if cmd == "serve":
        from .web import serve

        return serve(e, **args)
    if cmd == "list":
        result = e.projects()
    elif cmd == "settings":
        result = (
            services.configure(root, json.loads(args["file"].read_text()))
            if args["file"]
            else services.settings(root)
        )
    elif cmd == "check":
        result = {**build.check(), **services.check(root)}
    elif cmd == "create":
        result = e.create(args["image"].read_bytes(), args["prompt"], args["limits"])
    else:
        pid = args.pop("id")
        if cmd == "status":
            result = e.get(pid)
        elif cmd == "download":
            path = e.folder(pid) / "versions" / str(args["version"]) / (args["kind"] + ".zip")
            with path.open("rb") as src, args["output"].open("xb") as dst:
                shutil.copyfileobj(src, dst)
            result = {"file": str(args["output"])}
        else:
            if args.get("model"):
                args["model"] = args["model"].read_bytes()
            if args.get("image"):
                args["image"] = args["image"].read_bytes()
            if args.get("plan"):
                args["plan"] = json.loads(args["plan"].read_text())
            result = e.action(pid, cmd, args["limits"] if cmd == "limits" else args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if isinstance(result, dict) and result.get("status") in ("blocked", "conflict"):
        return 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError) as e:
        sys.exit(str(e))
