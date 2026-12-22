"""Meshy v2 Image-to-3D / Text-to-3D client with credit checks and mock mode."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from . import config

MESHY_BASE = "https://api.meshy.ai/openapi/v2"
ESTIMATED_CREDITS = 30
_TRUTHY = ("1", "true", "yes", "on")


class MeshyError(RuntimeError):
    """Raised when a Meshy task fails or the API is misconfigured."""


class MeshyLimitError(ValueError):
    """Raised when a Meshy request would exceed the configured credit limit."""


def is_mock() -> bool:
    return str(os.environ.get("STUDIO_MOCK_MESHY", "")).strip().lower() in _TRUTHY


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


def _extract_task_id(data: Any) -> str:
    if isinstance(data, str):
        return data
    if isinstance(data, dict):
        for key in ("result", "id", "task_id"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
            if isinstance(value, dict):
                nested = value.get("id") or value.get("task_id")
                if isinstance(nested, str) and nested.strip():
                    return nested.strip()
    raise MeshyError("Meshy 未返回任务 ID")


def _request_json(method: str, url: str, api_key: str, payload: dict[str, Any] | None = None) -> Any:
    try:
        with httpx.Client(timeout=60.0) as client:
            response = client.request(method, url, headers=_headers(api_key), json=payload)
    except httpx.HTTPError as exc:
        raise MeshyError(f"无法连接 Meshy 服务：{exc}") from None
    if response.status_code >= 400:
        detail = response.text[:400].strip()
        raise MeshyError(f"Meshy 请求失败（{response.status_code}）：{detail}")
    try:
        return response.json()
    except ValueError:
        raise MeshyError("Meshy 返回了无法解析的响应") from None


def create_image_to_3d(api_key: str, image_url: str, **options: Any) -> str:
    payload: dict[str, Any] = {
        "image_url": image_url,
        "enable_pbr": True,
        "should_remesh": True,
        "should_texture": True,
    }
    payload.update({key: value for key, value in options.items() if value is not None})
    data = _request_json("POST", f"{MESHY_BASE}/image-to-3d", api_key, payload)
    return _extract_task_id(data)


def create_text_to_3d(api_key: str, prompt: str, **options: Any) -> str:
    payload: dict[str, Any] = {
        "mode": "preview",
        "prompt": prompt,
        "art_style": "realistic",
        "should_remesh": True,
        "enable_pbr": True,
    }
    payload.update({key: value for key, value in options.items() if value is not None})
    data = _request_json("POST", f"{MESHY_BASE}/text-to-3d", api_key, payload)
    return _extract_task_id(data)


def get_task(api_key: str, task_id: str) -> dict[str, Any]:
    data = _request_json("GET", f"{MESHY_BASE}/tasks/{task_id}", api_key)
    if not isinstance(data, dict):
        raise MeshyError("Meshy 任务响应格式无效")
    return data


def wait_for_task(
    api_key: str,
    task_id: str,
    timeout: float = 300.0,
    poll_interval: float = 3.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + max(1.0, float(timeout))
    while True:
        task = get_task(api_key, task_id)
        status = str(task.get("status") or "").upper()
        if status in ("SUCCEEDED", "SUCCESS", "COMPLETED"):
            return task
        if status in ("FAILED", "CANCELED", "CANCELLED", "ERROR"):
            error = task.get("task_error") or task.get("error") or task.get("message") or status
            raise MeshyError(f"Meshy 任务失败：{error}")
        if time.monotonic() >= deadline:
            raise MeshyError("Meshy 任务处理超时")
        time.sleep(max(0.05, float(poll_interval)))


def _extract_model_url(task: dict[str, Any]) -> str:
    urls = task.get("model_urls")
    if isinstance(urls, dict):
        for key in ("glb", "GLB", "model_glb"):
            value = urls.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    for key in ("model_url", "glb_url", "asset_url"):
        value = task.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    raise MeshyError("Meshy 任务结果缺少 GLB 下载地址")


def download_model(url: str) -> bytes:
    try:
        with httpx.Client(timeout=120.0, follow_redirects=True) as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        raise MeshyError(f"下载 Meshy 模型失败：{exc}") from None
    if response.status_code >= 400:
        raise MeshyError(f"下载 Meshy 模型失败（{response.status_code}）")
    raw = response.content
    if not raw.startswith(b"glTF"):
        raise MeshyError("Meshy 返回的模型不是有效的 GLB 文件")
    return raw


def credits_from_task(task: dict[str, Any]) -> int:
    for key in ("credits_consumed", "consumed_credits", "credits"):
        value = task.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
            return round(value)
    return ESTIMATED_CREDITS


def check_credit_limit(limit: int | None, consumed: int, estimate: int = ESTIMATED_CREDITS) -> None:
    if limit is None:
        return
    if consumed + estimate > limit:
        raise MeshyLimitError(
            f"Meshy 额度不足：已用 {consumed} 点，本次预计 {estimate} 点，上限 {limit} 点"
        )


def _ledger_path(data_dir: str | os.PathLike[str]) -> Path:
    return Path(data_dir).expanduser() / "meshy_ledger.json"


def read_ledger(data_dir: str | os.PathLike[str]) -> dict[str, Any]:
    path = _ledger_path(data_dir)
    if not path.is_file():
        return {"total_credits": 0, "entries": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"total_credits": 0, "entries": []}
    if not isinstance(data, dict):
        return {"total_credits": 0, "entries": []}
    entries = data.get("entries") if isinstance(data.get("entries"), list) else []
    total = data.get("total_credits")
    if not isinstance(total, (int, float)):
        total = sum(int(entry.get("credits", 0)) for entry in entries if isinstance(entry, dict))
    return {"total_credits": int(total), "entries": entries}


def record_usage(
    data_dir: str | os.PathLike[str],
    project_id: str,
    asset_name: str,
    credits: int,
    task_id: str,
    mode: str,
) -> dict[str, Any]:
    root = Path(data_dir).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    ledger = read_ledger(data_dir)
    ledger["total_credits"] = int(ledger["total_credits"]) + int(credits)
    ledger["entries"].append(
        {
            "project_id": project_id,
            "asset_name": asset_name,
            "credits": int(credits),
            "task_id": task_id,
            "mode": mode,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
    )
    path = _ledger_path(data_dir)
    fd, tmp_name = tempfile.mkstemp(prefix=".ledger-", dir=str(root))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(ledger, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return ledger


def make_mock_glb(name: str = "model") -> bytes:
    """Build a valid minimal textured-cube GLB for offline tests."""
    positions = [
        (-0.5, -0.5, -0.5),
        (0.5, -0.5, -0.5),
        (0.5, 0.5, -0.5),
        (-0.5, 0.5, -0.5),
        (-0.5, -0.5, 0.5),
        (0.5, -0.5, 0.5),
        (0.5, 0.5, 0.5),
        (-0.5, 0.5, 0.5),
    ]
    indices = [
        4, 5, 6, 4, 6, 7,
        1, 0, 3, 1, 3, 2,
        5, 1, 2, 5, 2, 6,
        0, 4, 7, 0, 7, 3,
        3, 7, 6, 3, 6, 2,
        0, 1, 5, 0, 5, 4,
    ]
    pos_bytes = b"".join(struct.pack("<3f", *vertex) for vertex in positions)
    idx_bytes = b"".join(struct.pack("<H", index) for index in indices)
    bin_bytes = pos_bytes + idx_bytes
    gltf: dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "Zaojingtai Studio Mock"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name or "MockModel"}],
        "meshes": [
            {
                "name": name or "MockModel",
                "primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}],
            }
        ],
        "materials": [
            {
                "name": "MockMaterial",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.35, 0.72, 0.95, 1.0],
                    "metallicFactor": 0.15,
                    "roughnessFactor": 0.55,
                },
            }
        ],
        "buffers": [{"byteLength": len(bin_bytes)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {
                "buffer": 0,
                "byteOffset": len(pos_bytes),
                "byteLength": len(idx_bytes),
                "target": 34963,
            },
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(positions),
                "type": "VEC3",
                "min": [-0.5, -0.5, -0.5],
                "max": [0.5, 0.5, 0.5],
            },
            {
                "bufferView": 1,
                "componentType": 5123,
                "count": len(indices),
                "type": "SCALAR",
            },
        ],
    }
    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    bin_bytes += b"\x00" * ((4 - len(bin_bytes) % 4) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(bin_bytes)
    header = struct.pack("<4sII", b"glTF", 2, total)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_bytes), 0x004E4942) + bin_bytes
    return header + json_chunk + bin_chunk


def _normalize_image_data_uri(image_b64: str) -> str:
    text = str(image_b64 or "").strip()
    if text.startswith("data:image/"):
        return text
    return f"data:image/png;base64,{text}"


def generate_3d(
    data_dir: str | os.PathLike[str],
    prompt: str = "",
    image_b64: str | None = None,
    asset_name: str = "model",
    project_credits: int = 0,
    limit: int | None = None,
    timeout: float = 300.0,
    poll_interval: float = 3.0,
    project_id: str = "",
    api_key: str | None = None,
    texture: bool | None = None,
) -> dict[str, Any]:
    """Generate a GLB model via Meshy (or deterministic mock) and enforce credits."""
    settings = config.get_settings(data_dir, redact=False)
    effective_limit = limit if limit is not None else settings.get("meshy_limit_credits")
    check_credit_limit(effective_limit, int(project_credits or 0))
    clean_prompt = str(prompt or "").strip()
    clean_name = str(asset_name or "model").strip() or "model"
    mode = "image" if image_b64 else "text"

    if is_mock():
        digest = hashlib.sha256(f"{clean_name}|{clean_prompt}|{bool(image_b64)}".encode()).hexdigest()[:10]
        task_id = f"mock-task-{digest}"
        glb_bytes = make_mock_glb(clean_name)
        credits = ESTIMATED_CREDITS
        record_usage(data_dir, project_id, clean_name, credits, task_id, mode)
        return {
            "glb_bytes": glb_bytes,
            "credits_consumed": credits,
            "task_id": task_id,
            "prompt": clean_prompt,
            "asset_name": clean_name,
            "mode": mode,
            "mock": True,
        }

    resolved_key = str(api_key or settings.get("meshy_api_key") or "").strip()
    if not resolved_key:
        raise MeshyError("尚未配置 Meshy API Key，请先在设置中填写")
    options: dict[str, Any] = {}
    if texture is not None:
        options["should_texture"] = bool(texture)
    if image_b64:
        task_id = create_image_to_3d(resolved_key, _normalize_image_data_uri(image_b64), **options)
    elif clean_prompt:
        task_id = create_text_to_3d(resolved_key, clean_prompt, **options)
    else:
        raise ValueError("需要提示词或参考图才能生成 3D 模型")
    task = wait_for_task(resolved_key, task_id, timeout=timeout, poll_interval=poll_interval)
    glb_bytes = download_model(_extract_model_url(task))
    credits = credits_from_task(task)
    record_usage(data_dir, project_id, clean_name, credits, task_id, mode)
    return {
        "glb_bytes": glb_bytes,
        "credits_consumed": credits,
        "task_id": task_id,
        "prompt": clean_prompt,
        "asset_name": clean_name,
        "mode": mode,
        "mock": False,
    }
