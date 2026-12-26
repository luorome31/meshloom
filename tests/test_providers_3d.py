"""Multi-provider 3D generation layer tests (config, adapters, probe, agent tools)."""

from __future__ import annotations

import base64
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.testclient import TestClient

from backend import assets, config, meshy, providers_3d, server, tools


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _serve(app: FastAPI) -> Iterator[str]:
    port = _free_port()
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", access_log=False)
    uv_server = uvicorn.Server(cfg)
    thread = threading.Thread(target=uv_server.run, name="pytest-fake-3d", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not uv_server.started:
        if not thread.is_alive():
            break
        time.sleep(0.02)
    if not uv_server.started:
        raise RuntimeError("测试用 3D 假服务未能启动")
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        uv_server.should_exit = True
        thread.join(timeout=5)


def _configure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **patch: Any) -> dict[str, Any]:
    monkeypatch.delenv("STUDIO_MOCK_MESHY", raising=False)
    monkeypatch.delenv("STUDIO_MOCK_3D", raising=False)
    return config.update_settings(tmp_path, patch)


# ---- config -----------------------------------------------------------------


def test_config_gen3d_settings_validation_redaction_and_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("STUDIO_MOCK_MESHY", raising=False)
    monkeypatch.delenv("STUDIO_MOCK_3D", raising=False)

    defaults = config.get_settings(tmp_path)
    assert defaults["gen3d_provider"] == "meshy"
    assert defaults["gen3d_base_url"] == ""
    assert defaults["gen3d_texture"] is True
    assert defaults["gen3d_async_mode"] is True
    assert defaults["has_gen3d_key"] is False
    assert defaults["gen3d_mode"] == "unconfigured"
    assert defaults["gen3d_provider_label"] == "Meshy v2"
    assert defaults["gen3d_effective_url"] == "https://api.meshy.ai/openapi/v2"
    assert "gen3d_api_key" not in defaults

    updated = config.update_settings(
        tmp_path,
        {
            "gen3d_provider": "hunyuan3d",
            "gen3d_base_url": "http://127.0.0.1:9000/",
            "gen3d_api_key": "  hy-secret  ",
            "gen3d_texture": "false",
            "gen3d_async_mode": 0,
        },
    )
    assert updated["gen3d_provider"] == "hunyuan3d"
    assert updated["gen3d_base_url"] == "http://127.0.0.1:9000"
    assert updated["gen3d_texture"] is False
    assert updated["gen3d_async_mode"] is False
    assert updated["has_gen3d_key"] is True
    assert "gen3d_api_key" not in updated
    assert "hy-secret" not in json.dumps(updated)
    assert updated["gen3d_mode"] == "self_hosted"
    assert updated["gen3d_provider_label"] == "腾讯混元 3D（自部署）"
    assert updated["gen3d_effective_url"] == "http://127.0.0.1:9000"

    raw = config.get_settings(tmp_path, redact=False)
    assert raw["gen3d_api_key"] == "hy-secret"
    stored = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert stored["gen3d_api_key"] == "hy-secret"

    cleared = config.update_settings(tmp_path, {"gen3d_api_key": None})
    assert cleared["has_gen3d_key"] is False
    assert config.get_settings(tmp_path, redact=False)["gen3d_api_key"] == ""

    config.update_settings(tmp_path, {"gen3d_base_url": ""})
    assert config.get_settings(tmp_path)["gen3d_effective_url"] == "http://127.0.0.1:8081"

    custom = config.update_settings(
        tmp_path, {"gen3d_provider": "custom", "gen3d_base_url": "", "gen3d_api_key": None}
    )
    assert custom["gen3d_mode"] == "unconfigured"
    assert custom["gen3d_provider_label"] == "自定义 HTTP 3D"
    assert custom["gen3d_effective_url"] == ""
    custom_live = config.update_settings(tmp_path, {"gen3d_base_url": "https://trellis.local/api"})
    assert custom_live["gen3d_mode"] == "self_hosted"
    assert custom_live["gen3d_effective_url"] == "https://trellis.local/api"

    tripo = config.update_settings(
        tmp_path,
        {"gen3d_provider": "tripo", "gen3d_base_url": "", "gen3d_api_key": "tripo-key"},
    )
    assert tripo["gen3d_mode"] == "live"
    assert tripo["gen3d_provider_label"] == "Tripo3D"
    assert tripo["gen3d_effective_url"] == "https://api.tripo3d.ai/v2/openapi"

    mock_provider = config.update_settings(tmp_path, {"gen3d_provider": "mock"})
    assert mock_provider["gen3d_mode"] == "mock"
    assert mock_provider["gen3d_provider_label"] == "3D 模拟模式"

    config.update_settings(tmp_path, {"gen3d_provider": "hunyuan3d"})
    monkeypatch.setenv("STUDIO_MOCK_3D", "1")
    assert config.get_settings(tmp_path)["gen3d_mode"] == "mock"


def test_config_meshy_api_key_backward_compatibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("STUDIO_MOCK_MESHY", raising=False)
    monkeypatch.delenv("STUDIO_MOCK_3D", raising=False)

    legacy = config.update_settings(
        tmp_path, {"gen3d_provider": "meshy", "meshy_api_key": "msy-legacy"}
    )
    assert legacy["gen3d_mode"] == "live"
    assert legacy["has_gen3d_key"] is True
    assert legacy["has_meshy_key"] is True
    assert legacy["meshy_mode"] == "live"
    assert legacy["gen3d_effective_url"] == "https://api.meshy.ai/openapi/v2"
    assert (
        config.gen3d_api_key(config.get_settings(tmp_path, redact=False)) == "msy-legacy"
    )

    with_gen3d = config.update_settings(tmp_path, {"gen3d_api_key": "gen3d-only-key"})
    assert with_gen3d["has_gen3d_key"] is True
    assert with_gen3d["gen3d_mode"] == "live"
    assert config.gen3d_api_key(config.get_settings(tmp_path, redact=False)) == "gen3d-only-key"

    fresh = tmp_path / "fresh"
    only_gen3d = config.update_settings(fresh, {"gen3d_api_key": "gen3d-key"})
    assert only_gen3d["gen3d_mode"] == "live"
    assert only_gen3d["has_gen3d_key"] is True
    assert only_gen3d["has_meshy_key"] is False
    assert config.gen3d_api_key(config.get_settings(fresh, redact=False)) == "gen3d-key"


@pytest.mark.parametrize(
    "patch",
    [
        {"gen3d_provider": "unknown"},
        {"gen3d_base_url": "ftp://example.com"},
        {"gen3d_texture": "maybe"},
        {"gen3d_async_mode": "maybe"},
        {"gen3d_api_key": 123},
    ],
)
def test_config_invalid_gen3d_settings_raise(tmp_path: Path, patch: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        config.update_settings(tmp_path, patch)
    assert not (tmp_path / "settings.json").exists()


# ---- Hunyuan3D --------------------------------------------------------------


def test_hunyuan3d_async_send_status_base64_glb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    glb = meshy.make_mock_glb("HunyuanHero")
    state: dict[str, Any] = {"status_calls": 0}
    app = FastAPI()

    @app.post("/send")
    async def send(request: Request) -> dict[str, Any]:
        state["send_auth"] = request.headers.get("authorization")
        state["payload"] = await request.json()
        return {"uid": "uid-123"}

    @app.get("/status/{uid}")
    async def status(uid: str, request: Request) -> dict[str, Any]:
        state["status_auth"] = request.headers.get("authorization")
        state["status_uid"] = uid
        state["status_calls"] += 1
        if state["status_calls"] < 2:
            return {"status": "running"}
        return {"status": "completed", "model_base64": base64.b64encode(glb).decode("ascii")}

    with _serve(app) as base:
        _configure(
            tmp_path,
            monkeypatch,
            gen3d_provider="hunyuan3d",
            gen3d_base_url=base,
            gen3d_api_key="hy-secret",
            gen3d_texture=False,
            gen3d_async_mode=True,
        )
        result = providers_3d.generate_3d(
            tmp_path, "p1", "一只骑士雕像", "knight_statue", timeout=10.0
        )

    assert result["glb_bytes"] == glb
    assert result["credits"] == 0
    assert result["provider"] == "hunyuan3d"
    assert result["provider_label"] == "腾讯混元 3D（自部署）"
    assert result["task_id"] == "uid-123"
    assert result["mock"] is False
    assert state["send_auth"] == "Bearer hy-secret"
    assert state["status_auth"] == "Bearer hy-secret"
    assert state["status_uid"] == "uid-123"
    assert state["status_calls"] >= 2
    assert "knight statue" in state["payload"]["prompt"].lower()
    assert "isolated on pure white background" in state["payload"]["prompt"].lower()
    assert "cinematic lighting" in state["payload"]["negative_prompt"].lower()
    assert result["prompt_info"]["original_prompt"] == "一只骑士雕像"
    assert state["payload"]["texture"] is False
    assert state["payload"]["type"] == "glb"


def test_hunyuan3d_falls_back_to_sync_generate_with_image(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    glb = meshy.make_mock_glb("HunyuanSync")
    state: dict[str, Any] = {"generate_calls": 0}
    app = FastAPI()

    @app.post("/send")
    async def send(request: Request) -> JSONResponse:
        state["send_auth"] = request.headers.get("authorization")
        return JSONResponse({"detail": "Not Found"}, status_code=404)

    @app.post("/generate")
    async def generate(request: Request) -> Response:
        state["generate_calls"] += 1
        state["generate_auth"] = request.headers.get("authorization")
        state["payload"] = await request.json()
        return Response(content=glb, media_type="model/gltf-binary")

    image_bytes = b"\x89PNG\r\n\x1a\nfake-image"
    image_b64 = base64.b64encode(image_bytes).decode("ascii")
    with _serve(app) as base:
        _configure(
            tmp_path,
            monkeypatch,
            gen3d_provider="hunyuan3d",
            gen3d_base_url=base,
            gen3d_api_key="hy-secret",
            gen3d_texture=True,
            gen3d_async_mode=True,
        )
        result = providers_3d.generate_3d(
            tmp_path,
            "p1",
            f"data:image/png;base64,{image_b64}",
            "hero_from_image",
            timeout=10.0,
        )

    assert result["glb_bytes"] == glb
    assert result["credits"] == 0
    assert result["provider"] == "hunyuan3d"
    assert result["task_id"] == "sync"
    assert result["mock"] is False
    assert state["send_auth"] == "Bearer hy-secret"
    assert state["generate_calls"] == 1
    assert state["generate_auth"] == "Bearer hy-secret"
    assert state["payload"]["image"] == image_b64
    assert "data:" not in state["payload"]["image"]
    assert "prompt" not in state["payload"]
    assert state["payload"]["texture"] is True
    assert state["payload"]["type"] == "glb"


# ---- Tripo3D ----------------------------------------------------------------


def test_tripo3d_upload_task_poll_and_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    glb = meshy.make_mock_glb("TripoHero")
    state: dict[str, Any] = {"poll_calls": 0}
    app = FastAPI()

    @app.post("/upload")
    async def upload(request: Request) -> dict[str, Any]:
        state["upload_auth"] = request.headers.get("authorization")
        state["upload_content_type"] = request.headers.get("content-type", "")
        state["upload_body"] = await request.body()
        return {"code": 0, "data": {"image_token": "tok-1"}}

    @app.post("/task")
    async def task(request: Request) -> dict[str, Any]:
        state["task_auth"] = request.headers.get("authorization")
        state["task_payload"] = await request.json()
        return {"code": 0, "data": {"task_id": "task-42"}}

    @app.get("/task/{task_id}")
    async def get_task(task_id: str, request: Request) -> dict[str, Any]:
        state["poll_calls"] += 1
        state["poll_auth"] = request.headers.get("authorization")
        if state["poll_calls"] < 2:
            return {"code": 0, "data": {"status": "running"}}
        base = str(request.base_url).rstrip("/")
        return {
            "code": 0,
            "data": {
                "status": "success",
                "output": {"pbr_model": f"{base}/files/model.glb"},
                "consumed_credits": 0,
            },
        }

    @app.get("/files/model.glb")
    async def download() -> Response:
        return Response(content=glb, media_type="model/gltf-binary")

    image_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake-image").decode("ascii")
    with _serve(app) as base:
        _configure(
            tmp_path,
            monkeypatch,
            gen3d_provider="tripo",
            gen3d_base_url=base,
            gen3d_api_key="tripo-secret",
            meshy_limit_credits=100,
        )
        result = providers_3d.generate_3d(
            tmp_path,
            "p1",
            f"data:image/png;base64,{image_b64}",
            "tripo_hero",
            timeout=10.0,
        )

        assert result["glb_bytes"] == glb
        assert result["credits"] == 0
        assert result["provider"] == "tripo"
        assert result["provider_label"] == "Tripo3D"
        assert result["task_id"] == "task-42"
        assert result["mock"] is False
        assert state["upload_auth"] == "Bearer tripo-secret"
        assert state["upload_content_type"].startswith("multipart/form-data")
        assert state["task_auth"] == "Bearer tripo-secret"
        assert state["task_payload"] == {
            "type": "image_to_model",
            "file": {"type": "png", "file_token": "tok-1"},
        }
        assert state["poll_auth"] == "Bearer tripo-secret"
        assert state["poll_calls"] >= 2

        ledger = meshy.read_ledger(tmp_path)
        assert len(ledger["entries"]) == 1
        assert ledger["entries"][0]["project_id"] == "p1"

        config.update_settings(tmp_path, {"meshy_limit_credits": 20})
        with pytest.raises(meshy.MeshyLimitError):
            providers_3d.generate_3d(
                tmp_path,
                "p1",
                "一只猫",
                "tripo_cat",
                timeout=5.0,
            )


# ---- Custom HTTP 3D ---------------------------------------------------------


def test_custom_http_raw_glb_json_url_and_async(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    glb = meshy.make_mock_glb("CustomChest")
    state: dict[str, Any] = {"mode": "raw", "payloads": [], "auths": []}
    app = FastAPI()

    @app.post("/custom")
    async def custom(request: Request) -> Response:
        state["payloads"].append(await request.json())
        state["auths"].append(request.headers.get("authorization"))
        base = str(request.base_url).rstrip("/")
        if state["mode"] == "raw":
            return Response(content=glb, media_type="model/gltf-binary")
        if state["mode"] == "json":
            return JSONResponse({"glb_url": f"{base}/files/model.glb"})
        return JSONResponse({"uid": "cu-1"})

    @app.get("/files/model.glb")
    async def download() -> Response:
        return Response(content=glb, media_type="model/gltf-binary")

    @app.get("/status/{uid}")
    async def status(uid: str) -> dict[str, Any]:
        return {
            "status": "completed",
            "glb_base64": base64.b64encode(glb).decode("ascii"),
        }

    with _serve(app) as base:
        _configure(
            tmp_path,
            monkeypatch,
            gen3d_provider="custom",
            gen3d_base_url=f"{base}/custom",
            gen3d_api_key="custom-key",
        )
        raw_result = providers_3d.generate_3d(tmp_path, "p1", "一个宝箱", "chest", timeout=10.0)
        assert raw_result["glb_bytes"] == glb
        assert raw_result["credits"] == 0
        assert raw_result["provider"] == "custom"
        assert raw_result["provider_label"] == "自定义 HTTP 3D"
        assert raw_result["mock"] is False
        payload = state["payloads"][-1]
        assert payload["prompt"] == "一个宝箱"
        assert payload["image"] is None
        assert payload["texture"] is True
        assert payload["type"] == "glb"
        assert payload["asset_name"] == "chest"
        assert state["auths"][-1] == "Bearer custom-key"

        state["mode"] = "json"
        json_result = providers_3d.generate_3d(tmp_path, "p1", "一个宝箱", "chest2", timeout=10.0)
        assert json_result["glb_bytes"] == glb
        assert json_result["provider"] == "custom"

        state["mode"] = "async"
        async_result = providers_3d.generate_3d(tmp_path, "p1", "一个宝箱", "chest3", timeout=10.0)
        assert async_result["glb_bytes"] == glb
        assert async_result["task_id"] == "cu-1"
        assert async_result["provider"] == "custom"


# ---- probe & /api/check -----------------------------------------------------


def test_probe_3d_provider_reachable_unreachable_and_api_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = FastAPI()

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    with _serve(app) as base:
        _configure(tmp_path, monkeypatch, gen3d_provider="hunyuan3d", gen3d_base_url=base)
        probe = providers_3d.probe_3d_provider(tmp_path)
        assert probe["provider"] == "hunyuan3d"
        assert probe["label"] == "腾讯混元 3D（自部署）"
        assert probe["mode"] == "self_hosted"
        assert probe["configured"] is True
        assert probe["reachable"] is True
        assert "已连通" in probe["status"]

        config.update_settings(tmp_path, {"gen3d_api_key": "hy-key"})
        monkeypatch.setattr(
            server.godot_builder,
            "check_environment",
            lambda: {
                "godot": "Godot 4.4.1",
                "template": "ok",
                "browser": "chromium",
                "bwrap": True,
            },
        )
        app_instance = server.create_app(data_dir=tmp_path, preview_base="http://127.0.0.1:8742")
        with TestClient(app_instance) as client:
            check_data = client.post("/api/check").json()
        assert check_data["gen3d_provider"] == "hunyuan3d"
        assert check_data["gen3d_provider_label"] == "腾讯混元 3D（自部署）"
        assert check_data["gen3d_mode"] == "self_hosted"
        assert check_data["gen3d_configured"] is True
        assert "已连通" in check_data["gen3d_status"]
        assert "meshy_configured" in check_data
        assert "meshy_mode" in check_data

    dead_port = _free_port()
    config.update_settings(tmp_path, {"gen3d_base_url": f"http://127.0.0.1:{dead_port}"})
    unreachable = providers_3d.probe_3d_provider(tmp_path)
    assert unreachable["configured"] is True
    assert unreachable["reachable"] is False
    assert "未连通" in unreachable["status"]


# ---- mock provider & agent tools -------------------------------------------


def test_mock_provider_returns_zero_credit_glb(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STUDIO_MOCK_3D", "1")
    config.update_settings(tmp_path, {"gen3d_provider": "hunyuan3d"})
    result = providers_3d.generate_3d(tmp_path, "p1", "测试模型", "mock_hunyuan", timeout=5.0)
    assert result["glb_bytes"][:4] == b"glTF"
    assert result["credits"] == 0
    assert result["provider"] == "hunyuan3d"
    assert result["mock"] is True

    config.update_settings(tmp_path, {"gen3d_provider": "mock"})
    mock_result = providers_3d.generate_3d(tmp_path, "p1", "测试模型", "mock_model", timeout=5.0)
    assert mock_result["glb_bytes"][:4] == b"glTF"
    assert mock_result["credits"] == 0
    assert mock_result["provider"] == "mock"
    assert mock_result["provider_label"] == "3D 模拟模式"
    assert mock_result["mock"] is True


def _make_ctx(tmp_path: Path, data_dir: Path) -> tools.ToolContext:
    work_dir = tmp_path / "work"
    (work_dir / "assets" / "models").mkdir(parents=True, exist_ok=True)
    media_dir = tmp_path / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    events: list[dict[str, Any]] = []
    cost = {"meshy_credits": 0}

    def add_cost(**kwargs: Any) -> None:
        cost["meshy_credits"] = int(cost.get("meshy_credits") or 0) + int(
            kwargs.get("meshy_credits") or 0
        )

    ctx = tools.ToolContext(
        data_dir=data_dir,
        project_id="p1",
        project_dir=tmp_path,
        work_dir=work_dir,
        media_dir=media_dir,
        preview_base="http://127.0.0.1:8742",
        emit=events.append,
        wait_for_approval=lambda card: {"approved": True},
        is_cancelled=lambda: False,
        add_cost=add_cost,
        set_pending_approval=lambda card: None,
        get_cost=lambda: dict(cost),
        record_build=lambda payload, commit: None,
        turn_label="测试",
    )
    ctx._test_events = events  # type: ignore[attr-defined]
    return ctx


def test_agent_tool_generate_3d_asset_and_backward_compatible_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STUDIO_MOCK_MESHY", "1")
    data_dir = tmp_path / "studio-data"
    config.update_settings(data_dir, {"auto_approve_plan": True})
    ctx = _make_ctx(tmp_path, data_dir)

    spec_names = [spec["name"] for spec in tools.tool_specs()]
    assert "generate_3d_asset" in spec_names
    assert "generate_3d_meshy" not in spec_names
    assert tools.tool_label("generate_3d_asset", {"asset_name": "hero"}) == "生成 3D 模型 hero"

    result = tools.execute_tool(
        "generate_3d_asset",
        {"prompt_or_image": "a golden knight", "asset_name": "gold_knight"},
        ctx,
    )
    assert result["ok"] is True, result
    assert result["data"]["provider"] == "meshy"
    assert result["data"]["provider_label"] == "Meshy v2"
    assert result["data"]["credits_consumed"] == meshy.ESTIMATED_CREDITS
    assert result["data"]["mock"] is True
    imported_file = ctx.work_dir / "assets" / "models" / "gold_knight.glb"
    assert imported_file.is_file()
    assert imported_file.read_bytes()[:4] == b"glTF"
    vault_items = assets.list_assets(data_dir, source="meshy")
    assert len(vault_items) == 1

    alias = tools.execute_tool(
        "generate_3d_meshy",
        {"prompt_or_image": "a blue mage", "asset_name": "blue_mage"},
        ctx,
    )
    assert alias["ok"] is True, alias
    assert alias["data"]["provider"] == "meshy"
    assert alias["data"]["credits_consumed"] == meshy.ESTIMATED_CREDITS
    assert (ctx.work_dir / "assets" / "models" / "blue_mage.glb").is_file()


def test_agent_propose_plan_attaches_provider_and_zeroes_self_hosted_credits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("STUDIO_MOCK_MESHY", raising=False)
    monkeypatch.delenv("STUDIO_MOCK_3D", raising=False)
    data_dir = tmp_path / "studio-data"
    config.update_settings(
        data_dir,
        {
            "auto_approve_plan": True,
            "gen3d_provider": "hunyuan3d",
            "gen3d_base_url": "http://127.0.0.1:8081",
        },
    )
    ctx = _make_ctx(tmp_path, data_dir)

    result = tools.execute_tool(
        "propose_plan",
        {"title": "骑士方案", "pitch": "3D 冒险", "estimated_credits": 30},
        ctx,
    )
    assert result["ok"] is True, result
    assert result["data"]["provider_3d"] == "hunyuan3d"
    assert result["data"]["provider_3d_label"] == "腾讯混元 3D（自部署）"
    assert result["data"]["estimated_credits"] == 0
    events = ctx._test_events  # type: ignore[attr-defined]
    card = next(event for event in events if event["type"] == "pitch_card")
    assert card["provider_3d"] == "hunyuan3d"
    assert card["provider_3d_label"] == "腾讯混元 3D（自部署）"
    assert card["estimated_credits"] == 0


def test_private_ip_bypasses_env_proxy() -> None:
    assert providers_3d._client_kwargs("http://10.0.16.31:8081") == {"trust_env": False}
    assert providers_3d._client_kwargs("http://192.168.1.20:8081") == {"trust_env": False}
    assert providers_3d._client_kwargs("http://172.16.0.5:8081") == {"trust_env": False}
    assert providers_3d._client_kwargs("http://127.0.0.1:8081") == {"trust_env": False}
    assert providers_3d._client_kwargs("https://api.meshy.ai/openapi/v2") == {}


def test_normalize_3d_prompt_strips_pollution_and_rewrites_via_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = (
        "stylized brass steam dragon boss, dramatic shadow, cinematic lighting, "
        "depth of field, dark background, wind shader, 8K, on a pedestal"
    )
    info = providers_3d.normalize_3d_prompt(raw, asset_name="steam_dragon")
    norm = info["normalized_prompt"]
    assert "cinematic lighting" not in norm.lower()
    assert "dramatic shadow" not in norm.lower()
    assert "depth of field" not in norm.lower()
    assert "dark background" not in norm.lower()
    assert "wind shader" not in norm.lower()
    assert "8k" not in norm.lower()
    assert "pedestal" not in norm.lower()
    assert "isolated on pure white background" in norm.lower()
    assert "no cast shadow" in norm.lower()
    assert info["negative_prompt"] == providers_3d.DEFAULT_3D_NEGATIVE_PROMPT
    assert info["rewritten_by_llm"] is False
    assert len(info["stripped_terms"]) >= 5

    # Verify live LLM rewrite path for Chinese prompts
    llm_app = FastAPI()
    captured: dict[str, Any] = {}

    @llm_app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> dict[str, Any]:
        captured["body"] = await request.json()
        return {
            "choices": [
                {
                    "message": {
                        "content": (
                            "ornate brass clockwork dragon boss with glowing amber core, "
                            "stylized PBR armor plates, bold silhouette, dramatic shadow"
                        )
                    }
                }
            ]
        }

    with _serve(llm_app) as llm_base:
        monkeypatch.delenv("STUDIO_MOCK_LLM", raising=False)
        live_settings = {
            "llm_protocol": "openai",
            "llm_base_url": f"{llm_base}/v1",
            "llm_api_key": "test-key",
            "llm_model": "deepseek-chat",
        }
        zh_info = providers_3d.normalize_3d_prompt(
            "一个霸气的蒸汽朋克黄铜发条巨龙 Boss，带琥珀核心",
            asset_name="clockwork_dragon",
            settings=live_settings,
        )
    assert zh_info["rewritten_by_llm"] is True
    assert "clockwork dragon" in zh_info["normalized_prompt"].lower()
    assert "dramatic shadow" not in zh_info["normalized_prompt"].lower()
    assert "isolated on pure white background" in zh_info["normalized_prompt"].lower()
    assert captured["body"]["model"] == "deepseek-chat"
