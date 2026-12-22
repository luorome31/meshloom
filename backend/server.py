"""FastAPI REST + SSE + isolated static preview server for 造境台 Studio."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import mimetypes
import os
import queue
import re
import threading
import time
from email.parser import BytesParser
from email.policy import default as email_policy
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from . import __version__, assets, config, godot_builder, projects, providers_3d, skills
from .agent import AgentBusyError, AgentRunner
from .projects import ProjectStore

DEFAULT_DATA_DIR = Path.home() / ".local/share/zaojingtai-studio"
PREVIEW_MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".wasm": "application/wasm",
    ".pck": "application/octet-stream",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".css": "text/css; charset=utf-8",
    ".ico": "image/x-icon",
    ".zip": "application/zip",
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".bin": "application/octet-stream",
}
_ASSET_MIME = {
    ".glb": "model/gltf-binary",
    ".gltf": "model/gltf+json",
    ".bin": "application/octet-stream",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def resolve_data_dir(data_dir: str | os.PathLike[str] | None = None) -> Path:
    if data_dir:
        return Path(data_dir).expanduser().resolve()
    env = os.environ.get("STUDIO_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_DATA_DIR.expanduser().resolve()


def _preview_base_from_env() -> str:
    port = os.environ.get("STUDIO_PREVIEW_PORT", "8742")
    return f"http://127.0.0.1:{port}"


def _parse_multipart(content_type: str, body: bytes) -> dict[str, tuple[str | None, bytes]]:
    header = (
        b"Content-Type: "
        + content_type.encode("latin-1", "replace")
        + b"\r\nMIME-Version: 1.0\r\n\r\n"
        + body
    )
    try:
        message = BytesParser(policy=email_policy).parsebytes(header)
    except Exception:  # noqa: BLE001 - malformed multipart is a client error
        raise ValueError("上传表单格式无效") from None
    if not message.is_multipart():
        raise ValueError("上传表单格式无效")
    result: dict[str, tuple[str | None, bytes]] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        result[str(name)] = (str(filename) if filename else None, payload)
    return result


def _decode_b64(value: Any, label: str) -> bytes:
    text = str(value or "").strip()
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    if not text:
        raise ValueError(f"缺少 {label} 数据")
    try:
        return base64.b64decode(text, validate=False)
    except (binascii.Error, ValueError):
        raise ValueError(f"{label} base64 数据无效") from None


_ASSET_CATEGORIES = ("character", "vehicle", "environment", "prop")


def _normalize_asset_category(value: Any) -> str:
    category = str(value or "").strip().lower()
    if not category:
        return "character"
    if category not in _ASSET_CATEGORIES:
        raise ValueError("素材分类仅支持 character、vehicle、environment 或 prop")
    return category


def create_app(
    data_dir: str | os.PathLike[str] | None = None,
    preview_base: str | None = None,
) -> FastAPI:
    root = resolve_data_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    base = (preview_base or _preview_base_from_env()).rstrip("/")
    store = ProjectStore(root, preview_base=base)
    runner = AgentRunner(root, store, base)
    store.agent = runner

    app = FastAPI(
        title="造境台 Studio Backend",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.data_dir = root
    app.state.preview_base = base
    app.state.store = store
    app.state.agent = runner

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["*"],
    )

    @app.exception_handler(AgentBusyError)
    async def _busy_handler(_request: Request, exc: AgentBusyError) -> JSONResponse:
        return JSONResponse({"detail": str(exc) or "当前有任务正在运行"}, status_code=409)

    @app.exception_handler(ValueError)
    async def _value_handler(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(exc) or "请求无效"}, status_code=400)

    @app.exception_handler(FileNotFoundError)
    async def _not_found_handler(_request: Request, exc: FileNotFoundError) -> JSONResponse:
        return JSONResponse({"detail": str(exc) or "资源不存在"}, status_code=404)

    @app.exception_handler(Exception)
    async def _error_handler(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc) or "服务器内部错误"}, status_code=500)

    # ---- System & settings ---------------------------------------------
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__, "preview_base": base}

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return config.get_settings(root, redact=True)

    @app.post("/api/settings")
    def post_settings(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return config.update_settings(root, payload or {})

    @app.post("/api/check")
    def check() -> dict[str, Any]:
        environment = godot_builder.check_environment()
        raw = config.get_settings(root, redact=False)
        llm_mode = config.llm_mode(raw)
        meshy_mode = config.meshy_mode(raw)
        gen3d = providers_3d.probe_3d_provider(root)
        return {
            **environment,
            "llm_configured": llm_mode != "unconfigured",
            "meshy_configured": meshy_mode != "unconfigured",
            "llm_mode": llm_mode,
            "meshy_mode": meshy_mode,
            "gen3d_provider": gen3d["provider"],
            "gen3d_provider_label": gen3d["label"],
            "gen3d_mode": gen3d["mode"],
            "gen3d_configured": bool(gen3d["configured"]),
            "gen3d_status": gen3d["status"],
            "settings_path": str(config.settings_path(root)),
        }

    # ---- Skills --------------------------------------------------------
    @app.get("/api/skills")
    def get_skills() -> list[dict[str, Any]]:
        return skills.list_skills()

    @app.get("/api/skills/{name}")
    def get_skill(name: str) -> dict[str, Any]:
        return skills.read_skill(name)

    # ---- Assets --------------------------------------------------------
    @app.get("/api/assets")
    def get_assets(
        q: str = "",
        category: str = "",
        theme: str = "",
        source: str = "",
    ) -> list[dict[str, Any]]:
        return assets.list_assets(root, q=q, category=category, theme=theme, source=source)

    @app.post("/api/assets/upload")
    async def upload_asset(request: Request) -> dict[str, Any]:
        content_type = request.headers.get("content-type", "")
        body = await request.body()
        if len(body) > 70 * 1024 * 1024:
            raise ValueError("上传内容过大")
        name = "未命名模型"
        category = ""
        theme = "custom"
        description = ""
        source = "upload"
        file_bytes: bytes | None = None
        thumbnail_bytes: bytes | None = None
        filename: str | None = None

        if content_type.startswith("application/json"):
            try:
                data = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise ValueError("请求 JSON 无效") from None
            if not isinstance(data, dict):
                raise ValueError("请求 JSON 无效")
            raw_b64 = (
                data.get("glb_b64")
                or data.get("data")
                or data.get("file_b64")
                or data.get("glb")
                or data.get("model_b64")
            )
            if not raw_b64:
                raise ValueError("缺少 GLB 文件数据（glb_b64）")
            file_bytes = _decode_b64(raw_b64, "GLB 文件")
            filename = str(data.get("filename") or data.get("file_name") or "") or None
            name = str(data.get("name") or (Path(filename).stem if filename else "") or "未命名模型")
            category = str(data.get("category") or "")
            theme = str(data.get("theme") or "custom")
            description = str(data.get("description") or "")
            source = str(data.get("source") or "upload")
            thumb_b64 = data.get("thumbnail_b64") or data.get("thumbnail")
            if thumb_b64:
                thumbnail_bytes = _decode_b64(thumb_b64, "缩略图")
        elif content_type.startswith("multipart/form-data"):
            parts = _parse_multipart(content_type, body)
            fields: dict[str, str] = {}
            for key, (part_filename, payload) in parts.items():
                lowered = key.lower()
                if lowered in ("file", "glb", "model", "model_file", "glb_file") or (
                    part_filename and part_filename.lower().endswith(".glb")
                ):
                    file_bytes = payload
                    filename = part_filename or filename
                elif lowered in ("thumbnail", "thumb", "image") or (
                    part_filename
                    and part_filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))
                ):
                    thumbnail_bytes = payload
                else:
                    fields[lowered] = payload.decode("utf-8", errors="replace")
            name = fields.get("name") or (Path(filename).stem if filename else "") or "未命名模型"
            category = fields.get("category") or ""
            theme = fields.get("theme") or "custom"
            description = fields.get("description") or ""
            source = fields.get("source") or "upload"
        elif content_type.startswith(("model/gltf-binary", "application/octet-stream")):
            file_bytes = body
            name = request.query_params.get("name") or "未命名模型"
            category = request.query_params.get("category") or ""
            theme = request.query_params.get("theme") or "custom"
            description = request.query_params.get("description") or ""
            source = "upload"
        else:
            raise ValueError("不支持的素材上传格式（请使用 JSON base64 或 multipart/form-data）")

        if not file_bytes:
            raise ValueError("缺少 GLB 文件数据")
        category = _normalize_asset_category(category)
        return assets.save_vault_asset(
            root,
            name=name,
            glb_bytes=file_bytes,
            category=category,
            theme=theme,
            description=description,
            thumbnail_bytes=thumbnail_bytes,
            source=source,
        )

    @app.delete("/api/assets/{asset_id}")
    def delete_asset(asset_id: str) -> dict[str, Any]:
        return assets.delete_vault_asset(root, asset_id)

    @app.get("/api/assets/files/{path:path}")
    def get_asset_file(path: str) -> FileResponse:
        target = assets.asset_file_path(root, path)
        mime = _ASSET_MIME.get(target.suffix.lower())
        if not mime:
            mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return FileResponse(
            target,
            media_type=mime,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Cross-Origin-Resource-Policy": "cross-origin",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "public, max-age=3600",
            },
        )

    @app.get("/api/starters")
    def get_starters() -> list[dict[str, Any]]:
        return projects.list_starters()

    # ---- Projects & Git versions ---------------------------------------
    @app.get("/api/projects")
    def get_projects() -> list[dict[str, Any]]:
        return store.list_summaries()

    @app.post("/api/projects")
    def post_project(payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        asset_ids = data.get("asset_ids")
        if asset_ids is not None and not isinstance(asset_ids, list):
            raise ValueError("asset_ids 需要字符串数组")
        return store.create(
            title=data.get("title"),
            prompt=data.get("prompt"),
            starter_id=data.get("starter_id"),
            reference_image_b64=data.get("reference_image_b64"),
            asset_ids=asset_ids or [],
        )

    @app.get("/api/projects/{pid}")
    def get_project(pid: str) -> dict[str, Any]:
        return store.get_state(pid)

    @app.delete("/api/projects/{pid}")
    def delete_project(pid: str) -> dict[str, Any]:
        return store.delete(pid)

    @app.get("/api/projects/{pid}/files")
    def get_project_files(pid: str) -> list[dict[str, Any]]:
        return store.list_files(pid)

    @app.get("/api/projects/{pid}/file")
    def get_project_file(pid: str, path: str | None = None) -> dict[str, Any]:
        if not path:
            raise ValueError("缺少 path 参数")
        return store.read_file(pid, path)

    @app.get("/api/projects/{pid}/diff")
    def get_project_diff(pid: str, commit: str | None = None) -> dict[str, Any]:
        return store.get_diff(pid, commit)

    @app.post("/api/projects/{pid}/rollback")
    def post_project_rollback(pid: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        return store.rollback(pid, str(data.get("commit") or ""))

    @app.post("/api/projects/{pid}/build")
    def post_project_build(pid: str) -> dict[str, Any]:
        return store.build(pid, export_web=True, commit_if_dirty=True, emit=True)

    @app.post("/api/projects/{pid}/native-play")
    def post_native_play(pid: str) -> dict[str, Any]:
        return store.native_play(pid)

    @app.post("/api/projects/{pid}/open-godot")
    def post_open_godot(pid: str) -> dict[str, Any]:
        return store.open_godot(pid)

    @app.post("/api/projects/{pid}/open-folder")
    def post_open_folder(pid: str) -> dict[str, Any]:
        return store.open_folder(pid)

    @app.get("/api/projects/{pid}/export/source.zip")
    def download_source_zip(pid: str) -> FileResponse:
        record = store.get_record(pid)
        path = store.export_source_zip(pid)
        safe_title = _SAFE_NAME_RE.sub("_", str(record.get("title") or pid)).strip("_") or pid[:8]
        return FileResponse(
            path,
            media_type="application/zip",
            filename=f"{safe_title}-source.zip",
        )

    @app.get("/api/projects/{pid}/export/web.zip")
    def download_web_zip(pid: str) -> FileResponse:
        record = store.get_record(pid)
        path = store.export_web_zip(pid)
        safe_title = _SAFE_NAME_RE.sub("_", str(record.get("title") or pid)).strip("_") or pid[:8]
        return FileResponse(
            path,
            media_type="application/zip",
            filename=f"{safe_title}-web.zip",
        )

    @app.get("/api/projects/{pid}/media/{filename}")
    def get_project_media(pid: str, filename: str) -> FileResponse:
        path = store.media_file(pid, filename)
        mime = _ASSET_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
        return FileResponse(
            path,
            media_type=mime or "application/octet-stream",
            headers={
                "Access-Control-Allow-Origin": "*",
                "Cross-Origin-Resource-Policy": "cross-origin",
                "Cache-Control": "no-store",
            },
        )

    # ---- Agent conversation & SSE --------------------------------------
    @app.post("/api/projects/{pid}/chat")
    def post_chat(pid: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        asset_ids = data.get("asset_ids")
        if asset_ids is not None and not isinstance(asset_ids, list):
            raise ValueError("asset_ids 需要字符串数组")
        run_id = runner.start_run(
            pid,
            str(data.get("message") or ""),
            image_b64=data.get("image_b64"),
            asset_ids=asset_ids or [],
        )
        return {"run_id": run_id}

    @app.post("/api/projects/{pid}/approve")
    def post_approve(pid: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        data = payload or {}
        store.get_record(pid)
        return runner.approve(
            pid,
            bool(data.get("approved", False)),
            feedback=str(data.get("feedback") or ""),
            selected_flavor=str(data.get("selected_flavor") or ""),
        )

    @app.post("/api/projects/{pid}/stop")
    def post_stop(pid: str) -> dict[str, Any]:
        store.get_record(pid)
        return runner.stop(pid)

    @app.get("/api/projects/{pid}/events")
    async def get_events(pid: str, request: Request) -> StreamingResponse:
        store.get_record(pid)
        raw_last = request.headers.get("last-event-id") or request.query_params.get("last_event_id")
        last_id: int | None = None
        if raw_last:
            try:
                last_id = int(raw_last)
            except ValueError:
                last_id = None
        sub = runner.subscribe(pid)

        async def event_generator():
            sent_seq = last_id or 0
            last_ping = time.monotonic()
            try:
                for seq, event in runner.replay(pid, last_id):
                    if seq <= sent_seq:
                        continue
                    sent_seq = seq
                    yield f"id: {seq}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    drained = False
                    while True:
                        try:
                            seq, event = sub.get_nowait()
                        except queue.Empty:
                            break
                        if seq <= sent_seq:
                            continue
                        sent_seq = seq
                        drained = True
                        yield f"id: {seq}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                    if time.monotonic() - last_ping >= 12:
                        last_ping = time.monotonic()
                        yield ": keepalive\n\n"
                    await asyncio.sleep(0.0 if drained else 0.12)
            finally:
                runner.unsubscribe(pid, sub)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "Access-Control-Allow-Origin": "*",
            },
        )

    return app


def create_preview_app(data_dir: str | os.PathLike[str] | None = None) -> FastAPI:
    root = resolve_data_dir(data_dir)
    previews_root = (root / "previews").resolve()
    app = FastAPI(
        title="造境台 Studio Preview Server",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    headers = {
        "Content-Security-Policy": godot_builder.CSP,
        "Cross-Origin-Resource-Policy": "cross-origin",
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Cache-Control": "no-cache",
    }

    def _serve(pid: str, version: str, filename: str) -> FileResponse:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid):
            raise HTTPException(status_code=404, detail="预览不存在")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", version):
            raise HTTPException(status_code=404, detail="预览不存在")
        rel = (filename or "index.html").strip("/") or "index.html"
        base = (previews_root / pid / version).resolve()
        if previews_root not in base.parents:
            raise HTTPException(status_code=404, detail="预览不存在")
        target = (base / rel).resolve()
        if base not in target.parents and target != base:
            raise HTTPException(status_code=404, detail="预览文件不存在")
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            raise HTTPException(status_code=404, detail="预览文件不存在")
        mime = PREVIEW_MIME.get(target.suffix.lower()) or "application/octet-stream"
        return FileResponse(target, media_type=mime, headers=headers)

    @app.get("/{pid}/{version}/")
    def preview_index(pid: str, version: str) -> FileResponse:
        return _serve(pid, version, "index.html")

    @app.get("/{pid}/{version}")
    def preview_index_bare(pid: str, version: str) -> FileResponse:
        return _serve(pid, version, "index.html")

    @app.get("/{pid}/{version}/{filename:path}")
    def preview_file(pid: str, version: str, filename: str) -> FileResponse:
        return _serve(pid, version, filename)

    return app


def start_preview_server(
    data_dir: str | os.PathLike[str] | None = None,
    port: int = 8742,
    host: str = "127.0.0.1",
) -> tuple[uvicorn.Server, threading.Thread]:
    """Start the isolated preview server in a daemon thread."""
    preview_app = create_preview_app(data_dir)
    config_obj = uvicorn.Config(
        preview_app,
        host=host,
        port=int(port),
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config_obj)
    thread = threading.Thread(target=server.run, name="preview-server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not server.started:
        if not thread.is_alive():
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError(f"预览服务无法监听 {host}:{port}")
    return server, thread


app = create_app()
