"""Built-in CC0 asset catalog, search filters and user vault tests."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image

from backend import assets, meshy

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def test_builtin_catalog_has_at_least_28_valid_glb_models_and_thumbnails(tmp_path: Path) -> None:
    items = assets.list_assets(tmp_path)
    assert len(items) >= 28
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids))
    catalog = json.loads((assets.LIBRARY_DIR / "catalog.json").read_text(encoding="utf-8"))
    assert len(catalog) >= 28
    for item in items:
        assert item["origin"] == "builtin"
        assert str(item["license"]).strip()
        if item["source"] in {"kaykit", "quaternius"}:
            assert "CC0" in item["license"]
        assert item["file_url"].startswith("/api/assets/files/builtin/")
        assert item["thumbnail_url"].startswith("/api/assets/files/builtin/")
        assert item["tags"]
        rel_model = item["file_url"].removeprefix("/api/assets/files/")
        model_path = assets.asset_file_path(tmp_path, rel_model)
        raw = model_path.read_bytes()
        assert raw[:4] == b"glTF"
        info = assets.parse_glb(raw)
        assert info["mesh_count"] >= 1
        assert len(info["dimensions"]) == 3
        assert all(value > 0 for value in info["dimensions"])
        rel_thumb = item["thumbnail_url"].removeprefix("/api/assets/files/")
        thumb_path = assets.asset_file_path(tmp_path, rel_thumb)
        thumb_bytes = thumb_path.read_bytes()
        assert thumb_bytes.startswith(PNG_SIGNATURE)
        with Image.open(io.BytesIO(thumb_bytes)) as image:
            image.verify()
        with Image.open(thumb_path) as image:
            assert image.format == "PNG"
            assert image.width >= 128
            assert image.height >= 128


def test_get_asset_returns_absolute_glb_path(tmp_path: Path) -> None:
    item = assets.get_asset(tmp_path, "knight")
    assert item["id"] == "knight"
    assert Path(item["path"]).is_file()
    assert item["glb_path"] == item["path"]
    with pytest.raises(FileNotFoundError):
        assets.get_asset(tmp_path, "missing-asset")
    with pytest.raises(ValueError):
        assets.get_asset(tmp_path, "")


def test_search_and_filters_by_query_category_theme_and_source(tmp_path: Path) -> None:
    all_items = assets.list_assets(tmp_path)
    assert len(all_items) >= 28

    by_zh = assets.list_assets(tmp_path, q="骑士")
    assert "knight" in {item["id"] for item in by_zh}
    by_en = assets.list_assets(tmp_path, q="knight")
    assert "knight" in {item["id"] for item in by_en}
    assert assets.list_assets(tmp_path, q="zzzz-no-such-asset") == []

    characters = assets.list_assets(tmp_path, category="character")
    assert characters
    assert all(item["category"] == "character" for item in characters)
    assert "knight" in {item["id"] for item in characters}

    sci_fi = assets.list_assets(tmp_path, theme="sci-fi")
    assert sci_fi
    assert all(item["theme"] == "sci-fi" for item in sci_fi)

    builtin = assets.list_assets(tmp_path, source="builtin")
    assert len(builtin) == len(all_items)
    kaykit = assets.list_assets(tmp_path, source="kaykit")
    assert kaykit
    assert all(item["source"] == "kaykit" for item in kaykit)
    assert assets.list_assets(tmp_path, source="vault") == []

    sample = all_items[0]
    combined = assets.list_assets(
        tmp_path,
        q=sample["name"],
        category=sample["category"],
        theme=sample["theme"],
    )
    assert sample["id"] in {item["id"] for item in combined}
    assert all(
        item["category"] == sample["category"] and item["theme"] == sample["theme"]
        for item in combined
    )


def test_user_vault_upload_search_import_and_delete(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    work_dir = tmp_path / "project" / "work"
    glb = meshy.make_mock_glb("VaultHero")
    item = assets.save_vault_asset(
        data_dir,
        name="测试英雄",
        glb_bytes=glb,
        category="character",
        theme="custom",
        description="测试上传模型",
    )
    assert item["id"].startswith("vault-")
    assert item["origin"] == "vault"
    assert item["source"] == "upload"
    assert item["license"] == "User Asset"
    assert item["file_url"].startswith("/api/assets/files/vault/")
    assert item["thumbnail_url"].startswith("/api/assets/files/vault/")
    assert item["dimensions"] == [1.0, 1.0, 1.0]

    model_path = assets.asset_file_path(data_dir, item["file_url"].removeprefix("/api/assets/files/"))
    assert model_path.read_bytes() == glb
    thumb_path = assets.asset_file_path(
        data_dir, item["thumbnail_url"].removeprefix("/api/assets/files/")
    )
    assert thumb_path.read_bytes().startswith(PNG_SIGNATURE)

    vault_items = assets.list_assets(data_dir, source="vault")
    assert [entry["id"] for entry in vault_items] == [item["id"]]
    assert item["id"] in {entry["id"] for entry in assets.list_assets(data_dir, q="测试英雄")}
    assert item["id"] in {entry["id"] for entry in assets.list_assets(data_dir, q="upload")}

    imported = assets.import_asset_to_project(
        data_dir, item["id"], work_dir, dest_name="hero model.glb"
    )
    assert imported["asset_id"] == item["id"]
    assert imported["dest"] == "assets/models/hero_model.glb"
    assert imported["res_path"] == "res://assets/models/hero_model.glb"
    assert imported["path"] == imported["res_path"]
    assert imported["res_path"] in imported["usage"]
    assert "load(" in imported["usage"]
    copied = work_dir / "assets" / "models" / "hero_model.glb"
    assert copied.is_file()
    assert copied.read_bytes() == glb

    imported_default = assets.import_asset_to_project(data_dir, item["id"], work_dir)
    assert imported_default["dest"] == f"assets/models/{item['id']}.glb"

    deleted = assets.delete_vault_asset(data_dir, item["id"])
    assert deleted == {"ok": True, "deleted": item["id"]}
    assert assets.list_assets(data_dir, source="vault") == []
    assert not model_path.exists()
    assert not thumb_path.exists()


def test_vault_rejects_invalid_uploads_and_protects_builtin_assets(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    with pytest.raises(ValueError):
        assets.save_vault_asset(data_dir, "坏模型", b"not a glb")
    with pytest.raises(ValueError):
        assets.save_vault_asset(data_dir, "空模型", b"")
    with pytest.raises(ValueError):
        assets.delete_vault_asset(data_dir, "knight")
    with pytest.raises(FileNotFoundError):
        assets.delete_vault_asset(data_dir, "vault-missing")
    with pytest.raises(FileNotFoundError):
        assets.import_asset_to_project(data_dir, "missing-asset", tmp_path / "work")
    with pytest.raises(ValueError):
        assets.asset_file_path(data_dir, "../settings.json")
    with pytest.raises(FileNotFoundError):
        assets.asset_file_path(data_dir, "builtin/models/not-there.glb")
    with pytest.raises(FileNotFoundError):
        assets.asset_file_path(data_dir, "builtin/catalog.json")


def test_list_assets_matches_theme_tags_and_multitoken_query(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    steampunk = assets.list_assets(data_dir, theme="steampunk")
    if steampunk:
        assert all(
            item["theme"].lower() == "steampunk"
            or "steampunk" in {t.lower() for t in item["tags"]}
            for item in steampunk
        )
        multi = assets.list_assets(data_dir, q="steampunk prop")
        assert len(multi) >= 1
    # Always verify multi-token matching against built-in CC0 assets too
    knight_hits = assets.list_assets(data_dir, q="knight character")
    assert any(item["id"] == "knight" for item in knight_hits)
