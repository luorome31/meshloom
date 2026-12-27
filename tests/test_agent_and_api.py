"""FastAPI integration tests for Meshloom backend (mock LLM / Meshy)."""

from __future__ import annotations

import base64
import io
import json
import socket
import stat
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from PIL import Image

from backend import git_store, godot_builder, llm, meshy, server


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (20, 30, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


def _install_fake_build(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Replace the heavy Godot build with a fast deterministic stub for API tests."""
    calls: list[dict[str, object]] = []

    def fake_build(work_dir, out_preview_dir, screenshot_path, export_web=True):
        calls.append(
            {
                "work_dir": str(work_dir),
                "preview_dir": str(out_preview_dir),
                "export_web": bool(export_web),
            }
        )
        preview = Path(out_preview_dir)
        preview.mkdir(parents=True, exist_ok=True)
        (preview / "index.html").write_text(
            "<!doctype html><html><body>mock preview</body></html>", encoding="utf-8"
        )
        (preview / "index.js").write_text("console.log('mock');", encoding="utf-8")
        shot_str = None
        if screenshot_path is not None:
            shot = Path(screenshot_path)
            shot.parent.mkdir(parents=True, exist_ok=True)
            shot.write_bytes(_png_bytes())
            shot_str = str(shot)
        return {
            "ok": True,
            "imported": True,
            "started": True,
            "web_ready": bool(export_web),
            "errors": [],
            "log": "fake build",
            "screenshot_path": shot_str,
            "duration_ms": 3,
        }

    monkeypatch.setattr(godot_builder, "build_project", fake_build)
    return calls


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture()
def studio_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[SimpleNamespace]:
    data_dir = tmp_path / "studio-data"
    build_calls = _install_fake_build(monkeypatch)
    app = server.create_app(data_dir=data_dir, preview_base="http://127.0.0.1:8742")
    port = _free_port()
    config_obj = uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning", access_log=False
    )
    uv_server = uvicorn.Server(config_obj)
    thread = threading.Thread(target=uv_server.run, name="pytest-studio-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not uv_server.started:
        if not thread.is_alive():
            break
        time.sleep(0.05)
    if not uv_server.started:
        raise RuntimeError("测试后端服务未能启动")
    base = f"http://127.0.0.1:{port}"
    client = httpx.Client(base_url=base, trust_env=False, timeout=20.0)
    try:
        yield SimpleNamespace(
            base=base,
            client=client,
            data_dir=data_dir,
            app=app,
            build_calls=build_calls,
        )
    finally:
        client.close()
        uv_server.should_exit = True
        thread.join(timeout=5)


def _read_sse(
    client: httpx.Client,
    pid: str,
    stop_types: str | tuple[str, ...] = "run_done",
    timeout: float = 60.0,
    last_event_id: int = 0,
) -> list[dict[str, object]]:
    if isinstance(stop_types, str):
        stop_types = (stop_types,)
    events: list[dict[str, object]] = []
    headers = {"Last-Event-ID": str(last_event_id), "Accept": "text/event-stream"}
    request_timeout = httpx.Timeout(timeout, connect=5.0, read=timeout)
    with client.stream(
        "GET", f"/api/projects/{pid}/events", headers=headers, timeout=request_timeout
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        current_id = last_event_id
        for line in response.iter_lines():
            if not line or line.startswith(":"):
                continue
            if line.startswith("id:"):
                try:
                    current_id = int(line[3:].strip())
                except ValueError:
                    pass
                continue
            if line.startswith("data: "):
                event = json.loads(line[6:])
                event["_seq"] = current_id
                events.append(event)
                if event.get("type") in stop_types:
                    break
    return events


def _create_project(studio_server: SimpleNamespace, title: str = "测试项目") -> dict[str, object]:
    response = studio_server.client.post("/api/projects", json={"title": title})
    assert response.status_code == 200, response.text
    return response.json()


def _start_chat(studio_server: SimpleNamespace, pid: str, message: str) -> str:
    response = studio_server.client.post(f"/api/projects/{pid}/chat", json={"message": message})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["run_id"]
    return str(data["run_id"])


def test_system_settings_skills_assets_and_check(studio_server: SimpleNamespace) -> None:
    s = studio_server
    health = s.client.get("/api/health")
    assert health.status_code == 200
    health_data = health.json()
    assert health_data["ok"] is True
    assert health_data["version"] == "2.0.0"
    assert health_data["preview_base"].startswith("http://127.0.0.1:")

    settings = s.client.get("/api/settings").json()
    assert settings["llm_protocol"] == "openai"
    assert settings["has_llm_key"] is False
    assert settings["has_meshy_key"] is False
    assert settings["llm_mode"] == "mock"
    assert settings["meshy_mode"] == "mock"
    assert settings["settings_path"] == str((s.data_dir / "settings.json").resolve())
    assert "llm_api_key" not in settings
    assert "meshy_api_key" not in settings

    patched = s.client.post(
        "/api/settings",
        json={
            "llm_protocol": "anthropic",
            "llm_base_url": "https://api.anthropic.com",
            "llm_model": "claude-sonnet-4",
            "llm_api_key": "sk-test-secret",
            "meshy_api_key": "msy-test-secret",
            "meshy_limit_credits": 90,
            "auto_approve_plan": True,
            "theme": "light",
        },
    )
    assert patched.status_code == 200, patched.text
    patched_data = patched.json()
    assert patched_data["has_llm_key"] is True
    assert patched_data["has_meshy_key"] is True
    assert patched_data["meshy_limit_credits"] == 90
    assert patched_data["auto_approve_plan"] is True
    assert patched_data["theme"] == "light"
    assert "sk-test-secret" not in patched.text
    assert "msy-test-secret" not in patched.text
    settings_path = s.data_dir / "settings.json"
    assert settings_path.is_file()
    assert stat.S_IMODE(settings_path.stat().st_mode) == 0o600

    bad = s.client.post("/api/settings", json={"llm_protocol": "invalid"})
    assert bad.status_code == 400
    assert "detail" in bad.json()

    check = s.client.post("/api/check")
    assert check.status_code == 200
    check_data = check.json()
    assert set(check_data) >= {
        "godot",
        "template",
        "browser",
        "bwrap",
        "llm_configured",
        "meshy_configured",
        "llm_mode",
        "meshy_mode",
        "settings_path",
    }
    assert check_data["llm_configured"] is True
    assert check_data["meshy_configured"] is True
    assert check_data["llm_mode"] == "mock"
    assert check_data["meshy_mode"] == "mock"
    assert check_data["settings_path"] == str((s.data_dir / "settings.json").resolve())

    skills_response = s.client.get("/api/skills")
    assert skills_response.status_code == 200
    skill_list = skills_response.json()
    assert len(skill_list) == 6
    assert all(item["name"] and item["title"] and item["summary"] for item in skill_list)
    detail = s.client.get(f"/api/skills/{skill_list[0]['name']}")
    assert detail.status_code == 200
    assert len(detail.json()["content"]) > 200
    assert s.client.get("/api/skills/no-such-skill").status_code == 404

    assets_response = s.client.get("/api/assets")
    assert assets_response.status_code == 200
    all_assets = assets_response.json()
    assert len(all_assets) >= 28
    filtered = s.client.get("/api/assets", params={"category": "character", "q": "骑士"})
    assert filtered.status_code == 200
    assert "knight" in {item["id"] for item in filtered.json()}

    knight = next(item for item in all_assets if item["id"] == "knight")
    file_response = s.client.get(knight["file_url"])
    assert file_response.status_code == 200
    assert file_response.content[:4] == b"glTF"
    assert file_response.headers["content-type"].startswith("model/gltf-binary")
    assert file_response.headers.get("access-control-allow-origin") == "*"
    thumb_response = s.client.get(knight["thumbnail_url"])
    assert thumb_response.status_code == 200
    assert thumb_response.content.startswith(b"\x89PNG\r\n\x1a\n")

    glb = meshy.make_mock_glb("ApiHero")
    upload = s.client.post(
        "/api/assets/upload",
        json={
            "name": "API 英雄",
            "glb_b64": base64.b64encode(glb).decode("ascii"),
            "category": "character",
            "theme": "custom",
            "description": "上传测试",
        },
    )
    assert upload.status_code == 200, upload.text
    uploaded = upload.json()
    assert uploaded["id"].startswith("vault-")
    assert uploaded["origin"] == "vault"
    vault_list = s.client.get("/api/assets", params={"source": "vault"}).json()
    assert uploaded["id"] in {item["id"] for item in vault_list}
    uploaded_file = s.client.get(uploaded["file_url"])
    assert uploaded_file.status_code == 200
    assert uploaded_file.content == glb
    deleted = s.client.delete(f"/api/assets/{uploaded['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["ok"] is True
    assert s.client.get("/api/assets", params={"source": "vault"}).json() == []
    protected = s.client.delete("/api/assets/knight")
    assert protected.status_code == 400


def test_project_files_diff_rollback_and_exports(studio_server: SimpleNamespace) -> None:
    s = studio_server
    state = _create_project(s, "API 工程测试")
    pid = state["id"]
    assert state["title"] == "API 工程测试"
    assert len(state["versions"]) == 1
    first_sha = state["versions"][0]["sha"]
    assert state["current_version"] == state["versions"][0]["short_sha"]
    workdir = Path(state["workdir"])
    assert workdir.is_dir()
    assert (workdir / "project.godot").is_file()

    listed = s.client.get("/api/projects").json()
    assert pid in {item["id"] for item in listed}
    detail = s.client.get(f"/api/projects/{pid}")
    assert detail.status_code == 200
    assert detail.json()["id"] == pid

    files = s.client.get(f"/api/projects/{pid}/files").json()
    file_paths = {item["path"] for item in files}
    assert "project.godot" in file_paths
    assert "scripts/main.gd" in file_paths
    file_response = s.client.get(f"/api/projects/{pid}/file", params={"path": "project.godot"})
    assert file_response.status_code == 200
    assert "config_version=5" in file_response.json()["content"]
    assert s.client.get(f"/api/projects/{pid}/file").status_code == 400
    assert (
        s.client.get(f"/api/projects/{pid}/file", params={"path": "../secret"}).status_code == 400
    )
    assert (
        s.client.get(f"/api/projects/{pid}/file", params={"path": "missing.txt"}).status_code
        == 404
    )

    (workdir / "rollback_note.txt").write_text("v2 content\n", encoding="utf-8")
    main_gd = workdir / "scripts" / "main.gd"
    main_gd.write_text(main_gd.read_text(encoding="utf-8") + "\n# v2 change\n", encoding="utf-8")
    second = git_store.commit_turn(workdir, "v2: API 测试改动")
    assert second is not None
    assert second["n"] == 2

    diff_latest = s.client.get(f"/api/projects/{pid}/diff")
    assert diff_latest.status_code == 200
    diff_data = diff_latest.json()
    assert diff_data["commit"] == second["sha"]
    assert "v2 content" in diff_data["diff"]
    assert "rollback_note.txt" in diff_data["diff"]
    diff_first = s.client.get(f"/api/projects/{pid}/diff", params={"commit": first_sha})
    assert diff_first.status_code == 200
    assert "v1: 初始化工程" in diff_first.json()["diff"]

    rollback = s.client.post(f"/api/projects/{pid}/rollback", json={"commit": first_sha})
    assert rollback.status_code == 200, rollback.text
    rb = rollback.json()
    assert rb["changed"] is True
    assert rb["target_sha"] == first_sha
    assert rb["build"]["ok"] is True
    assert len(rb["state"]["versions"]) == 3
    assert not (workdir / "rollback_note.txt").exists()
    restored = s.client.get(
        f"/api/projects/{pid}/file", params={"path": "scripts/main.gd"}
    ).json()
    assert "# v2 change" not in restored["content"]
    assert len(s.build_calls) >= 1

    source = s.client.get(f"/api/projects/{pid}/export/source.zip")
    assert source.status_code == 200
    assert source.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(source.content)) as archive:
        source_names = archive.namelist()
    assert "project.godot" in source_names
    assert "scripts/main.gd" in source_names
    assert all(not name.startswith((".git/", ".godot/")) for name in source_names)

    web = s.client.get(f"/api/projects/{pid}/export/web.zip")
    assert web.status_code == 200
    with zipfile.ZipFile(io.BytesIO(web.content)) as archive:
        web_names = archive.namelist()
    assert "index.html" in web_names

    removed = s.client.delete(f"/api/projects/{pid}")
    assert removed.status_code == 200
    assert removed.json()["ok"] is True
    assert s.client.get(f"/api/projects/{pid}").status_code == 404


def test_agent_chat_approval_flow_streams_sse_and_builds(studio_server: SimpleNamespace) -> None:
    s = studio_server
    pid = _create_project(s, "骑士冒险")["id"]
    run_id = _start_chat(s, pid, "做一个骑士冒险游戏")

    first_events = _read_sse(s.client, pid, stop_types="pitch_card")
    first_types = [event["type"] for event in first_events]
    assert "run_start" in first_types
    assert "tool_start" in first_types
    assert "tool_end" in first_types
    assert "pitch_card" in first_types
    run_start = next(event for event in first_events if event["type"] == "run_start")
    assert run_start["run_id"] == run_id
    pitch = next(event for event in first_events if event["type"] == "pitch_card")
    assert pitch["title"]
    assert pitch["requires_approval"] is True
    assert pitch["estimated_credits"] == 0

    paused = s.client.get(f"/api/projects/{pid}").json()
    assert paused["running"] is True
    assert paused["pending_approval"] is not None
    assert paused["status"] == "awaiting_approval"

    approve = s.client.post(
        f"/api/projects/{pid}/approve",
        json={"approved": True, "selected_flavor": "经典冒险"},
    )
    assert approve.status_code == 200
    assert approve.json() == {"ok": True, "approved": True}

    events = _read_sse(s.client, pid, stop_types="run_done")
    event_types = [event["type"] for event in events]
    for required in ("run_start", "tool_start", "tool_end", "pitch_card", "run_done"):
        assert required in event_types, f"missing SSE event: {required}"

    tool_names = [event["name"] for event in events if event["type"] == "tool_start"]
    for expected_tool in (
        "load_skill",
        "search_assets",
        "propose_plan",
        "write_project_file",
        "build_and_verify",
    ):
        assert expected_tool in tool_names
    tool_ends = [event for event in events if event["type"] == "tool_end"]
    assert tool_ends
    assert all("duration_ms" in event for event in tool_ends)
    build_events = [event for event in events if event["type"] == "build_update"]
    assert build_events
    assert build_events[-1]["ok"] is True
    assert build_events[-1]["web_ready"] is True
    done = next(event for event in events if event["type"] == "run_done")
    assert done["status"] == "completed"

    final_state = s.client.get(f"/api/projects/{pid}").json()
    assert final_state["running"] is False
    assert final_state["pending_approval"] is None
    assert final_state["status"] == "ready"
    assert final_state["current_version"]
    assert final_state["preview_url"]
    assert final_state["screenshot_url"]
    assert final_state["cost"]["llm_tokens"] > 0
    assistant_messages = [m for m in final_state["messages"] if m["role"] == "assistant"]
    assert assistant_messages
    assert assistant_messages[-1]["status"] == "completed"
    note = s.client.get(f"/api/projects/{pid}/file", params={"path": "agent_note.txt"})
    assert note.status_code == 200
    assert "mock agent" in note.json()["content"].lower()


def test_agent_chat_rejection_cancels_plan_without_building(
    studio_server: SimpleNamespace,
) -> None:
    s = studio_server
    pid = _create_project(s, "拒绝方案测试")["id"]
    _start_chat(s, pid, "做一个太空射击游戏")
    first_events = _read_sse(s.client, pid, stop_types="pitch_card")
    assert any(event["type"] == "pitch_card" for event in first_events)

    reject = s.client.post(f"/api/projects/{pid}/approve", json={"approved": False})
    assert reject.status_code == 200
    assert reject.json() == {"ok": True, "approved": False}

    events = _read_sse(s.client, pid, stop_types="run_done")
    done = next(event for event in events if event["type"] == "run_done")
    assert done["status"] == "completed"
    tool_names = [event["name"] for event in events if event["type"] == "tool_start"]
    assert tool_names.count("propose_plan") == 1
    assert "write_project_file" not in tool_names
    assert "build_and_verify" not in tool_names

    state = s.client.get(f"/api/projects/{pid}").json()
    assert state["running"] is False
    assert state["pending_approval"] is None
    assistant_messages = [m for m in state["messages"] if m["role"] == "assistant"]
    assert assistant_messages
    assert "取消" in assistant_messages[-1]["content"]
    assert not s.build_calls


def test_agent_chat_plan_feedback_revises_and_approves(
    studio_server: SimpleNamespace,
) -> None:
    s = studio_server
    pid = _create_project(s, "修订方案测试")["id"]
    _start_chat(s, pid, "做一个骑士冒险游戏")

    first_events = _read_sse(s.client, pid, stop_types="pitch_card")
    first_pitch = next(event for event in first_events if event["type"] == "pitch_card")
    first_seq = int(first_events[-1]["_seq"])

    feedback = "改成赛博朋克风格，并加入更多骷髅敌人"
    revise = s.client.post(
        f"/api/projects/{pid}/approve",
        json={"approved": False, "feedback": feedback},
    )
    assert revise.status_code == 200
    assert revise.json() == {"ok": True, "approved": False}

    second_events = _read_sse(
        s.client, pid, stop_types="pitch_card", last_event_id=first_seq
    )
    second_pitch = next(event for event in second_events if event["type"] == "pitch_card")
    assert second_pitch["title"] != first_pitch["title"]
    assert feedback in str(second_pitch["pitch"]) or feedback in str(second_pitch["title"])
    assert any(
        event["type"] == "tool_start" and event.get("name") == "propose_plan"
        for event in second_events
    )
    second_seq = int(second_events[-1]["_seq"])

    paused = s.client.get(f"/api/projects/{pid}").json()
    assert paused["running"] is True
    assert paused["status"] == "awaiting_approval"
    assert paused["pending_approval"] is not None
    assert paused["pending_approval"]["title"] == second_pitch["title"]
    assert any(
        message.get("role") == "user" and message.get("content") == feedback
        for message in paused["messages"]
    )

    approve = s.client.post(f"/api/projects/{pid}/approve", json={"approved": True})
    assert approve.status_code == 200
    assert approve.json() == {"ok": True, "approved": True}

    final_events = _read_sse(
        s.client, pid, stop_types="run_done", last_event_id=second_seq
    )
    done = next(event for event in final_events if event["type"] == "run_done")
    assert done["status"] == "completed"
    final_tools = [event["name"] for event in final_events if event["type"] == "tool_start"]
    assert "build_and_verify" in final_tools

    state = s.client.get(f"/api/projects/{pid}").json()
    assert state["running"] is False
    assert state["pending_approval"] is None
    assert state["status"] == "ready"
    assert state["preview_url"]
    assert state["screenshot_url"]
    assert s.build_calls


def test_agent_stop_cancels_pending_approval_run(studio_server: SimpleNamespace) -> None:
    s = studio_server
    pid = _create_project(s, "停止测试")["id"]
    _start_chat(s, pid, "做一个驾驶游戏")
    first_events = _read_sse(s.client, pid, stop_types="pitch_card")
    assert any(event["type"] == "pitch_card" for event in first_events)

    stop = s.client.post(f"/api/projects/{pid}/stop")
    assert stop.status_code == 200
    assert stop.json() == {"ok": True, "stopped": True}

    events = _read_sse(s.client, pid, stop_types="run_done")
    done = next(event for event in events if event["type"] == "run_done")
    assert done["status"] == "stopped"
    state = s.client.get(f"/api/projects/{pid}").json()
    assert state["running"] is False
    assert state["pending_approval"] is None
    assert s.client.post(f"/api/projects/{pid}/stop").json() == {"ok": True, "stopped": False}
    late_approve = s.client.post(f"/api/projects/{pid}/approve", json={"approved": True})
    assert late_approve.status_code == 400
    assert not s.build_calls


def test_meshy_credit_limit_enforcement_in_mock_mode(studio_server: SimpleNamespace) -> None:
    s = studio_server
    assert meshy.is_mock() is True

    with pytest.raises(meshy.MeshyLimitError):
        meshy.check_credit_limit(10, 0)
    meshy.check_credit_limit(100, 70)
    with pytest.raises(meshy.MeshyLimitError):
        meshy.check_credit_limit(100, 71)
    meshy.check_credit_limit(None, 9999)

    limit_response = s.client.post("/api/settings", json={"meshy_limit_credits": 20})
    assert limit_response.status_code == 200
    with pytest.raises(meshy.MeshyLimitError):
        meshy.generate_3d(
            s.data_dir,
            prompt="骑士雕像",
            asset_name="knight_statue",
            project_credits=0,
            project_id="p-limit",
        )
    assert meshy.read_ledger(s.data_dir)["total_credits"] == 0

    ok_response = s.client.post("/api/settings", json={"meshy_limit_credits": 30})
    assert ok_response.status_code == 200
    result = meshy.generate_3d(
        s.data_dir,
        prompt="骑士雕像",
        asset_name="knight_statue",
        project_credits=0,
        project_id="p-ok",
    )
    assert result["mock"] is True
    assert result["credits_consumed"] == meshy.ESTIMATED_CREDITS
    assert result["glb_bytes"][:4] == b"glTF"
    assert result["task_id"].startswith("mock-task-")
    ledger = meshy.read_ledger(s.data_dir)
    assert ledger["total_credits"] == 30
    assert len(ledger["entries"]) == 1
    assert ledger["entries"][0]["project_id"] == "p-ok"

    with pytest.raises(meshy.MeshyLimitError):
        meshy.generate_3d(
            s.data_dir,
            prompt="第二个模型",
            asset_name="second",
            project_credits=30,
            project_id="p-ok",
        )

    unlimited = s.client.post("/api/settings", json={"meshy_limit_credits": None})
    assert unlimited.status_code == 200
    assert unlimited.json()["meshy_limit_credits"] is None
    second = meshy.generate_3d(
        s.data_dir,
        prompt="第二个模型",
        asset_name="second",
        project_credits=30,
        project_id="p-ok",
    )
    assert second["credits_consumed"] == meshy.ESTIMATED_CREDITS
    assert meshy.read_ledger(s.data_dir)["total_credits"] == 60


def test_project_file_binary_safety(studio_server: SimpleNamespace) -> None:
    s = studio_server
    state = _create_project(s, "二进制文件测试")
    pid = state["id"]
    workdir = Path(state["workdir"])

    text_file = workdir / "notes.txt"
    text_file.write_text("hello world\n", encoding="utf-8")
    text_resp = s.client.get(f"/api/projects/{pid}/file", params={"path": "notes.txt"})
    assert text_resp.status_code == 200
    text_data = text_resp.json()
    assert text_data["binary"] is False
    assert text_data["content"] == "hello world\n"
    assert text_data["size_bytes"] == len(b"hello world\n")

    glb_payload = b"glTF" + b"\x00\x01\x02\x03binary"
    (workdir / "assets").mkdir(exist_ok=True)
    (workdir / "assets" / "hero.glb").write_bytes(glb_payload)
    glb_resp = s.client.get(
        f"/api/projects/{pid}/file", params={"path": "assets/hero.glb"}
    )
    assert glb_resp.status_code == 200
    glb_data = glb_resp.json()
    assert glb_data == {
        "path": "assets/hero.glb",
        "binary": True,
        "size_bytes": len(glb_payload),
        "content": "",
    }

    nul_payload = b"text with \x00 nul byte"
    (workdir / "nul.txt").write_bytes(nul_payload)
    nul_resp = s.client.get(f"/api/projects/{pid}/file", params={"path": "nul.txt"})
    assert nul_resp.status_code == 200
    nul_data = nul_resp.json()
    assert nul_data["binary"] is True
    assert nul_data["content"] == ""
    assert nul_data["size_bytes"] == len(nul_payload)


def test_starter_project_creation_is_non_blocking(
    studio_server: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = studio_server
    release = threading.Event()
    started = threading.Event()

    def slow_build(work_dir, out_preview_dir, screenshot_path, export_web=True):
        started.set()
        assert release.wait(timeout=10)
        preview = Path(out_preview_dir)
        preview.mkdir(parents=True, exist_ok=True)
        (preview / "index.html").write_text(
            "<!doctype html><html><body>starter</body></html>", encoding="utf-8"
        )
        shot_str = None
        if screenshot_path is not None:
            shot = Path(screenshot_path)
            shot.parent.mkdir(parents=True, exist_ok=True)
            shot.write_bytes(_png_bytes())
            shot_str = str(shot)
        return {
            "ok": True,
            "imported": True,
            "started": True,
            "web_ready": bool(export_web),
            "errors": [],
            "log": "slow starter build",
            "screenshot_path": shot_str,
            "duration_ms": 5,
        }

    monkeypatch.setattr(godot_builder, "build_project", slow_build)

    start = time.monotonic()
    response = s.client.post("/api/projects", json={"starter_id": "dungeon-knight"})
    elapsed = time.monotonic() - start
    assert response.status_code == 200, response.text
    assert elapsed < 1.5
    state = response.json()
    pid = state["id"]
    assert state["status"] == "building"
    assert state["running"] is True
    assert state["building"] is True
    assert state["pending_approval"] is None
    welcome = [m for m in state["messages"] if m.get("role") == "assistant"]
    assert welcome
    welcome_text = welcome[-1]["content"]
    assert "圣殿遗迹寻宝" in welcome_text
    assert "骑士" in welcome_text
    assert "操作" in welcome_text or "WASD" in welcome_text

    live = s.client.get(f"/api/projects/{pid}").json()
    assert live["status"] == "building"
    assert live["running"] is True

    release.set()
    deadline = time.monotonic() + 10
    final = None
    while time.monotonic() < deadline:
        current = s.client.get(f"/api/projects/{pid}").json()
        if current["status"] == "ready" and current["preview_url"] and current["screenshot_url"]:
            final = current
            break
        time.sleep(0.05)
    assert final is not None
    assert final["running"] is False
    assert final["building"] is False
    assert final["preview_url"]
    assert final["screenshot_url"]
    assert started.is_set()

    events = _read_sse(s.client, pid, stop_types="build_update")
    types = [event["type"] for event in events]
    assert "status" in types
    assert "build_update" in types
    build_event = next(event for event in events if event["type"] == "build_update")
    assert build_event["ok"] is True
    assert build_event["web_ready"] is True


def test_asset_upload_category_json_and_multipart(studio_server: SimpleNamespace) -> None:
    s = studio_server
    glb = meshy.make_mock_glb("CategoryHero")

    json_resp = s.client.post(
        "/api/assets/upload",
        json={
            "name": "载具模型",
            "glb_b64": base64.b64encode(glb).decode("ascii"),
            "category": "vehicle",
        },
    )
    assert json_resp.status_code == 200, json_resp.text
    json_asset = json_resp.json()
    assert json_asset["category"] == "vehicle"

    multipart_resp = s.client.post(
        "/api/assets/upload",
        files={"file": ("prop.glb", glb, "model/gltf-binary")},
        data={"name": "道具模型", "category": "prop"},
    )
    assert multipart_resp.status_code == 200, multipart_resp.text
    multipart_asset = multipart_resp.json()
    assert multipart_asset["category"] == "prop"

    default_resp = s.client.post(
        "/api/assets/upload",
        json={
            "name": "默认分类",
            "glb_b64": base64.b64encode(glb).decode("ascii"),
        },
    )
    assert default_resp.status_code == 200, default_resp.text
    assert default_resp.json()["category"] == "character"

    bad_resp = s.client.post(
        "/api/assets/upload",
        json={
            "name": "非法分类",
            "glb_b64": base64.b64encode(glb).decode("ascii"),
            "category": "unknown",
        },
    )
    assert bad_resp.status_code == 400

    for asset in (json_asset, multipart_asset, default_resp.json()):
        deleted = s.client.delete(f"/api/assets/{asset['id']}")
        assert deleted.status_code == 200


def test_mock_llm_keyword_extraction_assets_and_reference_image() -> None:
    first = llm._mock_chat([{"role": "user", "content": "做一个骑士冒险游戏"}])
    search_call = next(
        call for call in first["tool_calls"] if call["name"] == "search_assets"
    )
    assert search_call["arguments"]["query"] == "骑士"

    attached = llm._mock_chat(
        [
            {
                "role": "user",
                "content": "做一个游戏\n\n[用户引用了素材，可按需调用 import_asset 导入: mage（法师）、knight（骑士）]",
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "s", "name": "search_assets", "arguments": {"query": "法师"}}
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "s",
                "name": "search_assets",
                "content": '{"ok": true, "data": {"assets": [{"id": "mage"}]}}',
            },
        ]
    )
    attached_plan = next(
        call for call in attached["tool_calls"] if call["name"] == "propose_plan"
    )
    assert attached_plan["arguments"]["hero"] == "mage"
    assert attached_plan["arguments"]["kit"][0] == "mage"

    reference = llm._mock_chat(
        [
            {
                "role": "user",
                "content": "请参考这张图片。",
                "images": [{"media_type": "image/png", "data": "AAAA"}],
            },
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {"id": "s", "name": "search_assets", "arguments": {"query": "骑士"}}
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "s",
                "name": "search_assets",
                "content": '{"ok": true, "data": {"assets": [{"id": "knight"}]}}',
            },
        ]
    )
    reference_plan = next(
        call for call in reference["tool_calls"] if call["name"] == "propose_plan"
    )
    assert reference_plan["arguments"]["hero"] == "参考图 → Meshy 3D"


def test_project_title_sync_from_propose_plan_and_godot_config(
    studio_server: SimpleNamespace,
) -> None:
    from backend.agent import _extract_godot_project_name, _sync_project_title

    s = studio_server
    # 1. End-to-end: propose_plan updates truncated prompt title to formal game title
    pid = _create_project(s, "请帮我搭建一个骑士探索古堡并收集圣杯的 3D 游戏…")["id"]
    _start_chat(s, pid, "做一个骑士冒险游戏")
    first_events = _read_sse(s.client, pid, stop_types="pitch_card")
    pitch = next(event for event in first_events if event["type"] == "pitch_card")
    s.client.post(f"/api/projects/{pid}/approve", json={"approved": True})
    _read_sse(s.client, pid, stop_types="run_done")

    refreshed = s.client.get(f"/api/projects/{pid}").json()
    assert refreshed["title"] == pitch["title"][:80]
    assert refreshed["title"] != "请帮我搭建一个骑士探索古堡并收集圣杯的 3D 游戏…"

    # 2. project.godot config/name ignores default placeholders and syncs formal names
    from backend.projects import ProjectStore

    store = ProjectStore(s.data_dir)
    pid2 = _create_project(s, "原始提示词截断标题")["id"]
    work_dir = store.work_dir(pid2)
    (work_dir / "project.godot").write_text(
        'config_version=5\n\n[application]\nconfig/name="Meshloom Project"\n',
        encoding="utf-8",
    )
    assert _extract_godot_project_name(work_dir) is None

    (work_dir / "project.godot").write_text(
        'config_version=5\n\n[application]\nconfig/name="星际跃迁前哨站"\n',
        encoding="utf-8",
    )
    extracted = _extract_godot_project_name(work_dir)
    assert extracted == "星际跃迁前哨站"
    assert _sync_project_title(store, pid2, extracted, force=False) == "星际跃迁前哨站"
    assert store.get_record(pid2)["title"] == "星际跃迁前哨站"

    # Non-forced sync (including Turn 2 sub-task propose_plan) does not overwrite formal title
    assert _sync_project_title(store, pid2, "子任务：终极神器", force=False) is None
    assert store.get_record(pid2)["title"] == "星际跃迁前哨站"
    # Forced sync truncates to 80 chars
    long_title = "星" * 100
    assert len(_sync_project_title(store, pid2, long_title, force=True) or "") == 80

    # 3. Follow-up chat image_b64 saves into media/ and updates record['reference_image']
    import base64
    import struct
    import zlib

    def _tiny_png_b64() -> str:
        raw = b"\x00\xff\xff\xff"
        def _chunk(tag: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
        return base64.b64encode(png).decode("ascii")

    chat_res = s.client.post(
        f"/api/projects/{pid}/chat",
        json={"message": "用这张图生成 3D 神器", "image_b64": _tiny_png_b64()},
    )
    assert chat_res.status_code == 200, chat_res.text
    _read_sse(s.client, pid, stop_types=("pitch_card", "run_done"))
    st = s.client.get(f"/api/projects/{pid}").json()
    assert st["reference_image"] is not None
    assert (store.media_dir(pid) / st["reference_image"]).is_file()
    # Turn 2 pitch card must NOT overwrite Turn 1 formal game title
    if st.get("pending_approval"):
        s.client.post(f"/api/projects/{pid}/approve", json={"approved": True})
        _read_sse(s.client, pid, stop_types="run_done")
    st_after = s.client.get(f"/api/projects/{pid}").json()
    assert st_after["title"] == pitch["title"][:80]
