"""Build the bundled offline demo in an isolated data directory."""

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from harness.engine import Engine

HERE = Path(__file__).resolve().parent


def main():
    with TemporaryDirectory() as tmp:
        engine = Engine(tmp)
        p = engine.create((HERE / "key.png").read_bytes(), "拾取这把钥匙，打开出口的大门")
        pid = p["id"]
        plan = engine.action(pid, "plan")["plan"]
        plan.update(
            title="星辉钥匙",
            subject="星辉钥匙",
            color="#efa53b",
            goal="拾取金色钥匙，穿过庭院，打开尽头的大门。",
            world="青石庭院 · 发光的门环指引出口",
            actions="悬浮、旋转、靠近拾取",
        )
        p = engine.action(pid, "confirm", dict(plan=plan, model=(HERE / "key.glb").read_bytes()))
        if p["status"] != "ready":
            raise RuntimeError(p["error"] or p["versions"][-1]["log"])
        v = p["versions"][-1]
        if "1 unlock" not in v["log"]:
            raise RuntimeError("Unexpected scene: " + v["log"])
        for kind in ["source", "web"]:
            copyfile(
                engine.folder(pid) / "versions/1" / (kind + ".zip"), HERE / ("key-" + kind + ".zip")
            )
        print(v["log"])


if __name__ == "__main__":
    main()
