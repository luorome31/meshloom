"""Pluggable multi-provider 3D generation layer.

Supports self-hosted Tencent Hunyuan3D (混元 3D-2 / 2.1 ``api_server.py``),
Meshy v2, Tripo3D, generic HTTP 3D endpoints (TRELLIS / ComfyUI / gateways)
and an offline mock provider.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse

import httpx

from . import config, meshy

_LOG = logging.getLogger("meshloom.providers_3d")

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")
_CJK_OR_NON_ASCII_RE = re.compile(r"[^\x00-\x7F]")
_SUCCESS_STATUSES = {"completed", "complete", "succeeded", "success", "done", "finished"}
_FAILURE_STATUSES = {"failed", "failure", "error", "cancelled", "canceled", "timeout"}
_POLL_INTERVAL = 0.15

STUDIO_3D_PROMPT_SUFFIX = (
    "single 3D game asset, clean silhouette, no base, isolated on pure white background, "
    "3/4 studio view, even diffuse lighting, no cast shadow"
)
DEFAULT_3D_NEGATIVE_PROMPT = (
    "background, floor, ground plane, pedestal, base, plinth, cast shadow, "
    "cinematic lighting, dramatic shadow, rim light, depth of field, bokeh, "
    "watercolor brushstroke, text, watermark, multiple objects, floating debris, "
    "thin paper-like geometry, blurry, cutaway"
)
_POLLUTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cinematic lighting", re.compile(r"\bcinematic\s+lighting\b", re.I)),
    ("dramatic lighting", re.compile(r"\bdramatic\s+lighting\b", re.I)),
    ("dramatic shadow", re.compile(r"\bdramatic\s+shadows?\b", re.I)),
    ("rim light", re.compile(r"\brim\s+light(?:ing)?\b", re.I)),
    ("volumetric lighting", re.compile(r"\bvolumetric\s+(?:lighting|fog|rays?)\b", re.I)),
    ("depth of field", re.compile(r"\bdepth\s+of\s+field\b|\bdof\b", re.I)),
    ("bokeh", re.compile(r"\bbokeh\b", re.I)),
    ("dark background", re.compile(r"\b(?:dark|black|night|starry|neon|city|forest|gradient)\s+background\b", re.I)),
    ("instancing", re.compile(r"\b(?:multimesh\s+)?instancing\b", re.I)),
    ("wind shader", re.compile(r"\b(?:vertex\s+)?wind\s+shader\b", re.I)),
    ("alpha cutout", re.compile(r"\balpha\s+cutout\b", re.I)),
    ("4K/8K", re.compile(r"\b(?:4k|8k|16k|uhd|hdr)\b", re.I)),
    ("render buzzwords", re.compile(r"\b(?:unreal\s+engine(?:\s*5)?|octane\s+render|ray\s*tracing|photorealistic\s+render)\b", re.I)),
    ("pedestal/base", re.compile(r"\b(?:on\s+a\s+)?(?:pedestal|plinth|display\s+stand|turntable\s+base)\b", re.I)),
)


class Provider3DError(RuntimeError):
    """Raised when any 3D provider task fails or is misconfigured."""


def _is_local_or_private_host(host: str) -> bool:
    clean = host.strip().lower().strip("[]")
    if clean in ("127.0.0.1", "localhost", "::1", "0.0.0.0") or clean.endswith(".local"):
        return True
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return False
    return bool(addr.is_private or addr.is_loopback or addr.is_link_local)


def _client_kwargs(url: str) -> dict[str, Any]:
    host = (urlparse(url).hostname or "").lower()
    if _is_local_or_private_host(host):
        return {"trust_env": False}
    return {}


def _strip_pollution_terms(text: str) -> tuple[str, list[str]]:
    cleaned = str(text or "").strip()
    stripped: list[str] = []
    for label, pattern in _POLLUTION_PATTERNS:
        if pattern.search(cleaned):
            stripped.append(label)
            cleaned = pattern.sub(" ", cleaned)
    cleaned = re.sub(r"\s*,\s*(?:,\s*)+", ", ", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,.;:|-")
    return cleaned, stripped


def _rewrite_3d_prompt_with_llm(
    raw_prompt: str, asset_name: str, settings: dict[str, Any]
) -> str | None:
    """Use the configured live LLM to compress/translate a noisy prompt into 20-35 clean English words."""
    if config.llm_mode(settings) != "live":
        return None
    protocol = str(settings.get("llm_protocol") or "openai").strip().lower()
    api_key = str(settings.get("llm_api_key") or "").strip()
    model = str(settings.get("llm_model") or "").strip()
    base_url = str(settings.get("llm_base_url") or "").strip().rstrip("/")
    if not (api_key and model and base_url):
        return None
    system_prompt = (
        "You normalize user descriptions into concise English prompts for 3D game asset generation "
        "(Image-to-3D via T2I + Hunyuan3D-2.1). Output ONLY 15 to 32 English words describing a single "
        "solid 3D object's shape, silhouette, materials, colors, and stylized PBR look. "
        "NEVER include lighting, shadows, background, floor, pedestal, base, camera bokeh, shaders, or 4K/8K. "
        "No quotes, no explanations."
    )
    user_prompt = f"Asset name: {asset_name}\nDescription: {raw_prompt}"
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0, connect=6.0), **_client_kwargs(base_url)) as client:
            if protocol == "anthropic":
                url = base_url if base_url.endswith(("/v1/messages", "/messages")) else (
                    f"{base_url}/messages" if base_url.endswith("/v1") else f"{base_url}/v1/messages"
                )
                resp = client.post(
                    url,
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": model,
                        "max_tokens": 90,
                        "temperature": 0.2,
                        "system": system_prompt,
                        "messages": [{"role": "user", "content": user_prompt}],
                    },
                )
                if resp.status_code >= 400:
                    return None
                data = resp.json()
                parts = [
                    str(block.get("text") or "")
                    for block in (data.get("content") or [])
                    if isinstance(block, dict) and block.get("type") == "text"
                ]
                rewritten = " ".join(parts).strip()
            else:
                url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "max_tokens": 90,
                        "temperature": 0.2,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                if resp.status_code >= 400:
                    return None
                data = resp.json()
                choices = data.get("choices") or []
                rewritten = ""
                if choices and isinstance(choices[0], dict):
                    msg = choices[0].get("message") or {}
                    rewritten = str(msg.get("content") or "").strip()
    except (httpx.HTTPError, ValueError, KeyError):
        return None
    rewritten = rewritten.strip(" \"'`\n\r\t")
    if not rewritten or _CJK_OR_NON_ASCII_RE.search(rewritten):
        return None
    return rewritten


def normalize_3d_prompt(
    raw_prompt: str,
    *,
    asset_name: str = "",
    settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically sanitize and standardize a text prompt for clean studio 3D generation."""
    original = str(raw_prompt or "").strip() or str(asset_name or "stylized 3D game prop").strip()
    cleaned, stripped_terms = _strip_pollution_terms(original)
    rewritten_by_llm = False

    has_non_ascii = bool(_CJK_OR_NON_ASCII_RE.search(cleaned))
    word_count = len(cleaned.split())
    if (has_non_ascii or word_count > 38) and isinstance(settings, dict):
        candidate = _rewrite_3d_prompt_with_llm(cleaned, asset_name or "game_asset", settings)
        if candidate:
            cleaned, extra_stripped = _strip_pollution_terms(candidate)
            for term in extra_stripped:
                if term not in stripped_terms:
                    stripped_terms.append(term)
            rewritten_by_llm = True

    if _CJK_OR_NON_ASCII_RE.search(cleaned):
        # Fallback when offline/unconfigured LLM cannot translate CJK: enrich with clean English asset_name.
        ascii_name = re.sub(r"[_-]+", " ", str(asset_name or "")).strip()
        ascii_name = re.sub(r"[^\x20-\x7E]+", "", ascii_name).strip()
        if ascii_name and ascii_name.lower() not in cleaned.lower():
            cleaned = f"{ascii_name}, {cleaned}"

    if not cleaned:
        cleaned = re.sub(r"[_-]+", " ", str(asset_name or "stylized game prop")).strip()

    lower_cleaned = cleaned.lower()
    if "isolated on pure white background" in lower_cleaned:
        normalized = cleaned
    else:
        normalized = f"{cleaned}, {STUDIO_3D_PROMPT_SUFFIX}"

    _LOG.info(
        "Normalized 3D prompt (llm=%s, stripped=%s) | before=%r | after=%r",
        rewritten_by_llm,
        stripped_terms,
        original[:200],
        normalized[:240],
    )
    return {
        "original_prompt": original,
        "normalized_prompt": normalized,
        "negative_prompt": DEFAULT_3D_NEGATIVE_PROMPT,
        "rewritten_by_llm": rewritten_by_llm,
        "stripped_terms": stripped_terms,
    }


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
    consecutive_net_errs = 0
    while True:
        response: httpx.Response | None = None
        last_exc: Exception | None = None
        for index, url in enumerate(urls):
            try:
                response = client.get(url, headers=headers)
                consecutive_net_errs = 0
            except (httpx.HTTPError, OSError) as exc:
                last_exc = exc
                response = None
                continue
            if response.status_code == 404 and index < len(urls) - 1:
                response = None
                continue
            break
        if response is None:
            consecutive_net_errs += 1
            if consecutive_net_errs >= 8 or time.monotonic() >= deadline:
                raise Provider3DError(f"无法连接 {label} 服务：{last_exc}") from None
            time.sleep(min(1.5, max(_POLL_INTERVAL, 0.5)))
            continue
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
    prompt_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "glb_bytes": glb_bytes,
        "credits": int(credits),
        "provider": provider,
        "provider_label": config.PROVIDER_3D_LABELS.get(provider, provider),
        "task_id": str(task_id),
        "mock": bool(mock),
    }
    if prompt_info is not None:
        out["prompt_info"] = prompt_info
    return out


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
    headers = {**_auth_headers(api_key), "Content-Type": "application/json", "Connection": "close"}
    resolved = _resolve_image_input(prompt_or_image, asset_name, media_dir)
    payload: dict[str, Any] = {
        "texture": bool(settings.get("gen3d_texture", True)),
        "type": "glb",
    }
    prompt_info: dict[str, Any] | None = None
    if resolved["image_b64"]:
        payload["image"] = resolved["image_b64"]
    else:
        prompt_info = normalize_3d_prompt(
            resolved["prompt"] or asset_name,
            asset_name=asset_name,
            settings=settings,
        )
        payload["prompt"] = prompt_info["normalized_prompt"]
        payload["negative_prompt"] = prompt_info["negative_prompt"]

    deadline = time.monotonic() + max(1.0, float(timeout))
    client_kwargs = {
        **_client_kwargs(base_url),
        "limits": httpx.Limits(max_keepalive_connections=0, max_connections=4),
    }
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
                    prompt_info=prompt_info,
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
                    prompt_info=prompt_info,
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
                prompt_info=prompt_info,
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
            prompt_info=prompt_info,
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
