"""Curated CC0 asset library + per-user GLB vault."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

from . import REPO_ROOT

LIBRARY_DIR = REPO_ROOT / "assets_library"
GLB_MAGIC = b"glTF"
JSON_CHUNK_TYPE = 0x4E4F534A

_VAULT_LOCK = threading.RLock()
_SLUG_RE = re.compile(r"[^A-Za-z0-9_-]+")


def library_dir() -> Path:
    return LIBRARY_DIR


def vault_dir(data_dir: str | os.PathLike[str]) -> Path:
    return Path(data_dir).expanduser() / "vault"


def _vault_catalog_path(data_dir: str | os.PathLike[str]) -> Path:
    return vault_dir(data_dir) / "catalog.json"


def _slug(text: str, fallback: str = "asset") -> str:
    slug = _SLUG_RE.sub("_", str(text or "").strip()).strip("_")
    return slug[:48] or fallback


def _read_json_catalog(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(raw, list):
        entries = raw
    elif isinstance(raw, dict):
        if isinstance(raw.get("assets"), list):
            entries = raw["assets"]
        elif isinstance(raw.get("items"), list):
            entries = raw["items"]
        else:
            entries = []
            for key, value in raw.items():
                if isinstance(value, dict):
                    item = dict(value)
                    item.setdefault("id", key)
                    entries.append(item)
    else:
        entries = []
    return [dict(item) for item in entries if isinstance(item, dict)]


def _write_vault_catalog(data_dir: str | os.PathLike[str], entries: list[dict[str, Any]]) -> None:
    root = vault_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "catalog.json"
    payload = json.dumps({"assets": entries}, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".catalog-", dir=str(root))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if "," in text:
            return [part.strip() for part in text.split(",") if part.strip()]
        return [text]
    return [value]


def _normalize_dimensions(value: Any) -> list[float]:
    if isinstance(value, dict):
        keys = ("x", "y", "z") if all(k in value for k in ("x", "y", "z")) else ("width", "height", "depth")
        if not all(k in value for k in keys):
            keys = ("w", "h", "d")
        try:
            return [round(float(value[k]), 3) for k in keys]
        except (KeyError, TypeError, ValueError):
            return []
    if isinstance(value, (list, tuple)):
        try:
            return [round(float(v), 3) for v in value[:3]]
        except (TypeError, ValueError):
            return []
    return []


def _normalize_animations(value: Any) -> list[str]:
    result: list[str] = []
    for item in _as_list(value):
        if isinstance(item, dict):
            name = item.get("name") or item.get("id")
            if name:
                result.append(str(name))
        elif item is not None and str(item).strip():
            result.append(str(item).strip())
    return result


def _normalize_tags(value: Any) -> list[str]:
    return [str(tag).strip() for tag in _as_list(value) if str(tag).strip()]


def _asset_file_url(origin: str, raw_value: Any, default_rel: str) -> str:
    text = str(raw_value or "").strip() or default_rel
    if text.startswith("/api/assets/files/"):
        return text
    if text.startswith(("http://", "https://")):
        return text
    rel = text.lstrip("/")
    if rel.startswith(f"{origin}/"):
        rel = rel[len(origin) + 1 :]
    return f"/api/assets/files/{origin}/{rel}"


def _normalize_builtin_item(raw: dict[str, Any], index: int) -> dict[str, Any] | None:
    asset_id = str(raw.get("id") or raw.get("asset_id") or raw.get("slug") or "").strip()
    name = str(raw.get("name") or raw.get("title") or asset_id or f"asset_{index}").strip()
    if not asset_id:
        asset_id = _slug(name, f"asset_{index}")
    file_value = raw.get("file") or raw.get("model") or raw.get("glb") or raw.get("path")
    if not file_value:
        file_value = f"models/{asset_id}.glb"
    thumb_value = raw.get("thumbnail") or raw.get("thumb") or raw.get("thumbnail_file")
    if raw.get("thumbnail_url"):
        thumb_url = str(raw["thumbnail_url"])
    elif thumb_value:
        thumb_url = _asset_file_url("builtin", thumb_value, f"thumbnails/{asset_id}.png")
    else:
        thumb_url = _asset_file_url("builtin", f"thumbnails/{asset_id}.png", f"thumbnails/{asset_id}.png")
    return {
        "id": asset_id,
        "name": name,
        "zh_name": str(raw.get("zh_name") or raw.get("zh") or raw.get("name_zh") or name),
        "category": str(raw.get("category") or "misc"),
        "theme": str(raw.get("theme") or "fantasy"),
        "tags": _normalize_tags(raw.get("tags")),
        "source": str(raw.get("source") or raw.get("author") or "builtin"),
        "origin": "builtin",
        "file_url": _asset_file_url("builtin", raw.get("file_url") or file_value, f"models/{asset_id}.glb"),
        "thumbnail_url": thumb_url,
        "license": str(raw.get("license") or "CC0"),
        "animations": _normalize_animations(raw.get("animations")),
        "dimensions": _normalize_dimensions(raw.get("dimensions")),
        "description": str(raw.get("description") or ""),
    }


def _normalize_vault_item(data_dir: str | os.PathLike[str], raw: dict[str, Any]) -> dict[str, Any] | None:
    asset_id = str(raw.get("id") or "").strip()
    if not asset_id:
        return None
    root = vault_dir(data_dir)
    rel_file = str(raw.get("file") or f"models/{asset_id}.glb").lstrip("/")
    rel_thumb = str(raw.get("thumbnail") or f"thumbnails/{asset_id}.png").lstrip("/")
    thumb_exists = (root / rel_thumb).is_file()
    name = str(raw.get("name") or asset_id)
    return {
        "id": asset_id,
        "name": name,
        "zh_name": str(raw.get("zh_name") or name),
        "category": str(raw.get("category") or "character"),
        "theme": str(raw.get("theme") or "custom"),
        "tags": _normalize_tags(raw.get("tags")),
        "source": str(raw.get("source") or "upload"),
        "origin": "vault",
        "file_url": f"/api/assets/files/vault/{rel_file}",
        "thumbnail_url": f"/api/assets/files/vault/{rel_thumb}" if thumb_exists else "",
        "license": str(raw.get("license") or "User Asset"),
        "animations": _normalize_animations(raw.get("animations")),
        "dimensions": _normalize_dimensions(raw.get("dimensions")),
        "description": str(raw.get("description") or ""),
    }


def _builtin_items() -> list[dict[str, Any]]:
    raw_entries = _read_json_catalog(LIBRARY_DIR / "catalog.json")
    items: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_entries):
        item = _normalize_builtin_item(raw, index)
        if item is not None:
            items.append(item)
    return items


def _vault_items(data_dir: str | os.PathLike[str]) -> list[dict[str, Any]]:
    raw_entries = _read_json_catalog(_vault_catalog_path(data_dir))
    items: list[dict[str, Any]] = []
    for raw in raw_entries:
        item = _normalize_vault_item(data_dir, raw)
        if item is not None:
            items.append(item)
    return items


def list_assets(
    data_dir: str | os.PathLike[str],
    q: str = "",
    category: str = "",
    theme: str = "",
    source: str = "",
) -> list[dict[str, Any]]:
    """Search built-in CC0 models and the user's vault."""
    items = _builtin_items() + _vault_items(data_dir)
    query = (q or "").strip().lower()
    category_filter = (category or "").strip().lower()
    theme_filter = (theme or "").strip().lower()
    source_filter = (source or "").strip().lower()
    results: list[dict[str, Any]] = []
    for item in items:
        if category_filter and item["category"].lower() != category_filter:
            continue
        if theme_filter:
            tag_set = {t.lower() for t in item["tags"]}
            if item["theme"].lower() != theme_filter and theme_filter not in tag_set:
                continue
        if source_filter:
            if source_filter in ("builtin", "library", "cc0"):
                if item["origin"] != "builtin":
                    continue
            elif source_filter in ("vault", "user", "custom"):
                if item["origin"] != "vault":
                    continue
            elif item["source"].lower() != source_filter:
                continue
        if query:
            haystack = " ".join(
                [
                    item["id"],
                    item["name"],
                    item["zh_name"],
                    item["category"],
                    item["theme"],
                    item["description"],
                    " ".join(item["tags"]),
                    item["source"],
                ]
            ).lower()
            tokens = [tok for tok in query.split() if tok]
            if query not in haystack and not (len(tokens) > 1 and all(tok in haystack for tok in tokens)):
                continue
        results.append(item)
    return results


def _raw_vault_entries(data_dir: str | os.PathLike[str]) -> list[dict[str, Any]]:
    return _read_json_catalog(_vault_catalog_path(data_dir))


def get_asset(data_dir: str | os.PathLike[str], asset_id: str) -> dict[str, Any]:
    """Return the full asset record plus absolute filesystem path to the GLB."""
    wanted = str(asset_id or "").strip()
    if not wanted:
        raise ValueError("缺少素材 ID")
    for item in _builtin_items():
        if item["id"] == wanted:
            rel = item["file_url"]
            prefix = "/api/assets/files/"
            rel = rel.removeprefix(prefix)
            rel = rel.removeprefix("builtin/")
            abs_path = (LIBRARY_DIR / rel).resolve()
            if not abs_path.is_file():
                raise FileNotFoundError(f"素材模型文件缺失：{wanted}")
            return {**item, "path": str(abs_path), "glb_path": str(abs_path)}
    for raw in _raw_vault_entries(data_dir):
        if str(raw.get("id")) == wanted:
            item = _normalize_vault_item(data_dir, raw)
            if item is None:
                break
            rel = str(raw.get("file") or f"models/{wanted}.glb").lstrip("/")
            abs_path = (vault_dir(data_dir) / rel).resolve()
            root = vault_dir(data_dir).resolve()
            if root not in abs_path.parents:
                raise ValueError("素材路径无效")
            if not abs_path.is_file():
                raise FileNotFoundError(f"素材模型文件缺失：{wanted}")
            return {**item, "path": str(abs_path), "glb_path": str(abs_path)}
    raise FileNotFoundError(f"素材不存在：{wanted}")


def parse_glb(glb_bytes: bytes) -> dict[str, Any]:
    """Validate GLB magic and extract basic dimensions / animation names."""
    if len(glb_bytes) < 20 or glb_bytes[:4] != GLB_MAGIC:
        raise ValueError("不是有效的 GLB 文件（缺少 glTF 魔数）")
    version, total_length = struct.unpack_from("<II", glb_bytes, 4)
    if version not in (1, 2):
        raise ValueError("不支持的 GLB 版本")
    if total_length and total_length > len(glb_bytes) + 16:
        raise ValueError("GLB 文件长度与头部不一致")
    offset = 12
    json_chunk: bytes | None = None
    while offset + 8 <= len(glb_bytes):
        chunk_length, chunk_type = struct.unpack_from("<II", glb_bytes, offset)
        offset += 8
        chunk = glb_bytes[offset : offset + chunk_length]
        offset += chunk_length
        if chunk_type == JSON_CHUNK_TYPE:
            json_chunk = chunk
            break
    if json_chunk is None:
        raise ValueError("GLB 缺少 JSON 数据块")
    try:
        gltf = json.loads(json_chunk.decode("utf-8").rstrip("\x00 \t\r\n"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("GLB JSON 数据块无法解析") from None
    if not isinstance(gltf, dict):
        raise ValueError("GLB JSON 数据块格式无效")  # noqa: TRY004

    accessors = gltf.get("accessors") if isinstance(gltf.get("accessors"), list) else []
    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    found = False
    meshes = gltf.get("meshes") if isinstance(gltf.get("meshes"), list) else []
    for mesh in meshes:
        if not isinstance(mesh, dict):
            continue
        primitives = mesh.get("primitives") if isinstance(mesh.get("primitives"), list) else []
        for primitive in primitives:
            if not isinstance(primitive, dict):
                continue
            attributes = primitive.get("attributes") if isinstance(primitive.get("attributes"), dict) else {}
            pos_index = attributes.get("POSITION")
            if isinstance(pos_index, int) and 0 <= pos_index < len(accessors):
                accessor = accessors[pos_index]
                if not isinstance(accessor, dict):
                    continue
                lo, hi = accessor.get("min"), accessor.get("max")
                if (
                    isinstance(lo, list)
                    and isinstance(hi, list)
                    and len(lo) >= 3
                    and len(hi) >= 3
                ):
                    try:
                        for axis in range(3):
                            mins[axis] = min(mins[axis], float(lo[axis]))
                            maxs[axis] = max(maxs[axis], float(hi[axis]))
                        found = True
                    except (TypeError, ValueError):
                        continue
    dimensions = [round(maxs[i] - mins[i], 3) for i in range(3)] if found else []
    animations: list[str] = []
    raw_animations = gltf.get("animations") if isinstance(gltf.get("animations"), list) else []
    for index, animation in enumerate(raw_animations):
        if isinstance(animation, dict) and animation.get("name"):
            animations.append(str(animation["name"]))
        else:
            animations.append(f"animation_{index}")
    nodes = gltf.get("nodes") if isinstance(gltf.get("nodes"), list) else []
    return {
        "dimensions": dimensions,
        "animations": animations,
        "mesh_count": len(meshes),
        "node_count": len(nodes),
    }


def _placeholder_thumbnail(name: str) -> bytes | None:
    try:
        import colorsys
        from io import BytesIO

        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001 - optional placeholder thumbnail
        return None
    digest = hashlib.sha256(name.encode("utf-8")).digest()
    hue = digest[0] / 255.0
    r, g, b = colorsys.hsv_to_rgb(hue, 0.55, 0.85)
    accent = (int(r * 255), int(g * 255), int(b * 255))
    image = Image.new("RGB", (256, 256), (22, 27, 38))
    draw = ImageDraw.Draw(image)
    # Soft studio backdrop
    draw.ellipse((28, 40, 228, 240), fill=(32, 39, 54))
    # Isometric cube silhouette
    top = [(128, 58), (196, 94), (128, 130), (60, 94)]
    left = [(60, 94), (128, 130), (128, 202), (60, 166)]
    right = [(196, 94), (128, 130), (128, 202), (196, 166)]
    light = tuple(min(255, c + 40) for c in accent)
    dark = tuple(max(0, int(c * 0.55)) for c in accent)
    draw.polygon(top, fill=light)
    draw.polygon(left, fill=accent)
    draw.polygon(right, fill=dark)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def save_vault_asset(
    data_dir: str | os.PathLike[str],
    name: str,
    glb_bytes: bytes,
    category: str = "character",
    theme: str = "custom",
    description: str = "",
    thumbnail_bytes: bytes | None = None,
    source: str = "upload",
) -> dict[str, Any]:
    """Validate a GLB, persist it in the User Vault and return its AssetItem."""
    if not isinstance(glb_bytes, (bytes, bytearray)) or not glb_bytes:
        raise ValueError("缺少 GLB 模型数据")
    raw = bytes(glb_bytes)
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError("GLB 文件过大（最多 64 MB）")
    info = parse_glb(raw)
    clean_name = str(name or "").strip() or "未命名模型"
    asset_id = f"vault-{uuid.uuid4().hex[:12]}"
    root = vault_dir(data_dir)
    models_dir = root / "models"
    thumbs_dir = root / "thumbnails"
    models_dir.mkdir(parents=True, exist_ok=True)
    thumbs_dir.mkdir(parents=True, exist_ok=True)

    rel_file = f"models/{asset_id}.glb"
    (root / rel_file).write_bytes(raw)

    thumb_bytes = thumbnail_bytes
    if not thumb_bytes:
        thumb_bytes = _placeholder_thumbnail(clean_name)
    rel_thumb = f"thumbnails/{asset_id}.png"
    if thumb_bytes:
        (root / rel_thumb).write_bytes(thumb_bytes)

    tags = [tag for tag in (category, theme, source) if tag]
    entry = {
        "id": asset_id,
        "name": clean_name,
        "zh_name": clean_name,
        "category": str(category or "character"),
        "theme": str(theme or "custom"),
        "tags": tags,
        "source": str(source or "upload"),
        "license": (
            "User Asset"
            if source == "upload"
            else ("Meshy Generated" if source == "meshy" else f"{source} Generated")
        ),
        "animations": info["animations"],
        "dimensions": info["dimensions"],
        "description": str(description or ""),
        "file": rel_file,
        "thumbnail": rel_thumb,
        "created_at": _now_iso(),
    }
    with _VAULT_LOCK:
        entries = _raw_vault_entries(data_dir)
        entries.append(entry)
        _write_vault_catalog(data_dir, entries)
    return _normalize_vault_item(data_dir, entry) or {}


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def delete_vault_asset(data_dir: str | os.PathLike[str], asset_id: str) -> dict[str, Any]:
    """Delete an asset from the user's vault (built-in CC0 assets are protected)."""
    wanted = str(asset_id or "").strip()
    if not wanted:
        raise ValueError("缺少素材 ID")
    with _VAULT_LOCK:
        entries = _raw_vault_entries(data_dir)
        found = next((entry for entry in entries if str(entry.get("id")) == wanted), None)
        if found is None:
            if any(item["id"] == wanted for item in _builtin_items()):
                raise ValueError("内置 CC0 素材不可删除")
            raise FileNotFoundError(f"素材不存在：{wanted}")
        remaining = [entry for entry in entries if str(entry.get("id")) != wanted]
        root = vault_dir(data_dir)
        for rel_key in ("file", "thumbnail"):
            rel = str(found.get(rel_key) or "").lstrip("/")
            if not rel:
                continue
            target = (root / rel).resolve()
            if root.resolve() in target.parents and target.is_file():
                target.unlink()
        _write_vault_catalog(data_dir, remaining)
    return {"ok": True, "deleted": wanted}


def import_asset_to_project(
    data_dir: str | os.PathLike[str],
    asset_id: str,
    project_work_dir: str | os.PathLike[str],
    dest_name: str | None = None,
) -> dict[str, Any]:
    """Copy an asset's GLB into ``work/assets/models/`` and return usage metadata."""
    asset = get_asset(data_dir, asset_id)
    source_path = Path(asset["path"])
    work_dir = Path(project_work_dir)
    base_name = dest_name or asset["id"]
    base_name = str(base_name).strip()
    if base_name.lower().endswith(".glb"):
        base_name = base_name[:-4]
    slug = _slug(base_name, _slug(asset["id"]))
    dest_dir = work_dir / "assets" / "models"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / f"{slug}.glb"
    shutil.copyfile(source_path, dest_path)
    res_path = f"res://assets/models/{slug}.glb"
    usage = (
        f"var model_scene := load(\"{res_path}\") as PackedScene\n"
        "var model := model_scene.instantiate()\n"
        "add_child(model)\n"
    )
    return {
        "asset_id": asset["id"],
        "name": asset["name"],
        "zh_name": asset["zh_name"],
        "path": res_path,
        "res_path": res_path,
        "dest": f"assets/models/{slug}.glb",
        "file_path": str(dest_path),
        "dimensions": asset["dimensions"],
        "animations": asset["animations"],
        "usage": usage,
    }


def asset_file_path(data_dir: str | os.PathLike[str], path: str) -> Path:
    """Resolve a URL path under ``/api/assets/files/`` to a safe local file."""
    raw = str(path or "").strip().lstrip("/")
    if not raw or ".." in Path(raw).parts:
        raise ValueError("素材路径无效")
    suffix = Path(raw).suffix.lower()
    if suffix not in {".glb", ".gltf", ".bin", ".png", ".jpg", ".jpeg", ".webp"}:
        raise FileNotFoundError("不支持的素材文件类型")
    parts = Path(raw).parts
    candidates: list[tuple[Path, str]] = []
    if parts and parts[0] in ("builtin", "vault"):
        origin = parts[0]
        rel = Path(*parts[1:])
        base = LIBRARY_DIR if origin == "builtin" else vault_dir(data_dir)
        candidates.append((base, str(rel)))
    else:
        candidates.append((LIBRARY_DIR, raw))
        candidates.append((vault_dir(data_dir), raw))
    for base, rel in candidates:
        base_resolved = base.resolve()
        target = (base_resolved / rel).resolve()
        if base_resolved not in target.parents and target != base_resolved:
            raise ValueError("素材路径无效")
        if target.is_file():
            return target
    raise FileNotFoundError("素材文件不存在")
