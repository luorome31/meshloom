"""Persistent Studio settings stored in ``<data_dir>/settings.json`` (0600)."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    "llm_protocol": "openai",
    "llm_base_url": "https://api.openai.com/v1",
    "llm_api_key": "",
    "llm_model": "gpt-4o",
    "meshy_api_key": "",
    "meshy_limit_credits": 100,
    "gen3d_provider": "meshy",
    "gen3d_base_url": "",
    "gen3d_api_key": "",
    "gen3d_texture": True,
    "gen3d_async_mode": True,
    "auto_approve_plan": False,
    "theme": "dark",
}

SECRET_FIELDS = ("llm_api_key", "meshy_api_key", "gen3d_api_key")
VALID_PROTOCOLS = ("openai", "anthropic", "mock")
VALID_THEMES = ("dark", "light")
VALID_3D_PROVIDERS = ("hunyuan3d", "meshy", "tripo", "custom", "mock")

PROVIDER_3D_LABELS: dict[str, str] = {
    "hunyuan3d": "腾讯混元 3D（自部署）",
    "meshy": "Meshy v2",
    "tripo": "Tripo3D",
    "custom": "自定义 HTTP 3D",
    "mock": "3D 模拟模式",
}

PROVIDER_3D_DEFAULT_URLS: dict[str, str] = {
    "hunyuan3d": "http://127.0.0.1:8081",
    "meshy": "https://api.meshy.ai/openapi/v2",
    "tripo": "https://api.tripo3d.ai/v2/openapi",
    "custom": "",
}

_LOCK = threading.RLock()


_TRUTHY = ("1", "true", "yes", "on")


def settings_path(data_dir: str | os.PathLike[str]) -> Path:
    """Return the resolved path of the persisted settings file."""
    return Path(data_dir).expanduser().resolve() / "settings.json"


def _settings_path(data_dir: str | os.PathLike[str]) -> Path:
    return settings_path(data_dir)


def _env_mock(name: str) -> bool:
    return str(os.environ.get(name, "")).strip().lower() in _TRUTHY


def llm_mode(data: dict[str, Any]) -> str:
    """Classify LLM configuration as ``mock``, ``live`` or ``unconfigured``."""
    if _env_mock("STUDIO_MOCK_LLM") or str(data.get("llm_protocol") or "").strip().lower() == "mock":
        return "mock"
    if str(data.get("llm_api_key") or "").strip():
        return "live"
    return "unconfigured"


def meshy_mode(data: dict[str, Any]) -> str:
    """Classify Meshy configuration as ``mock``, ``live`` or ``unconfigured``."""
    if _env_mock("STUDIO_MOCK_MESHY"):
        return "mock"
    if str(data.get("meshy_api_key") or "").strip():
        return "live"
    return "unconfigured"


def gen3d_provider(data: dict[str, Any]) -> str:
    """Return the normalized active 3D generation provider id."""
    provider = str(data.get("gen3d_provider") or "meshy").strip().lower()
    return provider if provider in VALID_3D_PROVIDERS else "meshy"


def gen3d_base_url(data: dict[str, Any]) -> str:
    """Return the effective base URL for the active 3D provider."""
    explicit = str(data.get("gen3d_base_url") or "").strip().rstrip("/")
    if explicit:
        return explicit
    provider = gen3d_provider(data)
    return str(PROVIDER_3D_DEFAULT_URLS.get(provider) or "").strip().rstrip("/")


def gen3d_api_key(data: dict[str, Any]) -> str:
    """Resolve the active 3D provider API key, staying compatible with ``meshy_api_key``."""
    key = str(data.get("gen3d_api_key") or "").strip()
    if key:
        return key
    if gen3d_provider(data) == "meshy":
        return str(data.get("meshy_api_key") or "").strip()
    return ""


def gen3d_mode(data: dict[str, Any]) -> str:
    """Classify the 3D generation configuration as ``mock``, ``self_hosted``, ``live`` or ``unconfigured``."""
    provider = gen3d_provider(data)
    if _env_mock("STUDIO_MOCK_MESHY") or _env_mock("STUDIO_MOCK_3D") or provider == "mock":
        return "mock"
    if provider in ("hunyuan3d", "custom"):
        return "self_hosted" if gen3d_base_url(data) else "unconfigured"
    if gen3d_api_key(data):
        return "live"
    return "unconfigured"


def _coerce_bool(value: Any, field: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off", ""):
            return False
    raise ValueError(f"设置项 {field} 需要布尔值")


def _coerce_limit(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("meshy_limit_credits 需要非负整数或 null")  # noqa: TRY004
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError("meshy_limit_credits 需要非负整数或 null") from None
    if number < 0:
        raise ValueError("meshy_limit_credits 不能为负数")
    return number


def _read_raw(data_dir: str | os.PathLike[str]) -> dict[str, Any]:
    path = _settings_path(data_dir)
    data = dict(DEFAULT_SETTINGS)
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            loaded = {}
        if isinstance(loaded, dict):
            for key in DEFAULT_SETTINGS:
                if key in loaded:
                    data[key] = loaded[key]
    return data


def _write_raw(data_dir: str | os.PathLike[str], data: dict[str, Any]) -> None:
    path = settings_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    root = path.parent
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".settings-", dir=str(root))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def get_settings(data_dir: str | os.PathLike[str], redact: bool = True) -> dict[str, Any]:
    """Return current settings.

    When ``redact`` is True (the default), secret API keys are removed and replaced by
    ``has_llm_key`` / ``has_meshy_key`` booleans so they never leak through HTTP.
    """
    with _LOCK:
        data = _read_raw(data_dir)
    if not redact:
        return data
    public = {key: value for key, value in data.items() if key not in SECRET_FIELDS}
    public["has_llm_key"] = bool(str(data.get("llm_api_key") or "").strip())
    public["has_meshy_key"] = bool(str(data.get("meshy_api_key") or "").strip())
    public["has_gen3d_key"] = bool(gen3d_api_key(data))
    public["llm_mode"] = llm_mode(data)
    public["meshy_mode"] = meshy_mode(data)
    public["gen3d_mode"] = gen3d_mode(data)
    provider = gen3d_provider(data)
    public["gen3d_provider_label"] = PROVIDER_3D_LABELS.get(provider, provider)
    public["gen3d_effective_url"] = gen3d_base_url(data)
    public["settings_path"] = str(settings_path(data_dir))
    return public


def update_settings(data_dir: str | os.PathLike[str], patch: dict[str, Any]) -> dict[str, Any]:
    """Validate and merge a settings patch, then return redacted settings."""
    if not isinstance(patch, dict):
        raise ValueError("设置内容需要 JSON 对象")  # noqa: TRY004
    with _LOCK:
        data = _read_raw(data_dir)
        for key, value in patch.items():
            if key in SECRET_FIELDS:
                if value is None:
                    data[key] = ""
                elif isinstance(value, str):
                    stripped = value.strip()
                    # Empty string means "leave existing secret unchanged".
                    if stripped:
                        data[key] = stripped
                else:
                    raise ValueError(f"设置项 {key} 需要字符串")
                continue
            if key == "llm_protocol":
                protocol = str(value or "").strip().lower()
                if protocol not in VALID_PROTOCOLS:
                    raise ValueError("llm_protocol 仅支持 openai、anthropic 或 mock")
                data[key] = protocol
            elif key == "llm_base_url":
                url = str(value or "").strip().rstrip("/")
                if not url:
                    url = DEFAULT_SETTINGS["llm_base_url"]
                if not url.startswith(("http://", "https://")):
                    raise ValueError("llm_base_url 需要以 http:// 或 https:// 开头")
                data[key] = url
            elif key == "llm_model":
                model = str(value or "").strip()
                if not model:
                    raise ValueError("llm_model 不能为空")
                data[key] = model
            elif key == "meshy_limit_credits":
                data[key] = _coerce_limit(value)
            elif key == "gen3d_provider":
                provider = str(value or "").strip().lower()
                if provider not in VALID_3D_PROVIDERS:
                    raise ValueError(
                        "gen3d_provider 仅支持 hunyuan3d、meshy、tripo、custom 或 mock"
                    )
                data[key] = provider
            elif key == "gen3d_base_url":
                url = str(value or "").strip().rstrip("/")
                if url and not url.startswith(("http://", "https://")):
                    raise ValueError("gen3d_base_url 需要以 http:// 或 https:// 开头")
                data[key] = url
            elif key in ("gen3d_texture", "gen3d_async_mode", "auto_approve_plan"):
                data[key] = _coerce_bool(value, key)
            elif key == "theme":
                theme = str(value or "").strip().lower()
                if theme not in VALID_THEMES:
                    raise ValueError("theme 仅支持 dark 或 light")
                data[key] = theme
            # Unknown / read-only fields (e.g. has_llm_key) are ignored.
        _write_raw(data_dir, data)
    return get_settings(data_dir, redact=True)
