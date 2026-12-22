"""Pluggable multi-provider 3D generation layer.

Supports self-hosted Tencent Hunyuan3D (混元 3D-2 / 2.1 ``api_server.py``),
Meshy v2, Tripo3D, generic HTTP 3D endpoints (TRELLIS / ComfyUI / gateways)
and an offline mock provider.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx

from . import config, meshy

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")
_SUCCESS_STATUSES = {"completed", "complete", "succeeded", "success", "done", "finished"}
_FAILURE_STATUSES = {"failed", "failure", "error", "cancelled", "canceled", "timeout"}
_POLL_INTERVAL = 0.15


class Provider3DError(RuntimeError):
    """Raised when any 3D provider task fails or is misconfigured."""


def _client_kwargs(url: str) -> dict[str, Any]:
    host = (urlparse(url).hostname or "").lower()
    if host in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
        return {"trust_env": False}
    return {}


def _auth_headers(api_key: str) -> dict[str, str]:
    key = str(api_key or "").strip()
    if not key:
        return {}
    return {"Authorization": f"Bearer {key}"}


def _validate_glb(raw: bytes, label: str) -> bytes:
    if not raw or not raw.startswith(b"glTF"):
        raise Provider3DError(f"{label} 返回的模型不是有效的 GLB 文件")
    return raw


def _decode_base64(value: str, label: str) -> bytes:
    text = str(value or "").strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    text = "".join(text.split())
    if not text:
        raise Provider3DError(f"{label} 返回了空的 base64 数据")
    try:
        return base64.b64decode(text, validate=False)
    except (binascii.Error, ValueError):
        raise Provider3DError(f"{label} 返回的 base64 数据无效") from None


def _download_glb(
    client: httpx.Client, url: str, headers: dict[str, str], label: str
) -> bytes:
    try:
        response = client.get(url, headers=headers, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise Provider3DError(f"下载 {label} 模型失败：{exc}") from None
    if response.status_code >= 400:
        raise Provider3DError(f"下载 {label} 模型失败（{response.status_code}）")
    return _validate_glb(response.content, label)


def _find_values(payload: Any, keys: tuple[str, ...], depth: int = 0) -> list[Any]:
    if depth > 5:
        return []
    found: list[Any] = []
    if isinstance(payload, dict):
        for key in keys:
            if key in payload and payload[key] not in (None, "", [], {}):
                found.append(payload[key])
        for value in payload.values():
            if isinstance(value, (dict, list)):
                found.extend(_find_values(value, keys, depth + 1))
    elif isinstance(payload, list):
        for item in payload[:8]:
            if isinstance(item, (dict, list)):
                found.extend(_find_values(item, keys, depth + 1))
    return found


def _extract_task_id(payload: Any, label: str) -> str:
    if isinstance(payload, str) and payload.strip():
        return payload.strip()
    for value in _find_values(payload, ("uid", "task_id", "taskId", "id", "result")):
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(int(value))
    raise Provider3DError(f"{label} 未返回任务 ID")


def _extract_status(payload: Any) -> str:
    for value in _find_values(payload, ("status", "state", "task_status")):
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return ""


def _extract_error(payload: Any, fallback: str) -> str:
    for value in _find_values(payload, ("error", "message", "detail", "task_error")):
        if isinstance(value, str) and value.strip():
            return value.strip()[:400]
        if isinstance(value, dict):
            nested = value.get("message") or value.get("detail")
            if isinstance(nested, str) and nested.strip():
                return nested.strip()[:400]
    return fallback


def _extract_glb_from_json(
    payload: Any,
    *,
    client: httpx.Client,
    headers: dict[str, str],
    base_url: str,
    label: str,
) -> bytes | None:
    """Extract GLB bytes from a provider JSON response (base64 or download URL)."""
    base64_values = _find_values(
        payload,
        (
            "model_base64",
            "glb_base64",
            "glb_b64",
            "model_b64",
            "glb",
            "model",
            "model_data",
            "base64",
        ),
    )
    for value in base64_values:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith(("http://", "https://")):
                return _download_glb(client, text, headers, label)
            if text.startswith("/"):
                return _download_glb(
                    client, urljoin(base_url.rstrip("/") + "/", text), headers, label
                )
            try:
                raw = _decode_base64(text, label)
            except Provider3DError:
                continue
            if raw.startswith(b"glTF"):
                return raw
    url_values = _find_values(
        payload,
        (
            "glb_url",
            "model_url",
            "url",
            "file_url",
            "download_url",
            "output_url",
            "pbr_model",
            "base_model",
            "textured_model",
            "model",
            "glb",
        ),
    )
    for value in url_values:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith(("http://", "https://")):
                return _download_glb(client, text, headers, label)
            if text.startswith("/"):
                return _download_glb(
                    client, urljoin(base_url.rstrip("/") + "/", text), headers, label
                )
    return None


def _poll_until_ready(
    client: httpx.Client,
    status_url: str | list[str],
    headers: dict[str, str],
    base_url: str,
    label: str,
    deadline: float,
) -> tuple[bytes, Any]:
    urls = [status_url] if isinstance(status_url, str) else list(status_url)
    while True:
        response: httpx.Response | None = None
        for index, url in enumerate(urls):
            try:
                response = client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                raise Provider3DError(f"无法连接 {label} 服务：{exc}") from None
            if response.status_code == 404 and index < len(urls) - 1:
                response = None
                continue
            break
        assert response is not None
        if response.status_code >= 400:
            detail = response.text[:400].strip()
            raise Provider3DError(f"{label} 状态查询失败（{response.status_code}）：{detail}")
        if response.content[:4] == b"glTF":
            return _validate_glb(response.content, label), {}
        try:
            data = response.json()
        except ValueError:
            raise Provider3DError(f"{label} 返回了无法解析的状态响应") from None
        status = _extract_status(data)
        if status in _FAILURE_STATUSES:
            raise Provider3DError(f"{label} 任务失败：{_extract_error(data, status)}")
        if status in _SUCCESS_STATUSES or not status:
            glb = _extract_glb_from_json(
                data, client=client, headers=headers, base_url=base_url, label=label
            )
            if glb is not None:
                return glb, data
            if status in _SUCCESS_STATUSES:
                raise Provider3DError(f"{label} 任务完成但未返回 GLB 模型数据")
        if time.monotonic() >= deadline:
            raise Provider3DError(f"{label} 任务处理超时")
        time.sleep(_POLL_INTERVAL)


def _resolve_image_input(
    prompt_or_image: str, asset_name: str, media_dir: str | os.PathLike[str] | None
) -> dict[str, Any]:
    raw = str(prompt_or_image or "").strip()
    result: dict[str, Any] = {
        "prompt": raw,
        "image_bytes": None,
        "image_b64": None,
        "image_ext": "png",
        "image_mime": "image/png",
    }
    if not raw:
        result["prompt"] = asset_name
        return result

    def _with_image(data: bytes, mime: str, ext: str) -> dict[str, Any]:
        if data:
            result["image_bytes"] = data
            result["image_b64"] = base64.b64encode(data).decode("ascii")
            result["image_mime"] = mime
            result["image_ext"] = ext
            result["prompt"] = asset_name
        return result

    if raw.startswith("data:image/") and ";base64," in raw:
        header, encoded = raw.split(";base64,", 1)
        mime = header[len("data:") :] or "image/png"
        ext = mime.split("/")[-1].lower()
        ext = "jpg" if ext in ("jpeg", "pjpeg") else (ext or "png")
        try:
            return _with_image(base64.b64decode(encoded, validate=False), mime, ext)
        except (binascii.Error, ValueError):
            return result
    if raw.startswith(("iVBOR", "/9j/")) or (
        len(raw) > 256 and bool(_BASE64_RE.fullmatch(raw))
    ):
        try:
            data = base64.b64decode("".join(raw.split()), validate=False)
        except (binascii.Error, ValueError):
            data = b""
        if data:
            if raw.startswith("/9j/"):
                return _with_image(data, "image/jpeg", "jpg")
            return _with_image(data, "image/png", "png")
    if media_dir:
        base = Path(media_dir).expanduser().resolve()
        try:
            candidate = (base / raw.lstrip("/")).resolve()
        except OSError:
            candidate = None
        if (
            candidate is not None
            and base in candidate.parents
            and candidate.is_file()
            and candidate.suffix.lower() in _IMAGE_SUFFIXES
        ):
            ext = candidate.suffix.lower().lstrip(".")
            mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
            return _with_image(candidate.read_bytes(), mime, "jpg" if ext == "jpeg" else ext)
    return result


def _project_credits(data_dir: str | os.PathLike[str], project_id: str) -> int:
    if not project_id:
        return 0
    record_path = Path(data_dir).expanduser() / "projects" / project_id / "project.json"
    if not record_path.is_file():
        return 0
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    if not isinstance(record, dict):
        return 0
    cost = record.get("cost") if isinstance(record.get("cost"), dict) else {}
    try:
        return int(cost.get("meshy_credits") or 0)
    except (TypeError, ValueError):
        return 0


def _result(
    *,
    glb_bytes: bytes,
    credits: int,
    provider: str,
    task_id: str,
    mock: bool,
) -> dict[str, Any]:
    return {
        "glb_bytes": glb_bytes,
        "credits": int(credits),
        "provider": provider,
        "provider_label": config.PROVIDER_3D_LABELS.get(provider, provider),
        "task_id": str(task_id),
        "mock": bool(mock),
    }


def _generate_hunyuan3d(
    settings: dict[str, Any],
    *,
    data_dir: str | os.PathLike[str],
    project_id: str,
    prompt_or_image: str,
    asset_name: str,
    media_dir: str | os.PathLike[str] | None,
    timeout: float,
) -> dict[str, Any]:
    label = config.PROVIDER_3D_LABELS["hunyuan3d"]
    base_url = config.gen3d_base_url(settings)
    if not base_url:
        raise Provider3DError("尚未配置腾讯混元 3D 服务地址（gen3d_base_url）")
    api_key = config.gen3d_api_key(settings)
    headers = {**_auth_headers(api_key), "Content-Type": "application/json"}
    resolved = _resolve_image_input(prompt_or_image, asset_name, media_dir)
    payload: dict[str, Any] = {
        "texture": bool(settings.get("gen3d_texture", True)),
        "type": "glb",
    }
    if resolved["image_b64"]:
        payload["image"] = resolved["image_b64"]
    else:
        payload["prompt"] = resolved["prompt"] or asset_name

    deadline = time.monotonic() + max(1.0, float(timeout))
    client_kwargs = _client_kwargs(base_url)
    with httpx.Client(timeout=httpx.Timeout(max(30.0, float(timeout)), connect=10.0), **client_kwargs) as client:
        task_id = ""
        if bool(settings.get("gen3d_async_mode", True)):
            try:
                response = client.post(f"{base_url}/send", headers=headers, json=payload)
            except httpx.HTTPError as exc:
                raise Provider3DError(f"无法连接{label}服务：{exc}") from None
            if response.status_code in (404, 405):
                task_id = ""
            elif response.status_code >= 400:
                detail = response.text[:400].strip()
                raise Provider3DError(
                    f"{label}请求失败（{response.status_code}）：{detail}"
                )
            elif response.content[:4] == b"glTF":
                return _result(
                    glb_bytes=_validate_glb(response.content, label),
                    credits=0,
                    provider="hunyuan3d",
                    task_id="sync",
                    mock=False,
                )
            else:
                try:
                    sent = response.json()
                except ValueError:
                    raise Provider3DError(f"{label}返回了无法解析的响应") from None
                task_id = _extract_task_id(sent, label)
                glb_bytes, _ = _poll_until_ready(
                    client,
                    f"{base_url}/status/{quote(task_id, safe='')}",
                    headers,
                    base_url,
                    label,
                    deadline,
                )
                return _result(
                    glb_bytes=glb_bytes,
                    credits=0,
                    provider="hunyuan3d",
                    task_id=task_id,
                    mock=False,
                )

        # Synchronous fallback (or when async mode is disabled).
        try:
            response = client.post(f"{base_url}/generate", headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise Provider3DError(f"无法连接{label}服务：{exc}") from None
        if response.status_code >= 400:
            detail = response.text[:400].strip()
            raise Provider3DError(f"{label}请求失败（{response.status_code}）：{detail}")
        if response.content[:4] == b"glTF":
            return _result(
                glb_bytes=_validate_glb(response.content, label),
                credits=0,
                provider="hunyuan3d",
                task_id=task_id or "sync",
                mock=False,
            )
        try:
            data = response.json()
        except ValueError:
            raise Provider3DError(f"{label}返回了无法解析的响应") from None
        status = _extract_status(data)
        if status in _FAILURE_STATUSES:
            raise Provider3DError(f"{label} 任务失败：{_extract_error(data, status)}")
        glb_bytes = _extract_glb_from_json(
            data, client=client, headers=headers, base_url=base_url, label=label
        )
        if glb_bytes is None:
            pending_id = ""
            try:
                pending_id = _extract_task_id(data, label)
            except Provider3DError:
                pending_id = ""
            if pending_id:
                glb_bytes, _ = _poll_until_ready(
                    client,
                    f"{base_url}/status/{quote(pending_id, safe='')}",
                    headers,
                    base_url,
                    label,
                    deadline,
                )
                task_id = pending_id
            else:
                raise Provider3DError(f"{label} 未返回 GLB 模型数据")
        return _result(
            glb_bytes=glb_bytes,
            credits=0,
            provider="hunyuan3d",
            task_id=task_id or "sync",
            mock=False,
        )


def _generate_meshy(
    settings: dict[str, Any],
    *,
    data_dir: str | os.PathLike[str],
    project_id: str,
    prompt_or_image: str,
    asset_name: str,
    media_dir: str | os.PathLike[str] | None,
    timeout: float,
) -> dict[str, Any]:
    resolved = _resolve_image_input(prompt_or_image, asset_name, media_dir)
    api_key = config.gen3d_api_key(settings)
    try:
        result = meshy.generate_3d(
            data_dir,
            prompt=resolved["prompt"] or asset_name,
            image_b64=resolved["image_b64"],
            asset_name=asset_name,
            project_credits=_project_credits(data_dir, project_id),
            limit=settings.get("meshy_limit_credits"),
            timeout=timeout,
            project_id=project_id,
            api_key=api_key or None,
            texture=bool(settings.get("gen3d_texture", True)),
        )
    except meshy.MeshyLimitError:
        raise
    except meshy.MeshyError as exc:
        raise Provider3DError(str(exc)) from None
    return _result(
        glb_bytes=result["glb_bytes"],
        credits=int(result.get("credits_consumed") or 0),
        provider="meshy",
        task_id=str(result.get("task_id") or ""),
        mock=bool(result.get("mock")),
    )


def _generate_tripo(
    settings: dict[str, Any],
    *,
    data_dir: str | os.PathLike[str],
    project_id: str,
    prompt_or_image: str,
    asset_name: str,
    media_dir: str | os.PathLike[str] | None,
    timeout: float,
) -> dict[str, Any]:
    label = config.PROVIDER_3D_LABELS["tripo"]
    base_url = config.gen3d_base_url(settings)
    api_key = config.gen3d_api_key(settings)
    if not api_key:
        raise Provider3DError("尚未配置 Tripo3D API Key，请先在设置中填写")
    resolved = _resolve_image_input(prompt_or_image, asset_name, media_dir)
    limit = settings.get("meshy_limit_credits")
    consumed = _project_credits(data_dir, project_id)
    meshy.check_credit_limit(limit, consumed)
    headers = _auth_headers(api_key)
    deadline = time.monotonic() + max(1.0, float(timeout))
    mode = "image" if resolved["image_bytes"] else "text"

    client_kwargs = _client_kwargs(base_url)
    with httpx.Client(timeout=httpx.Timeout(max(60.0, float(timeout)), connect=10.0), **client_kwargs) as client:
        if resolved["image_bytes"]:
            ext = resolved["image_ext"] or "png"
            files = {
                "file": (f"{asset_name or 'reference'}.{ext}", resolved["image_bytes"], resolved["image_mime"])
            }
            try:
                upload = client.post(f"{base_url}/upload", headers=headers, files=files)
            except httpx.HTTPError as exc:
                raise Provider3DError(f"无法连接{label}服务：{exc}") from None
            if upload.status_code >= 400:
                detail = upload.text[:400].strip()
                raise Provider3DError(f"{label}上传参考图失败（{upload.status_code}）：{detail}")
            try:
                upload_data = upload.json()
            except ValueError:
                raise Provider3DError(f"{label}返回了无法解析的上传响应") from None
            token = _find_values(upload_data, ("image_token", "file_token", "token"))
            token_text = next(
                (str(item) for item in token if isinstance(item, str) and item.strip()), ""
            )
            if not token_text:
                raise Provider3DError(f"{label}上传参考图未返回 file_token")
            task_payload: dict[str, Any] = {
                "type": "image_to_model",
                "file": {"type": ext, "file_token": token_text},
            }
        else:
            task_payload = {
                "type": "text_to_model",
                "prompt": resolved["prompt"] or asset_name,
            }
        try:
            created = client.post(f"{base_url}/task", headers=headers, json=task_payload)
        except httpx.HTTPError as exc:
            raise Provider3DError(f"无法连接{label}服务：{exc}") from None
        if created.status_code >= 400:
            detail = created.text[:400].strip()
            raise Provider3DError(f"{label}创建任务失败（{created.status_code}）：{detail}")
        try:
            created_data = created.json()
        except ValueError:
            raise Provider3DError(f"{label}返回了无法解析的响应") from None
        code = created_data.get("code") if isinstance(created_data, dict) else None
        if isinstance(code, int) and code != 0:
            raise Provider3DError(f"{label}创建任务失败：{_extract_error(created_data, str(code))}")
        task_id = _extract_task_id(created_data, label)
        glb_bytes, task_data = _poll_until_ready(
            client,
            f"{base_url}/task/{quote(task_id, safe='')}",
            headers,
            base_url,
            label,
            deadline,
        )
        credits = 0
        for value in _find_values(task_data, ("credits_consumed", "consumed_credits", "credits")):
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
                credits = round(value)
                break
        meshy.record_usage(data_dir, project_id, asset_name, credits, task_id, mode)
    return _result(
        glb_bytes=glb_bytes,
        credits=credits,
        provider="tripo",
        task_id=task_id,
        mock=False,
    )


def _custom_root(base_url: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return base_url.rstrip("/").removesuffix("/generate")


def _generate_custom(
    settings: dict[str, Any],
    *,
    data_dir: str | os.PathLike[str],
    project_id: str,
    prompt_or_image: str,
    asset_name: str,
    media_dir: str | os.PathLike[str] | None,
    timeout: float,
) -> dict[str, Any]:
    label = config.PROVIDER_3D_LABELS["custom"]
    base_url = str(settings.get("gen3d_base_url") or "").strip().rstrip("/")
    if not base_url:
        raise Provider3DError("自定义 HTTP 3D 需要配置服务地址（gen3d_base_url）")
    api_key = config.gen3d_api_key(settings)
    headers = {**_auth_headers(api_key), "Content-Type": "application/json"}
    resolved = _resolve_image_input(prompt_or_image, asset_name, media_dir)
    payload = {
        "image": resolved["image_b64"],
        "prompt": resolved["prompt"] or asset_name,
        "texture": bool(settings.get("gen3d_texture", True)),
        "type": "glb",
        "asset_name": asset_name,
    }
    root = _custom_root(base_url)
    deadline = time.monotonic() + max(1.0, float(timeout))
    client_kwargs = _client_kwargs(base_url)
    with httpx.Client(timeout=httpx.Timeout(max(60.0, float(timeout)), connect=10.0), **client_kwargs) as client:
        try:
            response = client.post(base_url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise Provider3DError(f"无法连接{label}服务：{exc}") from None
        if response.status_code >= 400:
            detail = response.text[:400].strip()
            raise Provider3DError(f"{label}请求失败（{response.status_code}）：{detail}")
        if response.content[:4] == b"glTF":
            return _result(
                glb_bytes=_validate_glb(response.content, label),
                credits=0,
                provider="custom",
                task_id="sync",
                mock=False,
            )
        try:
            data = response.json()
        except ValueError:
            raise Provider3DError(f"{label}返回了无法解析的响应") from None
        status = _extract_status(data)
        if status in _FAILURE_STATUSES:
            raise Provider3DError(f"{label} 任务失败：{_extract_error(data, status)}")
        glb_bytes = _extract_glb_from_json(
            data, client=client, headers=headers, base_url=base_url, label=label
        )
        task_id = ""
        if glb_bytes is None:
            try:
                task_id = _extract_task_id(data, label)
            except Provider3DError:
                task_id = ""
            if not task_id:
                raise Provider3DError(f"{label} 未返回 GLB 模型数据")
            encoded_id = quote(task_id, safe="")
            root_candidates: list[str] = []
            for candidate in (
                root,
                base_url.rstrip("/").removesuffix("/generate"),
                base_url.rstrip("/"),
            ):
                if candidate and candidate not in root_candidates:
                    root_candidates.append(candidate)
            status_urls = [f"{item}/status/{encoded_id}" for item in root_candidates]
            glb_bytes, _ = _poll_until_ready(
                client,
                status_urls,
                headers,
                root,
                label,
                deadline,
            )
        return _result(
            glb_bytes=glb_bytes,
            credits=0,
            provider="custom",
            task_id=task_id or "sync",
            mock=False,
        )


def _mock_result(
    provider: str, *, data_dir: str | os.PathLike[str], prompt_or_image: str, asset_name: str
) -> dict[str, Any]:
    digest = hashlib.sha256(
        f"{provider}|{asset_name}|{prompt_or_image}".encode()
    ).hexdigest()[:10]
    return _result(
        glb_bytes=meshy.make_mock_glb(asset_name),
        credits=0,
        provider=provider,
        task_id=f"mock-{provider}-{digest}",
        mock=True,
    )


def generate_3d(
    data_dir: str | os.PathLike[str],
    project_id: str,
    prompt_or_image: str,
    asset_name: str,
    *,
    media_dir: str | os.PathLike[str] | None = None,
    timeout: float = 300.0,
) -> dict[str, Any]:
    """Generate a GLB via the configured 3D provider and return unified metadata."""
    settings = config.get_settings(data_dir, redact=False)
    provider = config.gen3d_provider(settings)
    mode = config.gen3d_mode(settings)
    clean_name = str(asset_name or "model").strip() or "model"
    raw = str(prompt_or_image or "").strip()

    if mode == "mock":
        if provider == "meshy" and meshy.is_mock():
            return _generate_meshy(
                settings,
                data_dir=data_dir,
                project_id=project_id,
                prompt_or_image=raw,
                asset_name=clean_name,
                media_dir=media_dir,
                timeout=timeout,
            )
        return _mock_result(
            provider,
            data_dir=data_dir,
            prompt_or_image=raw,
            asset_name=clean_name,
        )

    if provider == "hunyuan3d":
        return _generate_hunyuan3d(
            settings,
            data_dir=data_dir,
            project_id=project_id,
            prompt_or_image=raw,
            asset_name=clean_name,
            media_dir=media_dir,
            timeout=timeout,
        )
    if provider == "meshy":
        return _generate_meshy(
            settings,
            data_dir=data_dir,
            project_id=project_id,
            prompt_or_image=raw,
            asset_name=clean_name,
            media_dir=media_dir,
            timeout=timeout,
        )
    if provider == "tripo":
        return _generate_tripo(
            settings,
            data_dir=data_dir,
            project_id=project_id,
            prompt_or_image=raw,
            asset_name=clean_name,
            media_dir=media_dir,
            timeout=timeout,
        )
    if provider == "custom":
        return _generate_custom(
            settings,
            data_dir=data_dir,
            project_id=project_id,
            prompt_or_image=raw,
            asset_name=clean_name,
            media_dir=media_dir,
            timeout=timeout,
        )
    raise Provider3DError(f"不支持的 3D 生成服务：{provider}")


def _probe_http(url: str, candidates: list[str], timeout: float = 1.5) -> tuple[bool, str]:
    headers = {}
    client_kwargs = _client_kwargs(url)
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, **client_kwargs) as client:
            for candidate in candidates:
                try:
                    response = client.get(candidate, headers=headers)
                except httpx.HTTPError:
                    continue
                if response.status_code < 500:
                    return True, candidate
    except httpx.HTTPError:
        return False, ""
    return False, ""


def probe_3d_provider(data_dir: str | os.PathLike[str]) -> dict[str, Any]:
    """Report provider configuration and (for self-hosted) reachability."""
    settings = config.get_settings(data_dir, redact=False)
    provider = config.gen3d_provider(settings)
    label = config.PROVIDER_3D_LABELS.get(provider, provider)
    mode = config.gen3d_mode(settings)
    base_url = config.gen3d_base_url(settings)

    if mode == "mock":
        return {
            "provider": provider,
            "label": label,
            "mode": mode,
            "configured": True,
            "reachable": None,
            "status": "模拟模式（离线 Mock，无需网络）",
        }

    if provider in ("hunyuan3d", "custom"):
        if not base_url:
            return {
                "provider": provider,
                "label": label,
                "mode": mode,
                "configured": False,
                "reachable": None,
                "status": "未配置服务地址（gen3d_base_url）",
            }
        root = _custom_root(base_url) if provider == "custom" else base_url.rstrip("/")
        candidates = [f"{root}/health", f"{root}/docs", root or base_url]
        reachable, hit = _probe_http(base_url, candidates, timeout=1.5)
        if reachable:
            return {
                "provider": provider,
                "label": label,
                "mode": mode,
                "configured": True,
                "reachable": True,
                "status": f"已连通（{hit}）",
            }
        return {
            "provider": provider,
            "label": label,
            "mode": mode,
            "configured": True,
            "reachable": False,
            "status": "未连通（请确认服务已启动）",
        }

    configured = bool(config.gen3d_api_key(settings))
    if configured:
        return {
            "provider": provider,
            "label": label,
            "mode": mode,
            "configured": True,
            "reachable": None,
            "status": "已配置（云端服务）",
        }
    return {
        "provider": provider,
        "label": label,
        "mode": mode,
        "configured": False,
        "reachable": None,
        "status": "未配置 API Key",
    }
