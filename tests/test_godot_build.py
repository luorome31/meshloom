"""Real Godot 4.4.1 build/export/browser verification integration test."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageStat

from backend import godot_builder, projects

REPO_ROOT = Path(__file__).resolve().parents[1]
GODOT_BIN = REPO_ROOT / ".tools" / "godot"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.mark.skipif(
    not GODOT_BIN.exists(),
    reason=".tools/godot 不存在，跳过真实 Godot 构建测试（可先运行 scripts/install-godot.sh）",
)
def test_build_godot_base_project_produces_playable_web_export_and_screenshot(
    tmp_path: Path,
) -> None:
    template = REPO_ROOT / "templates" / "godot-base"
    assert (template / "project.godot").is_file()
    work = tmp_path / "work"
    shutil.copytree(
        template,
        work,
        ignore=shutil.ignore_patterns(".git", ".godot", "__pycache__"),
    )
    preview_dir = tmp_path / "previews" / "proj" / "v1"
    screenshot = tmp_path / "media" / "screenshot.png"

    result = godot_builder.build_project(work, preview_dir, screenshot, export_web=True)

    assert result["ok"] is True, (result["errors"], result["log"][-2000:])
    assert result["imported"] is True
    assert result["started"] is True
    assert result["web_ready"] is True
    assert result["errors"] == []
    assert result["duration_ms"] >= 0
    assert "HARNESS_READY" in result["log"]

    for name in ("index.html", "index.wasm", "index.js", "index.pck", "web.zip"):
        artifact = preview_dir / name
        assert artifact.is_file(), f"missing Web export artifact: {name}"
        assert artifact.stat().st_size > 0, f"empty Web export artifact: {name}"

    assert result["screenshot_path"] == str(screenshot)
    assert screenshot.is_file()
    raw_png = screenshot.read_bytes()
    assert raw_png.startswith(PNG_SIGNATURE)
    with Image.open(io.BytesIO(raw_png)) as image:
        image.load()
        assert image.format == "PNG"
        assert image.width >= 640
        assert image.height >= 360
        rgb = image.convert("RGB")
        stats = ImageStat.Stat(rgb)
        assert max(stats.stddev) > 5.0, f"截图疑似空白：stddev={stats.stddev}"
        extrema = rgb.getextrema()
        assert any(high - low > 20 for low, high in extrema)
        thumbnail = rgb.resize((160, 90))
        colors = thumbnail.getcolors(maxcolors=160 * 90) or []
        assert len(colors) > 20, f"截图颜色过少，疑似空白：{len(colors)}"


def test_starters_listing_if_present_and_metadata_parsing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_starters = REPO_ROOT / "templates" / "starters"
    if real_starters.is_dir():
        meta_paths = sorted(real_starters.glob("*/starter.json"))
        assert meta_paths, "templates/starters 存在但没有 starter.json"
        starters = projects.list_starters()
        assert len(starters) == len(meta_paths)
        for starter in starters:
            assert starter["id"]
            assert starter["title"]
            assert isinstance(starter["tags"], list)
        for meta_path in meta_paths:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            assert raw.get("title")
            source = projects._find_template_source(meta_path.parent)
            assert (source / "project.godot").is_file()
    else:
        assert projects.list_starters() == []

    fake_root = tmp_path / "starters"
    alpha = fake_root / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "starter.json").write_text(
        json.dumps(
            {
                "title": "冒险起点",
                "subtitle": "sub",
                "theme": "adventure",
                "hero_asset_id": "knight",
                "description": "desc",
                "tags": ["冒险", "3D"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    broken = fake_root / "broken"
    broken.mkdir()
    (broken / "starter.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(projects, "STARTERS_DIR", fake_root)
    listed = projects.list_starters()
    assert listed == [
        {
            "id": "alpha",
            "title": "冒险起点",
            "subtitle": "sub",
            "theme": "adventure",
            "hero_asset_id": "knight",
            "description": "desc",
            "tags": ["冒险", "3D"],
        }
    ]


def test_asset_kit_defines_collision_and_3c_gait_helpers() -> None:
    src = (REPO_ROOT / "templates" / "godot-base" / "scripts" / "asset_kit.gd").read_text(
        encoding="utf-8"
    )
    assert "static func add_box_collider(" in src
    assert "static func animate_character(" in src
    assert "static func add_blob_shadow(" in src
