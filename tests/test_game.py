"""harness.game 与 harness/template 的单元测试与可选 Godot 集成测试。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import wave
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from harness import game

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "harness" / "template"


# ---------------------------------------------------------------------------
# 测试辅助
# ---------------------------------------------------------------------------

def _base_plan(**overrides) -> dict:
    plan = {
        "title": "星光收集者",
        "subject": "小蓝",
        "features": "蓝色身体、圆眼睛",
        "color": "#4fc3f7",
        "role": "player",
        "actions": "奔跑、跳跃",
        "core_action": True,
        "mechanic": "collect",
        "camera": "follow",
        "world": "森林草地",
        "controls": "WASD 移动，鼠标旋转视角",
        "goal": "在限定时间内收集全部 4 个发光目标",
        "rules": "触碰发光目标即可收集",
        "success": "集齐目标",
        "failure": "时间耗尽",
        "restart": "按 R 重新开始",
        "speed": 5.5,
        "duration": 45,
        "count": 4,
        "checks": ["能移动并收集目标", "结算后可重开"],
        "reductions": "无",
    }
    plan.update(overrides)
    return plan


def _make_image(path: Path, color=(40, 120, 220), accent=(255, 180, 40), size=128) -> Path:
    img = Image.new("RGB", (size, size), color)
    draw = ImageDraw.Draw(img)
    draw.ellipse((size // 4, size // 8, size * 3 // 4, size * 5 // 8), fill=accent)
    draw.rectangle((size * 3 // 8, size * 5 // 8, size * 5 // 8, size * 7 // 8), fill=(230, 60, 60))
    img.save(path, format="PNG")
    return path


def _make_glb(path: Path) -> Path:
    """生成一个可被 GLTFDocument 解析的最小 GLB（带材质与法线）。"""
    pos = [(-0.5, 0.0, 0.0), (0.5, 0.0, 0.0), (0.0, 1.0, 0.2)]
    norm = [(0.0, 0.0, 1.0)] * 3
    pos_b = b"".join(struct.pack("<3f", *p) for p in pos)
    norm_b = b"".join(struct.pack("<3f", *p) for p in norm)
    idx_b = struct.pack("<3H", 0, 1, 2) + b"\x00\x00"
    bin_data = pos_b + norm_b + idx_b
    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}, "indices": 2, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.9, 0.4, 0.2, 1.0], "metallicFactor": 0.0}}],
        "buffers": [{"byteLength": len(bin_data)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_b), "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_b), "byteLength": len(norm_b), "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_b) + len(norm_b), "byteLength": len(idx_b), "target": 34963},
        ],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [-0.5, 0.0, 0.0], "max": [0.5, 1.0, 0.2]},
            {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC3"},
            {"bufferView": 2, "componentType": 5123, "count": 3, "type": "SCALAR"},
        ],
    }
    raw = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    raw += b" " * ((4 - len(raw) % 4) % 4)
    total = 12 + 8 + len(raw) + 8 + len(bin_data)
    glb = (
        struct.pack("<III", 0x46546C67, 2, total)
        + struct.pack("<II", len(raw), 0x4E4F534A)
        + raw
        + struct.pack("<II", len(bin_data), 0x004E4942)
        + bin_data
    )
    path.write_bytes(glb)
    return path


def _snapshot(root: Path) -> dict[str, str]:
    out = {}
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".godot/") or "/.godot/" in rel:
            continue
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _vector3s(text: str) -> list[tuple[float, float, float]]:
    return [
        (float(a), float(b), float(c))
        for a, b, c in re.findall(r"Vector3\(([-\d.]+),\s*([-\d.]+),\s*([-\d.]+)\)", text)
    ]


def _godot_bin() -> Path | None:
    candidates = [os.environ.get("GODOT_BIN"), REPO / ".tools" / "godot"]
    for c in candidates:
        if c and Path(c).is_file() and os.access(c, os.X_OK):
            return Path(c)
    return None


# ---------------------------------------------------------------------------
# 初始生成
# ---------------------------------------------------------------------------

def test_initial_creates_complete_project(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    plan = _base_plan()
    game.generate(out, plan, 1, image, None, "", "initial")

    required = [
        "project.godot", "main.tscn", "main.gd", "map.gd", "rules.gd", "animation.gd",
        "subject.gd", "config.json", "subject.json", "plan.json", "harness.json",
        "version.txt", "README.md", "export_presets.cfg", "icon.svg",
        "assets/reference.png", "assets/fonts/cjk.ttf", "assets/fonts/LICENSE.txt",
        "assets/audio/pickup.wav", "assets/audio/unlock.wav", "assets/audio/checkpoint.wav",
        "assets/audio/hit.wav", "assets/audio/win.wav", "assets/audio/lose.wav", "assets/audio/click.wav",
    ]
    for rel in required:
        assert (out / rel).is_file(), f"缺少生成文件: {rel}"

    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "1"
    meta = _read_json(out / "harness.json")
    assert meta["version"] == 1
    assert meta["draft"] is True
    assert meta["offline_subject"] is True
    assert "离线" in meta["draft_reason"]

    subj = _read_json(out / "subject.json")
    assert subj["draft"] is True
    assert subj["use_model"] is False
    assert subj["model"] == ""
    assert subj["role"] == "player"
    assert subj["source_image"] == "res://assets/reference.png"
    assert (out / subj["source_image"].replace("res://", "")).is_file()

    cfg = _read_json(out / "config.json")
    assert cfg["title"] == plan["title"]
    assert cfg["mechanic"] == "collect"
    assert cfg["role"] == "player"
    assert cfg["speed"] == 5.5
    assert cfg["duration"] == 45
    assert cfg["count"] == 4
    assert cfg["camera"] == "follow"
    assert "palette" in cfg and "ground" in cfg["palette"] and "sky" in cfg["palette"]

    project = (out / "project.godot").read_text(encoding="utf-8")
    assert 'run/main_scene="res://main.tscn"' in project
    assert 'config/features=PackedStringArray("4.4", "GL Compatibility")' in project
    assert 'renderer/rendering_method="gl_compatibility"' in project
    assert 'config/version="1"' in project
    assert 'config/name="星光收集者"' in project
    assert (out / "main.tscn").read_text(encoding="utf-8").count("res://main.gd") == 1

    preset = (out / "export_presets.cfg").read_text(encoding="utf-8")
    assert 'name="Web"' in preset
    assert 'platform="Web"' in preset
    assert "variant/thread_support=false" in preset
    assert "variant/extensions_support=false" in preset
    for needle in ("config.json", "subject.json", "version.txt", "assets/subject_model.bin"):
        assert needle in preset

    # 参考图被复制进工程且是合法 PNG
    with Image.open(out / "assets" / "reference.png") as im:
        assert im.format == "PNG"
        assert im.size == (128, 128)

    # 生成的文本文件不泄露绝对临时路径或外部缓存路径
    for p in out.rglob("*"):
        if p.suffix in {".gd", ".json", ".md", ".cfg", ".godot", ".tscn", ".txt"}:
            text = p.read_text(encoding="utf-8", errors="ignore")
            assert str(tmp_path) not in text, f"{p} 包含绝对路径"
            assert str(image) not in text

    readme = (out / "README.md").read_text(encoding="utf-8")
    assert plan["title"] in readme
    assert "map.gd" in readme and "rules.gd" in readme and "HARNESS_READY" in readme


def test_offline_uses_image_for_subject_and_draft_marker(tmp_path):
    red = tmp_path / "red.png"
    Image.new("RGB", (64, 64), (220, 40, 40)).save(red, format="PNG")
    out = tmp_path / "proj"
    game.generate(out, _base_plan(color="#123456"), 2, red, None, "", "initial")
    subj = _read_json(out / "subject.json")
    # 离线主体使用参考图程序化表示，颜色来自图像主色（红色系）
    r = int(subj["color"][1:3], 16)
    g = int(subj["color"][3:5], 16)
    b = int(subj["color"][5:7], 16)
    assert r > g and r > b
    assert subj["draft"] is True
    assert "离线" in subj["draft_reason"]
    meta = _read_json(out / "harness.json")
    assert meta["draft"] is True and meta["version"] == 2
    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "2"
    # config 强调色采用方案颜色
    assert _read_json(out / "config.json")["color"] == "#123456"


def test_missing_image_creates_placeholder(tmp_path):
    out = tmp_path / "proj"
    game.generate(out, _base_plan(color="#22aa66"), 1, tmp_path / "nope.png", None, "", "initial")
    assert (out / "assets" / "reference.png").is_file()
    with Image.open(out / "assets" / "reference.png") as im:
        assert im.size[0] > 0 and im.size[1] > 0
    assert _read_json(out / "subject.json")["draft"] is True


def test_model_glb_marks_non_draft_and_removes_legacy(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    glb = _make_glb(tmp_path / "model.glb")
    out = tmp_path / "proj"
    game.generate(out, _base_plan(), 1, image, glb, "", "initial")
    subj = _read_json(out / "subject.json")
    assert subj["use_model"] is True
    assert subj["draft"] is False
    assert subj["model"] == "res://assets/subject_model.bin"
    assert (out / "assets" / "subject_model.bin").read_bytes() == glb.read_bytes()
    assert not (out / "assets" / "subject.glb").exists()
    meta = _read_json(out / "harness.json")
    assert meta["draft"] is False and meta["offline_subject"] is False

    # 旧版本遗留的 .glb 与 .import 在无模型时会被清理
    (out / "assets" / "subject.glb").write_bytes(b"old")
    (out / "assets" / "subject.glb.import").write_text("old", encoding="utf-8")
    game.generate(out, _base_plan(), 2, image, None, "", "subject")
    subj = _read_json(out / "subject.json")
    assert subj["use_model"] is False and subj["draft"] is True
    assert not (out / "assets" / "subject_model.bin").exists()
    assert not (out / "assets" / "subject.glb").exists()
    assert not (out / "assets" / "subject.glb.import").exists()


# ---------------------------------------------------------------------------
# 局部更新范围
# ---------------------------------------------------------------------------

def test_scope_speed_only_updates_speed_and_version(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    plan = _base_plan()
    game.generate(out, plan, 1, image, None, "", "initial")
    before = _snapshot(out)

    plan2 = dict(plan, speed=8.25)
    game.generate(out, plan2, 2, image, None, "", "speed")
    after = _snapshot(out)

    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "2"
    assert _read_json(out / "config.json")["speed"] == 8.25
    assert _read_json(out / "config.json")["count"] == plan["count"]
    assert _read_json(out / "harness.json")["version"] == 2
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {"version.txt", "config.json", "harness.json", "plan.json"}


def test_scope_action_only_updates_animation_and_version(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    plan = _base_plan()
    game.generate(out, plan, 1, image, None, "", "initial")
    before = _snapshot(out)
    anim_before = (out / "animation.gd").read_text(encoding="utf-8")

    plan2 = dict(plan, actions="高速旋转、跳跃、摆尾")
    game.generate(out, plan2, 3, image, None, "", "action")
    after = _snapshot(out)
    anim_after = (out / "animation.gd").read_text(encoding="utf-8")

    assert anim_after != anim_before
    assert '"spin": 1.500' in anim_after  # 旋转关键词增加自转参数
    assert '"tail": 0.600' in anim_after  # 摆尾关键词增加摆尾幅度
    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "3"
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {"animation.gd", "version.txt", "harness.json", "plan.json"}


def test_scope_subject_only_updates_subject_assets(tmp_path):
    img1 = _make_image(tmp_path / "ref1.png", color=(30, 80, 200))
    img2 = _make_image(tmp_path / "ref2.png", color=(30, 170, 70))
    glb = _make_glb(tmp_path / "model.glb")
    out = tmp_path / "proj"
    plan = _base_plan()
    game.generate(out, plan, 1, img1, None, "", "initial")
    before = _snapshot(out)

    game.generate(out, plan, 2, img2, glb, "", "subject")
    after = _snapshot(out)
    subj = _read_json(out / "subject.json")
    assert subj["use_model"] is True and subj["draft"] is False
    assert subj["role"] == "player"
    assert (out / "assets" / "subject_model.bin").read_bytes() == glb.read_bytes()
    assert after["assets/reference.png"] != before["assets/reference.png"]
    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "2"
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {
        "subject.json", "assets/reference.png", "assets/subject_model.bin",
        "version.txt", "harness.json",
    }
    assert _read_json(out / "harness.json")["draft"] is False

    # 再换回离线主体：仅主体相关文件变化
    before2 = _snapshot(out)
    game.generate(out, plan, 3, img1, None, "", "subject")
    after2 = _snapshot(out)
    changed2 = {k for k in before2.keys() | after2.keys() if before2.get(k) != after2.get(k)}
    assert changed2 == {
        "subject.json", "assets/reference.png", "assets/subject_model.bin",
        "version.txt", "harness.json",
    }
    assert _read_json(out / "subject.json")["draft"] is True


def test_scope_rules_updates_config_and_rules_but_preserves_map(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    plan = _base_plan()
    game.generate(out, plan, 1, image, None, "", "initial")
    before = _snapshot(out)
    map_before = (out / "map.gd").read_text(encoding="utf-8")

    plan2 = _base_plan(
        mechanic="race", role="vehicle", count=5, duration=70, camera="top",
        speed=7.5, goal="按顺序通过 5 个检查点并冲过终点", rules="撞击检查点后加速",
        title="极速竞速",
    )
    body = "if game.time_left < 10.0:\n    game.speed = 12.0"
    game.generate(out, plan2, 2, image, None, body, "rules")
    after = _snapshot(out)

    assert (out / "map.gd").read_text(encoding="utf-8") == map_before
    assert "changed" not in _read_json(out / "config.json")
    cfg = _read_json(out / "config.json")
    assert cfg["mechanic"] == "race" and cfg["role"] == "vehicle"
    assert cfg["count"] == 5 and cfg["duration"] == 70 and cfg["camera"] == "top"
    assert cfg["speed"] == 7.5 and cfg["goal"] == plan2["goal"]
    assert cfg["title"] == "极速竞速"
    rules = (out / "rules.gd").read_text(encoding="utf-8")
    assert "func tick(delta: float) -> void:" in rules
    assert "\tif game.time_left < 10.0:" in rules
    assert "\t\tgame.speed = 12.0" in rules
    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "2"
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {"config.json", "rules.gd", "version.txt", "harness.json", "plan.json"}


def test_scope_rebuild_only_writes_version(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    plan = _base_plan()
    game.generate(out, plan, 1, image, None, "", "initial")
    before = _snapshot(out)
    game.generate(out, _base_plan(title="完全不同", speed=1.0), 9, image, None, "game.score = 0", "rebuild")
    after = _snapshot(out)
    changed = {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}
    assert changed == {"version.txt", "harness.json"}
    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "9"
    assert _read_json(out / "harness.json")["version"] == 9
    assert _read_json(out / "config.json")["title"] == plan["title"]
    assert "game.score = 0" not in (out / "rules.gd").read_text(encoding="utf-8")


def test_non_initial_scope_on_empty_directory_creates_full_project(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "fresh"
    game.generate(out, _base_plan(), 4, image, None, "", "rules")
    assert (out / "project.godot").is_file()
    assert (out / "main.gd").is_file()
    assert (out / "map.gd").is_file()
    assert (out / "rules.gd").is_file()
    assert (out / "animation.gd").is_file()
    assert (out / "assets" / "reference.png").is_file()
    assert (out / "version.txt").read_text(encoding="utf-8").strip() == "4"
    assert _read_json(out / "harness.json")["version"] == 4


# ---------------------------------------------------------------------------
# 规则脚本与 GDScript 静态契约
# ---------------------------------------------------------------------------

def test_rules_body_normalization(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"

    # 空 body 与纯空白 body -> pass
    game.generate(out, _base_plan(), 1, image, None, "   \n\n", "initial")
    rules = (out / "rules.gd").read_text(encoding="utf-8")
    assert rules.startswith("extends Node\n")
    assert "var game = null" in rules
    assert "func tick(delta: float) -> void:\n\tpass\n" in rules

    # 4 空格缩进的嵌套代码 -> 全部转成 tab，且保留相对层级
    body = (
        "\n"
        "    if game.time_left < 5.0:\n"
        "        game.speed = 9.0\n"
        "        if game.score < 2:\n"
        "            game.score += 1\n"
        "    elif game.time_left > 40.0:\n"
        "        game.speed = 3.0\n"
        "\n"
    )
    game.generate(out, _base_plan(), 2, image, None, body, "rules")
    rules = (out / "rules.gd").read_text(encoding="utf-8")
    lines = rules.splitlines()
    tick_idx = lines.index("func tick(delta: float) -> void:")
    assert lines[tick_idx + 1] == "\tif game.time_left < 5.0:"
    assert lines[tick_idx + 2] == "\t\tgame.speed = 9.0"
    assert lines[tick_idx + 3] == "\t\tif game.score < 2:"
    assert lines[tick_idx + 4] == "\t\t\tgame.score += 1"
    assert lines[tick_idx + 5] == "\telif game.time_left > 40.0:"
    assert lines[tick_idx + 6] == "\t\tgame.speed = 3.0"
    for line in lines[tick_idx + 1:]:
        if line:
            assert line.startswith("\t"), f"规则体行未使用 tab 缩进: {line!r}"
            assert not line.startswith(" ")

    # 2 空格缩进与 CRLF 也能正确归一化
    body2 = "if game.score > 1:\r\n  game.finish(true)\r\n"
    game.generate(out, _base_plan(), 3, image, None, body2, "rules")
    rules = (out / "rules.gd").read_text(encoding="utf-8")
    assert "\tif game.score > 1:\n\t\tgame.finish(true)\n" in rules
    assert "\r" not in rules

    # 纯注释 body 补 pass，保证 GDScript 可解析
    game.generate(out, _base_plan(), 4, image, None, "# 仅注释\n# 第二行", "rules")
    rules = (out / "rules.gd").read_text(encoding="utf-8")
    assert "\t# 仅注释\n\t# 第二行\n\tpass\n" in rules


def test_generated_gdscript_static_contracts(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    game.generate(out, _base_plan(), 1, image, None, "", "initial")

    main = (out / "main.gd").read_text(encoding="utf-8")
    # 合同要求的公开 API 与首帧信号
    assert "var player: Node3D" in main
    assert "var subject: Node3D" in main
    assert "var speed: float" in main
    assert "var score: int" in main
    assert "var time_left: float" in main
    assert "func finish(won: bool) -> void:" in main
    assert "rules.tick(delta)" in main
    assert 'print("HARNESS_READY' in main
    assert "res://version.txt" in main
    # 键鼠操作、镜头、音效、结算重开与四种互动
    for needle in ("KEY_W", "KEY_A", "KEY_S", "KEY_D", "KEY_R", "KEY_SPACE", "InputEventMouseMotion",
                   "MOUSE_BUTTON_WHEEL_UP", "MOUSE_BUTTON_LEFT", "MOUSE_BUTTON_RIGHT",
                   "Camera3D", "AudioStreamPlayer", "_restart", "finish(", "HARNESS_READY"):
        assert needle in main, f"main.gd 缺少 {needle}"
    for mech in ("collect", "unlock", "race", "avoid"):
        assert f'"{mech}"' in main
    assert "res://map.gd" in main and "res://rules.gd" in main and "res://animation.gd" in main

    map_gd = (out / "map.gd").read_text(encoding="utf-8")
    assert map_gd.startswith("extends RefCounted")
    for needle in ("const SPAWN", "const BOUNDS", "const GOAL", "const ITEMS", "const OBSTACLES",
                   "const ENEMIES", "const DECOR", "static func get_data() -> Dictionary:"):
        assert needle in map_gd

    subj_gd = (out / "subject.gd").read_text(encoding="utf-8")
    assert "static func build_subject" in subj_gd
    assert "GLTFDocument" in subj_gd and "GLTFState" in subj_gd
    assert "build_explorer" in subj_gd
    assert "subject_model.bin" in subj_gd

    anim = (out / "animation.gd").read_text(encoding="utf-8")
    for needle in ("func setup(", "func update(", "func trigger(", "const PROFILE", "__"):
        if needle == "__":
            assert "__BOB__" not in anim and "__SPIN__" not in anim
        else:
            assert needle in anim


# ---------------------------------------------------------------------------
# 四种互动与地图布局
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "mechanic,role,count,item_count,enemy_count",
    [
        ("collect", "player", 4, 4, 0),
        ("unlock", "item", 3, 3, 0),
        ("race", "vehicle", 5, 5, 0),
        ("avoid", "enemy", 3, 0, 3),
    ],
)
def test_four_mechanics_map_and_config(tmp_path, mechanic, role, count, item_count, enemy_count):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    plan = _base_plan(mechanic=mechanic, role=role, count=count, camera="top" if mechanic == "avoid" else "follow")
    game.generate(out, plan, 1, image, None, "", "initial")
    cfg = _read_json(out / "config.json")
    assert cfg["mechanic"] == mechanic and cfg["role"] == role and cfg["count"] == count

    map_gd = (out / "map.gd").read_text(encoding="utf-8")
    items_block = map_gd.split("const ITEMS := [", 1)[1].split("]", 1)[0]
    obstacles_block = map_gd.split("const OBSTACLES := [", 1)[1].split("]", 1)[0]
    enemies_block = map_gd.split("const ENEMIES := [", 1)[1].split("]", 1)[0]
    items = _vector3s(items_block)
    assert len(items) == item_count
    assert len(_vector3s(enemies_block)) // 2 == enemy_count
    # 障碍物不与道具/钥匙/检查点、出生点、终点重叠
    obstacle_rows = re.findall(r'"pos": Vector3\(([-\d.]+), ([-\d.]+), ([-\d.]+)\), "size": Vector3\(([-\d.]+), ([-\d.]+), ([-\d.]+)\)', obstacles_block)
    obstacles = [(float(x), float(z), float(w), float(d)) for x, _y, z, w, _h, d in obstacle_rows]
    assert len(obstacles) >= 5
    spawn = _vector3s(map_gd.split("const SPAWN := ", 1)[1].splitlines()[0])[0]
    goal = _vector3s(map_gd.split("const GOAL := ", 1)[1].splitlines()[0])[0]
    if mechanic == "avoid":
        assert goal[2] == pytest.approx(-11.0)
    else:
        assert goal[2] == pytest.approx(-10.5)
    points = [(p[0], p[2]) for p in items] + [(spawn[0], spawn[2]), (goal[0], goal[2])]
    for x, z in points:
        for ox, oz, w, d in obstacles:
            assert not (abs(x - ox) < w / 2 and abs(z - oz) < d / 2), f"({x},{z}) 与障碍物 ({ox},{oz}) 重叠"
    # 道具/检查点彼此不重叠，且都在场地范围内
    for i in range(len(items)):
        x, _y, z = items[i]
        assert abs(x) <= 13.0 and abs(z) <= 13.0
        for j in range(i + 1, len(items)):
            x2, _y2, z2 = items[j]
            assert (x - x2) ** 2 + (z - z2) ** 2 > 1.0


def test_plan_defaults_and_validation(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    # 缺省角色/机制/数量/速度等字段时按角色或机制默认值归一化
    out = tmp_path / "proj"
    game.generate(out, {"title": "默认值测试"}, 1, image, None, "", "initial")
    cfg = _read_json(out / "config.json")
    assert cfg["mechanic"] == "collect" and cfg["role"] == "player"
    assert cfg["count"] == 5
    assert cfg["duration"] == 60
    assert cfg["speed"] > 0
    assert cfg["color"].startswith("#")

    # 未知 scope 与非法版本号给出中文 ValueError
    with pytest.raises(ValueError) as e:
        game.generate(out, _base_plan(), 1, image, None, "", "unknown")
    assert "生成范围" in str(e.value)
    with pytest.raises(ValueError) as e:
        game.generate(out, _base_plan(), -1, image, None, "", "initial")
    assert "版本号" in str(e.value)

    # 极端数值被钳制
    plan = _base_plan(speed=-100, duration=1, count=999, camera="weird", color="not-a-color")
    game.generate(out, plan, 2, image, None, "", "initial")
    cfg = _read_json(out / "config.json")
    assert cfg["speed"] >= 1.0
    assert cfg["duration"] >= 5
    assert cfg["count"] <= 12
    assert cfg["camera"] == "follow"
    assert re.fullmatch(r"#[0-9a-f]{6}", cfg["color"])


def test_audio_assets_are_valid_wav(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    game.generate(out, _base_plan(), 1, image, None, "", "initial")
    audio_dir = out / "assets" / "audio"
    names = {"pickup", "unlock", "checkpoint", "hit", "win", "lose", "click"}
    assert {p.stem for p in audio_dir.glob("*.wav")} == names
    for name in names:
        with wave.open(str(audio_dir / f"{name}.wav"), "rb") as w:
            assert w.getnchannels() == 1
            assert w.getsampwidth() == 2
            assert w.getframerate() == 22050
            assert w.getnframes() > 0


def test_font_assets_copied_from_template(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    game.generate(out, _base_plan(), 1, image, None, "", "initial")
    assert (out / "assets" / "fonts" / "cjk.ttf").read_bytes() == (TEMPLATE / "assets" / "fonts" / "cjk.ttf").read_bytes()
    assert (out / "assets" / "fonts" / "cjk.ttf").stat().st_size > 100_000
    assert (out / "assets" / "fonts" / "LICENSE.txt").is_file()


# ---------------------------------------------------------------------------
# 可选：本地 Godot 4.4.1 集成测试（无编辑器时跳过）
# ---------------------------------------------------------------------------

GODOT = _godot_bin()


@pytest.mark.skipif(GODOT is None, reason="本地没有 .tools/godot 或 GODOT_BIN，跳过 Godot 集成测试")
def test_godot_import_run_and_marker(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    out = tmp_path / "proj"
    body = "if game.time_left < 40.0:\n    game.speed = 6.0"
    game.generate(out, _base_plan(), 3, image, None, body, "initial")
    env = dict(os.environ)
    r_imp = subprocess.run(
        [str(GODOT), "--headless", "--path", str(out), "--import"],
        capture_output=True, text=True, timeout=120, env=env,
    )
    log_imp = r_imp.stdout + r_imp.stderr
    assert r_imp.returncode == 0, log_imp[-2000:]
    assert not re.search(r"(?m)^\s*(?:SCRIPT ERROR|ERROR|Parse Error|FATAL):", log_imp), log_imp[-2000:]

    r_run = subprocess.run(
        [str(GODOT), "--headless", "--path", str(out), "--quit-after", "12"],
        capture_output=True, text=True, timeout=60, env=env,
    )
    log_run = r_run.stdout + r_run.stderr
    assert r_run.returncode == 0, log_run[-2000:]
    assert not re.search(r"(?m)^\s*(?:SCRIPT ERROR|ERROR|Parse Error|FATAL):", log_run), log_run[-2000:]
    markers = [l.strip() for l in log_run.splitlines() if l.strip().startswith("HARNESS_READY")]
    assert markers and markers[0].startswith("HARNESS_READY 3 "), log_run[-1000:]
    assert "collect" in markers[0]


@pytest.mark.skipif(GODOT is None, reason="本地没有 .tools/godot 或 GODOT_BIN，跳过 Godot 集成测试")
def test_godot_runtime_loads_glb_model_without_import_error(tmp_path):
    image = _make_image(tmp_path / "ref.png")
    glb = _make_glb(tmp_path / "model.glb")
    out = tmp_path / "proj"
    game.generate(out, _base_plan(), 1, image, glb, "", "initial")
    r_imp = subprocess.run(
        [str(GODOT), "--headless", "--path", str(out), "--import"],
        capture_output=True, text=True, timeout=120,
    )
    log_imp = r_imp.stdout + r_imp.stderr
    assert r_imp.returncode == 0
    assert not re.search(r"(?m)^\s*(?:SCRIPT ERROR|ERROR|Parse Error|FATAL):", log_imp), log_imp[-2000:]
    r_run = subprocess.run(
        [str(GODOT), "--headless", "--path", str(out), "--quit-after", "12"],
        capture_output=True, text=True, timeout=60,
    )
    log_run = r_run.stdout + r_run.stderr
    assert r_run.returncode == 0
    assert not re.search(r"(?m)^\s*(?:SCRIPT ERROR|ERROR|Parse Error|FATAL):", log_run), log_run[-2000:]
    assert any(l.strip().startswith("HARNESS_READY 1 ") for l in log_run.splitlines())
