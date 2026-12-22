import base64
import io
import json
import os
import threading
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from harness import build, services
from harness.engine import Engine
from harness.web import applications


def picture(color="orange"):
    data = io.BytesIO()
    Image.new("RGB", (72, 72), color).save(data, "PNG")
    return data.getvalue()


@pytest.fixture()
def project(tmp_path, monkeypatch):
    e = Engine(tmp_path)

    def success(src, folder, report):
        return dict(started=True, imported=True, web=True, reason="", log="OK")

    monkeypatch.setattr(build, "run", success)
    pid = e.create(picture(), "控制橘色小车通过检查点竞速")["id"]
    p = e.action(pid, "plan")
    assert p["status"] == "planned"
    assert not p["ledger"]
    assert p["plan"]["mechanic"] == "race"
    return e, pid


def test_versioned_edits_and_rollback(project, monkeypatch):
    e, pid = project
    p = e.action(pid, "confirm")
    assert p["current"] == 1 and p["status"] == "draft", p["error"]
    e.action(pid, "accept", dict(version=1, passed=True))
    work = Path(p["workdir"])
    scene = work / "map.gd"
    original = scene.read_bytes()
    hand = original + b"\n# manual modification\n"
    scene.write_bytes(hand)
    with monkeypatch.context() as m:
        m.setattr(services, "mesh", lambda *args: pytest.fail("unexpected 3D request"))
        p = e.action(pid, "edit", dict(instruction="只把移速提高 20%"))
    assert p["current"] == 2
    assert json.loads((work / "config.json").read_text())["speed"] == pytest.approx(
        p["versions"][0]["plan"]["speed"] * 1.2
    )
    assert p["versions"][-1]["accepted"] is None
    assert scene.read_bytes() == hand
    p = e.action(pid, "edit", dict(instruction="换图，别动地图", image=picture("blue")))
    assert p["current"] == 3 and scene.read_bytes() == hand
    assert p["ref"] != p["versions"][0]["ref"]
    p = e.action(pid, "edit", dict(instruction="当前速度是多少？"))
    assert len(p["versions"]) == 3
    e.action(pid, "limits", dict(meshy=92))
    p = e.action(pid, "rollback", dict(version=1))
    assert p["current"] == 1 and scene.read_bytes() == original
    assert p["budget"]["meshy"]["limit"] == 92 and len(p["versions"]) == 3
    assert p["versions"][0]["accepted"]


def test_conflict_before_write_and_mid_run(project, monkeypatch):
    e, pid = project
    work = Path(e.action(pid, "confirm")["workdir"])
    file = work / "config.json"
    file.write_text(file.read_text().replace('  "speed":', '  "manual": true, "speed":'))
    old = file.read_text()
    p = e.action(pid, "edit", dict(instruction="速度改为 7"))
    assert p["status"] == "conflict" and p["conflicts"][0]["path"] == "config.json"
    assert old == file.read_text()
    p = e.action(pid, "resolve", dict(choice="mine"))
    assert p["current"] == 2 and file.read_text() == old

    def modify(src, folder, report):
        file.write_text(old + "\n")
        return dict(started=True, imported=True, web=True, reason="", log="OK")

    with monkeypatch.context() as m:
        m.setattr(build, "run", modify)
        p = e.action(pid, "edit", dict(instruction="速度改为 11"))
    assert p["status"] == "conflict"
    assert file.read_text() == old + "\n"
    p = e.action(pid, "resolve", dict(choice="ai"))
    assert p["current"] == 3 and json.loads(file.read_text())["speed"] == 11


def test_stop_resume_and_failed_version(project, monkeypatch):
    e, pid = project
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def mesh(*args):
        calls.append(args[2])
        entered.set()
        release.wait(4)
        return False

    monkeypatch.setattr(services, "mesh", mesh)
    e.action(pid, "confirm", background=True)
    assert entered.wait(4)
    assert Engine(e.root).get(pid)["status"] == "running"
    e.action(pid, "stop")
    release.set()
    for _ in range(100):
        if e.get(pid)["status"] == "paused":
            break
        time.sleep(0.02)
    assert e.get(pid)["status"] == "paused"
    p = Engine(e.root).action(pid, "resume")
    assert len(calls) == 1 and p["current"] == 1
    monkeypatch.setattr(
        build,
        "run",
        lambda *a: dict(
            started=False,
            imported=True,
            web=False,
            reason="Web 导出失败",
            log="template unavailable",
        ),
    )
    p = e.action(pid, "export")
    assert p["current"] == 1 and not p["versions"][1]["web"]
    assert (e.folder(pid) / "versions/2/source.zip").exists()


def test_api_origin_secret_and_archives(project):
    e, pid = project
    app, preview = applications(e)
    with TestClient(app, base_url="http://127.0.0.1:8741") as c:
        assert (
            c.get("/api/settings", headers={"Origin": "http://127.0.0.1:8742"}).status_code == 403
        )
        assert (
            c.post("/api/settings", json={"openai_key": "private-credential"}).json()["openai_key"]
            == ""
        )
        assert (
            c.post(
                "/api/projects",
                json=dict(image=base64.b64encode(picture()).decode(), prompt="用钥匙开锁"),
            ).status_code
            == 200
        )
        assert c.post("/api/projects/bad/edit", json={}).status_code == 400
        folder = e.folder(pid)
        (folder / "work" / ".env").write_text("private-credential")
        e.action(pid, "confirm")
        data = c.get(f"/api/projects/{pid}/versions/1/source.zip").content
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            assert "project.godot" in z.namelist()
            assert not any(b"private-credential" in z.read(k) for k in z.namelist())
    assert TestClient(preview).get("/api/settings").status_code == 404


def test_rule_boundary():
    build.validate_body("if game.score > 4:\n    game.finish(true)")
    for body in [
        'OS.execute("x")',
        "game.get_tree().quit()",
        "while true:\n    pass",
        "FileAccess.open(x,y)",
    ]:
        with pytest.raises(ValueError):
            build.validate_body(body)


@pytest.mark.skipif(
    not os.environ.get("REAL_GODOT"), reason="set REAL_GODOT=1 for headless + Chromium"
)
def test_portable_unlock_game(tmp_path):
    e = Engine(tmp_path / "workspace")
    pid = e.create(picture(), "拿到钥匙，靠近门开锁")["id"]
    plan = e.action(pid, "plan")["plan"]
    assert plan["mechanic"] == "unlock"
    p = e.action(pid, "confirm")
    v = p["versions"][-1]
    assert v["started"] and "1 unlock" in v["log"], v["log"]
    folder = e.folder(pid) / "versions/1"
    for kind in ("web", "source"):
        with zipfile.ZipFile(folder / (kind + ".zip")) as z:
            z.extractall(tmp_path / kind)
    build.sandbox(tmp_path / "source", tmp_path / "web", ["--import"])
    assert "HARNESS_READY 1 unlock" in build.sandbox(
        tmp_path / "source", tmp_path / "web", ["--quit-after", "12"]
    )
    assert build.browser_check(tmp_path / "web") == v["log"]


@pytest.mark.skipif(
    not os.environ.get("REAL_GODOT"), reason="set REAL_GODOT=1 for GLB gameplay checks"
)
def test_bundled_key(tmp_path):
    folder = Path(__file__).resolve().parents[1]
    src = tmp_path / "key"
    out = tmp_path / "out"
    out.mkdir()
    with zipfile.ZipFile(folder / "examples/key-source.zip") as z:
        z.extractall(src)
    (src / "exercise.gd").write_bytes((folder / "tests/key_flow.gd").read_bytes())
    build.sandbox(src, out, ["--import"])
    log = build.sandbox(src, out, ["--script", "res://exercise.gd", "--quit-after", "600"])
    assert "KEY_FLOW_OK" in log


def test_examples_and_explicit_limit(tmp_path):
    e = Engine(tmp_path)
    services.configure(tmp_path, {"openai_limit": 10, "meshy_limit": 100})
    p = e.create(picture(), "拾取这把钥匙，打开出口的大门", dict(meshy=None))
    assert p["budget"]["meshy"]["limit"] is None
    assert p["budget"]["openai"]["limit"] == 10
    assert e.action(p["id"], "plan")["plan"]["mechanic"] == "unlock"


def test_missing_usage_stays_reserved(tmp_path, monkeypatch):
    e = Engine(tmp_path)
    services.configure(
        tmp_path, dict(mode="live", openai_key="mock", allow_plan=True, openai_limit=2)
    )
    p = e.create(picture(), "收集")
    image = e.folder(p["id"]) / "cache" / p["ref"]

    class Response:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "一颗橘色的球"}}]}

    posts = []

    def fake(*a, **kw):
        posts.append(kw)
        return Response()

    monkeypatch.setattr(services.requests, "post", fake)
    with pytest.raises(ValueError, match="回执不明"):
        services.plan(tmp_path, p["id"], "op", image, "收集")
    money = services.budget(tmp_path, p["id"])["openai"]
    assert len(posts) == 1 and money["spent"] == 0 and money["reserved"] > 0


def test_stopping_between_vision_and_plan(tmp_path, monkeypatch):
    e = Engine(tmp_path)
    services.configure(
        tmp_path, dict(mode="live", openai_key="mock", allow_plan=True, openai_limit=2)
    )
    pid = e.create(picture(), "收集")["id"]
    calls = []

    class Response:
        status_code = 200

        def json(self):
            return {
                "choices": [{"message": {"content": "图片"}}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 10},
            }

    def fake(*a, **kw):
        calls.append(kw)
        e.action(pid, "stop")
        return Response()

    monkeypatch.setattr(services.requests, "post", fake)
    monkeypatch.setattr(build, "check", lambda: {})
    p = e.action(pid, "plan")
    assert p["status"] == "paused" and len(calls) == 1
    assert p["budget"]["openai"]["spent"] > 0


def test_core_action_and_asset_reuse(project, monkeypatch):
    e, pid = project
    model = (Path(__file__).resolve().parents[1] / "examples/key.glb").read_bytes()
    plan = e.get(pid)["plan"]
    plan["core_action"] = True
    p = e.action(pid, "confirm", dict(plan=plan, model=model))
    assert p["status"] == "draft" and "核心动作" in p["versions"][0]["reason"]
    monkeypatch.setattr(services, "mesh", lambda *a: pytest.fail("unexpected new model"))
    p = e.action(pid, "edit", dict(instruction="只重做动作，车轮旋转"))
    assert p["current"] == 2
    assert (Path(p["workdir"]) / "assets/subject_model.bin").read_bytes() == model
    assert p["versions"][0]["model"] == p["versions"][1]["model"]


def test_orientation_reuses_original_model(project, monkeypatch):
    e, pid = project
    model = (Path(__file__).resolve().parents[1] / "examples/key.glb").read_bytes()
    p = e.action(pid, "confirm", dict(model=model))
    monkeypatch.setattr(services, "mesh", lambda *a: pytest.fail("unexpected new model"))
    monkeypatch.setattr(services, "code", lambda *a: pytest.fail("unexpected new code"))
    p = e.action(pid, "edit", dict(instruction="把车头朝向改为 180 度"))
    assert p["current"] == 2 and p["plan"]["yaw_degrees"] == 180
    src = Path(p["workdir"])
    assert json.loads((src / "subject.json").read_text())["yaw_degrees"] == 180
    assert (src / "assets/subject_model.bin").read_bytes() == model


@pytest.mark.skipif(
    not os.environ.get("REAL_GODOT"), reason="set REAL_GODOT=1 for vehicle controls"
)
def test_vehicle_steering_and_heading(tmp_path):
    from harness import game

    folder = Path(__file__).resolve().parents[1]
    src = tmp_path / "vehicle"
    out = tmp_path / "out"
    out.mkdir()
    game.generate(
        src,
        dict(role="vehicle", mechanic="race", speed=10, yaw_degrees=180),
        1,
        folder / "examples/key.png",
        folder / "examples/key.glb",
        "",
        "initial",
    )
    (src / "exercise.gd").write_bytes((folder / "tests/drive_flow.gd").read_bytes())
    build.sandbox(src, out, ["--import"])
    log = build.sandbox(src, out, ["--script", "res://exercise.gd", "--quit-after", "600"])
    assert "DRIVE_FLOW_OK" in log
