"""Sandboxed tool schemas and execution handlers for the Godot Studio agent."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import assets, config, git_store, godot_builder, providers_3d, skills

_BASE64_RE = re.compile(r"^[A-Za-z0-9+/=\s]+$")
_BINARY_EXTENSIONS = {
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


@dataclass
class ToolContext:
    """Everything a tool handler needs, injected by the AgentRunner."""

    data_dir: Path
    project_id: str
    project_dir: Path
    work_dir: Path
    media_dir: Path
    preview_base: str
    emit: Callable[[dict[str, Any]], None]
    wait_for_approval: Callable[[dict[str, Any]], dict[str, Any]]
    is_cancelled: Callable[[], bool]
    add_cost: Callable[..., None]
    set_pending_approval: Callable[[dict[str, Any] | None], None]
    get_cost: Callable[[], dict[str, Any]]
    record_build: Callable[[dict[str, Any], dict[str, Any] | None], None]
    turn_label: str = ""
    reference_image: str | None = None
    plan_approved: bool = False


TOOL_DEFS: list[dict[str, Any]] = [
    {
        "name": "load_skill",
        "description": (
            "加载一份Meshloom领域技能文档（Godot 4.4 场景搭建、GDScript、3D 素材、Meshy、游戏手感等）。"
            "在编写 Godot 场景或脚本前，应先调用本工具阅读相关技能。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "技能名称，例如 godot-3d-basics"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "search_assets",
        "description": (
            "搜索内置 CC0 3D 素材库（KayKit / Quaternius）与用户素材库，返回可直接导入工程的 GLB 模型。"
            "优先使用精选 CC0 模型而不是粗糙的几何体，让游戏更精致统一。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "关键词（中英文均可）"},
                "category": {"type": "string", "description": "可选分类：character / prop / environment / vehicle 等"},
                "theme": {"type": "string", "description": "可选主题：fantasy / space / city / custom 等"},
            },
            "required": [],
        },
    },
    {
        "name": "import_asset",
        "description": (
            "把素材库中的 GLB 模型复制到当前工程的 res://assets/models/ 目录，并返回尺寸、动画与使用代码片段。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "asset_id": {"type": "string", "description": "素材 ID（来自 search_assets）"},
                "target_name": {"type": "string", "description": "可选：导入后的文件名（不含 .glb）"},
            },
            "required": ["asset_id"],
        },
    },
    {
        "name": "list_project_files",
        "description": "列出当前 Godot 工程 work/ 目录下的全部文件（排除 .git 与 .godot）。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "read_project_file",
        "description": "读取当前 Godot 工程中的文本文件内容。路径可写 main.gd 或 res://main.gd。",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "工程内相对路径"}},
            "required": ["path"],
        },
    },
    {
        "name": "write_project_file",
        "description": "写入（覆盖或新建）当前 Godot 工程中的文本文件，例如 .gd / .tscn / project.godot。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "工程内相对路径"},
                "content": {"type": "string", "description": "完整文件内容"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "patch_project_file",
        "description": "在工程文本文件中把 old_text 精确替换为 new_text，适合小范围修改。",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "工程内相对路径"},
                "old_text": {"type": "string", "description": "需要被替换的原文"},
                "new_text": {"type": "string", "description": "替换后的文本"},
            },
            "required": ["path", "old_text", "new_text"],
        },
    },
    {
        "name": "propose_plan",
        "description": (
            "向用户展示紧凑的初始方向/方案确认卡片。当用户未开启自动确认时，本工具会暂停等待用户点击确认，"
            "用于新项目定方向或即将消耗 3D 生成点数前。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "方案标题"},
                "pitch": {"type": "string", "description": "一句话玩法与风格说明"},
                "hero": {"type": "string", "description": "主角/核心素材 ID 或名称"},
                "kit": {"type": "array", "items": {"type": "string"}, "description": "拟使用的素材 ID 列表"},
                "flavors": {"type": "array", "items": {"type": "string"}, "description": "可选风格/玩法方向"},
                "estimated_credits": {"type": "integer", "description": "预计消耗的 3D 生成点数"},
            },
            "required": ["title", "pitch"],
        },
    },
    {
        "name": "generate_3d_asset",
        "description": (
            "调用当前配置的 3D 生成服务生成自定义 3D 模型（GLB），支持自部署腾讯混元 Hunyuan3D、"
            "Meshy v2、Tripo3D 与自定义 HTTP 3D，保存到用户素材库并自动导入工程。"
            "仅在用户上传了自定义参考图或明确要求生成自定义 3D 模型时使用，且应先用 propose_plan 确认。"
            "传入文本提示词时，请务必输出 15–35 词的简洁英文视觉描述（单一主体、无底座/地台、明确造型材质与姿态，"
            "严禁包含 cinematic lighting / dramatic shadow / dark background / 4K 等光影背景词）；"
            "若用户已上传参考图，请直接传入 \"ref\" 或该图片文件名。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "prompt_or_image": {
                    "type": "string",
                    "description": (
                        "简洁英文单主体 3D 资产视觉描述（无底座、无背景、无戏剧光影），"
                        "或参考图标记/文件名/base64 data URI（如 ref / ref.png）"
                    ),
                },
                "asset_name": {"type": "string", "description": "生成模型的英文文件名，如 hero_knight"},
            },
            "required": ["prompt_or_image", "asset_name"],
        },
    },
    {
        "name": "build_and_verify",
        "description": (
            "提交 Git 版本检查点，调用 Godot 4.4.1 沙箱导入/启动/Web 导出，并用 Chromium 截图与检查控制台错误。"
            "每次编辑 Godot 文件后都必须调用本工具；若返回错误或截图异常，应继续修复（最多 3 轮）。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "export_web": {"type": "boolean", "description": "是否导出 Web 预览，默认 true"},
            },
            "required": [],
        },
    },
]

_LABELS = {
    "load_skill": "加载技能",
    "search_assets": "搜索素材",
    "import_asset": "导入素材",
    "list_project_files": "查看工程文件",
    "read_project_file": "读取文件",
    "write_project_file": "写入文件",
    "patch_project_file": "编辑文件",
    "propose_plan": "提出方案",
    "generate_3d_asset": "生成 3D 模型",
    "generate_3d_meshy": "生成 3D 模型",
    "build_and_verify": "构建并验证",
}


def tool_specs() -> list[dict[str, Any]]:
    return TOOL_DEFS


def tool_label(name: str, args: dict[str, Any] | None = None) -> str:
    data = args if isinstance(args, dict) else {}
    base = _LABELS.get(name, name)
    if name in ("read_project_file", "write_project_file", "patch_project_file"):
        path = str(data.get("path") or "").strip()
        return f"{base} {path}".strip()
    if name == "load_skill":
        return f"{base} {data.get('name') or ''}".strip()
    if name == "search_assets":
        query = str(data.get("query") or "").strip()
        return f"{base}：{query}" if query else base
    if name == "import_asset":
        return f"{base} {data.get('asset_id') or ''}".strip()
    if name in ("generate_3d_asset", "generate_3d_meshy"):
        return f"{base} {data.get('asset_name') or ''}".strip()
    if name == "propose_plan":
        return f"{base}：{data.get('title') or ''}".strip()
    return base


def _safe_project_path(work_dir: Path, raw_path: Any) -> tuple[str, Path]:
    text = str(raw_path or "").strip()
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
    root = work_dir.resolve()
    target = (root / rel).resolve()
    if root not in target.parents:
        raise ValueError("文件路径超出工程目录")
    return rel, target


def _looks_like_image_base64(text: str) -> bool:
    stripped = text.strip()
    if stripped.startswith("data:image/"):
        return True
    if stripped.startswith(("iVBOR", "/9j/")):
        return True
    return len(stripped) > 256 and bool(_BASE64_RE.fullmatch(stripped))


def _resolve_image_reference(ctx: ToolContext, value: str) -> bytes | None:
    text = value.strip()
    if text.startswith("data:image/") and ";base64," in text:
        try:
            return base64.b64decode(text.split(";base64,", 1)[1], validate=False)
        except Exception:  # noqa: BLE001 - invalid image data is treated as non-image
            return None
    if text.startswith("res://"):
        rel = text[len("res://") :]
        try:
            _, target = _safe_project_path(ctx.work_dir, rel)
        except ValueError:
            return None
        if target.is_file() and target.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            return target.read_bytes()
        return None
    if text in ("ref", "reference", "@ref", "ref.png", "reference.png") and ctx.reference_image:
        candidate = (ctx.media_dir / ctx.reference_image).resolve()
        if candidate.is_file():
            return candidate.read_bytes()
    if text and not _looks_like_image_base64(text):
        for base in (ctx.media_dir, ctx.work_dir):
            try:
                base_resolved = base.resolve()
                candidate = (base_resolved / text.lstrip("/")).resolve()
            except OSError:
                continue
            if (
                base_resolved in candidate.parents
                and candidate.is_file()
                and candidate.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            ):
                return candidate.read_bytes()
    return None


def _tool_load_skill(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    name = str(args.get("name") or "").strip()
    try:
        skill = skills.read_skill(name)
    except FileNotFoundError:
        available = [item["name"] for item in skills.list_skills()]
        raise ValueError(
            f"技能不存在：{name}。可用技能：{', '.join(available) if available else '（暂无技能）'}"
        ) from None
    return {
        "ok": True,
        "summary": f"已加载技能《{skill['title']}》",
        "data": skill,
    }


def _tool_search_assets(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    query = str(args.get("query") or args.get("q") or "").strip()
    category = str(args.get("category") or "").strip()
    theme = str(args.get("theme") or "").strip()
    items = assets.list_assets(ctx.data_dir, q=query, category=category, theme=theme)
    total = len(items)
    shown = items[:16]
    if total == 0:
        summary = "未找到匹配素材"
    else:
        summary = f"找到 {total} 个素材" + (f"，展示前 {len(shown)} 个" if total > len(shown) else "")
    return {
        "ok": True,
        "summary": summary,
        "data": {"assets": shown, "total": total, "query": query},
    }


def _tool_import_asset(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    asset_id = str(args.get("asset_id") or "").strip()
    target_name = args.get("target_name") or args.get("dest_name")
    info = assets.import_asset_to_project(
        ctx.data_dir, asset_id, ctx.work_dir, dest_name=str(target_name) if target_name else None
    )
    return {
        "ok": True,
        "summary": f"导入素材 {info['name']} → {info['path']}",
        "data": info,
    }


def _tool_list_project_files(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    files = git_store.list_files(ctx.work_dir)
    return {
        "ok": True,
        "summary": f"工程共 {len(files)} 个文件",
        "data": {"files": files},
    }


def _tool_read_project_file(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    rel, target = _safe_project_path(ctx.work_dir, args.get("path"))
    if not target.is_file():
        raise FileNotFoundError(f"文件不存在：{rel}")
    size = target.stat().st_size
    if size > 512 * 1024:
        raise ValueError(f"文件过大（{size} 字节），无法通过工具读取")
    data = target.read_bytes()
    if target.suffix.lower() in _BINARY_EXTENSIONS or b"\x00" in data[:4096]:
        return {
            "ok": True,
            "summary": f"{rel} 是二进制文件（{size} 字节）",
            "data": {"path": rel, "binary": True, "size_bytes": size, "content": ""},
        }
    content = data.decode("utf-8", errors="replace")
    return {
        "ok": True,
        "summary": f"读取 {rel}",
        "data": {"path": rel, "binary": False, "size_bytes": size, "content": content},
    }


def _tool_write_project_file(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    rel, target = _safe_project_path(ctx.work_dir, args.get("path"))
    content = args.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False, indent=2)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {
        "ok": True,
        "summary": f"写入 {rel}",
        "data": {"path": rel, "res_path": f"res://{rel}", "bytes": len(content.encode("utf-8"))},
    }


def _tool_patch_project_file(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    rel, target = _safe_project_path(ctx.work_dir, args.get("path"))
    old_text = args.get("old_text")
    new_text = args.get("new_text")
    if not isinstance(old_text, str) or not old_text:
        raise ValueError("old_text 不能为空")
    if new_text is None:
        new_text = ""
    if not isinstance(new_text, str):
        new_text = str(new_text)
    if not target.is_file():
        raise FileNotFoundError(f"文件不存在：{rel}")
    content = target.read_text(encoding="utf-8", errors="replace")
    count = content.count(old_text)
    if count == 0:
        raise ValueError(f"未在 {rel} 中找到要替换的文本")
    updated = content.replace(old_text, new_text)
    target.write_text(updated, encoding="utf-8")
    return {
        "ok": True,
        "summary": f"编辑 {rel}（替换 {count} 处）",
        "data": {"path": rel, "replacements": count, "bytes": len(updated.encode("utf-8"))},
    }


def _as_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        result: list[str] = []
        for item in value:
            if isinstance(item, dict):
                label = item.get("id") or item.get("name") or item.get("label")
                if label:
                    result.append(str(label))
            elif item is not None and str(item).strip():
                result.append(str(item))
        return result
    return [str(value)]


def _tool_propose_plan(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    title = str(args.get("title") or "新游戏方案").strip()[:120] or "新游戏方案"
    pitch = str(args.get("pitch") or "").strip()
    hero_raw = args.get("hero")
    if isinstance(hero_raw, (dict, list)):
        hero: Any = hero_raw
    else:
        hero = str(hero_raw or "").strip()
    kit = _as_string_list(args.get("kit"))
    flavors = _as_string_list(args.get("flavors"))
    try:
        estimated_credits = max(0, int(float(args.get("estimated_credits") or 0)))
    except (TypeError, ValueError):
        estimated_credits = 0
    settings = config.get_settings(ctx.data_dir, redact=True)
    provider_3d = str(settings.get("gen3d_provider") or "meshy")
    provider_3d_label = str(
        settings.get("gen3d_provider_label")
        or config.PROVIDER_3D_LABELS.get(provider_3d, provider_3d)
    )
    if provider_3d in ("hunyuan3d", "custom"):
        estimated_credits = 0
    requires_approval = not bool(settings.get("auto_approve_plan", False))
    card = {
        "title": title,
        "pitch": pitch,
        "hero": hero,
        "kit": kit,
        "flavors": flavors,
        "estimated_credits": estimated_credits,
        "provider_3d": provider_3d,
        "provider_3d_label": provider_3d_label,
        "requires_approval": requires_approval,
    }
    if requires_approval:
        # Register the pending approval before announcing the card so an immediate
        # /approve call triggered by the SSE event can never race the pause.
        ctx.set_pending_approval(card)
    ctx.emit({"type": "pitch_card", **card})
    if not requires_approval:
        ctx.plan_approved = True
        return {
            "ok": True,
            "summary": "方案已生成并自动确认",
            "data": {"approved": True, "auto_approved": True, **card},
        }
    try:
        decision = ctx.wait_for_approval(card)
    finally:
        ctx.set_pending_approval(None)
    if decision.get("cancelled"):
        return {
            "ok": False,
            "summary": "任务已停止",
            "data": {"approved": False, "cancelled": True, **card},
        }
    approved = bool(decision.get("approved"))
    feedback = str(decision.get("feedback") or "").strip()
    selected_flavor = str(decision.get("selected_flavor") or "")
    data = {
        "approved": approved,
        "feedback": feedback,
        "selected_flavor": selected_flavor,
        **card,
    }
    if approved:
        ctx.plan_approved = True
        summary = "方案已确认" + (f"（方向：{selected_flavor}）" if selected_flavor else "")
        return {"ok": True, "summary": summary, "data": data}
    if feedback:
        data["action"] = "revise"
        data["message"] = (
            "用户希望按反馈修改方案，请调整构想并重新调用 propose_plan 提交修订版卡片"
        )
        data["cancelled"] = False
        return {"ok": True, "summary": f"用户希望按反馈修改方案：{feedback}", "data": data}
    data["action"] = "cancel"
    data["cancelled"] = True
    data["message"] = "用户未确认方案且没有提供修改意见，已取消本次方案"
    return {"ok": True, "summary": "用户未确认方案，已取消", "data": data}


def _tool_generate_3d_asset(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    settings = config.get_settings(ctx.data_dir, redact=True)
    if not settings.get("auto_approve_plan", False) and not ctx.plan_approved:
        raise ValueError("请先调用 propose_plan 让用户确认方案，再生成 3D 模型")
    raw = str(args.get("prompt_or_image") or args.get("prompt") or "").strip()
    asset_name = str(args.get("asset_name") or "custom_model").strip() or "custom_model"
    # Resolve "ref" / reference shorthand to the user's attached reference image if present.
    if raw in ("ref", "reference", "@ref", "ref.png", "reference.png") and ctx.reference_image:
        raw = ctx.reference_image
    result = providers_3d.generate_3d(
        ctx.data_dir,
        ctx.project_id,
        raw or asset_name,
        asset_name,
        media_dir=ctx.media_dir,
    )
    provider = str(result.get("provider") or "meshy")
    provider_label = str(result.get("provider_label") or provider)
    item = assets.save_vault_asset(
        ctx.data_dir,
        name=asset_name,
        glb_bytes=result["glb_bytes"],
        category="character",
        theme="custom",
        description=f"{provider_label} 生成模型：{(raw or asset_name)[:200]}",
        source=provider,
    )
    imported = assets.import_asset_to_project(
        ctx.data_dir, item["id"], ctx.work_dir, dest_name=asset_name
    )
    credits = int(result.get("credits") or 0)
    ctx.add_cost(meshy_credits=credits)
    data: dict[str, Any] = {
        "asset": item,
        "imported": imported,
        "credits_consumed": credits,
        "provider": provider,
        "provider_label": provider_label,
        "task_id": result.get("task_id"),
        "mock": bool(result.get("mock")),
    }
    if result.get("prompt_info"):
        data["prompt_info"] = result["prompt_info"]
    return {
        "ok": True,
        "summary": f"生成并导入 3D 模型 {asset_name}（{provider_label}，{credits} 点）",
        "data": data,
    }


def _tool_build_and_verify(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    export_web = args.get("export_web", True)
    if isinstance(export_web, str):
        export_web = export_web.strip().lower() not in ("false", "0", "no", "")
    export_web = bool(export_web)
    versions = git_store.list_versions(ctx.work_dir)
    next_n = (versions[0]["n"] if versions else 0) + 1
    label = (ctx.turn_label or "Agent 构建更新").strip()[:80] or "Agent 构建更新"
    commit = git_store.commit_turn(ctx.work_dir, f"v{next_n}: {label}")
    version = git_store.head_short_sha(ctx.work_dir) or "v1"
    preview_dir = ctx.data_dir / "previews" / ctx.project_id / version
    screenshot_path = ctx.media_dir / "screenshot.png"
    result = godot_builder.build_project(
        ctx.work_dir, preview_dir, screenshot_path, export_web=export_web
    )
    preview_url = (
        f"{ctx.preview_base}/{ctx.project_id}/{version}/index.html" if result["web_ready"] else None
    )
    screenshot_url = (
        f"/api/projects/{ctx.project_id}/media/screenshot.png?v={version}"
        if result.get("screenshot_path")
        else None
    )
    build_payload: dict[str, Any] = {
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
    ctx.record_build(build_payload, commit)
    ctx.emit(
        {
            "type": "build_update",
            "ok": result["ok"],
            "web_ready": result["web_ready"],
            "preview_url": preview_url,
            "screenshot_url": screenshot_url,
            "errors": result["errors"],
            "version": version,
        }
    )
    if result["ok"]:
        summary = "构建成功，Web 预览与截图已更新"
    else:
        detail = "；".join(result["errors"][:2]) or "未知错误"
        summary = f"构建失败：{detail}"
    return {
        "ok": bool(result["ok"]),
        "summary": summary,
        "data": {**build_payload, "commit": commit},
    }


_HANDLERS: dict[str, Callable[[dict[str, Any], ToolContext], dict[str, Any]]] = {
    "load_skill": _tool_load_skill,
    "search_assets": _tool_search_assets,
    "import_asset": _tool_import_asset,
    "list_project_files": _tool_list_project_files,
    "read_project_file": _tool_read_project_file,
    "write_project_file": _tool_write_project_file,
    "patch_project_file": _tool_patch_project_file,
    "propose_plan": _tool_propose_plan,
    "generate_3d_asset": _tool_generate_3d_asset,
    "generate_3d_meshy": _tool_generate_3d_asset,
    "build_and_verify": _tool_build_and_verify,
}


def execute_tool(name: str, args: dict[str, Any] | None, ctx: ToolContext) -> dict[str, Any]:
    """Execute one tool, converting all failures into ``{ok: False, summary, data}``."""
    handler = _HANDLERS.get(name)
    if handler is None:
        return {
            "ok": False,
            "summary": f"未知工具：{name}",
            "data": {"error": f"未知工具：{name}"},
        }
    if ctx.is_cancelled() and name != "propose_plan":
        return {"ok": False, "summary": "任务已取消", "data": {"cancelled": True}}
    payload = args if isinstance(args, dict) else {}
    try:
        return handler(payload, ctx)
    except (ValueError, FileNotFoundError, RuntimeError, OSError, KeyError, TypeError) as exc:
        message = str(exc) or exc.__class__.__name__
        return {"ok": False, "summary": message, "data": {"error": message}}
    except Exception as exc:  # noqa: BLE001 - tool failures must never crash the run
        message = f"工具执行异常：{exc}"
        return {"ok": False, "summary": message, "data": {"error": message}}
