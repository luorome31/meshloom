#!/usr/bin/env python3
"""Batch 3D asset generator and Meshloom catalog registrar for Tencent Hunyuan3D-2.1.

Reads multi-batch manifests under ``pipelines/manifests/`` (``index.json`` +
``batch_01_*.json`` .. ``batch_04_*.json``), supports resumable execution,
filtering by batch/theme/suitability tier, two generation modes
(``t2i-i23d`` and ``t23d`` / ``--image-dir``), GLB v2 validation, structured
ledger tracking, and optional ``--register`` import into ``assets_library/``
with automatic 512x512 studio thumbnail rendering.

Credentials are never hardcoded; inject ``HY3D_BASE_URL`` / ``HY3D_API_KEY``
(and optionally ``T2I_BASE_URL`` / ``T2I_API_KEY`` / ``T2I_MODEL``) via
environment variables or a local ``.env`` file.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx

ROOT = Path(__file__).resolve().parent.parent
MANIFESTS_DIR = ROOT / "pipelines" / "manifests"
INDEX_PATH = MANIFESTS_DIR / "index.json"
DEFAULT_OUTPUT_DIR = ROOT / "pipelines" / "outputs" / "hunyuan3d"
LIB_DIR = ROOT / "assets_library"
MODELS_DIR = LIB_DIR / "models"
CATALOG_PATH = LIB_DIR / "catalog.json"
RENDER_THUMBS_SCRIPT = ROOT / "scripts" / "render_thumbnails.py"

GLB_MAGIC = b"glTF"
JSON_CHUNK_TYPE = 0x4E4F534A
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
TIER_ORDER = {
    "tier1_ready": 0,
    "tier2_postprocess": 1,
    "tier3_split_or_align": 2,
}
SUCCESS_STATUSES = {"completed", "complete", "succeeded", "success", "done", "finished"}
FAILURE_STATUSES = {"failed", "failure", "error", "cancelled", "canceled", "timeout"}


# ---------------------------------------------------------------------------
# Environment / .env helper (no third-party dotenv dependency required)
# ---------------------------------------------------------------------------

def load_dotenv_file(path: Path) -> None:
    """Load KEY=VALUE pairs from a .env file into os.environ (without overwriting existing vars)."""
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(key, value)


def _httpx_kwargs(url: str) -> dict[str, Any]:
    host = (urlparse(url).hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or host.startswith(("10.", "192.168.", "172.")):
        return {"trust_env": False}
    return {}


# ---------------------------------------------------------------------------
# Pure-Python GLB v2 validation & world-space dimension parser
# ---------------------------------------------------------------------------

def _mat_identity() -> list[list[float]]:
    return [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _mat_mul(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)] for r in range(4)]


def _node_local_matrix(node: dict[str, Any]) -> list[list[float]]:
    if isinstance(node.get("matrix"), list) and len(node["matrix"]) == 16:
        m = [float(v) for v in node["matrix"]]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = (node.get("translation") or [0.0, 0.0, 0.0])[:3]
    qx, qy, qz, qw = (node.get("rotation") or [0.0, 0.0, 0.0, 1.0])[:4]
    sx, sy, sz = (node.get("scale") or [1.0, 1.0, 1.0])[:3]
    norm = math.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    r00 = 1 - 2 * (qy * qy + qz * qz)
    r01 = 2 * (qx * qy - qz * qw)
    r02 = 2 * (qx * qz + qy * qw)
    r10 = 2 * (qx * qy + qz * qw)
    r11 = 1 - 2 * (qx * qx + qz * qz)
    r12 = 2 * (qy * qz - qx * qw)
    r20 = 2 * (qx * qz - qy * qw)
    r21 = 2 * (qy * qz + qx * qw)
    r22 = 1 - 2 * (qx * qx + qy * qy)
    return [
        [r00 * sx, r01 * sy, r02 * sz, float(tx)],
        [r10 * sx, r11 * sy, r12 * sz, float(ty)],
        [r20 * sx, r21 * sy, r22 * sz, float(tz)],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _transform_point(m: list[list[float]], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
        m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
        m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3],
    )


def validate_glb_bytes(raw: bytes, min_bytes: int = 1024) -> dict[str, Any]:
    """Validate GLB v2 header, JSON chunk, and compute world-space dimensions."""
    if len(raw) < max(20, min_bytes):
        raise ValueError(f"GLB too small ({len(raw)} bytes < {min_bytes})")
    if raw[:4] != GLB_MAGIC:
        raise ValueError("Missing b'glTF' magic header")
    version, total_length = struct.unpack_from("<II", raw, 4)
    if version != 2:
        raise ValueError(f"Unsupported GLB version {version} (expected 2)")
    if total_length != len(raw):
        raise ValueError(f"GLB length mismatch: header={total_length}, actual={len(raw)}")
    chunk_length, chunk_type = struct.unpack_from("<II", raw, 12)
    if chunk_type != JSON_CHUNK_TYPE:
        raise ValueError("First GLB chunk is not JSON")
    json_bytes = raw[20 : 20 + chunk_length]
    gltf = json.loads(json_bytes.decode("utf-8").rstrip("\x00 \t\r\n"))
    if not isinstance(gltf, dict):
        raise ValueError("GLB JSON chunk is not an object")

    accessors = gltf.get("accessors") if isinstance(gltf.get("accessors"), list) else []
    meshes = gltf.get("meshes") if isinstance(gltf.get("meshes"), list) else []
    nodes = gltf.get("nodes") if isinstance(gltf.get("nodes"), list) else []
    if not meshes:
        raise ValueError("GLB contains no meshes")

    mins = [math.inf] * 3
    maxs = [-math.inf] * 3
    found = False

    def visit(node_index: int, parent: list[list[float]], stack: set[int]) -> None:
        nonlocal found
        if node_index in stack or not (0 <= node_index < len(nodes)):
            return
        node = nodes[node_index]
        if not isinstance(node, dict):
            return
        world = _mat_mul(parent, _node_local_matrix(node))
        mesh_index = node.get("mesh")
        if isinstance(mesh_index, int) and 0 <= mesh_index < len(meshes):
            mesh = meshes[mesh_index]
            for primitive in (mesh.get("primitives") or []) if isinstance(mesh, dict) else []:
                if not isinstance(primitive, dict):
                    continue
                attrs = primitive.get("attributes") if isinstance(primitive.get("attributes"), dict) else {}
                pos_index = attrs.get("POSITION")
                if not (isinstance(pos_index, int) and 0 <= pos_index < len(accessors)):
                    continue
                acc = accessors[pos_index]
                lo, hi = acc.get("min"), acc.get("max")
                if not (isinstance(lo, list) and isinstance(hi, list) and len(lo) >= 3 and len(hi) >= 3):
                    continue
                try:
                    x0, y0, z0 = float(lo[0]), float(lo[1]), float(lo[2])
                    x1, y1, z1 = float(hi[0]), float(hi[1]), float(hi[2])
                except (TypeError, ValueError):
                    continue
                for cx in (x0, x1):
                    for cy in (y0, y1):
                        for cz in (z0, z1):
                            wx, wy, wz = _transform_point(world, (cx, cy, cz))
                            if math.isfinite(wx) and math.isfinite(wy) and math.isfinite(wz):
                                mins[0] = min(mins[0], wx)
                                mins[1] = min(mins[1], wy)
                                mins[2] = min(mins[2], wz)
                                maxs[0] = max(maxs[0], wx)
                                maxs[1] = max(maxs[1], wy)
                                maxs[2] = max(maxs[2], wz)
                                found = True
        next_stack = stack | {node_index}
        for child in node.get("children") or []:
            if isinstance(child, int):
                visit(child, world, next_stack)

    scenes = gltf.get("scenes") if isinstance(gltf.get("scenes"), list) else []
    scene_index = gltf.get("scene", 0)
    roots: list[int] = []
    if isinstance(scene_index, int) and 0 <= scene_index < len(scenes):
        scene = scenes[scene_index]
        if isinstance(scene, dict):
            roots = [n for n in scene.get("nodes") or [] if isinstance(n, int)]
    if not roots:
        child_ids = {
            c
            for n in nodes
            if isinstance(n, dict)
            for c in (n.get("children") or [])
            if isinstance(c, int)
        }
        roots = [i for i in range(len(nodes)) if i not in child_ids]
    identity = _mat_identity()
    for root in roots:
        visit(root, identity, set())

    if not found:
        for mesh in meshes:
            if not isinstance(mesh, dict):
                continue
            for primitive in mesh.get("primitives") or []:
                if not isinstance(primitive, dict):
                    continue
                attrs = primitive.get("attributes") if isinstance(primitive.get("attributes"), dict) else {}
                pos_index = attrs.get("POSITION")
                if isinstance(pos_index, int) and 0 <= pos_index < len(accessors):
                    acc = accessors[pos_index]
                    lo, hi = acc.get("min"), acc.get("max")
                    if isinstance(lo, list) and isinstance(hi, list) and len(lo) >= 3 and len(hi) >= 3:
                        for axis in range(3):
                            mins[axis] = min(mins[axis], float(lo[axis]))
                            maxs[axis] = max(maxs[axis], float(hi[axis]))
                        found = True

    dimensions = (
        {
            "width": round(maxs[0] - mins[0], 3),
            "height": round(maxs[1] - mins[1], 3),
            "depth": round(maxs[2] - mins[2], 3),
        }
        if found
        else {"width": 0.0, "height": 0.0, "depth": 0.0}
    )
    animations = [
        str(a["name"]) if isinstance(a, dict) and a.get("name") else f"animation_{idx}"
        for idx, a in enumerate(gltf.get("animations") or [])
    ]
    materials_count = len(gltf.get("materials") or [])
    textures_count = len(gltf.get("textures") or [])
    return {
        "size_bytes": len(raw),
        "size_kb": round(len(raw) / 1024.0, 1),
        "dimensions": dimensions,
        "animations": animations,
        "meshes_count": len(meshes),
        "materials_count": materials_count,
        "textures_count": textures_count,
    }


def is_valid_glb_file(path: Path, min_bytes: int = 1024) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return validate_glb_bytes(path.read_bytes(), min_bytes=min_bytes)
    except (OSError, ValueError, struct.error):
        return None


# ---------------------------------------------------------------------------
# Manifest loading & filtering
# ---------------------------------------------------------------------------

def resolve_manifest_files(batches: list[str] | None, manifests: list[str] | None) -> list[Path]:
    """Resolve CLI --batch / --manifest arguments into ordered manifest file paths."""
    paths: list[Path] = []
    if manifests:
        for item in manifests:
            p = Path(item).expanduser()
            if not p.is_absolute():
                p = (ROOT / p).resolve() if (ROOT / p).exists() else (MANIFESTS_DIR / p).resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Manifest file not found: {item}")
            if p not in paths:
                paths.append(p)
        return paths

    index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    batch_entries = index.get("batches") or []
    by_id = {entry["batch_id"]: MANIFESTS_DIR / entry["file"] for entry in batch_entries}
    by_file = {entry["file"]: MANIFESTS_DIR / entry["file"] for entry in batch_entries}

    requested = batches or ["all"]
    if any(b.lower() == "all" for b in requested):
        return [MANIFESTS_DIR / entry["file"] for entry in batch_entries]

    for item in requested:
        candidate_path = Path(item)
        if candidate_path.is_file():
            resolved = candidate_path.resolve()
        elif (ROOT / item).is_file():
            resolved = (ROOT / item).resolve()
        elif item in by_id:
            resolved = by_id[item]
        elif item in by_file:
            resolved = by_file[item]
        else:
            # Allow short prefixes like "batch_01"
            matches = [path for bid, path in by_id.items() if bid.startswith(item)]
            if len(matches) == 1:
                resolved = matches[0]
            else:
                raise FileNotFoundError(
                    f"Unknown batch '{item}'. Available: {', '.join(by_id.keys())}"
                )
        if resolved not in paths:
            paths.append(resolved)
    return paths


def load_assets(
    manifest_paths: list[Path],
    *,
    themes: set[str] | None = None,
    tiers: set[str] | None = None,
    ids: set[str] | None = None,
    tier1_first: bool = True,
) -> list[dict[str, Any]]:
    """Load assets across manifest files, apply filters, and optionally prioritize tier1_ready."""
    collected: list[tuple[int, int, dict[str, Any]]] = []
    seq = 0
    for manifest_path in manifest_paths:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        batch_id = data.get("batch_id") or manifest_path.stem
        defaults = data.get("hunyuan3d_2_1_defaults") or {}
        for asset in data.get("assets") or []:
            aid = str(asset["id"])
            theme = str(asset.get("theme") or "")
            tier = str(asset.get("ai_suitability") or "tier1_ready")
            if themes and theme not in themes:
                continue
            if tiers and tier not in tiers:
                continue
            if ids and aid not in ids:
                continue
            enriched = dict(asset)
            enriched["_batch_id"] = batch_id
            enriched["_manifest_file"] = manifest_path.name
            enriched["_defaults"] = defaults
            tier_rank = TIER_ORDER.get(tier, 99) if tier1_first else 0
            collected.append((tier_rank, seq, enriched))
            seq += 1
    collected.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in collected]


# ---------------------------------------------------------------------------
# 2D Text-to-Image client (for --mode t2i-i23d)
# ---------------------------------------------------------------------------

def generate_reference_image(
    *,
    prompt: str,
    negative_prompt: str,
    t2i_url: str,
    t2i_api_key: str,
    t2i_model: str,
    t2i_protocol: str,
    size: str,
    seed: int | None,
    timeout: float,
) -> bytes:
    """Call a configurable 2D T2I endpoint and return PNG/JPEG image bytes."""
    if not t2i_url:
        raise RuntimeError(
            "T2I endpoint not configured. Set T2I_BASE_URL / --t2i-url, "
            "or pass --image-dir with pre-generated reference images."
        )
    url = t2i_url.strip().rstrip("/")
    headers: dict[str, str] = {"Content-Type": "application/json"}
    if t2i_api_key:
        headers["Authorization"] = f"Bearer {t2i_api_key}"

    proto = t2i_protocol.lower()
    if proto == "auto":
        if "/sdapi/" in url or "txt2img" in url:
            proto = "sdwebui"
        else:
            proto = "openai"

    with httpx.Client(timeout=httpx.Timeout(timeout, connect=15.0), **_httpx_kwargs(url)) as client:
        if proto == "sdwebui":
            endpoint = url if url.endswith("/txt2img") else f"{url}/sdapi/v1/txt2img"
            width, height = (int(x) for x in size.lower().split("x", 1))
            payload: dict[str, Any] = {
                "prompt": prompt,
                "negative_prompt": negative_prompt,
                "width": width,
                "height": height,
                "steps": 28,
            }
            if seed is not None:
                payload["seed"] = int(seed)
            resp = client.post(endpoint, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"T2I (sdwebui) failed ({resp.status_code}): {resp.text[:300]}")
            data = resp.json()
            images = data.get("images") or []
            if not images:
                raise RuntimeError("T2I (sdwebui) returned no images")
            raw_b64 = images[0].split(",", 1)[-1]
            return base64.b64decode(raw_b64)

        # OpenAI-compatible (/v1/images/generations or full URL)
        endpoint = url if url.endswith("/images/generations") else f"{url}/images/generations"
        payload = {
            "model": t2i_model or "flux-schnell",
            "prompt": prompt,
            "size": size,
            "n": 1,
            "response_format": "b64_json",
        }
        if negative_prompt:
            payload["negative_prompt"] = negative_prompt
        if seed is not None:
            payload["seed"] = int(seed)

        resp = client.post(endpoint, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"T2I (openai) failed ({resp.status_code}): {resp.text[:300]}")
        data = resp.json()
        items = data.get("data") if isinstance(data, dict) else None
        if isinstance(items, list) and items:
            first = items[0]
            if isinstance(first, dict):
                if first.get("b64_json"):
                    return base64.b64decode(first["b64_json"])
                if first.get("url"):
                    img_resp = client.get(first["url"], follow_redirects=True)
                    img_resp.raise_for_status()
                    return img_resp.content
        for key in ("image_base64", "image", "b64_json"):
            val = data.get(key) if isinstance(data, dict) else None
            if isinstance(val, str) and val.strip():
                return base64.b64decode(val.split(",", 1)[-1])
        raise RuntimeError(f"T2I returned unexpected payload: {str(data)[:300]}")


# ---------------------------------------------------------------------------
# Hunyuan3D-2.1 API client (aligned with backend/providers_3d.py)
# ---------------------------------------------------------------------------

def _decode_glb_from_response(
    client: httpx.Client,
    response: httpx.Response,
    headers: dict[str, str],
    base_url: str,
) -> bytes | None:
    if response.content[:4] == GLB_MAGIC:
        return response.content
    data = response.json()
    for key in ("model_base64", "glb_base64", "glb_b64", "model_b64", "base64"):
        val = data.get(key) if isinstance(data, dict) else None
        if isinstance(val, str) and val.strip():
            text = val.split(",", 1)[1] if val.startswith("data:") and "," in val else val
            try:
                raw = base64.b64decode("".join(text.split()), validate=False)
            except (binascii.Error, ValueError):
                continue
            if raw[:4] == GLB_MAGIC:
                return raw
    for key in ("glb_url", "model_url", "url", "download_url"):
        val = data.get(key) if isinstance(data, dict) else None
        if isinstance(val, str) and val.strip():
            target = val if val.startswith(("http://", "https://")) else urljoin(base_url + "/", val)
            dl = client.get(target, headers=headers, follow_redirects=True)
            dl.raise_for_status()
            if dl.content[:4] == GLB_MAGIC:
                return dl.content
    return None


def call_hunyuan3d(
    *,
    base_url: str,
    api_key: str,
    payload: dict[str, Any],
    sync_mode: bool = False,
    timeout: float = 600.0,
    poll_interval: float = 2.0,
) -> tuple[bytes, str]:
    """Submit a generation task to Hunyuan3D-2.1 (/send + /status/{uid}, or /generate)."""
    root = base_url.strip().rstrip("/")
    headers = {"Content-Type": "application/json", "Connection": "close"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    deadline = time.monotonic() + max(30.0, float(timeout))
    client_opts = {
        **_httpx_kwargs(root),
        "limits": httpx.Limits(max_keepalive_connections=0, max_connections=4),
    }
    with httpx.Client(timeout=httpx.Timeout(max(60.0, float(timeout)), connect=15.0), **client_opts) as client:
        if not sync_mode:
            resp: httpx.Response | None = None
            for attempt in range(3):
                try:
                    resp = client.post(f"{root}/send", headers=headers, json=payload)
                    break
                except (httpx.HTTPError, OSError):
                    if attempt == 2:
                        raise
                    time.sleep(2.0)
            assert resp is not None
            if resp.status_code not in (404, 405):
                if resp.status_code >= 400:
                    raise RuntimeError(f"POST /send failed ({resp.status_code}): {resp.text[:400]}")
                if resp.content[:4] == GLB_MAGIC:
                    return resp.content, "sync"
                sent = resp.json()
                uid = str(sent.get("uid") or sent.get("task_id") or sent.get("id") or "").strip()
                if not uid:
                    raise RuntimeError(f"POST /send did not return uid: {sent}")
                status_url = f"{root}/status/{quote(uid, safe='')}"
                consecutive_net_errs = 0
                while True:
                    try:
                        st_resp = client.get(status_url, headers=headers)
                        consecutive_net_errs = 0
                    except (httpx.HTTPError, OSError):
                        consecutive_net_errs += 1
                        if consecutive_net_errs >= 10 or time.monotonic() >= deadline:
                            raise
                        time.sleep(poll_interval)
                        continue
                    if st_resp.status_code >= 400:
                        raise RuntimeError(
                            f"GET /status/{uid} failed ({st_resp.status_code}): {st_resp.text[:400]}"
                        )
                    if st_resp.content[:4] == GLB_MAGIC:
                        return st_resp.content, uid
                    data = st_resp.json()
                    status = str(data.get("status") or data.get("state") or "").strip().lower()
                    if status in FAILURE_STATUSES:
                        err = data.get("error") or data.get("message") or data.get("detail") or status
                        raise RuntimeError(f"Task {uid} failed: {err}")
                    if status in SUCCESS_STATUSES or not status:
                        glb = _decode_glb_from_response(client, st_resp, headers, root)
                        if glb is not None:
                            return glb, uid
                        if status in SUCCESS_STATUSES:
                            raise RuntimeError(f"Task {uid} completed without GLB payload")
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Task {uid} timed out after {timeout:.0f}s")
                    time.sleep(poll_interval)

        # Synchronous fallback (/generate)
        resp = client.post(f"{root}/generate", headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"POST /generate failed ({resp.status_code}): {resp.text[:400]}")
        glb = _decode_glb_from_response(client, resp, headers, root)
        if glb is None:
            raise RuntimeError(f"POST /generate did not return valid GLB: {resp.text[:300]}")
        return glb, "sync"


# ---------------------------------------------------------------------------
# Reference image discovery
# ---------------------------------------------------------------------------

def find_reference_image(image_dir: Path | None, asset_id: str, fallback_image: Path | None) -> Path | None:
    if image_dir is not None:
        for ext in IMAGE_EXTS:
            candidate = image_dir / f"{asset_id}{ext}"
            if candidate.is_file():
                return candidate
    if fallback_image is not None and fallback_image.is_file():
        return fallback_image
    return None


# ---------------------------------------------------------------------------
# Ledger & Catalog registration
# ---------------------------------------------------------------------------

def load_ledger(path: Path) -> dict[str, Any]:
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("items"), dict):
                return data
        except (OSError, ValueError):
            pass
    return {
        "schema_version": "1.0.0",
        "updated_at": "",
        "items": {},
    }


def save_ledger(path: Path, ledger: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def register_asset_in_catalog(
    asset: dict[str, Any],
    glb_src: Path,
    glb_info: dict[str, Any],
) -> dict[str, Any]:
    """Copy GLB into assets_library/models/<id>.glb and upsert into assets_library/catalog.json."""
    aid = str(asset["id"])
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    dest_glb = MODELS_DIR / f"{aid}.glb"
    shutil.copy2(glb_src, dest_glb)

    if CATALOG_PATH.is_file():
        catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        if not isinstance(catalog, list):
            raise RuntimeError(f"{CATALOG_PATH} is not a JSON list")
    else:
        catalog = []

    raw_tags = list(asset.get("tags") or [])
    for extra in (asset.get("catalog_theme"), asset.get("catalog_category"), "hunyuan3d-2.1", "pbr"):
        if extra and extra not in raw_tags:
            raw_tags.append(str(extra))

    entry = {
        "id": aid,
        "name": str(asset.get("name") or aid),
        "zh_name": str(asset.get("zh_name") or asset.get("name") or aid),
        "category": str(asset.get("catalog_category") or "prop"),
        "theme": str(asset.get("catalog_theme") or "adventure"),
        "tags": raw_tags,
        "source": "hunyuan3d-2.1",
        "file": f"models/{aid}.glb",
        "thumbnail": f"thumbnails/{aid}.png",
        "license": "Tencent-Hunyuan3D-2.1-Non-Commercial",
        "animations": list(glb_info.get("animations") or []),
        "dimensions": dict(glb_info.get("dimensions") or {"width": 0.0, "height": 0.0, "depth": 0.0}),
        "description": (
            f"{asset.get('zh_name') or asset.get('name')}（{asset.get('theme_zh') or asset.get('theme')} · "
            f"{asset.get('asset_type_zh') or asset.get('asset_type')}），由 Tencent Hunyuan3D-2.1 生成的 PBR 3D 资产。"
        ),
        "size_kb": float(glb_info.get("size_kb") or round(dest_glb.stat().st_size / 1024.0, 1)),
    }

    replaced = False
    for idx, existing in enumerate(catalog):
        if isinstance(existing, dict) and existing.get("id") == aid:
            catalog[idx] = entry
            replaced = True
            break
    if not replaced:
        catalog.append(entry)

    prev_mode = CATALOG_PATH.stat().st_mode & 0o777 if CATALOG_PATH.exists() else 0o644
    fd, tmp_name = tempfile.mkstemp(prefix=".catalog-", dir=str(CATALOG_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n")
        os.chmod(tmp_name, prev_mode)
        os.replace(tmp_name, CATALOG_PATH)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return entry


def render_thumbnails_for_ids(asset_ids: list[str]) -> None:
    if not asset_ids:
        return
    venv_py = ROOT / ".venv" / "bin" / "python"
    py_exe = str(venv_py) if venv_py.is_file() else sys.executable
    cmd = [py_exe, str(RENDER_THUMBS_SCRIPT), "--ids", *asset_ids]
    print(f"[register] Rendering 512x512 thumbnails for {len(asset_ids)} asset(s): {' '.join(asset_ids)}")
    subprocess.run(cmd, cwd=str(ROOT), check=True)


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Resumable batch 3D asset generator for Tencent Hunyuan3D-2.1 & Meshloom."
    )
    parser.add_argument(
        "--manifest",
        action="append",
        help="Explicit manifest JSON path (repeatable). Overrides --batch.",
    )
    parser.add_argument(
        "--batch",
        action="append",
        help="Batch ID/prefix/filename or 'all' (repeatable; default: all).",
    )
    parser.add_argument(
        "--theme",
        action="append",
        help="Filter by manifest theme (e.g. medieval_fantasy, sci_fi). Repeatable.",
    )
    parser.add_argument(
        "--tier",
        "--suitability",
        dest="tiers",
        action="append",
        help="Filter by ai_suitability (tier1_ready, tier2_postprocess, tier3_split_or_align). Repeatable.",
    )
    parser.add_argument(
        "--ids",
        nargs="*",
        help="Filter to specific asset IDs.",
    )
    parser.add_argument(
        "--no-tier-priority",
        action="store_true",
        help="Keep manifest order instead of sorting tier1_ready first.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Maximum number of assets to process in this run (0 = unlimited).",
    )
    parser.add_argument(
        "--mode",
        choices=("t2i-i23d", "t23d"),
        default="t2i-i23d",
        help="Generation mode: 't2i-i23d' (2D ref image -> Hunyuan3D-2.1) or 't23d' (direct prompt).",
    )
    parser.add_argument(
        "--image-dir",
        type=Path,
        default=None,
        help="Directory with pre-generated reference images (<id>.png/.jpg/.webp) for I23D.",
    )
    parser.add_argument(
        "--fallback-image",
        type=Path,
        default=None,
        help="Optional single fallback image used when <image-dir>/<id>.* is absent (handy for smoke tests).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for generated GLBs, cached ref images, and ledger (default: {DEFAULT_OUTPUT_DIR}).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=ROOT / ".env",
        help="Optional .env file to load credentials from (default: <repo>/.env).",
    )
    parser.add_argument(
        "--base-url",
        default="",
        help="Hunyuan3D-2.1 base URL (default: env HY3D_BASE_URL).",
    )
    parser.add_argument(
        "--api-key",
        default="",
        help="Hunyuan3D-2.1 Bearer API key (default: env HY3D_API_KEY).",
    )
    parser.add_argument(
        "--t2i-url",
        default="",
        help="2D T2I base URL for --mode t2i-i23d (default: env T2I_BASE_URL).",
    )
    parser.add_argument(
        "--t2i-api-key",
        default="",
        help="2D T2I Bearer API key (default: env T2I_API_KEY).",
    )
    parser.add_argument(
        "--t2i-model",
        default="",
        help="2D T2I model name (default: env T2I_MODEL or flux-schnell).",
    )
    parser.add_argument(
        "--t2i-protocol",
        choices=("auto", "openai", "sdwebui"),
        default="auto",
        help="2D T2I API protocol (default: auto).",
    )
    parser.add_argument(
        "--t2i-size",
        default="1024x1024",
        help="2D reference image resolution (default: 1024x1024).",
    )
    parser.add_argument(
        "--no-texture",
        action="store_true",
        help="Override manifest params to disable PBR texture generation (shape only).",
    )
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Use synchronous POST /generate instead of async /send + /status/{id}.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=600.0,
        help="Per-asset timeout in seconds (default: 600).",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=2.0,
        help="Polling interval in seconds for /status/{id} (default: 2.0).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate even if a valid .glb already exists.",
    )
    parser.add_argument(
        "--force-t2i",
        action="store_true",
        help="Regenerate cached 2D reference image in t2i-i23d mode.",
    )
    parser.add_argument(
        "--register",
        action="store_true",
        help="Copy validated GLBs to assets_library/models/, update catalog.json, and render 512x512 thumbnails.",
    )
    parser.add_argument(
        "--register-only",
        action="store_true",
        help="Offline mode: register already-generated valid GLBs under --output-dir without calling remote APIs.",
    )
    parser.add_argument(
        "--skip-thumbnails",
        action="store_true",
        help="With --register, update catalog.json without running render_thumbnails.py.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List selected assets and payloads without calling external services.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    load_dotenv_file(args.env_file)
    base_url = (args.base_url or os.environ.get("HY3D_BASE_URL") or "").strip().rstrip("/")
    api_key = (args.api_key or os.environ.get("HY3D_API_KEY") or "").strip()
    t2i_url = (args.t2i_url or os.environ.get("T2I_BASE_URL") or "").strip().rstrip("/")
    t2i_api_key = (args.t2i_api_key or os.environ.get("T2I_API_KEY") or "").strip()
    t2i_model = (args.t2i_model or os.environ.get("T2I_MODEL") or "flux-schnell").strip()

    manifest_paths = resolve_manifest_files(args.batch, args.manifest)
    assets = load_assets(
        manifest_paths,
        themes=set(args.theme) if args.theme else None,
        tiers=set(args.tiers) if args.tiers else None,
        ids=set(args.ids) if args.ids else None,
        tier1_first=not args.no_tier_priority,
    )
    if args.limit and args.limit > 0:
        assets = assets[: args.limit]

    if not assets:
        print("No assets matched the requested filters.", file=sys.stderr)
        return 1

    if args.register_only:
        args.register = True

    offline_register = args.register_only or (args.register and not base_url)
    if not args.dry_run and not offline_register and not base_url:
        print("Error: set HY3D_BASE_URL or pass --base-url (e.g. http://10.0.16.31:8081).", file=sys.stderr)
        return 2

    out_dir = args.output_dir.expanduser().resolve()
    models_out = out_dir / "models"
    refs_out = out_dir / "ref_images"
    ledger_path = out_dir / "ledger.json"
    models_out.mkdir(parents=True, exist_ok=True)
    refs_out.mkdir(parents=True, exist_ok=True)
    ledger = load_ledger(ledger_path)

    print(
        f"Selected {len(assets)} asset(s) from {len(manifest_paths)} manifest(s) "
        f"| mode={args.mode} | output={out_dir}"
    )

    if args.dry_run:
        for idx, asset in enumerate(assets, 1):
            print(
                f"  [{idx:2d}/{len(assets)}] {asset['id']:32s} "
                f"tier={asset.get('ai_suitability'):18s} theme={asset.get('theme'):16s} "
                f"zh={asset.get('zh_name')}"
            )
        return 0

    registered_ids: list[str] = []
    succeeded = 0
    skipped = 0
    failed = 0

    for idx, asset in enumerate(assets, 1):
        aid = str(asset["id"])
        batch_id = str(asset["_batch_id"])
        glb_path = models_out / f"{aid}.glb"
        params = dict(asset.get("hunyuan3d_params") or {})
        defaults = dict(asset.get("_defaults") or {})
        post_process = list(asset.get("post_process") or [])

        existing_info = None if args.force else is_valid_glb_file(glb_path)
        if existing_info is not None:
            print(
                f"[{idx:2d}/{len(assets)}] SKIP {aid} (valid GLB already exists: "
                f"{existing_info['size_kb']} KB)"
            )
            skipped += 1
            entry_record = ledger["items"].get(aid) or {}
            entry_record.update(
                {
                    "id": aid,
                    "batch_id": batch_id,
                    "name": asset.get("name"),
                    "zh_name": asset.get("zh_name"),
                    "ai_suitability": asset.get("ai_suitability"),
                    "status": "skipped_existing",
                    "glb_path": str(glb_path),
                    "size_kb": existing_info["size_kb"],
                    "dimensions": existing_info["dimensions"],
                    "post_process": post_process,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            if args.register:
                register_asset_in_catalog(asset, glb_path, existing_info)
                entry_record["registered"] = True
                registered_ids.append(aid)
            ledger["items"][aid] = entry_record
            save_ledger(ledger_path, ledger)
            continue

        if offline_register:
            print(f"[{idx:2d}/{len(assets)}] MISS {aid} (offline register mode: no valid GLB at {glb_path})")
            skipped += 1
            continue

        t0 = time.monotonic()
        print(f"[{idx:2d}/{len(assets)}] RUN  {aid} ({asset.get('zh_name')}) ...")

        try:
            payload: dict[str, Any] = {
                "type": str(params.get("type") or defaults.get("type") or "glb"),
                "texture": False if args.no_texture else bool(params.get("texture", defaults.get("texture", True))),
                "remove_background": bool(params.get("remove_background", defaults.get("remove_background", True))),
            }
            for opt_key in ("octree_resolution", "num_inference_steps", "guidance_scale", "face_count", "seed"):
                if opt_key in params and params[opt_key] is not None:
                    payload[opt_key] = params[opt_key]

            ref_image_path = find_reference_image(args.image_dir, aid, args.fallback_image)
            ref_source = ""

            if ref_image_path is not None:
                image_bytes = ref_image_path.read_bytes()
                payload["image"] = base64.b64encode(image_bytes).decode("ascii")
                ref_source = str(ref_image_path)
            elif args.mode == "t2i-i23d":
                cached_ref = refs_out / f"{aid}.png"
                if cached_ref.is_file() and not args.force_t2i and cached_ref.stat().st_size > 256:
                    image_bytes = cached_ref.read_bytes()
                    ref_source = str(cached_ref)
                else:
                    t2i_prompt = str(asset.get("t2i_prompt") or asset.get("prompt") or asset.get("name"))
                    neg_prompt = str(asset.get("negative_prompt") or defaults.get("negative_prompt") or "")
                    image_bytes = generate_reference_image(
                        prompt=t2i_prompt,
                        negative_prompt=neg_prompt,
                        t2i_url=t2i_url,
                        t2i_api_key=t2i_api_key,
                        t2i_model=t2i_model,
                        t2i_protocol=args.t2i_protocol,
                        size=args.t2i_size,
                        seed=params.get("seed"),
                        timeout=min(180.0, args.timeout),
                    )
                    cached_ref.write_bytes(image_bytes)
                    ref_source = str(cached_ref)
                payload["image"] = base64.b64encode(image_bytes).decode("ascii")
            else:
                payload["prompt"] = str(asset.get("prompt") or asset.get("name"))
                if asset.get("negative_prompt"):
                    payload["negative_prompt"] = str(asset["negative_prompt"])

            glb_bytes, task_id = call_hunyuan3d(
                base_url=base_url,
                api_key=api_key,
                payload=payload,
                sync_mode=args.sync,
                timeout=args.timeout,
                poll_interval=args.poll_interval,
            )
            glb_info = validate_glb_bytes(glb_bytes)

            tmp_glb = glb_path.with_suffix(".glb.tmp")
            tmp_glb.write_bytes(glb_bytes)
            os.replace(tmp_glb, glb_path)

            elapsed = round(time.monotonic() - t0, 2)
            succeeded += 1
            print(
                f"       OK   {aid} | {elapsed:.1f}s | {glb_info['size_kb']} KB | "
                f"dims={glb_info['dimensions']} | tex={glb_info['textures_count']}"
            )

            logged_params = {k: v for k, v in payload.items() if k != "image"}
            record: dict[str, Any] = {
                "id": aid,
                "batch_id": batch_id,
                "name": asset.get("name"),
                "zh_name": asset.get("zh_name"),
                "theme": asset.get("theme"),
                "ai_suitability": asset.get("ai_suitability"),
                "status": "ok",
                "task_id": task_id,
                "elapsed_s": elapsed,
                "ref_image": ref_source,
                "glb_path": str(glb_path),
                "size_kb": glb_info["size_kb"],
                "dimensions": glb_info["dimensions"],
                "meshes_count": glb_info["meshes_count"],
                "materials_count": glb_info["materials_count"],
                "textures_count": glb_info["textures_count"],
                "params": logged_params,
                "post_process": post_process,
                "error": None,
                "registered": False,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            if args.register:
                register_asset_in_catalog(asset, glb_path, glb_info)
                record["registered"] = True
                registered_ids.append(aid)

            ledger["items"][aid] = record
            save_ledger(ledger_path, ledger)

        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 2)
            failed += 1
            print(f"       FAIL {aid} ({elapsed:.1f}s): {exc}", file=sys.stderr)
            ledger["items"][aid] = {
                "id": aid,
                "batch_id": batch_id,
                "name": asset.get("name"),
                "zh_name": asset.get("zh_name"),
                "theme": asset.get("theme"),
                "ai_suitability": asset.get("ai_suitability"),
                "status": "failed",
                "elapsed_s": elapsed,
                "params": params,
                "post_process": post_process,
                "error": str(exc),
                "registered": False,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            save_ledger(ledger_path, ledger)

    if args.register and registered_ids and not args.skip_thumbnails:
        render_thumbnails_for_ids(registered_ids)

    print(
        f"\nBatch summary: ok={succeeded}, skipped={skipped}, failed={failed}, "
        f"registered={len(registered_ids)} | ledger={ledger_path}"
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
