"""Tool-use agent loop with SSE event streaming, approval gating and cancellation."""

from __future__ import annotations

import base64
import json
import logging
import queue
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import assets, config, skills
from .llm import LLMClient, estimate_usd
from .tools import ToolContext, execute_tool, tool_label, tool_specs

_LOG = logging.getLogger("meshloom.agent")

_MOCK_QA_PREFIX = "以下是最新构建的截图与验证结果"
_MAX_HISTORY = 60
_MAX_TURNS = 24
_MAX_FIX_ROUNDS = 3
_DEFAULT_GODOT_NAMES = {
    "3d game",
    "meshloom project",
    "meshloom",
    "new game project",
    "未命名项目",
    "新游戏方案",
}
_GODOT_CONFIG_NAME_RE = re.compile(r'^\s*config/name\s*=\s*"([^"\r\n]+)"', re.MULTILINE)


def _extract_godot_project_name(work_dir: Path) -> str | None:
    """Return non-default config/name from project.godot, or None."""
    godot_file = work_dir / "project.godot"
    if not godot_file.is_file():
        return None
    try:
        text = godot_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = _GODOT_CONFIG_NAME_RE.search(text)
    if not match:
        return None
    clean = " ".join(match.group(1).split()).strip()[:80]
    if not clean or clean.lower() in _DEFAULT_GODOT_NAMES:
        return None
    return clean


def _sync_project_title(
    store: Any,
    pid: str,
    candidate: str,
    *,
    force: bool = False,
) -> str | None:
    """Persist a formal game title onto the project record (truncated to 80 chars)."""
    clean = " ".join(str(candidate or "").split()).strip()[:80]
    if not clean or clean.lower() in _DEFAULT_GODOT_NAMES:
        return None
    try:
        record = store.get_record(pid)
    except Exception:
        return None
    if not force and record.get("title_synced"):
        return None
    if record.get("title") == clean and record.get("title_synced"):
        return clean
    store.update_fields(pid, title=clean, title_synced=True)
    return clean


class AgentBusyError(RuntimeError):
    """Raised when a project already has an active agent run."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class _RunState:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id
        self.cancel = threading.Event()
        self.approval_event = threading.Event()
        self.approval_decision: dict[str, Any] | None = None
        self.pending_approval: dict[str, Any] | None = None
        self.waiting_approval = False
        self.thread: threading.Thread | None = None
        self.done = threading.Event()


class _Channels:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.seq = 0
        self.buffer: deque[tuple[int, dict[str, Any]]] = deque(maxlen=800)
        self.subscribers: set[queue.Queue[tuple[int, dict[str, Any]]]] = set()

    def publish(self, event: dict[str, Any]) -> int:
        with self.lock:
            self.seq += 1
            entry = (self.seq, event)
            self.buffer.append(entry)
            for sub in list(self.subscribers):
                try:
                    sub.put_nowait(entry)
                except queue.Full:
                    pass
            return self.seq

    def subscribe(self) -> queue.Queue[tuple[int, dict[str, Any]]]:
        sub: queue.Queue[tuple[int, dict[str, Any]]] = queue.Queue()
        with self.lock:
            self.subscribers.add(sub)
        return sub

    def unsubscribe(self, sub: queue.Queue[tuple[int, dict[str, Any]]]) -> None:
        with self.lock:
            self.subscribers.discard(sub)

    def snapshot(self, last_id: int | None = None) -> list[tuple[int, dict[str, Any]]]:
        with self.lock:
            entries = list(self.buffer)
        if last_id is None:
            return entries
        return [(seq, event) for seq, event in entries if seq > last_id]

    def clear_buffer(self) -> None:
        with self.lock:
            self.buffer.clear()


def _split_deltas(text: str, size: int = 24) -> list[str]:
    if not text:
        return []
    return [text[i : i + size] for i in range(0, len(text), size)]


def _compact_history_for_llm(
    messages: list[dict[str, Any]], *, keep_recent: int = 8, max_old_tool_chars: int = 1800
) -> list[dict[str, Any]]:
    """Trim bulky older tool outputs and old write_project_file payloads so LLM context stays lean."""
    total = len(messages)
    cutoff = max(0, total - keep_recent)
    compacted: list[dict[str, Any]] = []
    for idx, message in enumerate(messages):
        if idx < cutoff and message.get("role") == "tool":
            content = str(message.get("content") or "")
            if len(content) > max_old_tool_chars:
                trimmed = (
                    content[:max_old_tool_chars]
                    + f"\n... [trimmed {len(content) - max_old_tool_chars} chars of older tool output] ..."
                )
                compacted.append({**message, "content": trimmed})
                continue
        if idx < cutoff and message.get("role") == "assistant" and (message.get("tool_calls") or message.get("reasoning_content")):
            new_msg = {k: v for k, v in message.items() if k != "reasoning_content"}
            changed = "reasoning_content" in message
            if message.get("tool_calls"):
                new_calls = []
                for call in message["tool_calls"]:
                    if isinstance(call, dict) and call.get("name") == "write_project_file":
                        args = call.get("arguments")
                        if isinstance(args, dict) and isinstance(args.get("content"), str) and len(args["content"]) > 1200:
                            new_args = {**args, "content": f"[written {len(args['content'])} bytes to {args.get('path')}]"}
                            new_calls.append({**call, "arguments": new_args})
                            changed = True
                            continue
                    new_calls.append(call)
                new_msg["tool_calls"] = new_calls
            if changed:
                compacted.append(new_msg)
                continue
        compacted.append(message)
    return compacted


def _compact_tool_data(name: str, data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    if name == "build_and_verify":
        keys = (
            "ok",
            "imported",
            "started",
            "web_ready",
            "errors",
            "version",
            "preview_url",
            "screenshot_url",
            "duration_ms",
        )
        return {key: data.get(key) for key in keys if key in data}
    if name == "import_asset":
        keys = ("asset_id", "name", "path", "dimensions", "animations", "usage")
        return {key: data.get(key) for key in keys if key in data}
    if name in ("generate_3d_asset", "generate_3d_meshy"):
        keys = ("credits_consumed", "task_id", "provider", "provider_label", "mock", "imported")
        return {key: data.get(key) for key in keys if key in data}
    if name == "propose_plan":
        keys = ("approved", "cancelled", "action", "feedback", "title", "selected_flavor")
        return {key: data.get(key) for key in keys if key in data}
    if name == "read_project_file":
        return {"path": data.get("path")}
    if name == "write_project_file" or name == "patch_project_file":
        keys = ("path", "bytes", "replacements")
        return {key: data.get(key) for key in keys if key in data}
    if name == "list_project_files":
        files = data.get("files")
        return {"count": len(files) if isinstance(files, list) else 0}
    if name == "search_assets":
        items = data.get("assets")
        return {
            "total": data.get("total", 0),
            "ids": [item.get("id") for item in items if isinstance(item, dict)][:16]
            if isinstance(items, list)
            else [],
        }
    return {}


def _resolve_history_images(
    messages: list[dict[str, Any]], media_dir: Path
) -> list[dict[str, Any]]:
    resolved: list[dict[str, Any]] = []
    media_root = media_dir.resolve()
    for message in messages:
        item = dict(message)
        images = message.get("images")
        if images:
            converted: list[Any] = []
            for ref in images:
                if isinstance(ref, dict) and ref.get("media"):
                    try:
                        path = (media_root / str(ref["media"])).resolve()
                    except OSError:
                        continue
                    if media_root in path.parents and path.is_file():
                        mime = (
                            "image/jpeg"
                            if path.suffix.lower() in (".jpg", ".jpeg")
                            else "image/png"
                        )
                        converted.append(
                            {
                                "media_type": mime,
                                "data": base64.b64encode(path.read_bytes()).decode("ascii"),
                            }
                        )
                else:
                    converted.append(ref)
            item["images"] = converted
        resolved.append(item)
    return resolved


def _repair_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    repaired: list[dict[str, Any]] = []
    index = 0
    while index < len(history):
        message = history[index]
        repaired.append(message)
        if message.get("role") == "assistant" and message.get("tool_calls"):
            expected = [str(call.get("id") or "") for call in message["tool_calls"]]
            found: set[str] = set()
            cursor = index + 1
            while cursor < len(history) and history[cursor].get("role") == "tool":
                tool_message = history[cursor]
                repaired.append(tool_message)
                found.add(str(tool_message.get("tool_call_id") or ""))
                cursor += 1
            for call_id in expected:
                if call_id and call_id not in found:
                    repaired.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "name": "",
                            "content": json.dumps(
                                {"ok": False, "summary": "工具调用被中断", "data": {}},
                                ensure_ascii=False,
                            ),
                            "is_error": True,
                        }
                    )
            index = cursor
            continue
        index += 1
    return repaired


def _trim_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(history) <= _MAX_HISTORY:
        return history
    start = len(history) - _MAX_HISTORY
    for index in range(start, len(history)):
        message = history[index]
        if message.get("role") == "user" and not str(message.get("content") or "").startswith(
            _MOCK_QA_PREFIX
        ):
            return history[index:]
    return history[-40:]


class AgentRunner:
    """Per-project agent runtime: active run, SSE channels, approval and history."""

    def __init__(self, data_dir: Path, store: Any, preview_base: str) -> None:
        self.data_dir = Path(data_dir)
        self.store = store
        self.preview_base = preview_base
        self._lock = threading.RLock()
        self._runs: dict[str, _RunState] = {}
        self._channels: dict[str, _Channels] = {}

    # ---- channels -------------------------------------------------------
    def _channel(self, pid: str) -> _Channels:
        with self._lock:
            channel = self._channels.get(pid)
            if channel is None:
                channel = _Channels()
                self._channels[pid] = channel
            return channel

    def publish(self, pid: str, event: dict[str, Any]) -> None:
        payload = dict(event)
        run = self._runs.get(pid)
        if run is not None and "run_id" not in payload:
            payload["run_id"] = run.run_id
        self._channel(pid).publish(payload)

    def subscribe(self, pid: str) -> queue.Queue[tuple[int, dict[str, Any]]]:
        return self._channel(pid).subscribe()

    def unsubscribe(self, pid: str, sub: queue.Queue[tuple[int, dict[str, Any]]]) -> None:
        self._channel(pid).unsubscribe(sub)

    def replay(
        self, pid: str, last_event_id: int | None
    ) -> list[tuple[int, dict[str, Any]]]:
        if last_event_id is None:
            run = self.active_run(pid)
            if run is None or run.done.is_set():
                return []
        return self._channel(pid).snapshot(last_event_id)

    # ---- runtime state --------------------------------------------------
    def active_run(self, pid: str) -> _RunState | None:
        with self._lock:
            return self._runs.get(pid)

    def is_running(self, pid: str) -> bool:
        run = self.active_run(pid)
        return bool(run is not None and not run.done.is_set() and not run.cancel.is_set())

    def runtime_state(self, pid: str) -> dict[str, Any]:
        run = self.active_run(pid)
        if run is None or run.done.is_set():
            return {"running": False, "pending_approval": None, "status": None}
        running = not run.cancel.is_set()
        pending = run.pending_approval if running else None
        if not running:
            status = "idle"
        elif pending is not None:
            status = "awaiting_approval"
        else:
            status = "running"
        return {"running": running, "pending_approval": pending, "status": status}

    # ---- chat / approval / stop ----------------------------------------
    def start_run(
        self,
        pid: str,
        message: str,
        image_b64: str | None = None,
        asset_ids: list[str] | None = None,
    ) -> str:
        record = self.store.get_record(pid)
        with self._lock:
            existing = self._runs.get(pid)
            if existing is not None and not existing.done.is_set():
                raise AgentBusyError("当前有任务正在运行，请先等待完成或点击停止")
            run_id = uuid.uuid4().hex
            run = _RunState(run_id)
            self._runs[pid] = run
        channel = self._channel(pid)
        channel.clear_buffer()

        clean_message = str(message or "").strip()
        image_filename: str | None = None
        if image_b64:
            image_filename = self.store.save_chat_image(pid, image_b64)
            if not clean_message:
                clean_message = "请参考这张图片。"
        asset_ids = [str(aid) for aid in (asset_ids or []) if str(aid).strip()]
        if not clean_message and not image_filename and not asset_ids:
            with self._lock:
                self._runs.pop(pid, None)
            raise ValueError("消息不能为空")

        messages = list(record.get("messages") or [])
        image_urls = (
            [f"/api/projects/{pid}/media/{image_filename}"] if image_filename else []
        )
        prompt_message_id = record.get("prompt_message_id")
        dedupe = bool(
            prompt_message_id
            and messages
            and messages[-1].get("id") == prompt_message_id
            and messages[-1].get("role") == "user"
            and str(messages[-1].get("content") or "") == clean_message
            and not image_filename
        )
        if dedupe and asset_ids:
            updated = dict(messages[-1])
            updated["assets"] = asset_ids
            messages[-1] = updated
            self.store.update_fields(pid, messages=messages)
        if not dedupe:
            user_message = {
                "id": uuid.uuid4().hex,
                "role": "user",
                "content": clean_message,
                "created_at": _now_iso(),
                "images": image_urls,
                "assets": asset_ids,
            }
            self.store.append_message(pid, user_message)
        if prompt_message_id:
            self.store.update_fields(pid, prompt_message_id=None)

        asset_context = ""
        if asset_ids:
            parts: list[str] = []
            for asset_id in asset_ids:
                try:
                    item = assets.get_asset(self.data_dir, asset_id)
                    parts.append(f"{asset_id}（{item.get('zh_name') or item.get('name')}）")
                except (FileNotFoundError, ValueError):
                    parts.append(asset_id)
            asset_context = "\n\n[用户引用了素材，可按需调用 import_asset 导入: " + "、".join(parts) + "]"

        history = self.store.load_history(pid)
        user_history: dict[str, Any] = {
            "role": "user",
            "content": (clean_message or "请参考这张图片。") + asset_context,
        }
        if image_filename:
            user_history["images"] = [{"media": image_filename}]
        history.append(user_history)
        self.store.save_history(pid, history)

        if image_filename:
            self.store.update_fields(pid, reference_image=image_filename)

        self.publish(pid, {"type": "run_start", "run_id": run_id})
        thread = threading.Thread(
            target=self._run,
            args=(pid, run),
            name=f"agent-{pid[:8]}",
            daemon=True,
        )
        run.thread = thread
        thread.start()
        return run_id

    def approve(
        self,
        pid: str,
        approved: bool,
        feedback: str = "",
        selected_flavor: str = "",
    ) -> dict[str, Any]:
        feedback_text = str(feedback or "").strip()
        with self._lock:
            run = self._runs.get(pid)
            if run is None or run.done.is_set() or not run.waiting_approval:
                raise ValueError("当前没有待确认的方案")
            run.approval_decision = {
                "approved": bool(approved),
                "feedback": feedback_text,
                "selected_flavor": str(selected_flavor or ""),
            }
            run.pending_approval = None
            run.waiting_approval = False
        if not approved and feedback_text:
            try:
                self.store.append_message(
                    pid,
                    {
                        "id": uuid.uuid4().hex,
                        "role": "user",
                        "content": feedback_text,
                        "created_at": _now_iso(),
                        "images": [],
                        "assets": [],
                    },
                )
            except Exception:  # noqa: BLE001, S110 - best-effort persistence
                pass
        try:
            self.store.update_fields(pid, pending_approval=None)
        except Exception:  # noqa: BLE001, S110 - best-effort persistence
            pass
        with self._lock:
            run.approval_event.set()
        return {"ok": True, "approved": bool(approved)}

    def stop(self, pid: str) -> dict[str, Any]:
        cleared_pending = False
        with self._lock:
            run = self._runs.get(pid)
            if run is None or run.done.is_set():
                return {"ok": True, "stopped": False}
            run.cancel.set()
            if run.waiting_approval:
                run.approval_decision = {"approved": False, "cancelled": True}
                run.pending_approval = None
                run.waiting_approval = False
                cleared_pending = True
                run.approval_event.set()
        if cleared_pending:
            try:
                self.store.update_fields(pid, pending_approval=None)
            except Exception:  # noqa: BLE001, S110 - best-effort persistence
                pass
        return {"ok": True, "stopped": True}

    # ---- agent loop -----------------------------------------------------
    def _wait_for_approval(self, pid: str, run: _RunState) -> dict[str, Any]:
        self.publish(
            pid, {"type": "status", "stage": "awaiting_approval", "label": "等待确认"}
        )
        while not run.approval_event.wait(timeout=0.2):
            if run.cancel.is_set():
                return {"approved": False, "cancelled": True}
        decision = run.approval_decision or {"approved": False}
        run.approval_event.clear()
        self.publish(pid, {"type": "status", "stage": "thinking", "label": "思考中"})
        return decision

    def _build_system_prompt(self, pid: str, record: dict[str, Any], settings: dict[str, Any]) -> str:
        available_skills = skills.list_skills()
        if available_skills:
            skill_lines = "\n".join(
                f"- {item['name']}: {item['title']} — {item['summary']}"
                for item in available_skills
            )
        else:
            skill_lines = "- （当前技能库为空，可跳过 load_skill）"
        try:
            from . import git_store

            files = [item["path"] for item in git_store.list_files(self.store.work_dir(pid))]
            versions = git_store.list_versions(self.store.work_dir(pid))
        except (OSError, ValueError, RuntimeError, KeyError):
            files = []
            versions = []
        file_preview = ", ".join(files[:48]) if files else "（暂无文件）"
        current_version = versions[0]["short_sha"] if versions else "未初始化"
        auto_approve = bool(settings.get("auto_approve_plan", False))
        limit = settings.get("meshy_limit_credits")
        limit_text = "不限" if limit is None else f"{limit} 点"
        provider = config.gen3d_provider(settings)
        provider_label = config.PROVIDER_3D_LABELS.get(provider, provider)
        mode = config.gen3d_mode(settings)
        if provider == "hunyuan3d":
            provider_text = "腾讯混元 3D（自部署，0 积分）"
        elif provider == "custom":
            provider_text = "自定义 HTTP 3D（自部署，0 积分）"
        elif mode == "mock":
            provider_text = f"{provider_label}（模拟模式）"
        else:
            provider_text = provider_label
        reference_note = ""
        if record.get("reference_image"):
            reference_note = (
                f"\n用户为本项目提供了参考图（media/{record['reference_image']}）。"
                "如需生成自定义 3D 模型，在方案确认后调用 "
                "generate_3d_asset(prompt_or_image=\"ref.png\", asset_name=\"...\")。"
            )
        return f"""你是「Meshloom」的资深 Godot 4.4.1 3D 游戏工作室工程师，通过工具直接编辑真实工程并验证运行效果。

# 工作方式与硬性规则
1. 首次编写 Godot 场景/脚本前，先加载最核心的 1–2 份技能（如 `godot-3d-basics`）；单轮内尽量**并行**调用多个独立工具（如一次并行 `import_asset` 所需核心素材），避免逐个串行浪费轮次。
2. 优先使用 search_assets 搜索内置素材库（含 CC0 精选与主题 3D 资产），再用 import_asset 导入到 res://assets/models/；尽量少用粗糙纯几何体，让游戏画面精致统一。
3. 只有用户上传了自定义参考图或明确要求生成自定义 3D 模型时，才调用 generate_3d_asset；不要为了普通素材消耗 3D 生成点数。
4. 当 auto_approve_plan 为 false 时：若本工程尚未完成首次构建，拿到素材列表后**优先先调用 propose_plan** 生成紧凑方案卡片并等待用户确认，确认后再导入素材与编写代码；即将调用 generate_3d_asset 生成新 3D 模型前也必须先调用 propose_plan 确认。
5. 保持代码精简高效：将 `scripts/main.gd` 控制在 **240–380 行**，直接复用 `AssetKit` 的 8 个静态方法（无需读取 `asset_kit.gd`）：
   - `AssetKit.load_glb(res_path: String, target_height: float = 1.6, yaw_deg: float = 0.0) -> Node3D`（自动缩放高度并将底部对齐 y=0）
   - `AssetKit.add_box_collider(node: Node3D, shrink: float = 0.85) -> StaticBody3D`（自动合并局部 AABB 挂载实心静态盒碰撞体，彻底杜绝建筑/障碍物穿模；可穿行的拱门本体勿套整块盒，改给左右门柱加碰撞）
   - `AssetKit.animate_character(visual: Node3D, move_ratio: float, on_floor: bool, time_sec: float, vy: float = 0.0, turn_rate: float = 0.0) -> void`（驱动呼吸、步态起伏摇摆 waddle、前倾侧倾与起跳拉伸/落地挤压，尤其适配无骨骼动画的 `nailong.glb`）
   - `AssetKit.add_blob_shadow(parent: Node3D, radius: float = 0.65) -> MeshInstance3D`（在角色脚底加柔和落点投影圆）
   - `AssetKit.find_animation_player(root: Node) -> AnimationPlayer`
   - `AssetKit.play_best_anim(ap: AnimationPlayer, keywords: Array, loop: bool = true) -> String`
   - `AssetKit.make_procedural_sfx(kind: String) -> AudioStreamWAV`（支持 `"pickup"/"jump"/"hit"/"win"/"lose"/"click"/"engine"`）
   - `AssetKit.setup_stylized_environment(parent: Node3D, preset: String = "sunny") -> WorldEnvironment`
   **硬性物理与 3C 规范**：
   - 玩家与主要可移动单位**必须使用 `CharacterBody3D` + `CapsuleShape3D` + `move_and_slide()`**，严禁靠直接修改 `position += ...` 绕过碰撞；场景中所有实心建筑、柱子、墙体、树木、巨石、摊位、祭坛底座摆放后**必须调用 `AssetKit.add_box_collider(node, 0.85)`** 保证碰撞沿墙滑动不穿模；
   - 水平速度用 `move_toward` 做惯性起步加速与干脆刹车、朝向用 `lerp_angle` 平滑转身、相机用 `lerp` 阻尼跟随，并每帧调用 `AssetKit.animate_character(...)`（有骨骼动画时同步 `play_best_anim`），彻底告别刚体木头人平移。
   不要调用任何不存在的 `AssetKit` 方法，不要 `preload` 不存在的 `.tscn`，严格使用 GDScript `func` 语法。后续增量迭代优先使用 `patch_project_file` 局部修改。每次编辑或导入文件后**必须立即调用 `build_and_verify`** 提交版本与构建验证（若报错最多自动修复 3 轮；一旦 `build_and_verify` 返回 `ok=true` 且截图主体清晰可见，最多再做 1 次视觉微调即可直接回复用户结束本轮，切勿反复重建）。
6. 工程根目录 res:// 对应 work/ 目录。主场景 res://scenes/main.tscn 通过 Autoload `HarnessBridge` 自动在首帧打印以 "HARNESS_READY" 开头的标记，并可复用 `AssetKit`（scripts/asset_kit.gd）进行 GLB 归一化加载、骨骼动画播放、程序音效与环境灯光设置。
7. 目标平台是 Godot 4.4.1 GL Compatibility 渲染器 + 单线程 Web 导出（导出预设名 "Web"），不要依赖外部网络资源、原生插件或 GDScript 之外的运行时。
8. 修改文件用相对路径（如 scripts/main.gd、scenes/main.tscn），不要访问 .git 或 .godot。
9. 最终回复简洁清晰，使用用户的语言（默认中文），说明改了什么以及如何试玩。

# 当前设置
- auto_approve_plan: {str(auto_approve).lower()}
- 当前 3D 生成服务：{provider_text}
- 3D 生成点数上限: {limit_text}

# 可用技能（通过 load_skill(name) 加载）
{skill_lines}

# 当前项目
- 项目 ID: {pid}
- 标题: {record.get("title") or "未命名项目"}
- 当前版本: {current_version}
- 工程文件: {file_preview}{reference_note}
"""

    def _run(self, pid: str, run: _RunState) -> None:
        state: dict[str, Any] = {
            "status": "completed",
            "message": "完成",
            "trace": [],
            "texts": [],
            "pitch_card": None,
            "history": None,
        }
        try:
            self._run_loop(pid, run, state)
        except Exception as exc:  # noqa: BLE001 - surface any failure cleanly
            detail = str(exc) or exc.__class__.__name__
            self.publish(pid, {"type": "error", "detail": detail})
            state["status"] = "error"
            state["message"] = detail
        finally:
            self._finalize(pid, run, state)

    def _run_loop(self, pid: str, run: _RunState, state: dict[str, Any]) -> None:
        settings = config.get_settings(self.data_dir, redact=False)
        record = self.store.get_record(pid)
        work_dir = self.store.work_dir(pid)
        media_dir = self.store.media_dir(pid)
        project_dir = self.store.project_dir(pid)
        history = self.store.load_history(pid)
        state["history"] = history
        trace: list[dict[str, Any]] = state["trace"]
        texts: list[str] = state["texts"]
        turn_label = ""
        messages = record.get("messages") or []
        for item in reversed(messages):
            if item.get("role") == "user":
                turn_label = str(item.get("content") or "").strip().replace("\n", " ")[:40]
                break
        client = LLMClient(settings)

        def emit(event: dict[str, Any]) -> None:
            self.publish(pid, event)

        def add_cost(
            llm_tokens: int = 0,
            llm_usd_est: float = 0.0,
            meshy_credits: int = 0,
        ) -> dict[str, Any]:
            cost = self.store.add_cost(
                pid,
                llm_tokens=llm_tokens,
                llm_usd_est=llm_usd_est,
                meshy_credits=meshy_credits,
            )
            self.publish(
                pid,
                {
                    "type": "cost_update",
                    "llm_tokens": cost.get("llm_tokens", 0),
                    "llm_usd_est": cost.get("llm_usd_est", 0.0),
                    "meshy_credits": cost.get("meshy_credits", 0),
                },
            )
            return cost

        def get_cost() -> dict[str, Any]:
            return dict(self.store.get_record(pid).get("cost") or {})

        def set_pending(card: dict[str, Any] | None) -> None:
            with self._lock:
                if card is not None:
                    run.approval_event.clear()
                    run.approval_decision = None
                run.pending_approval = card
                run.waiting_approval = card is not None
            try:
                self.store.update_fields(pid, pending_approval=card)
            except Exception:  # noqa: BLE001, S110 - best-effort persistence
                pass

        def wait_for_approval(card: dict[str, Any]) -> dict[str, Any]:
            return self._wait_for_approval(pid, run)

        def record_build(payload: dict[str, Any], commit: dict[str, Any] | None) -> None:
            self.store.record_build(pid, payload, commit)

        ctx = ToolContext(
            data_dir=self.data_dir,
            project_id=pid,
            project_dir=project_dir,
            work_dir=work_dir,
            media_dir=media_dir,
            preview_base=self.preview_base,
            emit=emit,
            wait_for_approval=wait_for_approval,
            is_cancelled=run.cancel.is_set,
            add_cost=add_cost,
            set_pending_approval=set_pending,
            get_cost=get_cost,
            record_build=record_build,
            turn_label=turn_label,
            reference_image=record.get("reference_image"),
            plan_approved=bool(settings.get("auto_approve_plan", False)),
        )
        system_prompt = self._build_system_prompt(pid, record, settings)
        consecutive_build_failures = 0
        successful_builds_this_turn = 0
        did_edit_or_import = False
        did_build = False
        continuation_nudges = 0
        turns = 0

        while True:
            if run.cancel.is_set():
                state["status"] = "stopped"
                state["message"] = "已停止生成"
                break
            turns += 1
            if turns > _MAX_TURNS:
                detail = "Agent 达到最大轮次上限，已停止"
                self.publish(pid, {"type": "error", "detail": detail})
                state["status"] = "error"
                state["message"] = detail
                break
            self.publish(pid, {"type": "status", "stage": "thinking", "label": "思考中"})
            request_messages = [
                {"role": "system", "content": system_prompt},
                *_resolve_history_images(_compact_history_for_llm(history), media_dir),
            ]
            try:
                response = client.chat(request_messages, tools=tool_specs())
            except Exception as exc:  # noqa: BLE001
                detail = str(exc) or exc.__class__.__name__
                _LOG.warning("LLM call failed for project %s (turn %d): %s", pid, turns, detail)
                self.publish(pid, {"type": "error", "detail": detail})
                state["status"] = "error"
                state["message"] = detail
                break
            if run.cancel.is_set():
                state["status"] = "stopped"
                state["message"] = "已停止生成"
                break

            usage = response.get("usage") if isinstance(response.get("usage"), dict) else {}
            total_tokens = int(usage.get("total_tokens") or 0)
            usd = estimate_usd(usage, str(settings.get("llm_model") or ""))
            if total_tokens or usd:
                add_cost(llm_tokens=total_tokens, llm_usd_est=usd)

            text = str(response.get("text") or "")
            tool_calls = response.get("tool_calls") or []
            stop_reason = str(response.get("stop_reason") or "").lower()
            if text:
                texts.append(text)
                for chunk in _split_deltas(text):
                    self.publish(pid, {"type": "assistant_delta", "text": chunk})

            if not tool_calls:
                should_nudge = (
                    client.protocol != "mock"
                    and continuation_nudges < 2
                    and (stop_reason == "length" or (did_edit_or_import and not did_build))
                )
                if should_nudge:
                    continuation_nudges += 1
                    history.append({"role": "assistant", "content": text})
                    history.append(
                        {
                            "role": "user",
                            "content": (
                                "刚才的回复尚未完成文件写入与 build_and_verify（可能因输出过长被截断）。"
                                "请立刻精简代码结构（将 scripts/main.gd 控制在 250–380 行内），直接调用 "
                                "write_project_file 或 patch_project_file 完成修改，随后务必调用 build_and_verify。"
                            ),
                        }
                    )
                    continue
                history.append({"role": "assistant", "content": text})
                state["status"] = "completed"
                state["message"] = text[:300] or "完成"
                break

            normalized_calls: list[dict[str, Any]] = []
            for index, call in enumerate(tool_calls):
                if not isinstance(call, dict):
                    continue
                name = str(call.get("name") or "")
                if not name:
                    continue
                raw_args = call.get("arguments")
                if isinstance(raw_args, str):
                    try:
                        raw_args = json.loads(raw_args)
                    except ValueError:
                        raw_args = {"_raw_arguments": raw_args}
                if not isinstance(raw_args, dict):
                    raw_args = {}
                normalized_calls.append(
                    {
                        "id": str(call.get("id") or f"call_{turns}_{index + 1}"),
                        "name": name,
                        "arguments": raw_args,
                    }
                )
            assistant_entry: dict[str, Any] = {
                "role": "assistant",
                "content": text,
                "tool_calls": normalized_calls,
            }
            if response.get("reasoning_content"):
                assistant_entry["reasoning_content"] = str(response["reasoning_content"])
            history.append(assistant_entry)
            stop_after_tools = False
            for call in normalized_calls:
                if run.cancel.is_set():
                    stop_after_tools = True
                    break
                name = call["name"]
                args = call["arguments"]
                label = tool_label(name, args)
                self.publish(
                    pid,
                    {
                        "type": "tool_start",
                        "id": call["id"],
                        "name": name,
                        "args": args,
                        "label": label,
                    },
                )
                if name in ("import_asset", "write_project_file", "patch_project_file", "generate_3d_asset", "generate_3d_meshy"):
                    did_edit_or_import = True
                if name == "build_and_verify":
                    did_build = True
                    self.publish(
                        pid, {"type": "status", "stage": "building", "label": "构建并验证"}
                    )
                started_at = time.monotonic()
                result = execute_tool(name, args, ctx)
                duration_ms = int((time.monotonic() - started_at) * 1000)
                ok = bool(result.get("ok"))
                summary = str(result.get("summary") or "")
                data = result.get("data") if isinstance(result.get("data"), dict) else {}
                tool_payload = {"ok": ok, "summary": summary, "data": data}
                history.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "name": name,
                        "content": json.dumps(tool_payload, ensure_ascii=False, default=str),
                        "is_error": not ok,
                    }
                )
                compact = _compact_tool_data(name, data)
                trace_item: dict[str, Any] = {
                    "id": call["id"],
                    "name": name,
                    "args": args,
                    "label": label,
                    "ok": ok,
                    "summary": summary,
                    "duration_ms": duration_ms,
                }
                if compact:
                    trace_item["data"] = compact
                trace.append(trace_item)
                end_event: dict[str, Any] = {
                    "type": "tool_end",
                    "id": call["id"],
                    "name": name,
                    "ok": ok,
                    "summary": summary,
                    "duration_ms": duration_ms,
                }
                if compact:
                    end_event["data"] = compact
                self.publish(pid, end_event)

                if name == "propose_plan" and data.get("title"):
                    _sync_project_title(self.store, pid, str(data.get("title")), force=False)
                    state["pitch_card"] = {
                        "title": data.get("title"),
                        "pitch": data.get("pitch"),
                        "hero": data.get("hero"),
                        "kit": data.get("kit"),
                        "flavors": data.get("flavors"),
                        "estimated_credits": data.get("estimated_credits"),
                        "provider_3d": data.get("provider_3d"),
                        "provider_3d_label": data.get("provider_3d_label"),
                        "requires_approval": data.get("requires_approval"),
                        "approved": data.get("approved"),
                        "selected_flavor": data.get("selected_flavor"),
                    }
                if (
                    ok
                    and name in ("write_project_file", "patch_project_file")
                    and str(args.get("path") or "").strip() == "project.godot"
                ):
                    godot_name = _extract_godot_project_name(self.store.work_dir(pid))
                    if godot_name:
                        _sync_project_title(self.store, pid, godot_name, force=False)
                if data.get("cancelled") or run.cancel.is_set():
                    if data.get("cancelled") and not run.cancel.is_set():
                        state["status"] = "completed"
                        state["message"] = "已取消方案"
                        texts.append(
                            "好的，已取消这个方案。你可以告诉我新的方向或风格，我再重新规划。"
                        )
                    stop_after_tools = True
                    break
                if name == "build_and_verify":
                    if ok:
                        consecutive_build_failures = 0
                        successful_builds_this_turn += 1
                    else:
                        consecutive_build_failures += 1
                        if consecutive_build_failures > _MAX_FIX_ROUNDS:
                            detail = (
                                f"连续 {consecutive_build_failures} 次构建验证失败，"
                                f"已停止自动修复：{summary}"
                            )
                            self.publish(pid, {"type": "error", "detail": detail})
                            state["status"] = "error"
                            state["message"] = detail
                            stop_after_tools = True
                            break
                    shot_path = data.get("screenshot_path")
                    if shot_path and Path(shot_path).is_file():
                        history = [
                            msg
                            for msg in history
                            if not (
                                msg.get("role") == "user"
                                and str(msg.get("content") or "").startswith(_MOCK_QA_PREFIX)
                            )
                        ]
                        state["history"] = history
                        qa_summary = {
                            key: data.get(key)
                            for key in (
                                "ok",
                                "imported",
                                "started",
                                "web_ready",
                                "errors",
                                "version",
                                "preview_url",
                            )
                        }
                        finish_hint = (
                            "\n本轮已完成视觉自检与微调且构建零报错，请直接向用户简洁总结本轮改动与试玩方式，不要再继续调用工具重建。"
                            if (ok and successful_builds_this_turn >= 2)
                            else ""
                        )
                        history.append(
                            {
                                "role": "user",
                                "content": f"{_MOCK_QA_PREFIX}\n构建结果："
                                + json.dumps(qa_summary, ensure_ascii=False)
                                + finish_hint,
                                "images": [{"media": Path(shot_path).name}],
                            }
                        )
            if stop_after_tools:
                if run.cancel.is_set():
                    state["status"] = "stopped"
                    state["message"] = "已停止生成"
                break

    def _finalize(self, pid: str, run: _RunState, state: dict[str, Any]) -> None:
        status = str(state.get("status") or "completed")
        message = str(state.get("message") or "完成")
        trace = state.get("trace") or []
        texts = state.get("texts") or []
        content = "\n\n".join(part for part in texts if part).strip()
        if not content:
            if status == "error":
                content = f"任务出错：{message}"
            elif status == "stopped":
                content = "已停止生成。"
            else:
                content = "完成。"
        assistant_message: dict[str, Any] = {
            "id": uuid.uuid4().hex,
            "role": "assistant",
            "content": content,
            "created_at": _now_iso(),
            "run_id": run.run_id,
            "tool_calls": trace,
            "status": status,
        }
        if state.get("pitch_card"):
            assistant_message["pitch_card"] = state["pitch_card"]
        try:
            self.store.append_message(pid, assistant_message)
        except Exception:  # noqa: BLE001, S110 - best-effort persistence
            pass
        history = state.get("history")
        if isinstance(history, list):
            try:
                repaired = _trim_history(_repair_history(history))
                self.store.save_history(pid, repaired)
            except Exception:  # noqa: BLE001, S110 - best-effort persistence
                pass
        persisted_status = "error" if status == "error" else ("ready" if status == "completed" else "idle")
        try:
            self.store.update_fields(pid, status=persisted_status, pending_approval=None)
        except Exception:  # noqa: BLE001, S110 - best-effort persistence
            pass
        with self._lock:
            run.pending_approval = None
            run.waiting_approval = False
            run.done.set()
        self.publish(
            pid,
            {
                "type": "run_done",
                "status": status,
                "message": message[:500],
            },
        )
