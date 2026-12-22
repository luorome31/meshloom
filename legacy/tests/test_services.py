"""Tests for harness.services (offline planning, budget ledger, providers)."""

from __future__ import annotations

import json
import json as jsonlib
import sys
import threading
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from harness import services  # noqa: E402

FAKE_PLAN = {
    "title": "钥匙开锁挑战",
    "subject": "红色金属钥匙",
    "features": "红色金属钥匙，轮廓清晰，带齿状标志部件",
    "color": "#d22828",
    "role": "item",
    "actions": "被拾取、插入锁孔",
    "core_action": True,
    "mechanic": "unlock",
    "camera": "follow",
    "world": "小型封闭房间，尽头设置锁门",
    "controls": "WASD 移动，鼠标转向，空格互动，R 重开",
    "goal": "找到并拾取钥匙，打开锁门",
    "rules": "拾取钥匙后靠近锁门按空格开锁",
    "success": "锁门打开，显示解锁成功",
    "failure": "时间耗尽仍未开锁",
    "restart": "按 R 重新开始一局",
    "speed": 4.5,
    "duration": 90,
    "count": 1,
    "checks": ["检查钥匙外观", "检查开锁流程"],
    "reductions": "装饰细节简化，保留轮廓与主色",
}


class FakeResp:
    def __init__(self, status_code=200, data=None, text=None, content=b""):
        self.status_code = status_code
        self._data = data
        if text is not None:
            self.text = text
        elif data is not None:
            self.text = json.dumps(data, ensure_ascii=False)
        else:
            self.text = ""
        self.content = content

    def json(self):
        if self._data is None:
            raise ValueError("no json body")
        return self._data


def make_image(path: Path, color=(210, 40, 40), size=(96, 96), transparent=False) -> Path:
    if transparent:
        image = Image.new("RGBA", size, (255, 255, 255, 0))
        fill = (*color, 255)
    else:
        image = Image.new("RGB", size, (255, 255, 255))
        fill = color
    draw = ImageDraw.Draw(image)
    draw.rectangle(
        [size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4],
        fill=fill,
    )
    image.save(path)
    return path


def configure_live(root: Path, **overrides):
    patch = {
        "mode": "live",
        "openai_key": "sk-test-secret-key",
        "meshy_key": "ms-test-secret-key",
        "vision_model": "vision-model",
        "plan_model": "plan-model",
        "code_model": "code-model",
        "allow_plan": True,
        "allow_code": True,
        "allow_meshy": True,
        "input_price": 1_000_000.0,
        "output_price": 1_000_000.0,
        "meshy_price": 30.0,
    }
    patch.update(overrides)
    return services.configure(root, patch)


def openai_success(content: str, prompt_tokens: int, completion_tokens: int):
    return FakeResp(
        200,
        {
            "choices": [{"message": {"content": content}}],
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
            },
        },
    )


# ---------------------------------------------------------------------------
# Offline / settings / budget basics
# ---------------------------------------------------------------------------


def test_offline_plan_supports_chinese_and_english_and_is_free(tmp_path):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")

    plan = services.plan(root, "p1", "op-cn", image, "用这把钥匙开锁")
    assert plan["role"] == "item"
    assert plan["mechanic"] == "unlock"
    assert plan["color"] == "#d22828"
    assert set(plan.keys()) == set(services.PLAN_KEYS)
    assert plan["speed"] > 0
    assert isinstance(plan["duration"], int)
    assert isinstance(plan["count"], int)
    assert isinstance(plan["core_action"], bool)
    assert isinstance(plan["checks"], list) and plan["checks"]
    assert all(isinstance(item, str) and item for item in plan["checks"])

    car = services.plan(root, "p1", "op-car", image, "a red car for a racing game")
    assert car["role"] == "vehicle"
    assert car["mechanic"] == "race"

    enemy = services.plan(root, "p1", "op-enemy", image, "avoid monsters in the dark")
    assert enemy["role"] == "enemy"
    assert enemy["mechanic"] == "avoid"

    player = services.plan(root, "p1", "op-player", image, "操控角色收集金币")
    assert player["role"] == "player"
    assert player["mechanic"] == "collect"

    key_en = services.plan(root, "p1", "op-key", image, "a golden key to unlock a door")
    assert key_en["role"] == "item"
    assert key_en["mechanic"] == "unlock"

    assert services.quote(root) == {"plan": 0.0, "code": 0.0, "meshy": 0.0}
    assert services.ledger(root, "p1") == []
    assert services.code(root, "p1", "code-1", plan, "加速", "") == ""
    dest = tmp_path / "out.glb"
    assert services.mesh(root, "p1", "mesh-1", image, dest) is False
    assert not dest.exists()
    checked = services.check(root)
    assert isinstance(checked["openai"], str) and isinstance(checked["meshy"], str)

    with pytest.raises(ValueError):
        services.plan(root, "p1", "missing", tmp_path / "missing.png", "钥匙")


def test_settings_redaction_and_validation(tmp_path):
    root = tmp_path / "data"
    initial = services.settings(root)
    assert initial["mode"] == "offline"
    assert initial["openai_key"] == "" and initial["meshy_key"] == ""
    assert initial["has_openai_key"] is False and initial["has_meshy_key"] is False
    assert initial["allow_plan"] is False
    assert initial["openai_limit"] is None and initial["meshy_limit"] is None

    updated = services.configure(
        root,
        {
            "mode": "live",
            "openai_key": " sk-secret ",
            "meshy_key": "ms-secret",
            "allow_plan": True,
            "openai_limit": 10,
            "meshy_limit": 50,
            "input_price": 1.5,
            "output_price": 3,
            "meshy_price": 20,
            "vision_model": "v-model",
        },
    )
    assert updated["openai_key"] == "" and updated["meshy_key"] == ""
    assert updated["has_openai_key"] is True and updated["has_meshy_key"] is True
    dumped = json.dumps(updated, ensure_ascii=False)
    assert "sk-secret" not in dumped and "ms-secret" not in dumped
    assert updated["vision_model"] == "v-model"
    assert updated["openai_limit"] == 10.0 and updated["meshy_price"] == 20.0

    # Empty key in a redacted round-trip patch must not wipe the stored key.
    again = services.configure(root, {"openai_key": "", "allow_code": True})
    assert again["has_openai_key"] is True and again["allow_code"] is True
    assert services.settings(root)["has_openai_key"] is True

    for bad in (
        {"mode": "invalid"},
        {"input_price": -1},
        {"output_price": None},
        {"meshy_price": float("nan")},
        {"allow_plan": "yes"},
        {"vision_model": ""},
        {"openai_limit": -5},
        {"openai_key": 123},
    ):
        with pytest.raises(ValueError):
            services.configure(root, bad)


def test_budget_units_defaults_and_limits(tmp_path):
    root = tmp_path / "data"
    services.configure(root, {"openai_limit": 5.0, "meshy_limit": 100.0})
    services.init_budget(root, "p1", {"openai": None, "meshy": None})
    b = services.budget(root, "p1")
    assert b["openai"] == {
        "limit": 5.0,
        "spent": 0.0,
        "reserved": 0.0,
        "available": 5.0,
        "unit": "USD",
        "blocked": False,
    }
    assert b["meshy"]["limit"] == 100.0
    assert b["meshy"]["unit"] == "credits"
    assert b["meshy"]["available"] == 100.0
    assert b["meshy"]["blocked"] is False

    services.set_limits(root, "p1", {"meshy": 0})
    b = services.budget(root, "p1")
    assert b["meshy"]["limit"] == 0.0
    assert b["meshy"]["available"] == 0.0
    assert b["meshy"]["blocked"] is True
    assert b["openai"]["limit"] == 5.0

    # Changing settings defaults must not retroactively alter existing projects.
    services.configure(root, {"meshy_limit": 250.0})
    assert services.budget(root, "p1")["meshy"]["limit"] == 0.0

    services.init_budget(root, "p2", {"openai": 1.5, "meshy": None})
    b2 = services.budget(root, "p2")
    assert b2["openai"]["limit"] == 1.5 and b2["meshy"]["limit"] == 250.0

    services.init_budget(root, "p3", {})
    b3 = services.budget(root, "p3")
    assert b3["openai"]["limit"] == 5.0 and b3["meshy"]["limit"] == 250.0

    services.set_limits(root, "p2", {"openai": None})
    b2 = services.budget(root, "p2")
    assert b2["openai"]["limit"] is None
    assert b2["openai"]["available"] is None
    assert b2["openai"]["blocked"] is True

    # init_budget is idempotent for an existing project.
    services.init_budget(root, "p2", {"openai": 999.0, "meshy": 999.0})
    assert services.budget(root, "p2")["openai"]["limit"] is None


def test_live_requires_authorization_and_keys_without_network(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    sent = []

    def forbidden_post(*args, **kwargs):
        sent.append(args)
        raise AssertionError("unauthorized request must not be sent")

    monkeypatch.setattr(services.requests, "post", forbidden_post)
    services.configure(
        root,
        {
            "mode": "live",
            "allow_plan": True,
            "allow_code": True,
            "allow_meshy": True,
        },
    )
    services.init_budget(root, "p", {"openai": 1000, "meshy": 1000})

    with pytest.raises(ValueError) as exc:
        services.plan(root, "p", "op", image, "钥匙")
    assert "API Key" in str(exc.value)
    with pytest.raises(ValueError) as exc:
        services.code(root, "p", "op", FAKE_PLAN, "加速", "")
    assert "API Key" in str(exc.value)
    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "op", image, tmp_path / "x.glb")
    assert "API Key" in str(exc.value)

    services.configure(
        root,
        {
            "openai_key": "sk",
            "meshy_key": "ms",
            "allow_plan": False,
            "allow_code": False,
            "allow_meshy": False,
        },
    )
    with pytest.raises(ValueError) as exc:
        services.plan(root, "p", "op", image, "钥匙")
    assert "授权" in str(exc.value)
    with pytest.raises(ValueError) as exc:
        services.code(root, "p", "op", FAKE_PLAN, "加速", "")
    assert "授权" in str(exc.value)
    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "op", image, tmp_path / "x.glb")
    assert "授权" in str(exc.value)
    assert sent == []


def test_live_quote_upper_bounds(tmp_path):
    root = tmp_path / "data"
    services.configure(root, {"mode": "offline"})
    assert services.quote(root) == {"plan": 0.0, "code": 0.0, "meshy": 0.0}
    configure_live(root)
    q = services.quote(root)
    assert q == {"plan": 29500.0, "code": 20000.0, "meshy": 30.0}


# ---------------------------------------------------------------------------
# OpenAI live flows
# ---------------------------------------------------------------------------


def test_live_plan_settles_actual_usage_and_caches(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p1", {"openai": 100000, "meshy": 1000})
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        assert headers["Authorization"].startswith("Bearer ")
        if json["model"] == "vision-model":
            parts = json["messages"][1]["content"]
            assert any(
                part.get("type") == "image_url"
                and part["image_url"]["url"].startswith("data:image/")
                for part in parts
            )
            return openai_success("红色金属钥匙，带齿状部件", 100, 20)
        assert json["model"] == "plan-model"
        content = "```json\n" + jsonlib.dumps(FAKE_PLAN, ensure_ascii=False) + "\n```"
        return openai_success(content, 200, 30)

    monkeypatch.setattr(services.requests, "post", fake_post)

    plan = services.plan(root, "p1", "plan-1", image, "用钥匙开锁")
    assert plan["title"] == "钥匙开锁挑战"
    assert plan["role"] == "item" and plan["mechanic"] == "unlock"
    assert len(calls) == 2

    entries = services.ledger(root, "p1")
    assert [e["op"] for e in entries] == ["plan-1:vision", "plan-1:plan"]
    assert all(e["status"] == "settled" for e in entries)
    assert entries[0]["amount"] == pytest.approx(120.0)
    assert entries[1]["amount"] == pytest.approx(230.0)
    assert entries[0]["service"] == "openai"

    b = services.budget(root, "p1")
    assert b["openai"]["spent"] == pytest.approx(350.0)
    assert b["openai"]["reserved"] == 0.0
    assert b["openai"]["available"] == pytest.approx(100000.0 - 350.0)
    assert b["meshy"]["spent"] == 0.0

    # Same op is idempotent: cached result, no extra HTTP and no extra charge.
    cached = services.plan(root, "p1", "plan-1", image, "用钥匙开锁")
    assert cached == plan
    assert len(calls) == 2
    assert services.budget(root, "p1")["openai"]["spent"] == pytest.approx(350.0)


def test_live_plan_budget_block_then_resume_reuses_vision(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    # Covers the vision upper bound (9500) but not the plan call (20000).
    services.init_budget(root, "p1", {"openai": 15000, "meshy": 100})
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json["model"])
        if json["model"] == "vision-model":
            return openai_success("红色钥匙", 100, 20)
        return openai_success(jsonlib.dumps(FAKE_PLAN, ensure_ascii=False), 200, 30)

    monkeypatch.setattr(services.requests, "post", fake_post)

    with pytest.raises(ValueError) as exc:
        services.plan(root, "p1", "plan-resume", image, "钥匙开锁")
    message = str(exc.value)
    assert "预算不足" in message and "还差" in message
    assert calls == ["vision-model"]

    entries = services.ledger(root, "p1")
    assert len(entries) == 1
    assert entries[0]["op"] == "plan-resume:vision"
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(120.0)
    assert services.budget(root, "p1")["openai"]["reserved"] == 0.0

    services.set_limits(root, "p1", {"openai": 100000})
    plan = services.plan(root, "p1", "plan-resume", image, "钥匙开锁")
    assert plan["title"] == "钥匙开锁挑战"
    assert calls == ["vision-model", "plan-model"]
    entries = services.ledger(root, "p1")
    assert [e["op"] for e in entries] == ["plan-resume:vision", "plan-resume:plan"]
    assert entries[1]["status"] == "settled"
    assert entries[1]["amount"] == pytest.approx(230.0)
    assert services.budget(root, "p1")["openai"]["spent"] == pytest.approx(350.0)


def test_live_plan_no_limit_blocks_without_sending(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p1", {"openai": None, "meshy": None})

    def forbidden_post(*args, **kwargs):
        raise AssertionError("must not send without a limit")

    monkeypatch.setattr(services.requests, "post", forbidden_post)
    with pytest.raises(ValueError) as exc:
        services.plan(root, "p1", "op", image, "钥匙")
    assert "未设置" in str(exc.value)
    assert services.ledger(root, "p1") == []


def test_openai_timeout_keeps_reserve_and_does_not_resend(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 100000, "meshy": 100})
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json["model"])
        raise services.requests.Timeout("simulated timeout")

    monkeypatch.setattr(services.requests, "post", fake_post)

    with pytest.raises(ValueError) as exc:
        services.plan(root, "p", "op-timeout", image, "钥匙")
    assert "回执不明" in str(exc.value)
    assert len(calls) == 1

    entries = services.ledger(root, "p")
    assert len(entries) == 1
    assert entries[0]["op"] == "op-timeout:vision"
    assert entries[0]["status"] == "unknown"
    assert entries[0]["reserved"] == pytest.approx(9500.0)
    b = services.budget(root, "p")
    assert b["openai"]["reserved"] == pytest.approx(9500.0)
    assert b["openai"]["spent"] == 0.0

    # Retrying the same op must not blindly resend.
    with pytest.raises(ValueError):
        services.plan(root, "p", "op-timeout", image, "钥匙")
    assert len(calls) == 1

    services.settle_manual(root, "p", "op-timeout:vision", 12.5)
    services.settle_manual(root, "p", "op-timeout:vision", 12.5)
    b = services.budget(root, "p")
    assert b["openai"]["spent"] == pytest.approx(12.5)
    assert b["openai"]["reserved"] == 0.0
    assert b["openai"]["available"] == pytest.approx(100000.0 - 12.5)


def test_live_plan_invalid_json_still_settles_actual_usage(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 100000, "meshy": 100})

    def fake_post(url, headers=None, json=None, timeout=None):
        if json["model"] == "vision-model":
            return openai_success("红色钥匙", 10, 5)
        return openai_success("这不是 JSON", 20, 10)

    monkeypatch.setattr(services.requests, "post", fake_post)
    with pytest.raises(ValueError) as exc:
        services.plan(root, "p", "op-bad", image, "钥匙")
    assert "JSON" in str(exc.value)
    entries = services.ledger(root, "p")
    assert [e["status"] for e in entries] == ["settled", "settled"]
    assert entries[0]["amount"] == pytest.approx(15.0)
    assert entries[1]["amount"] == pytest.approx(30.0)
    assert services.budget(root, "p")["openai"]["spent"] == pytest.approx(45.0)
    assert services.budget(root, "p")["openai"]["reserved"] == 0.0


def test_live_code_returns_body_only_and_is_idempotent(tmp_path, monkeypatch):
    root = tmp_path / "data"
    configure_live(root)
    services.init_budget(root, "p", {"openai": 100000, "meshy": 100})
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        content = (
            "```gdscript\n"
            "func tick(delta: float) -> void:\n"
            "\tgame.speed += 1.0\n"
            "\tif game.score >= 3:\n"
            "\t\tgame.finish(true)\n"
            "```"
        )
        return openai_success(content, 50, 40)

    monkeypatch.setattr(services.requests, "post", fake_post)
    body = services.code(root, "p", "code-1", FAKE_PLAN, "把移速提高 20%", "context")
    assert "game.speed += 1.0" in body
    assert "func tick" not in body
    assert "```" not in body
    assert body.splitlines()[0] == "game.speed += 1.0"
    assert "\tgame.finish(true)" in body
    assert len(calls) == 1

    entries = services.ledger(root, "p")
    assert len(entries) == 1
    assert entries[0]["op"] == "code-1"
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(90.0)

    body2 = services.code(root, "p", "code-1", FAKE_PLAN, "把移速提高 20%", "context")
    assert body2 == body
    assert len(calls) == 1
    assert services.budget(root, "p")["openai"]["spent"] == pytest.approx(90.0)


def test_live_code_rejects_empty_body_and_charges(tmp_path, monkeypatch):
    root = tmp_path / "data"
    configure_live(root)
    services.init_budget(root, "p", {"openai": 100000, "meshy": 100})

    def fake_post(url, headers=None, json=None, timeout=None):
        return openai_success("   ", 10, 0)

    monkeypatch.setattr(services.requests, "post", fake_post)
    with pytest.raises(ValueError) as exc:
        services.code(root, "p", "code-empty", FAKE_PLAN, "实现规则", "")
    assert "函数体" in str(exc.value)
    entries = services.ledger(root, "p")
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Meshy live flows
# ---------------------------------------------------------------------------


def test_mesh_pending_resume_download_and_settle_once(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000, "meshy": 100})
    state = {"posts": 0, "polls": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        assert "image-to-3d" in url
        assert json["image_url"].startswith("data:image/")
        state["posts"] += 1
        assert json["texture_model"] == "meshy-7"
        return FakeResp(202, {"id": "task-abc"})

    def fake_get(url, headers=None, timeout=None, params=None):
        if url == "https://api.meshy.ai/openapi/v2/tasks/task-abc":
            state["polls"] += 1
            if state["polls"] == 1:
                return FakeResp(
                    200,
                    {
                        "id": "task-abc",
                        "status": "IN_PROGRESS",
                        "consumed_credits": None,
                    },
                )
            return FakeResp(
                200,
                {
                    "id": "task-abc",
                    "status": "SUCCEEDED",
                    "consumed_credits": 30,
                    "output": {"model_urls": {"glb": "https://cdn.example/task-abc.glb"}},
                },
            )
        if url == "https://cdn.example/task-abc.glb":
            return FakeResp(200, content=b"glTF-test-binary")
        raise AssertionError(f"unexpected GET {url}")

    monkeypatch.setattr(services.requests, "post", fake_post)
    monkeypatch.setattr(services.requests, "get", fake_get)
    dest = tmp_path / "out" / "model.glb"

    with pytest.raises(services.Pending) as exc:
        services.mesh(root, "p", "mesh-1", image, dest)
    assert isinstance(exc.value, ValueError)
    assert "处理中" in str(exc.value)
    assert state["posts"] == 1 and state["polls"] == 1
    assert not dest.exists()

    entries = services.ledger(root, "p")
    assert len(entries) == 1
    assert entries[0]["op"] == "mesh-1"
    assert entries[0]["status"] == "pending"
    assert entries[0]["task_id"] == "task-abc"
    assert entries[0]["reserved"] == pytest.approx(30.0)
    b = services.budget(root, "p")
    assert b["meshy"]["reserved"] == pytest.approx(30.0)
    assert b["meshy"]["available"] == pytest.approx(70.0)

    assert services.mesh(root, "p", "mesh-1", image, dest) is True
    assert dest.read_bytes() == b"glTF-test-binary"
    assert state["posts"] == 1 and state["polls"] == 2

    entries = services.ledger(root, "p")
    assert len(entries) == 1
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(30.0)
    assert entries[0]["reserved"] == 0.0
    assert entries[0]["task_id"] == "task-abc"
    b = services.budget(root, "p")
    assert b["meshy"]["spent"] == pytest.approx(30.0)
    assert b["meshy"]["reserved"] == 0.0
    assert b["meshy"]["available"] == pytest.approx(70.0)

    dest2 = tmp_path / "out2" / "model.glb"
    assert services.mesh(root, "p", "mesh-1", image, dest2) is True
    assert dest2.read_bytes() == b"glTF-test-binary"
    assert state["posts"] == 1 and state["polls"] == 2
    assert services.budget(root, "p")["meshy"]["spent"] == pytest.approx(30.0)


def test_mesh_failed_releases_reserve_and_allows_retry(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000, "meshy": 100})
    state = {"posts": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        state["posts"] += 1
        return FakeResp(200, {"result": f"task-{state['posts']}"})

    def fake_get(url, headers=None, timeout=None, params=None):
        if url.endswith("/task-1"):
            return FakeResp(
                200,
                {
                    "id": "task-1",
                    "status": "FAILED",
                    "consumed_credits": 0,
                    "task_error": {"message": "生成失败"},
                },
            )
        if url.endswith("/task-2"):
            return FakeResp(200, {"id": "task-2", "status": "PENDING"})
        raise AssertionError(url)

    monkeypatch.setattr(services.requests, "post", fake_post)
    monkeypatch.setattr(services.requests, "get", fake_get)

    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "mesh-fail", image, tmp_path / "a.glb")
    assert "失败" in str(exc.value)
    entries = services.ledger(root, "p")
    assert entries[0]["status"] == "failed"
    assert entries[0]["reserved"] == 0.0
    b = services.budget(root, "p")
    assert b["meshy"]["reserved"] == 0.0 and b["meshy"]["spent"] == 0.0

    with pytest.raises(services.Pending):
        services.mesh(root, "p", "mesh-fail", image, tmp_path / "a.glb")
    assert state["posts"] == 2
    entries = services.ledger(root, "p")
    assert entries[0]["status"] == "pending"
    assert entries[0]["task_id"] == "task-2"
    assert entries[0]["reserved"] == pytest.approx(30.0)


def test_mesh_submit_timeout_keeps_reserve_and_manual_settle_is_idempotent(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000, "meshy": 100})
    state = {"posts": 0, "gets": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        state["posts"] += 1
        raise services.requests.Timeout("submit timed out")

    def fake_get(url, headers=None, timeout=None, params=None):
        state["gets"] += 1
        raise AssertionError("no task id was returned, reconcile must not guess")

    monkeypatch.setattr(services.requests, "post", fake_post)
    monkeypatch.setattr(services.requests, "get", fake_get)

    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "mesh-timeout", image, tmp_path / "a.glb")
    assert "回执不明" in str(exc.value)
    assert state["posts"] == 1
    entries = services.ledger(root, "p")
    assert entries[0]["status"] == "unknown"
    assert entries[0]["task_id"] is None
    assert entries[0]["reserved"] == pytest.approx(30.0)

    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "mesh-timeout", image, tmp_path / "a.glb")
    assert "不会重复提交" in str(exc.value)
    assert state["posts"] == 1

    entries = services.reconcile(root, "p")
    assert entries[0]["status"] == "unknown"
    assert entries[0]["reserved"] == pytest.approx(30.0)
    assert state["gets"] == 0

    services.settle_manual(root, "p", "mesh-timeout", 20.0)
    services.settle_manual(root, "p", "mesh-timeout", 20.0)
    b = services.budget(root, "p")
    assert b["meshy"]["spent"] == pytest.approx(20.0)
    assert b["meshy"]["reserved"] == 0.0
    assert b["meshy"]["available"] == pytest.approx(80.0)
    entries = services.ledger(root, "p")
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(20.0)

    with pytest.raises(ValueError):
        services.settle_manual(root, "p", "does-not-exist", 1.0)


def test_reconcile_settles_pending_and_duplicate_receipts(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000, "meshy": 100})
    state = {"polls": 0, "reconcile_gets": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        return FakeResp(200, {"result": "task-r"})

    def fake_get(url, headers=None, timeout=None, params=None):
        if url.endswith("/task-r"):
            if state["polls"] == 0:
                state["polls"] += 1
                return FakeResp(
                    200,
                    {
                        "id": "task-r",
                        "status": "IN_PROGRESS",
                        "consumed_credits": None,
                    },
                )
            state["reconcile_gets"] += 1
            return FakeResp(
                200,
                {
                    "id": "task-r",
                    "status": "SUCCEEDED",
                    "consumed_credits": 30,
                    "model_urls": {"glb": "https://cdn.example/task-r.glb"},
                },
            )
        raise AssertionError(url)

    monkeypatch.setattr(services.requests, "post", fake_post)
    monkeypatch.setattr(services.requests, "get", fake_get)

    with pytest.raises(services.Pending):
        services.mesh(root, "p", "mesh-r", image, tmp_path / "r.glb")
    assert state["reconcile_gets"] == 0

    entries = services.reconcile(root, "p")
    assert state["reconcile_gets"] == 1
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(30.0)
    assert entries[0]["reserved"] == 0.0
    b = services.budget(root, "p")
    assert b["meshy"]["spent"] == pytest.approx(30.0)
    assert b["meshy"]["reserved"] == 0.0

    # Duplicate receipts / repeated reconcile must not double count.
    entries = services.reconcile(root, "p")
    assert state["reconcile_gets"] == 1
    assert entries[0]["amount"] == pytest.approx(30.0)
    services.settle_manual(root, "p", "mesh-r", 30.0)
    services.settle_manual(root, "p", "mesh-r", 30.0)
    assert services.budget(root, "p")["meshy"]["spent"] == pytest.approx(30.0)


def test_mesh_success_without_consumed_credits_waits_for_reconcile(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000, "meshy": 100})
    state = {"phase": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        return FakeResp(200, {"result": "task-c"})

    def fake_get(url, headers=None, timeout=None, params=None):
        if url.endswith("/task-c"):
            state["phase"] += 1
            if state["phase"] == 1:
                return FakeResp(
                    200,
                    {
                        "id": "task-c",
                        "status": "SUCCEEDED",
                        "consumed_credits": None,
                        "model_urls": {"glb": "https://cdn.example/task-c.glb"},
                    },
                )
            return FakeResp(
                200,
                {
                    "id": "task-c",
                    "status": "SUCCEEDED",
                    "consumed_credits": 30,
                    "model_urls": {"glb": "https://cdn.example/task-c.glb"},
                },
            )
        if url == "https://cdn.example/task-c.glb":
            return FakeResp(200, content=b"glTF-c")
        raise AssertionError(url)

    monkeypatch.setattr(services.requests, "post", fake_post)
    monkeypatch.setattr(services.requests, "get", fake_get)
    dest = tmp_path / "c.glb"

    assert services.mesh(root, "p", "mesh-c", image, dest) is True
    assert dest.read_bytes() == b"glTF-c"
    entries = services.ledger(root, "p")
    assert entries[0]["status"] == "pending"
    assert entries[0]["amount"] == 0.0
    assert entries[0]["reserved"] == pytest.approx(30.0)
    b = services.budget(root, "p")
    assert b["meshy"]["reserved"] == pytest.approx(30.0)
    assert b["meshy"]["spent"] == 0.0

    entries = services.reconcile(root, "p")
    assert entries[0]["status"] == "settled"
    assert entries[0]["amount"] == pytest.approx(30.0)
    assert entries[0]["reserved"] == 0.0
    b = services.budget(root, "p")
    assert b["meshy"]["spent"] == pytest.approx(30.0)
    assert b["meshy"]["reserved"] == 0.0


def test_mesh_no_limit_and_units_do_not_borrow(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000.0, "meshy": None})
    posts = []

    def fake_post(*args, **kwargs):
        posts.append(args)
        raise AssertionError("must not send without a Meshy limit")

    monkeypatch.setattr(services.requests, "post", fake_post)
    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "m1", image, tmp_path / "m1.glb")
    assert "未设置" in str(exc.value)
    assert posts == []

    services.set_limits(root, "p", {"meshy": 0})
    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "m2", image, tmp_path / "m2.glb")
    assert "预算不足" in str(exc.value)
    assert posts == []
    b = services.budget(root, "p")
    assert b["openai"]["limit"] == 1000.0
    assert b["meshy"]["limit"] == 0.0 and b["meshy"]["blocked"] is True
    assert services.ledger(root, "p") == []


def test_concurrent_mesh_budget_race_and_gap(tmp_path, monkeypatch):
    root = tmp_path / "data"
    image = make_image(tmp_path / "ref.png")
    configure_live(root)
    services.init_budget(root, "p", {"openai": 1000, "meshy": 100})

    lock = threading.Lock()
    started = threading.Event()
    release = threading.Event()
    mode = {"phase": "prior", "posts": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        if mode["phase"] == "prior":
            return FakeResp(200, {"result": "task-prior"})
        with lock:
            mode["posts"] += 1
        started.set()
        release.wait(timeout=5)
        return FakeResp(200, {"result": "task-new"})

    def fake_get(url, headers=None, timeout=None, params=None):
        if url.endswith("/task-prior"):
            return FakeResp(
                200,
                {
                    "id": "task-prior",
                    "status": "SUCCEEDED",
                    "consumed_credits": 50,
                    "model_urls": {"glb": "https://cdn.example/prior.glb"},
                },
            )
        if url == "https://cdn.example/prior.glb":
            return FakeResp(200, content=b"prior-glb")
        if url.endswith("/task-new"):
            return FakeResp(200, {"id": "task-new", "status": "IN_PROGRESS"})
        raise AssertionError(url)

    monkeypatch.setattr(services.requests, "post", fake_post)
    monkeypatch.setattr(services.requests, "get", fake_get)

    assert services.mesh(root, "p", "prior", image, tmp_path / "prior.glb") is True
    b = services.budget(root, "p")
    assert b["meshy"]["spent"] == pytest.approx(50.0)
    assert b["meshy"]["available"] == pytest.approx(50.0)

    # A 50-credit charge on a 30-credit hold freezes further spending.
    assert b["meshy"]["blocked"]
    with pytest.raises(ValueError, match="超出预留"):
        services.mesh(root, "p", "before-review", image, tmp_path / "held.glb")
    services.set_limits(root, "p", {"meshy": 100})
    mode["phase"] = "race"
    errors: dict[str, BaseException] = {}
    results: dict[str, bool] = {}

    def worker(op: str):
        try:
            results[op] = services.mesh(root, "p", op, image, tmp_path / f"{op}.glb")
        except BaseException as exc:  # noqa: BLE001
            errors[op] = exc

    first = threading.Thread(target=worker, args=("op-a",))
    first.start()
    assert started.wait(timeout=5)

    # While op-a holds its 30-credit reservation, op-b must be blocked by 10.
    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "op-b", image, tmp_path / "op-b.glb")
    message = str(exc.value)
    assert "预算不足" in message and "还差" in message and "10" in message

    release.set()
    first.join(timeout=5)
    assert isinstance(errors.get("op-a"), services.Pending)
    assert mode["posts"] == 1

    by_op = {entry["op"]: entry for entry in services.ledger(root, "p")}
    assert by_op["prior"]["status"] == "settled"
    assert by_op["op-a"]["status"] == "pending"
    assert by_op["op-a"]["reserved"] == pytest.approx(30.0)
    assert "op-b" not in by_op
    b = services.budget(root, "p")
    assert b["meshy"]["spent"] == pytest.approx(50.0)
    assert b["meshy"]["reserved"] == pytest.approx(30.0)
    assert b["meshy"]["available"] == pytest.approx(20.0)

    # Retrying op-b is still blocked and never reaches the provider.
    with pytest.raises(ValueError) as exc:
        services.mesh(root, "p", "op-b", image, tmp_path / "op-b.glb")
    assert "还差" in str(exc.value)
    assert mode["posts"] == 1


def test_check_live_is_non_billable(tmp_path, monkeypatch):
    root = tmp_path / "data"
    configure_live(root, openai_limit=5.0, meshy_limit=10.0)
    urls = []

    def fake_get(url, headers=None, timeout=None, params=None):
        urls.append(url)
        return FakeResp(200, {"data": []})

    def forbidden_post(*args, **kwargs):
        raise AssertionError("check must not call billable endpoints")

    monkeypatch.setattr(services.requests, "get", fake_get)
    monkeypatch.setattr(services.requests, "post", forbidden_post)
    checked = services.check(root)
    assert "可用" in checked["openai"]
    assert "可用" in checked["meshy"]
    assert any("/v1/models" in url for url in urls)
    assert any("image-to-3d" in url for url in urls)
    assert services.ledger(root, "p") == []
