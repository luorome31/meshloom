"""Project persistence, template/starter scaffolding, builds, exports and Git versions."""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import REPO_ROOT, assets, git_store, godot_builder

PROJECTS_DIRNAME = "projects"
PREVIEWS_DIRNAME = "previews"
TEMPLATES_DIR = REPO_ROOT / "templates"
STARTERS_DIR = TEMPLATES_DIR / "starters"
BASE_TEMPLATE_DIR = TEMPLATES_DIR / "godot-base"

_PID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MEDIA_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,96}$")
_MAX_IMAGE_BYTES = 16 * 1024 * 1024
_COPY_SKIP = {".git", ".godot", "__pycache__", "node_modules"}
BINARY_EXTENSIONS = {
    ".ttf",
    ".otf",
    ".glb",
    ".gltf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".wav",
    ".ogg",
    ".mp3",
    ".wasm",
    ".pck",
    ".zip",
    ".bin",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def is_binary_file(path: Path, data: bytes | None = None) -> bool:
    """Return True when a project file should never be decoded as text."""
    if path.suffix.lower() in BINARY_EXTENSIONS:
        return True
    if data is None:
        try:
            with path.open("rb") as handle:
                data = handle.read(4096)
        except OSError:
            return False
    return b"\x00" in data[:4096]


def _starter_controls(starter_dir: Path) -> str:
    try:
        text = (starter_dir / "scripts" / "main.gd").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    for line in text.splitlines()[:40]:
        stripped = line.strip()
        if stripped.startswith("##") and "操作" in stripped:
            controls = stripped.lstrip("#").strip()
            if "：" in controls:
                controls = controls.split("：", 1)[1].strip()
            elif ":" in controls:
                controls = controls.split(":", 1)[1].strip()
            if controls:
                return controls
    return ""


def _starter_welcome_text(starter_meta: dict[str, Any], starter_dir: Path | None) -> str:
    title = str(starter_meta.get("title") or "起始项目").strip()
    subtitle = str(starter_meta.get("subtitle") or "").strip()
    description = str(starter_meta.get("description") or "").strip()
    controls = _starter_controls(starter_dir) if starter_dir is not None else ""
    lines = [f"《{title}》已经创建完成，正在生成可试玩的 3D 预览。"]
    if subtitle:
        lines.append(subtitle)
    if description:
        lines.append(description)
    if controls:
        lines.append(f"操作说明：{controls}")
    lines.append("你可以直接在右侧试玩；如果想调整玩法、镜头、难度或美术风格，直接告诉我即可。")
    return "\n\n".join(lines)


def _default_cost() -> dict[str, Any]:
    return {"llm_tokens": 0, "llm_usd_est": 0.0, "meshy_credits": 0}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [value]


def list_starters() -> list[dict[str, Any]]:
    """List playable starter kits from ``templates/starters/*/starter.json``."""
    if not STARTERS_DIR.is_dir():
        return []
    starters: list[dict[str, Any]] = []
    for meta_path in sorted(STARTERS_DIR.glob("*/starter.json")):
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        dir_id = meta_path.parent.name
        starter_id = str(raw.get("id") or dir_id).strip() or dir_id
        starters.append(
            {
                "id": starter_id,
                "title": str(raw.get("title") or starter_id),
                "subtitle": str(raw.get("subtitle") or ""),
                "theme": str(raw.get("theme") or ""),
                "hero_asset_id": str(raw.get("hero_asset_id") or raw.get("hero") or ""),
                "description": str(raw.get("description") or ""),
                "tags": [str(tag) for tag in _as_list(raw.get("tags")) if str(tag).strip()],
            }
        )
    return starters


def _find_template_source(src_dir: Path) -> Path:
    if (src_dir / "project.godot").is_file():
        return src_dir
    for name in ("project", "work", "template", "godot"):
        candidate = src_dir / name
        if (candidate / "project.godot").is_file():
            return candidate
    return src_dir


def _copy_clean(
    src: Path, dest: Path, exclude_names: set[str] | None = None
) -> None:
    excluded = set(exclude_names or ())
    src = src.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(src):
        root_path = Path(root)
        dirs[:] = [
            d
            for d in dirs
            if d not in _COPY_SKIP and d not in excluded and not (root_path / d).is_symlink()
        ]
        rel_root = root_path.relative_to(src)
        target_root = dest / rel_root
        target_root.mkdir(parents=True, exist_ok=True)
        for name in files:
            if name in excluded:
                continue
            source_file = root_path / name
            if source_file.is_symlink() or not source_file.is_file():
                continue
            shutil.copyfile(source_file, target_root / name)


def _normalize_image_bytes(image_data: str | bytes) -> bytes:
    """Decode base64 (or data URI) and re-encode as a safe PNG."""
    if isinstance(image_data, bytes):
        raw = image_data
    else:
        text = str(image_data or "").strip()
        if not text:
            raise ValueError("缺少图片数据")
        if text.startswith("data:") and "," in text:
            text = text.split(",", 1)[1]
        try:
            raw = base64.b64decode(text, validate=False)
        except (binascii.Error, ValueError):
            raise ValueError("图片 base64 数据无效") from None
    if not raw:
        raise ValueError("缺少图片数据")
    if len(raw) > _MAX_IMAGE_BYTES:
        raise ValueError("图片过大（最多 16 MB）")
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(raw)) as img:
            if img.width * img.height > 24_000_000:
                raise ValueError("图片像素过大（最多 2400 万像素）")
            image = ImageOps.exif_transpose(img).convert("RGBA")
            image.thumbnail((1536, 1536))
            image.info.clear()
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            return buffer.getvalue()
    except ValueError:
        raise
    except Exception:  # noqa: BLE001 - normalize any PIL decode failure
        raise ValueError("请选择可读取的图片，最多 16 MB、2400 万像素") from None


def _write_fallback_base(work_dir: Path, title: str) -> None:
    """Minimal runnable Godot 4.4.1 project used when templates/godot-base is absent."""
    work_dir.mkdir(parents=True, exist_ok=True)
    safe_title = str(title or "Zaojingtai Project").replace('"', "'")
    (work_dir / "project.godot").write_text(
        f"""; Engine configuration file.
config_version=5

[application]

config/name="{safe_title}"
run/main_scene="res://main.tscn"
config/features=PackedStringArray("4.4", "GL Compatibility")
boot_splash/show_image=false
boot_splash/bg_color=Color(0.06, 0.08, 0.12, 1)

[display]

window/size/viewport_width=1280
window/size/viewport_height=720
window/stretch/mode="canvas_items"
window/stretch/aspect="expand"

[rendering]

renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
environment/defaults/default_clear_color=Color(0.06, 0.08, 0.12, 1)
""",
        encoding="utf-8",
    )
    (work_dir / "main.tscn").write_text(
        """[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://main.gd" id="1_main"]

[node name="Main" type="Node3D"]
script = ExtResource("1_main")
""",
        encoding="utf-8",
    )
    (work_dir / "main.gd").write_text(
        """extends Node3D


func _ready() -> void:
\tprint("HARNESS_READY 2.0.0")
\tvar env := Environment.new()
\tenv.background_mode = Environment.BG_COLOR
\tenv.background_color = Color(0.06, 0.08, 0.12, 1.0)
\tenv.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
\tenv.ambient_light_color = Color(0.72, 0.82, 1.0)
\tenv.ambient_light_energy = 0.65
\tvar world_env := WorldEnvironment.new()
\tworld_env.environment = env
\tadd_child(world_env)
\tvar light := DirectionalLight3D.new()
\tlight.rotation_degrees = Vector3(-45, 35, 0)
\tadd_child(light)
\tvar camera := Camera3D.new()
\tcamera.position = Vector3(3.2, 2.6, 4.2)
\tcamera.rotation_degrees = Vector3(-20, 35, 0)
\tadd_child(camera)
\tvar box := MeshInstance3D.new()
\tvar mesh := BoxMesh.new()
\tmesh.size = Vector3(1.4, 1.4, 1.4)
\tbox.mesh = mesh
\tvar material := StandardMaterial3D.new()
\tmaterial.albedo_color = Color(0.35, 0.72, 0.95)
\tbox.material_override = material
\tbox.position = Vector3(0, 0.7, 0)
\tadd_child(box)
""",
        encoding="utf-8",
    )
    (work_dir / "export_presets.cfg").write_text(
        """[preset.0]

name="Web"
platform="Web"
runnable=true
advanced_options=false
dedicated_server=false
custom_features=""
export_filter="all_resources"
include_filter=""
exclude_filter=""
export_path="build/web/index.html"
patches=PackedStringArray()
encryption_include_filters=""
encryption_exclude_filters=""
seed=0
encrypt_pck=false
encrypt_directory=false
script_export_mode=2

[preset.0.options]

custom_template/debug=""
custom_template/release=""
variant/extensions_support=false
variant/thread_support=false
vram_texture_compression/for_desktop=true
vram_texture_compression/for_mobile=false
html/export_icon=true
html/custom_html_shell=""
html/head_include=""
html/canvas_resize_policy=2
html/focus_canvas_on_start=true
html/experimental_virtual_keyboard=false
progressive_web_app/enabled=false
progressive_web_app/ensure_cross_origin_isolation_headers=true
progressive_web_app/offline_page=""
progressive_web_app/display=1
progressive_web_app/orientation=0
progressive_web_app/icon_144x144=""
progressive_web_app/icon_180x180=""
progressive_web_app/icon_512x512=""
progressive_web_app/background_color=Color(0.06, 0.08, 0.12, 1)
""",
        encoding="utf-8",
    )
    (work_dir / "icon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">'
        '<rect width="128" height="128" rx="24" fill="#101725"/>'
        '<path d="M64 24l34 19v42L64 104 30 85V43z" fill="#4fa8e8"/>'
        '<path d="M64 24l34 19-34 19-34-19z" fill="#8fd0ff"/>'
        "</svg>\n",
        encoding="utf-8",
    )


class ProjectStore:
    """Disk-backed project store under ``<data_dir>/projects``."""

    def __init__(self, data_dir: str | os.PathLike[str], preview_base: str | None = None) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.projects_root = self.data_dir / PROJECTS_DIRNAME
        self.previews_root = self.data_dir / PREVIEWS_DIRNAME
        self.agent: Any = None
        if preview_base:
            self.preview_base = preview_base.rstrip("/")
        else:
            port = os.environ.get("STUDIO_PREVIEW_PORT", "8742")
            self.preview_base = f"http://127.0.0.1:{port}"
        self._lock = threading.RLock()
        self._project_locks: dict[str, threading.RLock] = {}
        self._starter_builds: dict[str, threading.Thread] = {}

    # ---- paths & locks --------------------------------------------------
    def _validate_pid(self, pid: str) -> str:
        text = str(pid or "").strip()
        if not _PID_RE.fullmatch(text):
            raise ValueError("项目 ID 无效")
        return text

    def _plock(self, pid: str) -> threading.RLock:
        with self._lock:
            lock = self._project_locks.get(pid)
            if lock is None:
                lock = threading.RLock()
                self._project_locks[pid] = lock
            return lock

    def _starter_build_running(self, pid: str) -> bool:
        with self._lock:
            thread = self._starter_builds.get(pid)
        return bool(thread is not None and thread.is_alive())

    def project_dir(self, pid: str) -> Path:
        return self.projects_root / self._validate_pid(pid)

    def work_dir(self, pid: str) -> Path:
        return self.project_dir(pid) / "work"

    def media_dir(self, pid: str) -> Path:
        return self.project_dir(pid) / "media"

    def history_path(self, pid: str) -> Path:
        return self.project_dir(pid) / "history.json"

    def record_path(self, pid: str) -> Path:
        return self.project_dir(pid) / "project.json"

    # ---- record persistence --------------------------------------------
    def get_record(self, pid: str) -> dict[str, Any]:
        path = self.record_path(pid)
        if not path.is_file():
            raise FileNotFoundError("项目不存在")
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ValueError("项目数据损坏") from None
        if not isinstance(record, dict):
            raise ValueError("项目数据损坏")  # noqa: TRY004
        return record

    def _write_record(self, pid: str, record: dict[str, Any]) -> None:
        root = self.project_dir(pid)
        root.mkdir(parents=True, exist_ok=True)
        path = root / "project.json"
        payload = json.dumps(record, ensure_ascii=False, indent=2, default=str)
        fd, tmp_name = tempfile.mkstemp(prefix=".project-", dir=str(root))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    def update_fields(self, pid: str, **fields: Any) -> dict[str, Any]:
        with self._plock(pid):
            record = self.get_record(pid)
            record.update(fields)
            record["updated_at"] = _now_iso()
            self._write_record(pid, record)
            return record

    def set_status(self, pid: str, status: str) -> None:
        self.update_fields(pid, status=status)

    def append_message(self, pid: str, message: dict[str, Any]) -> dict[str, Any]:
        with self._plock(pid):
            record = self.get_record(pid)
            messages = list(record.get("messages") or [])
            messages.append(message)
            record["messages"] = messages
            record["updated_at"] = _now_iso()
            self._write_record(pid, record)
            return record

    def add_cost(
        self,
        pid: str,
        llm_tokens: int = 0,
        llm_usd_est: float = 0.0,
        meshy_credits: int = 0,
    ) -> dict[str, Any]:
        with self._plock(pid):
            record = self.get_record(pid)
            cost = dict(record.get("cost") or _default_cost())
            cost["llm_tokens"] = int(cost.get("llm_tokens") or 0) + int(llm_tokens or 0)
            cost["llm_usd_est"] = round(
                float(cost.get("llm_usd_est") or 0.0) + float(llm_usd_est or 0.0), 6
            )
            cost["meshy_credits"] = int(cost.get("meshy_credits") or 0) + int(
                meshy_credits or 0
            )
            record["cost"] = cost
            record["updated_at"] = _now_iso()
            self._write_record(pid, record)
            return cost

    def load_history(self, pid: str) -> list[dict[str, Any]]:
        path = self.history_path(pid)
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return data if isinstance(data, list) else []

    def save_history(self, pid: str, history: list[dict[str, Any]]) -> None:
        root = self.project_dir(pid)
        root.mkdir(parents=True, exist_ok=True)
        path = root / "history.json"
        payload = json.dumps(history, ensure_ascii=False, default=str)
        fd, tmp_name = tempfile.mkstemp(prefix=".history-", dir=str(root))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)

    # ---- media ----------------------------------------------------------
    def save_media(self, pid: str, filename: str, data: bytes) -> Path:
        if not _MEDIA_RE.fullmatch(str(filename or "")):
            raise ValueError("媒体文件名无效")
        root = self.media_dir(pid)
        root.mkdir(parents=True, exist_ok=True)
        path = root / filename
        path.write_bytes(data)
        return path

    def save_chat_image(self, pid: str, image_b64: str) -> str:
        png = _normalize_image_bytes(image_b64)
        filename = "img_" + hashlib.sha256(png).hexdigest()[:12] + ".png"
        self.save_media(pid, filename, png)
        return filename

    def media_file(self, pid: str, filename: str) -> Path:
        self.get_record(pid)
        if not _MEDIA_RE.fullmatch(str(filename or "")):
            raise ValueError("媒体文件名无效")
        path = self.media_dir(pid) / filename
        if not path.is_file():
            raise FileNotFoundError("媒体文件不存在")
        return path

    # ---- state ----------------------------------------------------------
    def _summary(self, record: dict[str, Any]) -> dict[str, Any]:
        pid = str(record.get("id") or "")
        runtime = (
            self.agent.runtime_state(pid)
            if self.agent is not None
            else {"running": False, "pending_approval": None, "status": None}
        )
        building = self._starter_build_running(pid) and record.get("status") == "building"
        pending = runtime.get("pending_approval")
        if pending is None and runtime.get("running") and record.get("pending_approval"):
            pending = record.get("pending_approval")
        messages = record.get("messages") or []
        last_message = ""
        if messages:
            last = messages[-1]
            if isinstance(last, dict):
                last_message = str(last.get("content") or "")[:160]
        return {
            "id": pid,
            "title": record.get("title") or "未命名项目",
            "created_at": record.get("created_at"),
            "updated_at": record.get("updated_at"),
            "status": runtime.get("status") or record.get("status") or "idle",
            "running": bool(runtime.get("running")) or building,
            "building": building,
            "pending_approval": pending,
            "preview_url": record.get("preview_url"),
            "screenshot_url": record.get("screenshot_url"),
            "current_version": record.get("current_version"),
            "message_count": len(messages),
            "last_message": last_message,
            "cost": record.get("cost") or _default_cost(),
        }

    def list_summaries(self) -> list[dict[str, Any]]:
        if not self.projects_root.is_dir():
            return []
        summaries: list[dict[str, Any]] = []
        for entry in self.projects_root.iterdir():
            if not entry.is_dir():
                continue
            try:
                record = self.get_record(entry.name)
            except (FileNotFoundError, ValueError):
                continue
            summaries.append(self._summary(record))
        summaries.sort(key=lambda item: str(item.get("updated_at") or ""), reverse=True)
        return summaries

    def get_state(self, pid: str) -> dict[str, Any]:
        record = self.get_record(pid)
        work = self.work_dir(pid)
        versions = git_store.list_versions(work)
        files = git_store.list_files(work)
        runtime = (
            self.agent.runtime_state(pid)
            if self.agent is not None
            else {"running": False, "pending_approval": None, "status": None}
        )
        building = self._starter_build_running(pid) and record.get("status") == "building"
        running = bool(runtime.get("running")) or building
        pending = runtime.get("pending_approval")
        if pending is None and runtime.get("running") and record.get("pending_approval"):
            pending = record.get("pending_approval")
        status = runtime.get("status") or record.get("status") or "idle"
        current_version = record.get("current_version") or (
            versions[0]["short_sha"] if versions else None
        )
        reference_image = record.get("reference_image")
        return {
            "id": record["id"],
            "title": record.get("title") or "未命名项目",
            "created_at": record.get("created_at"),
            "updated_at": record.get("updated_at"),
            "status": status,
            "running": running,
            "building": building,
            "pending_approval": pending,
            "messages": record.get("messages") or [],
            "versions": versions,
            "current_version": current_version,
            "preview_url": record.get("preview_url"),
            "screenshot_url": record.get("screenshot_url"),
            "cost": record.get("cost") or _default_cost(),
            "files": files,
            "workdir": str(work),
            "last_build": record.get("last_build"),
            "prompt": record.get("prompt") or "",
            "starter_id": record.get("starter_id"),
            "reference_image": reference_image,
            "reference_image_url": (
                f"/api/projects/{pid}/media/{reference_image}" if reference_image else None
            ),
            "imported_assets": record.get("imported_assets") or [],
        }

    # ---- creation & deletion -------------------------------------------
    def create(
        self,
        title: str | None = None,
        prompt: str | None = None,
        starter_id: str | None = None,
        reference_image_b64: str | None = None,
        asset_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        clean_prompt = str(prompt or "").strip()
        clean_starter = str(starter_id or "").strip() or None
        starter_meta: dict[str, Any] | None = None
        starter_dir: Path | None = None
        if clean_starter:
            starters = list_starters()
            starter_meta = next((item for item in starters if item["id"] == clean_starter), None)
            if starter_meta is None:
                raise ValueError(f"起始模板不存在：{clean_starter}")
            candidate = (STARTERS_DIR / clean_starter).resolve()
            if STARTERS_DIR.resolve() not in candidate.parents or not candidate.is_dir():
                raise ValueError(f"起始模板不存在：{clean_starter}")
            starter_dir = candidate

        asset_ids = [str(aid).strip() for aid in (asset_ids or []) if str(aid).strip()]
        asset_records: list[tuple[str, dict[str, Any]]] = []
        for aid in asset_ids:
            item = assets.get_asset(self.data_dir, aid)
            asset_records.append((aid, item))

        reference_png: bytes | None = None
        if reference_image_b64:
            reference_png = _normalize_image_bytes(reference_image_b64)

        clean_title = str(title or "").strip()
        if not clean_title:
            if starter_meta:
                clean_title = str(starter_meta.get("title") or clean_starter)
            elif clean_prompt:
                clean_title = " ".join(clean_prompt.split())[:24]
            else:
                clean_title = "未命名项目"
        clean_title = clean_title[:80]

        pid = uuid.uuid4().hex
        project_root = self.project_dir(pid)
        work = self.work_dir(pid)
        media = self.media_dir(pid)
        try:
            project_root.mkdir(parents=True, exist_ok=False)
            media.mkdir(parents=True, exist_ok=True)
            if starter_dir is not None:
                source = _find_template_source(starter_dir)
                if not (source / "project.godot").is_file():
                    raise ValueError("起始模板缺少 Godot 工程")
                _copy_clean(
                    source,
                    work,
                    exclude_names={"starter.json", "web", "preview", "__pycache__"},
                )
            elif BASE_TEMPLATE_DIR.is_dir():
                source = _find_template_source(BASE_TEMPLATE_DIR)
                if (source / "project.godot").is_file():
                    _copy_clean(source, work)
                else:
                    _write_fallback_base(work, clean_title)
            else:
                _write_fallback_base(work, clean_title)

            imported_assets: list[dict[str, Any]] = []
            for aid, _item in asset_records:
                info = assets.import_asset_to_project(self.data_dir, aid, work)
                imported_assets.append(
                    {
                        "asset_id": info["asset_id"],
                        "name": info["name"],
                        "path": info["path"],
                        "dimensions": info["dimensions"],
                        "animations": info["animations"],
                    }
                )

            reference_image: str | None = None
            if reference_png is not None:
                self.save_media(pid, "ref.png", reference_png)
                reference_image = "ref.png"

            created_at = _now_iso()
            messages: list[dict[str, Any]] = []
            prompt_message_id: str | None = None
            if clean_prompt:
                prompt_message_id = uuid.uuid4().hex
                messages.append(
                    {
                        "id": prompt_message_id,
                        "role": "user",
                        "content": clean_prompt,
                        "created_at": created_at,
                        "images": [f"/api/projects/{pid}/media/ref.png"] if reference_image else [],
                        "assets": asset_ids,
                    }
                )
            elif starter_meta is not None:
                messages.append(
                    {
                        "id": uuid.uuid4().hex,
                        "role": "assistant",
                        "content": _starter_welcome_text(starter_meta, starter_dir),
                        "created_at": created_at,
                        "tool_calls": [],
                        "status": "completed",
                    }
                )

            record: dict[str, Any] = {
                "id": pid,
                "title": clean_title,
                "created_at": created_at,
                "updated_at": created_at,
                "prompt": clean_prompt,
                "starter_id": clean_starter,
                "reference_image": reference_image,
                "status": "building" if starter_dir is not None else "idle",
                "pending_approval": None,
                "messages": messages,
                "prompt_message_id": prompt_message_id,
                "cost": _default_cost(),
                "current_version": None,
                "preview_url": None,
                "screenshot_url": None,
                "last_build": None,
                "imported_assets": imported_assets,
            }
            commit = git_store.init_repo(work)
            if commit:
                record["current_version"] = commit.get("short_sha")
            self._write_record(pid, record)
        except Exception:
            shutil.rmtree(project_root, ignore_errors=True)
            raise

        if starter_dir is not None:
            self._start_starter_build(pid)
        return self.get_state(pid)

    def _start_starter_build(self, pid: str) -> None:
        """Build a freshly scaffolded starter in the background (non-blocking)."""

        def worker() -> None:
            record: dict[str, Any] = {}
            try:
                if self.agent is not None:
                    self.agent.publish(
                        pid,
                        {
                            "type": "status",
                            "stage": "building",
                            "label": "正在构建起始项目",
                        },
                    )
                self.build(pid, export_web=True, commit_if_dirty=False, emit=True)
            except Exception as exc:  # noqa: BLE001 - keep project creation resilient
                with self._plock(pid):
                    try:
                        record = self.get_record(pid)
                    except (FileNotFoundError, ValueError):
                        record = {}
                    if record:
                        record["last_build"] = {
                            "ok": False,
                            "imported": False,
                            "started": False,
                            "web_ready": False,
                            "errors": [str(exc)],
                            "version": record.get("current_version"),
                            "preview_url": record.get("preview_url"),
                            "screenshot_url": record.get("screenshot_url"),
                            "log": "",
                            "duration_ms": 0,
                        }
                        record["status"] = "error"
                        record["updated_at"] = _now_iso()
                        self._write_record(pid, record)
                if self.agent is not None:
                    self.agent.publish(
                        pid,
                        {
                            "type": "build_update",
                            "ok": False,
                            "web_ready": False,
                            "preview_url": record.get("preview_url"),
                            "screenshot_url": record.get("screenshot_url"),
                            "errors": [str(exc)],
                            "version": record.get("current_version"),
                        },
                    )
            finally:
                with self._lock:
                    self._starter_builds.pop(pid, None)

        thread = threading.Thread(
            target=worker, name=f"starter-build-{pid[:8]}", daemon=True
        )
        with self._lock:
            self._starter_builds[pid] = thread
        thread.start()

    def delete(self, pid: str) -> dict[str, Any]:
        project_root = self.project_dir(pid)
        if not project_root.is_dir():
            raise FileNotFoundError("项目不存在")
        if self.agent is not None:
            try:
                self.agent.stop(pid)
            except Exception:  # noqa: BLE001, S110 - best-effort stop
                pass
        shutil.rmtree(project_root, ignore_errors=True)
        previews = self.previews_root / pid
        if previews.is_dir():
            shutil.rmtree(previews, ignore_errors=True)
        return {"ok": True, "deleted": pid}

    # ---- files & diffs --------------------------------------------------
    def list_files(self, pid: str) -> list[dict[str, Any]]:
        self.get_record(pid)
        return git_store.list_files(self.work_dir(pid))

    def read_file(self, pid: str, path: str) -> dict[str, Any]:
        self.get_record(pid)
        work = self.work_dir(pid)
        text = str(path or "").strip()
        if not text:
            raise ValueError("缺少文件路径")
        text = text.removeprefix("res://")
        text = text.replace("\\", "/").lstrip("/")
        parts = [part for part in text.split("/") if part not in ("", ".")]
        if not parts or ".." in parts:
            raise ValueError("文件路径无效")
        if parts[0] in (".git", ".godot"):
            raise ValueError("不允许访问 .git 或 .godot 目录")
        rel = "/".join(parts)
        root = work.resolve()
        target = (root / rel).resolve()
        if root not in target.parents:
            raise ValueError("文件路径超出工程目录")
        if not target.is_file():
            raise FileNotFoundError(f"文件不存在：{rel}")
        data = target.read_bytes()
        size = len(data)
        if is_binary_file(target, data[:4096]):
            return {"path": rel, "binary": True, "size_bytes": size, "content": ""}
        content = data.decode("utf-8", errors="replace")
        return {"path": rel, "binary": False, "size_bytes": size, "content": content}

    def get_diff(self, pid: str, commit: str | None = None) -> dict[str, Any]:
        self.get_record(pid)
        work = self.work_dir(pid)
        target = str(commit or "").strip()
        if not target:
            versions = git_store.list_versions(work)
            if not versions:
                raise ValueError("项目尚无版本记录")
            target = versions[0]["sha"]
        diff = git_store.get_diff(work, target)
        return {"commit": target, "diff": diff}

    # ---- builds & rollback ---------------------------------------------
    def build(
        self,
        pid: str,
        export_web: bool = True,
        commit_if_dirty: bool = True,
        emit: bool = True,
    ) -> dict[str, Any]:
        self.get_record(pid)
        work = self.work_dir(pid)
        media = self.media_dir(pid)
        media.mkdir(parents=True, exist_ok=True)
        if commit_if_dirty and git_store.has_uncommitted_changes(work):
            versions = git_store.list_versions(work)
            next_n = (versions[0]["n"] if versions else 0) + 1
            git_store.commit_turn(work, f"v{next_n}: 手动更新")
        version = git_store.head_short_sha(work) or "v1"
        preview_dir = self.previews_root / pid / version
        screenshot_path = media / "screenshot.png"
        result = godot_builder.build_project(
            work, preview_dir, screenshot_path, export_web=export_web
        )
        with self._plock(pid):
            record = self.get_record(pid)
            new_preview_url = (
                f"{self.preview_base}/{pid}/{version}/index.html"
                if result["web_ready"]
                else None
            )
            preview_url = new_preview_url or record.get("preview_url")
            screenshot_url = (
                f"/api/projects/{pid}/media/screenshot.png?v={version}"
                if result.get("screenshot_path")
                else record.get("screenshot_url")
            )
            payload: dict[str, Any] = {
                "ok": result["ok"],
                "imported": result["imported"],
                "started": result["started"],
                "web_ready": result["web_ready"],
                "errors": result["errors"],
                "version": version,
                "preview_url": preview_url,
                "screenshot_url": screenshot_url,
                "screenshot_path": result.get("screenshot_path"),
                "log": result["log"][-4000:],
                "duration_ms": result["duration_ms"],
            }
            record["last_build"] = payload
            record["preview_url"] = preview_url
            record["screenshot_url"] = screenshot_url
            record["current_version"] = version
            record["status"] = "ready" if result["ok"] else "error"
            record["updated_at"] = _now_iso()
            self._write_record(pid, record)
        if emit and self.agent is not None:
            self.agent.publish(
                pid,
                {
                    "type": "build_update",
                    "ok": payload["ok"],
                    "web_ready": payload["web_ready"],
                    "preview_url": payload["preview_url"],
                    "screenshot_url": payload["screenshot_url"],
                    "errors": payload["errors"],
                    "version": version,
                },
            )
        return payload

    def record_build(
        self, pid: str, build_payload: dict[str, Any], commit: dict[str, Any] | None
    ) -> None:
        with self._plock(pid):
            record = self.get_record(pid)
            version = str(build_payload.get("version") or "")
            preview_url = (
                build_payload.get("preview_url")
                if build_payload.get("web_ready") and build_payload.get("preview_url")
                else record.get("preview_url")
            )
            screenshot_url = build_payload.get("screenshot_url") or record.get("screenshot_url")
            payload = dict(build_payload)
            payload["preview_url"] = preview_url
            payload["screenshot_url"] = screenshot_url
            if commit is not None:
                payload["commit"] = commit
            record["last_build"] = payload
            record["preview_url"] = preview_url
            record["screenshot_url"] = screenshot_url
            if version:
                record["current_version"] = version
            record["status"] = "ready" if build_payload.get("ok") else "error"
            record["updated_at"] = _now_iso()
            self._write_record(pid, record)

    def rollback(self, pid: str, commit: str) -> dict[str, Any]:
        self.get_record(pid)
        target = str(commit or "").strip()
        if not target:
            raise ValueError("缺少要回退的提交")
        work = self.work_dir(pid)
        info = git_store.rollback_to(work, target)
        build_result = self.build(pid, export_web=True, commit_if_dirty=False, emit=True)
        return {
            "commit": info.get("sha"),
            "short_sha": info.get("short_sha"),
            "message": info.get("message"),
            "target": info.get("target"),
            "target_sha": info.get("target_sha"),
            "changed": info.get("changed", False),
            "build": build_result,
            "state": self.get_state(pid),
        }

    # ---- native launch / exports ---------------------------------------
    def native_play(self, pid: str) -> dict[str, Any]:
        self.get_record(pid)
        return godot_builder.launch_native_godot(self.work_dir(pid), editor=False)

    def open_godot(self, pid: str) -> dict[str, Any]:
        self.get_record(pid)
        return godot_builder.launch_native_godot(self.work_dir(pid), editor=True)

    def open_folder(self, pid: str) -> dict[str, Any]:
        self.get_record(pid)
        work = self.work_dir(pid)
        opener = shutil.which("xdg-open") or shutil.which("open")
        if not opener:
            raise RuntimeError("系统缺少 xdg-open，无法打开文件夹")
        try:
            proc = subprocess.Popen(
                [opener, str(work)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            raise RuntimeError(f"无法打开文件夹：{exc}") from None
        return {"ok": True, "pid": proc.pid, "path": str(work)}

    def export_source_zip(self, pid: str) -> Path:
        self.get_record(pid)
        exports_dir = self.project_dir(pid) / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        zip_path = exports_dir / "source.zip"
        godot_builder.create_source_zip(self.work_dir(pid), zip_path)
        return zip_path

    def export_web_zip(self, pid: str) -> Path:
        record = self.get_record(pid)
        version = record.get("current_version") or git_store.head_short_sha(
            self.work_dir(pid)
        )
        if not version:
            raise FileNotFoundError("尚未生成 Web 导出")
        preview_dir = self.previews_root / pid / str(version)
        if not (preview_dir / "index.html").is_file():
            raise FileNotFoundError("尚未生成 Web 导出")
        exports_dir = self.project_dir(pid) / "exports"
        exports_dir.mkdir(parents=True, exist_ok=True)
        zip_path = exports_dir / "web.zip"
        built_zip = preview_dir / "web.zip"
        if built_zip.is_file():
            shutil.copyfile(built_zip, zip_path)
            return zip_path
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=2) as archive:
            for path in sorted(preview_dir.rglob("*")):
                if not path.is_file() or path.is_symlink():
                    continue
                rel = path.relative_to(preview_dir)
                if rel.as_posix() == "web.zip":
                    continue
                archive.write(path, rel.as_posix())
        return zip_path
