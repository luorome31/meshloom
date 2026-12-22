"""Provider, budget, ledger and recovery services for the local game harness.

Only stdlib, ``requests`` and Pillow are used here.  All persistent state lives
inside the caller supplied private ``root`` directory (SQLite + generated asset
cache).  Secrets are never returned by the public settings functions.

Public functions raise ``ValueError`` with human readable Chinese details when
an operation is blocked or fails.  ``Pending`` is a ``ValueError`` subclass used
for asynchronous provider tasks that are still being processed.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import re
import sqlite3
import tempfile
import textwrap
import threading
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from PIL import Image


class Pending(ValueError):
    """Raised when a paid remote task is still processing and can be polled."""


# ---------------------------------------------------------------------------
# Constants and defaults
# ---------------------------------------------------------------------------

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_MODELS_URL = "https://api.openai.com/v1/models"
MESHY_TASKS_URL = "https://api.meshy.ai/openapi/v2/tasks"
MESHY_CREATE_URL = "https://api.meshy.ai/openapi/v2/image-to-3d"

# Conservative token ceilings used to build request upper bounds.
VISION_INPUT_TOKENS = 8000
VISION_OUTPUT_TOKENS = 1500
PLAN_INPUT_TOKENS = 16000
PLAN_OUTPUT_TOKENS = 4000
CODE_INPUT_TOKENS = 16000
CODE_OUTPUT_TOKENS = 4000

ACTIVE_STATUSES = ("pending", "unknown")

DEFAULT_SETTINGS: dict[str, Any] = {
    "mode": "offline",
    "openai_key": "",
    "meshy_key": "",
    "vision_model": "gpt-4o",
    "plan_model": "gpt-4o",
    "code_model": "gpt-4o",
    "allow_plan": False,
    "allow_code": False,
    "allow_meshy": False,
    "openai_limit": None,
    "meshy_limit": None,
    "meshy_price": 30.0,
    "input_price": 2.5,
    "output_price": 10.0,
}

PLAN_KEYS = (
    "title",
    "subject",
    "features",
    "color",
    "role",
    "actions",
    "core_action",
    "mechanic",
    "camera",
    "world",
    "controls",
    "goal",
    "rules",
    "success",
    "failure",
    "restart",
    "speed",
    "duration",
    "count",
    "checks",
    "reductions",
)

ROLES = ("player", "item", "vehicle", "enemy")
MECHANICS = ("collect", "unlock", "race", "avoid")
CAMERAS = ("follow", "top")

ROLE_DEFAULT_MECHANIC = {
    "item": "unlock",
    "enemy": "avoid",
    "vehicle": "race",
    "player": "collect",
}

_DB_LOCK = threading.RLock()
_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY: set[str] = set()
_MISSING = object()


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _fmt(value: Any) -> str:
    try:
        return f"{round(float(value), 6):g}"
    except Exception:
        return str(value)


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _validate_pid(pid: Any) -> str:
    if not isinstance(pid, str) or not pid.strip():
        raise ValueError("项目标识 pid 无效，必须是非空字符串")
    return pid


def _validate_op(op: Any) -> str:
    if not isinstance(op, str) or not op.strip():
        raise ValueError("操作标识 op 无效，必须是非空字符串")
    return op


def _unit(service: str) -> str:
    return "USD" if service == "openai" else "credits"


def _service_label(service: str) -> str:
    return "OpenAI 模型服务" if service == "openai" else "Meshy 3D 服务"


# ---------------------------------------------------------------------------
# SQLite plumbing
# ---------------------------------------------------------------------------


def _db_path(root: Path) -> Path:
    return Path(root) / "services.sqlite3"


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS settings ( k TEXT PRIMARY KEY, v TEXT NOT NULL)")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS budgets ("
            " pid TEXT NOT NULL, service TEXT NOT NULL, limit_value REAL,"
            " PRIMARY KEY (pid, service))"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS ledger ("
            " pid TEXT NOT NULL, op TEXT NOT NULL, service TEXT NOT NULL,"
            " status TEXT NOT NULL, amount REAL NOT NULL DEFAULT 0,"
            " reserved REAL NOT NULL DEFAULT 0, task_id TEXT,"
            " extra TEXT NOT NULL DEFAULT '{}', created TEXT NOT NULL,"
            " updated TEXT NOT NULL, PRIMARY KEY (pid, op))"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS results ("
            " pid TEXT NOT NULL, op TEXT NOT NULL, data TEXT NOT NULL,"
            " created TEXT NOT NULL, PRIMARY KEY (pid, op))"
        )
        conn.execute("COMMIT")
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def _connect(root: Path) -> sqlite3.Connection:
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root_path, 0o700)
    except OSError:
        pass
    db_file = _db_path(root_path)
    conn = sqlite3.connect(str(db_file), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    key = str(db_file.resolve())
    if key not in _SCHEMA_READY:
        with _SCHEMA_LOCK:
            if key not in _SCHEMA_READY:
                _ensure_schema(conn)
                _SCHEMA_READY.add(key)
    return conn


@contextmanager
def _tx(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    else:
        conn.execute("COMMIT")


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


def _read_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    stored: dict[str, Any] = {}
    for row in conn.execute("SELECT k, v FROM settings").fetchall():
        try:
            stored[row["k"]] = json.loads(row["v"])
        except Exception:
            continue
    result = dict(DEFAULT_SETTINGS)
    for key in DEFAULT_SETTINGS:
        if key in stored:
            result[key] = stored[key]
    return result


def _get_settings(root: Path) -> dict[str, Any]:
    with _DB_LOCK, closing(_connect(root)) as conn:
        return _read_settings(conn)


def _redact(settings: dict[str, Any]) -> dict[str, Any]:
    out = dict(settings)
    openai_key = str(out.get("openai_key") or "")
    meshy_key = str(out.get("meshy_key") or "")
    out["openai_key"] = ""
    out["meshy_key"] = ""
    out["has_openai_key"] = bool(openai_key.strip())
    out["has_meshy_key"] = bool(meshy_key.strip())
    return out


def settings(root: Path) -> dict[str, Any]:
    """Return redacted settings."""
    return _redact(_get_settings(root))


def _validate_limits_value(value: Any, label: str, allow_none: bool = True) -> float | None:
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{label} 不能为空")
    if not _is_number(value) or float(value) < 0:
        raise ValueError(f"{label} 必须是非负数字或留空")
    return float(value)


def configure(root: Path, patch: dict[str, Any]) -> dict[str, Any]:
    """Patch settings and return redacted settings."""
    if not isinstance(patch, dict):
        raise ValueError("设置补丁必须是 JSON 对象")
    updates: dict[str, Any] = {}

    if "mode" in patch:
        mode = patch["mode"]
        if mode not in ("offline", "live"):
            raise ValueError("mode 只能是 offline 或 live")
        updates["mode"] = mode

    for key_field in ("openai_key", "meshy_key"):
        if key_field in patch:
            value = patch[key_field]
            if value is None:
                updates[key_field] = ""
            elif isinstance(value, str):
                stripped = value.strip()
                if stripped:
                    updates[key_field] = stripped
                # empty string means "keep the existing key" (redacted UI round-trip)
            else:
                raise ValueError(f"{key_field} 必须是字符串")

    for model_field in ("vision_model", "plan_model", "code_model"):
        if model_field in patch:
            value = patch[model_field]
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{model_field} 必须是非空模型名称")
            updates[model_field] = value.strip()

    for bool_field in ("allow_plan", "allow_code", "allow_meshy"):
        if bool_field in patch:
            value = patch[bool_field]
            if isinstance(value, bool):
                updates[bool_field] = value
            elif isinstance(value, int) and value in (0, 1):
                updates[bool_field] = bool(value)
            else:
                raise ValueError(f"{bool_field} 必须是布尔值")

    for limit_field in ("openai_limit", "meshy_limit"):
        if limit_field in patch:
            updates[limit_field] = _validate_limits_value(
                patch[limit_field], limit_field, allow_none=True
            )

    for price_field in ("meshy_price", "input_price", "output_price"):
        if price_field in patch:
            value = _validate_limits_value(patch[price_field], price_field, allow_none=False)
            updates[price_field] = value

    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            for key, value in updates.items():
                conn.execute(
                    "INSERT INTO settings(k, v) VALUES(?, ?) "
                    "ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                    (key, json.dumps(value, ensure_ascii=False)),
                )
        current = _read_settings(conn)
    return _redact(current)


def _require_auth(s: dict[str, Any], kind: str) -> None:
    if kind == "plan":
        if not s.get("allow_plan"):
            raise ValueError(
                "未授权规划与看图：请在 Settings 中开启 allow_plan 并确认允许上传的图片与文字范围"
            )
        if not str(s.get("openai_key") or "").strip():
            raise ValueError("未配置 OpenAI API Key，无法调用看图与规划服务")
    elif kind == "code":
        if not s.get("allow_code"):
            raise ValueError(
                "未授权编程：请在 Settings 中开启 allow_code 并确认允许上传的工程上下文范围"
            )
        if not str(s.get("openai_key") or "").strip():
            raise ValueError("未配置 OpenAI API Key，无法调用编程服务")
    elif kind == "meshy":
        if not s.get("allow_meshy"):
            raise ValueError(
                "未授权 3D 生成：请在 Settings 中开启 allow_meshy 并确认允许发送给 Meshy 的素材范围"
            )
        if not str(s.get("meshy_key") or "").strip():
            raise ValueError("未配置 Meshy API Key，无法调用 3D 生成服务")
    else:
        raise ValueError("未知的授权类型")


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------


def _ensure_budget(conn: sqlite3.Connection, pid: str, s: dict[str, Any] | None = None) -> None:
    if s is None:
        s = _read_settings(conn)
    existing = {
        row["service"]
        for row in conn.execute("SELECT service FROM budgets WHERE pid=?", (pid,)).fetchall()
    }
    for service, setting_key in (("openai", "openai_limit"), ("meshy", "meshy_limit")):
        if service in existing:
            continue
        default = s.get(setting_key)
        limit = float(default) if _is_number(default) else None
        conn.execute(
            "INSERT OR IGNORE INTO budgets(pid, service, limit_value) VALUES(?, ?, ?)",
            (pid, service, limit),
        )


def init_budget(root: Path, pid: str, limits: dict[str, Any] | None) -> None:
    """Initialise per-project budgets, filling missing values from settings."""
    _validate_pid(pid)
    if limits is None:
        limits = {}
    if not isinstance(limits, dict):
        raise ValueError("项目限额必须是 JSON 对象")
    provided: dict[str, float | None] = {}
    for service in ("openai", "meshy"):
        if service in limits and limits[service] is not None:
            provided[service] = _validate_limits_value(
                limits[service], f"{service} 限额", allow_none=True
            )
        else:
            provided[service] = None
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            s = _read_settings(conn)
            existing = {
                row["service"]: row["limit_value"]
                for row in conn.execute(
                    "SELECT service, limit_value FROM budgets WHERE pid=?", (pid,)
                ).fetchall()
            }
            for service, setting_key in (
                ("openai", "openai_limit"),
                ("meshy", "meshy_limit"),
            ):
                if service in existing:
                    continue
                value = provided[service]
                if value is None:
                    default = s.get(setting_key)
                    value = float(default) if _is_number(default) else None
                conn.execute(
                    "INSERT INTO budgets(pid, service, limit_value) VALUES(?, ?, ?)",
                    (pid, service, value),
                )


def set_limits(root: Path, pid: str, limits: dict[str, Any]) -> None:
    """Update project limits; omitted services keep their current limits."""
    _validate_pid(pid)
    if not isinstance(limits, dict):
        raise ValueError("项目限额必须是 JSON 对象")
    parsed: dict[str, float | None] = {}
    for service in ("openai", "meshy"):
        if service in limits:
            parsed[service] = _validate_limits_value(
                limits[service], f"{service} 限额", allow_none=True
            )
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            s = _read_settings(conn)
            _ensure_budget(conn, pid, s)
            for service, value in parsed.items():
                conn.execute(
                    "UPDATE ledger SET extra=json_remove(extra,'$.overrun') WHERE pid=? AND service=?",
                    (pid, service),
                )
                conn.execute(
                    "UPDATE budgets SET limit_value=? WHERE pid=? AND service=?",
                    (value, pid, service),
                )


def _ledger_sums(conn: sqlite3.Connection, pid: str) -> tuple[dict[str, float], dict[str, float]]:
    spent = {"openai": 0.0, "meshy": 0.0}
    reserved = {"openai": 0.0, "meshy": 0.0}
    for row in conn.execute(
        "SELECT service, status, amount, reserved FROM ledger WHERE pid=?", (pid,)
    ).fetchall():
        service = row["service"]
        if service not in spent:
            continue
        if row["status"] == "settled":
            spent[service] += float(row["amount"] or 0.0)
        elif row["status"] in ACTIVE_STATUSES:
            reserved[service] += float(row["reserved"] or 0.0)
    return spent, reserved


def budget(root: Path, pid: str) -> dict[str, Any]:
    """Return per-service budget state with separate units."""
    _validate_pid(pid)
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            s = _read_settings(conn)
            _ensure_budget(conn, pid, s)
            limits = {
                row["service"]: row["limit_value"]
                for row in conn.execute(
                    "SELECT service, limit_value FROM budgets WHERE pid=?", (pid,)
                ).fetchall()
            }
            spent, reserved = _ledger_sums(conn, pid)
        holds = {s: _overrun(conn, pid, s) for s in limits}
    out: dict[str, Any] = {}
    for service in ("openai", "meshy"):
        limit_raw = limits.get(service)
        limit = float(limit_raw) if _is_number(limit_raw) else None
        spent_value = round(spent[service], 8)
        reserved_value = round(reserved[service], 8)
        if limit is None:
            available = None
            blocked = True
        else:
            available = round(limit - spent[service] - reserved[service], 8)
            blocked = available <= 1e-9 or holds.get(service, False)
        out[service] = {
            "limit": limit,
            "spent": spent_value,
            "reserved": reserved_value,
            "available": available,
            "unit": _unit(service),
            "blocked": blocked,
        }
    return out


def _overrun(conn, pid, service):
    return bool(
        conn.execute(
            "SELECT 1 FROM ledger WHERE pid=? AND service=? AND json_extract(extra,'$.overrun')=1",
            (pid, service),
        ).fetchone()
    )


def _check_budget(conn: sqlite3.Connection, pid: str, service: str, need: float) -> None:
    if not _is_number(need) or float(need) < 0:
        raise ValueError("无法确定本次支出的有效上界，已停止付费请求")
    need = float(need)
    s = _read_settings(conn)
    _ensure_budget(conn, pid, s)
    row = conn.execute(
        "SELECT limit_value FROM budgets WHERE pid=? AND service=?", (pid, service)
    ).fetchone()
    limit_raw = row["limit_value"] if row is not None else None
    limit = float(limit_raw) if _is_number(limit_raw) else None
    spent, reserved = _ledger_sums(conn, pid)
    if conn.execute(
        "SELECT 1 FROM ledger WHERE pid=? AND service=? AND status='unknown'", (pid, service)
    ).fetchone():
        raise ValueError("该服务存在回执不明的请求，请先对账再继续")
    if _overrun(conn, pid, service):
        raise ValueError("净扣费超出预留，本服务已暂停。请核对价格并重新保存项目限额")
    unit = _unit(service)
    label = _service_label(service)
    if limit is None:
        raise ValueError(
            f"未设置 {label} 限额，已阻止本次付费请求（本次预计需要 {_fmt(need)} {unit}）。"
            "请在 Settings 中设置默认限额或在项目中调整限额。"
        )
    available = limit - spent[service] - reserved[service]
    if available + 1e-9 < need:
        gap = need - available
        raise ValueError(
            f"预算不足：{label} 限额 {_fmt(limit)} {unit}，"
            f"已结算 {_fmt(spent[service])}，在途预留 {_fmt(reserved[service])}，"
            f"可用 {_fmt(max(available, 0.0))}，本次预计需要 {_fmt(need)} {unit}，"
            f"还差 {_fmt(gap)} {unit}。请调高限额、缩减方案或结束本轮。"
        )


# ---------------------------------------------------------------------------
# Ledger helpers
# ---------------------------------------------------------------------------


def _get_row(conn: sqlite3.Connection, pid: str, op: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM ledger WHERE pid=? AND op=?", (pid, op)).fetchone()


def _insert_pending(
    conn: sqlite3.Connection,
    pid: str,
    op: str,
    service: str,
    reserved: float,
    meta: dict[str, Any],
) -> None:
    now = _now()
    conn.execute(
        "INSERT INTO ledger(pid, op, service, status, amount, reserved, task_id,"
        " extra, created, updated) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pid,
            op,
            service,
            "pending",
            0.0,
            float(reserved),
            None,
            json.dumps(meta or {}, ensure_ascii=False),
            now,
            now,
        ),
    )


def _reset_pending(
    conn: sqlite3.Connection,
    pid: str,
    op: str,
    reserved: float,
    meta: dict[str, Any],
) -> None:
    now = _now()
    conn.execute(
        "UPDATE ledger SET status='pending', amount=0, reserved=?, task_id=NULL,"
        " extra=?, created=?, updated=? WHERE pid=? AND op=?",
        (
            float(reserved),
            json.dumps(meta or {}, ensure_ascii=False),
            now,
            now,
            pid,
            op,
        ),
    )


def _update_extra(conn: sqlite3.Connection, pid: str, op: str, updates: dict[str, Any]) -> None:
    row = _get_row(conn, pid, op)
    if row is None:
        return
    try:
        extra = json.loads(row["extra"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    extra.update(updates or {})
    conn.execute(
        "UPDATE ledger SET extra=?, updated=? WHERE pid=? AND op=?",
        (json.dumps(extra, ensure_ascii=False), _now(), pid, op),
    )


def _set_task_id(
    conn: sqlite3.Connection,
    pid: str,
    op: str,
    task_id: str,
    updates: dict[str, Any] | None = None,
) -> None:
    row = _get_row(conn, pid, op)
    if row is None:
        raise ValueError(f"找不到操作 {op} 的账目记录")
    try:
        extra = json.loads(row["extra"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    if updates:
        extra.update(updates)
    conn.execute(
        "UPDATE ledger SET task_id=?, status='pending', extra=?, updated=? WHERE pid=? AND op=?",
        (task_id, json.dumps(extra, ensure_ascii=False), _now(), pid, op),
    )


def _mark_unknown(conn: sqlite3.Connection, pid: str, op: str, note: str) -> None:
    row = _get_row(conn, pid, op)
    if row is None or row["status"] not in ACTIVE_STATUSES:
        return
    try:
        extra = json.loads(row["extra"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    extra["note"] = note
    conn.execute(
        "UPDATE ledger SET status='unknown', extra=?, updated=? WHERE pid=? AND op=?",
        (json.dumps(extra, ensure_ascii=False), _now(), pid, op),
    )


def _settle(
    conn: sqlite3.Connection,
    pid: str,
    op: str,
    amount: float,
    task_id: str | None = None,
    note: str | None = None,
    extra_updates: dict[str, Any] | None = None,
) -> None:
    if not _is_number(amount) or float(amount) < 0:
        raise ValueError("结算金额必须是非负数字")
    amount = float(amount)
    row = _get_row(conn, pid, op)
    if row is None:
        raise ValueError(f"找不到操作 {op} 的账目记录")
    try:
        extra = json.loads(row["extra"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    if extra_updates:
        extra.update(extra_updates)
    if (
        row["status"] in ACTIVE_STATUSES
        and amount > float(row["reserved"]) + 1e-9
        and note != "用户确认净扣费"
    ):
        extra["overrun"] = True
        extra["note"] = "净扣费超出预留，请核对价格与项目限额"
    if row["status"] == "settled":
        old = float(row["amount"] or 0.0)
        if abs(old - amount) <= 1e-9:
            if note:
                extra.setdefault("note", note)
            conn.execute(
                "UPDATE ledger SET reserved=0, task_id=?, extra=?, updated=? WHERE pid=? AND op=?",
                (
                    task_id or row["task_id"],
                    json.dumps(extra, ensure_ascii=False),
                    _now(),
                    pid,
                    op,
                ),
            )
            return
        extra["note"] = f"重复结算金额不一致：原 {_fmt(old)}，新 {_fmt(amount)}，按新净额入账"
    else:
        existing_note = extra.get("note")
        if note:
            if existing_note and existing_note != note:
                extra["note"] = f"{existing_note}；{note}"
            else:
                extra["note"] = note
    conn.execute(
        "UPDATE ledger SET status='settled', amount=?, reserved=0, task_id=?,"
        " extra=?, updated=? WHERE pid=? AND op=?",
        (
            amount,
            task_id or row["task_id"],
            json.dumps(extra, ensure_ascii=False),
            _now(),
            pid,
            op,
        ),
    )


def _fail(
    conn: sqlite3.Connection,
    pid: str,
    op: str,
    note: str | None = None,
    extra_updates: dict[str, Any] | None = None,
) -> None:
    row = _get_row(conn, pid, op)
    if row is None:
        return
    if row["status"] == "settled":
        return
    try:
        extra = json.loads(row["extra"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    if extra_updates:
        extra.update(extra_updates)
    if note:
        extra["note"] = note
    conn.execute(
        "UPDATE ledger SET status='failed', amount=0, reserved=0, extra=?, updated=?"
        " WHERE pid=? AND op=?",
        (json.dumps(extra, ensure_ascii=False), _now(), pid, op),
    )


def _entry(row: sqlite3.Row) -> dict[str, Any]:
    try:
        extra = json.loads(row["extra"] or "{}")
    except Exception:
        extra = {}
    if not isinstance(extra, dict):
        extra = {}
    out: dict[str, Any] = {
        "op": row["op"],
        "service": row["service"],
        "status": row["status"],
        "amount": round(float(row["amount"] or 0.0), 8),
        "reserved": round(float(row["reserved"] or 0.0), 8),
        "task_id": row["task_id"],
        "created": row["created"],
        "updated": row["updated"],
    }
    for key, value in extra.items():
        if key not in out and key != "model_urls":
            out[key] = value
    return out


def ledger(root: Path, pid: str) -> list[dict[str, Any]]:
    """Return ledger entries for a project ordered by creation."""
    _validate_pid(pid)
    with _DB_LOCK, closing(_connect(root)) as conn:
        rows = conn.execute("SELECT * FROM ledger WHERE pid=? ORDER BY rowid", (pid,)).fetchall()
    return [_entry(row) for row in rows]


def _get_result(conn: sqlite3.Connection, pid: str, key: str) -> Any:
    row = conn.execute("SELECT data FROM results WHERE pid=? AND op=?", (pid, key)).fetchone()
    if row is None:
        return _MISSING
    try:
        return json.loads(row["data"])
    except Exception:
        return _MISSING


def _set_result(conn: sqlite3.Connection, pid: str, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO results(pid, op, data, created) VALUES(?, ?, ?, ?) "
        "ON CONFLICT(pid, op) DO UPDATE SET data=excluded.data, created=excluded.created",
        (pid, key, json.dumps(value, ensure_ascii=False), _now()),
    )


def settle_manual(root: Path, pid: str, op: str, amount: float) -> dict[str, Any]:
    """Record a user-confirmed net bill for an operation (idempotent)."""
    _validate_pid(pid)
    _validate_op(op)
    if not _is_number(amount) or float(amount) < 0:
        raise ValueError("手动结算金额必须是非负数字")
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            row = _get_row(conn, pid, op)
            if row is None:
                raise ValueError(f"找不到操作 {op} 的账目记录，无法手动结算")
            _settle(conn, pid, op, float(amount), note="用户确认净扣费")
            updated = _get_row(conn, pid, op)
            return _entry(updated)


def reconcile(root: Path, pid: str) -> list[dict[str, Any]]:
    """Check pending provider tasks and update the ledger without resubmitting."""
    _validate_pid(pid)
    s = _get_settings(root)
    with _DB_LOCK, closing(_connect(root)) as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM ledger WHERE pid=? AND status IN ('pending','unknown')"
                " ORDER BY rowid",
                (pid,),
            ).fetchall()
        ]
    can_query_meshy = (
        s.get("mode") == "live"
        and bool(s.get("allow_meshy"))
        and bool(str(s.get("meshy_key") or "").strip())
    )
    if not can_query_meshy:
        return ledger(root, pid)
    for row in rows:
        if row["service"] != "meshy":
            continue
        op = row["op"]
        task_id = row.get("task_id")
        if not task_id:
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    _update_extra(
                        conn,
                        pid,
                        op,
                        {"note": "提交回执不明且无任务标识，保留预留待人工对账"},
                    )
            continue
        try:
            data = _meshy_fetch(s, str(task_id))
        except Exception as exc:  # noqa: BLE001 - keep pending on transient errors
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    _update_extra(
                        conn,
                        pid,
                        op,
                        {"note": f"对账查询失败：{type(exc).__name__}"},
                    )
            continue
        status = _task_status(data)
        if status == "SUCCEEDED":
            urls = data.get("model_urls")
            if not isinstance(urls, dict):
                urls = {}
            consumed = data.get("consumed_credits")
            if consumed is None:
                with _DB_LOCK, closing(_connect(root)) as conn:
                    with _tx(conn):
                        _update_extra(
                            conn,
                            pid,
                            op,
                            {
                                "task_status": status,
                                "model_urls": urls,
                                "note": "consumed_credits 为空，保留预留继续续查",
                            },
                        )
            else:
                amount = None
                try:
                    candidate = float(consumed)
                    if math.isfinite(candidate) and candidate >= 0:
                        amount = candidate
                except Exception:
                    amount = None
                with _DB_LOCK, closing(_connect(root)) as conn:
                    with _tx(conn):
                        if amount is None:
                            _update_extra(
                                conn,
                                pid,
                                op,
                                {
                                    "task_status": status,
                                    "note": "consumed_credits 无效，保留预留待核对",
                                },
                            )
                        else:
                            _settle(
                                conn,
                                pid,
                                op,
                                amount,
                                task_id=str(task_id),
                                note="对账确认 Meshy 净扣费",
                                extra_updates={
                                    "task_status": status,
                                    "model_urls": urls,
                                },
                            )
        elif status in ("FAILED", "CANCELED", "CANCELLED"):
            err = data.get("task_error") or data.get("error") or {}
            consumed = data.get("consumed_credits")
            charged: float | None = None
            if consumed is not None:
                try:
                    candidate = float(consumed)
                    if math.isfinite(candidate) and candidate > 0:
                        charged = candidate
                except Exception:
                    charged = None
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    if consumed is None:
                        _mark_unknown(conn, pid, op, "等待失败任务的净扣费回执")
                    elif charged is not None:
                        _settle(
                            conn,
                            pid,
                            op,
                            charged,
                            task_id=str(task_id),
                            note=f"Meshy 任务{status}，按实际扣费入账",
                            extra_updates={"task_status": status},
                        )
                    else:
                        _fail(
                            conn,
                            pid,
                            op,
                            note=f"Meshy 任务{status}：{_meshy_error_msg(err)}",
                            extra_updates={"task_status": status},
                        )
        else:
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    _update_extra(
                        conn,
                        pid,
                        op,
                        {"task_status": status or "PENDING"},
                    )
    return ledger(root, pid)


# ---------------------------------------------------------------------------
# Pricing / quotes
# ---------------------------------------------------------------------------


def _prices(s: dict[str, Any]) -> tuple[float, float]:
    inp = float(s.get("input_price") or 0.0)
    out = float(s.get("output_price") or 0.0)
    return inp, out


def _quote_vision(s: dict[str, Any]) -> float:
    inp, out = _prices(s)
    return (VISION_INPUT_TOKENS * inp + VISION_OUTPUT_TOKENS * out) / 1_000_000.0


def _quote_plan_call(s: dict[str, Any]) -> float:
    inp, out = _prices(s)
    return (PLAN_INPUT_TOKENS * inp + PLAN_OUTPUT_TOKENS * out) / 1_000_000.0


def _quote_code_call(s: dict[str, Any]) -> float:
    inp, out = _prices(s)
    return (CODE_INPUT_TOKENS * inp + CODE_OUTPUT_TOKENS * out) / 1_000_000.0


def _quote_openai_single(kind: str, s: dict[str, Any]) -> float:
    if kind == "vision":
        return _quote_vision(s)
    if kind == "plan":
        return _quote_plan_call(s)
    if kind == "code":
        return _quote_code_call(s)
    raise ValueError("未知的计价类型")


def quote(root: Path) -> dict[str, float]:
    """Return conservative upper-bound estimates; offline is always free."""
    s = _get_settings(root)
    if s.get("mode") != "live":
        return {"plan": 0.0, "code": 0.0, "meshy": 0.0}
    return {
        "plan": round(_quote_vision(s) + _quote_plan_call(s), 8),
        "code": round(_quote_code_call(s), 8),
        "meshy": round(float(s.get("meshy_price") or 0.0), 8),
    }


# ---------------------------------------------------------------------------
# Image helpers
# ---------------------------------------------------------------------------


def _open_image(path: Path) -> Image.Image:
    try:
        with Image.open(path) as image:
            image.load()
            return image.convert("RGBA")
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"无法读取参考图：{exc}") from None


def _color_name(r: int, g: int, b: int) -> str:
    max_c = max(r, g, b)
    min_c = min(r, g, b)
    if max_c - min_c <= 24:
        if max_c >= 220:
            return "白色"
        if max_c <= 45:
            return "黑色"
        return "灰色"
    import colorsys

    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    deg = h * 360.0
    if deg < 15 or deg >= 345:
        return "红色"
    if deg < 40:
        return "橙色"
    if deg < 70:
        return "黄色"
    if deg < 165:
        return "绿色"
    if deg < 195:
        return "青色"
    if deg < 255:
        return "蓝色"
    if deg < 290:
        return "紫色"
    return "粉色"


def _analyze_image(path: Path) -> dict[str, Any]:
    rgba = _open_image(path)
    width, height = rgba.size
    if width <= 0 or height <= 0:
        raise ValueError("参考图尺寸无效")
    work = rgba.copy()
    work.thumbnail((128, 128))
    w, h = work.size
    pixels = list(
        work.get_flattened_data() if hasattr(work, "get_flattened_data") else work.getdata()
    )
    total = len(pixels)

    def qbin(pixel: tuple[int, int, int, int]) -> tuple[int, int, int]:
        return (pixel[0] >> 4, pixel[1] >> 4, pixel[2] >> 4)

    # Determine background from opaque border pixels.
    border_bins: dict[tuple[int, int, int], int] = {}
    for y in range(h):
        for x in (0, w - 1):
            if x >= w:
                continue
            p = pixels[y * w + x]
            if p[3] < 32:
                continue
            b = qbin(p)
            border_bins[b] = border_bins.get(b, 0) + 1
    for x in range(w):
        for y in (0, h - 1):
            if y >= h:
                continue
            p = pixels[y * w + x]
            if p[3] < 32:
                continue
            b = qbin(p)
            border_bins[b] = border_bins.get(b, 0) + 1
    bg_bin = max(border_bins, key=border_bins.get) if border_bins else None

    bins: dict[tuple[int, int, int], list[int]] = {}
    for p in pixels:
        if p[3] < 32:
            continue
        b = qbin(p)
        entry = bins.get(b)
        if entry is None:
            bins[b] = [1, p[0], p[1], p[2]]
        else:
            entry[0] += 1
            entry[1] += p[0]
            entry[2] += p[1]
            entry[3] += p[2]

    opaque_total = sum(entry[0] for entry in bins.values())
    chosen: tuple[int, int, int] | None = None
    if bins:
        candidates = {b: e for b, e in bins.items() if b != bg_bin}
        if not candidates:
            candidates = bins
        chosen = max(candidates, key=lambda b: candidates[b][0])
        # If the non-background region is tiny, fall back to overall dominant color.
        if chosen is not None and bg_bin is not None:
            if candidates[chosen][0] < max(1, int(opaque_total * 0.01)):
                chosen = max(bins, key=lambda b: bins[b][0])
    if chosen is not None and bins.get(chosen, [0])[0] > 0:
        entry = bins[chosen]
        count = entry[0]
        r = int(round(entry[1] / count))
        g = int(round(entry[2] / count))
        b = int(round(entry[3] / count))
    elif opaque_total > 0:
        sum_r = sum(e[1] for e in bins.values())
        sum_g = sum(e[2] for e in bins.values())
        sum_b = sum(e[3] for e in bins.values())
        r = int(round(sum_r / opaque_total))
        g = int(round(sum_g / opaque_total))
        b = int(round(sum_b / opaque_total))
    else:
        r, g, b = 74, 144, 217
    color = f"#{r:02x}{g:02x}{b:02x}"

    # Foreground occupancy estimate.
    fg = 0
    for p in pixels:
        if p[3] < 32:
            continue
        if bg_bin is not None and qbin(p) == bg_bin:
            continue
        fg += 1
    occupancy = fg / total if total else 0.0
    if bg_bin is not None and occupancy < 0.01:
        occupancy = 1.0
    aspect = width / height if height else 1.0
    return {
        "color": color,
        "color_name": _color_name(r, g, b),
        "width": width,
        "height": height,
        "aspect": aspect,
        "occupancy": occupancy,
    }


def _image_data_uri(path: Path) -> str:
    rgba = _open_image(path)
    background = Image.new("RGB", rgba.size, (255, 255, 255))
    background.paste(rgba, mask=rgba.split()[3])
    background.thumbnail((1024, 1024), Image.LANCZOS)
    buffer = io.BytesIO()
    background.save(buffer, format="JPEG", quality=85)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return "data:image/jpeg;base64," + encoded


# ---------------------------------------------------------------------------
# Offline planner
# ---------------------------------------------------------------------------


_ROLE_KEYWORDS = {
    "vehicle": [
        "载具",
        "汽车",
        "跑车",
        "赛车",
        "卡车",
        "货车",
        "火车",
        "飞船",
        "飞机",
        "直升机",
        "摩托",
        "自行车",
        "坦克",
        "火箭",
        "车",
        "船",
        "vehicle",
        "car",
        "truck",
        "ship",
        "boat",
        "plane",
        "airplane",
        "motorcycle",
        "bike",
        "tank",
        "train",
        "rocket",
        "spaceship",
    ],
    "item": [
        "钥匙",
        "道具",
        "物品",
        "宝箱",
        "箱子",
        "药水",
        "宝石",
        "金币",
        "剑",
        "武器",
        "工具",
        "书",
        "锁",
        "key",
        "item",
        "potion",
        "chest",
        "sword",
        "tool",
        "coin",
        "gem",
        "book",
        "weapon",
        "lock",
    ],
    "enemy": [
        "敌人",
        "怪物",
        "僵尸",
        "对手",
        "机器人",
        "怪兽",
        "追兵",
        "鬼",
        "enemy",
        "monster",
        "zombie",
        "robot",
        "ghost",
        "foe",
        "opponent",
        "guard",
        "villain",
    ],
    "player": [
        "玩家",
        "主角",
        "角色",
        "英雄",
        "我控制",
        "操控",
        "控制",
        "player",
        "hero",
        "character",
        "avatar",
        "protagonist",
    ],
}

_CONTROL_CUES = ["操控", "控制", "驾驶", "play as", "control", "you are"]

_MECHANIC_KEYWORDS = {
    "unlock": [
        "开锁",
        "解锁",
        "钥匙",
        "锁门",
        "开门",
        "锁",
        "unlock",
        "lock",
        "open the door",
        "door",
    ],
    "race": [
        "比赛",
        "竞速",
        "赛车",
        "赛道",
        "终点",
        "冲刺",
        "race",
        "racing",
        "finish line",
        "lap",
        "checkpoint",
    ],
    "avoid": [
        "躲避",
        "避开",
        "躲开",
        "逃离",
        "生存",
        "不要被抓",
        "不要碰到",
        "追捕",
        "avoid",
        "dodge",
        "escape",
        "survive",
        "chase",
        "flee",
    ],
    "collect": [
        "收集",
        "拾取",
        "捡",
        "金币",
        "宝石",
        "collect",
        "gather",
        "pick up",
        "pickup",
        "coins",
        "gems",
    ],
}

_AVOID_OBJECT_RE = re.compile(
    r"(?:躲避|避开|躲开|逃离|远离|不要碰到|avoid|dodge|escape|flee|run from)"
    r"\s*(?:the\s+|a\s+|an\s+|from\s+)?([A-Za-z]+|[\u4e00-\u9fff]{1,4})",
    re.IGNORECASE,
)


def _keyword_hits(text: str, keyword: str) -> int:
    if not keyword:
        return 0
    if re.search(r"[A-Za-z]", keyword):
        pattern = r"(?<![A-Za-z])" + re.escape(keyword) + r"(?:s|es)?(?![A-Za-z])"
        return len(re.findall(pattern, text, flags=re.IGNORECASE))
    return text.count(keyword)


def _detect_role(text: str) -> str:
    scores = {role: 0 for role in ROLES}
    for role, words in _ROLE_KEYWORDS.items():
        for word in words:
            hits = _keyword_hits(text, word)
            if hits:
                scores[role] += hits * 3
    lower = text.lower()
    if any(cue in lower for cue in _CONTROL_CUES):
        scores["player"] += 2

    # Strong cue: phrases referring to the image subject.
    subject_patterns = [
        r"(?:图里|图中|这张图|参考图|图片)(?:里|中)?的?([\u4e00-\u9fff]{1,6})",
        r"(?:主体|主角|角色)(?:是|为)\s*([\u4e00-\u9fff]{1,6})",
        r"(?:一|这|那)?\s*(?:辆|把|只|个|张|条|位|名|座|架|艘|台|支|颗|枚)([\u4e00-\u9fff]{1,6})",
        r"(?:this|the)\s+(?:image|picture|photo)\s+(?:shows|is|of)\s+(?:a|an)?\s*([A-Za-z]+)",
    ]
    for pattern in subject_patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            phrase = match.group(1)
            for role, words in _ROLE_KEYWORDS.items():
                for word in words:
                    if _keyword_hits(phrase, word):
                        scores[role] += 5
                        break

    # If an enemy is only mentioned as the thing being avoided, tone it down.
    for match in _AVOID_OBJECT_RE.finditer(text):
        token = match.group(1)
        for word in _ROLE_KEYWORDS["enemy"]:
            if _keyword_hits(token, word):
                scores["enemy"] -= 2
                break

    best_role = "player"
    best_score = -(10**9)
    for role in ("player", "vehicle", "item", "enemy"):
        if scores[role] > best_score:
            best_score = scores[role]
            best_role = role
    if best_score <= 0:
        return "player"
    return best_role


def _detect_mechanic(text: str, role: str) -> str:
    if re.search(r"开锁|解锁|开(?:启|开)?[^，。]{0,8}门|unlock|open.{0,16}door", text, re.I):
        return "unlock"
    best = None
    best_count = 0
    best_pos = 10**9
    for mechanic, words in _MECHANIC_KEYWORDS.items():
        count = 0
        pos = 10**9
        for word in words:
            hits = _keyword_hits(text, word)
            if hits:
                count += hits
                if re.search(r"[A-Za-z]", word):
                    m = re.search(
                        r"(?<![A-Za-z])" + re.escape(word) + r"(?:s|es)?(?![A-Za-z])",
                        text,
                        flags=re.IGNORECASE,
                    )
                    if m:
                        pos = min(pos, m.start())
                else:
                    found = text.find(word)
                    if found >= 0:
                        pos = min(pos, found)
        if count > best_count or (count == best_count and count > 0 and pos < best_pos):
            best_count = count
            best_pos = pos
            best = mechanic
    if best is not None and best_count > 0:
        return best
    return ROLE_DEFAULT_MECHANIC.get(role, "collect")


def _detect_speed(text: str, role: str) -> float:
    match = re.search(
        r"(?:速度|移速|speed)\s*(?:为|是|=|:|：)?\s*(\d+(?:\.\d+)?)",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        try:
            value = float(match.group(1))
            if 0.5 <= value <= 60:
                return round(value, 2)
        except Exception:
            pass
    return {"player": 5.0, "vehicle": 12.0, "enemy": 3.5, "item": 4.0}[role]


def _offline_plan(image: Path, prompt: str) -> dict[str, Any]:
    info = _analyze_image(Path(image))
    text = (prompt or "").strip()
    role = _detect_role(text)
    mechanic = _detect_mechanic(text, role)
    color = info["color"]
    speed = _detect_speed(text, role)
    color_name = info["color_name"]
    aspect = info["aspect"]
    occupancy = info["occupancy"]

    role_label = {
        "player": "主角",
        "item": "关键道具",
        "vehicle": "载具",
        "enemy": "敌人",
    }[role]
    title_suffix = {
        "unlock": "开启机关",
        "race": "极速竞速",
        "avoid": "惊险躲避",
        "collect": "收集挑战",
    }[mechanic]
    title = f"{role_label}{title_suffix}"

    features = (
        f"主色 {color}（{color_name}），原图 {info['width']}×{info['height']}，"
        f"宽高比 {aspect:.2f}，主体占画面约 {occupancy * 100:.0f}%；"
        "保留主要轮廓、主色块与标志部件"
    )
    subject = f"参考图中的{role_label}（{color_name}主色）"

    actions = {
        "player": "移动、转向、互动与拾取",
        "item": "被拾取、旋转展示或插入使用",
        "vehicle": "驾驶、加速、转向与碰撞减速",
        "enemy": "巡逻、追踪、转向与扑击",
    }[role]
    if mechanic == "unlock" and role != "item":
        actions = "移动、转向、拾取钥匙并靠近锁门互动"
    if mechanic == "race":
        actions = "驾驶、转向、加速与通过检查点"
    if mechanic == "avoid":
        actions = "移动、转向、闪避与保持存活"
    if mechanic == "collect":
        actions = "移动、转向、靠近并拾取目标物"

    camera = "top" if (role == "item" and mechanic == "unlock") else "follow"
    controls = "空格开始，WASD 移动，鼠标拖动旋转视角，滚轮缩放，R 重开"

    if mechanic == "unlock":
        duration = 90
        count = 1
        world = (
            f"小型封闭关卡，中央放置{subject}，尽头设置锁门与机关；"
            "地面使用程序材质，灯光突出主体主色"
        )
        goal = f"在 {duration} 秒内拾取 {count} 把钥匙并打开尽头的大门"
        rules = "靠近钥匙自动拾取，集齐后走到门前自动开锁"
        success = "持有全部钥匙时靠近大门，显示解锁成功"
        failure = "时间耗尽仍未打开锁门"
    elif mechanic == "race":
        duration = 45
        count = 3
        world = (
            f"封闭场地，{subject}位于起点，沿路设置 {count} 个检查点和终点拱门；"
            "赛道边缘用程序化护栏与地标标识"
        )
        goal = f"驾驶{subject}沿赛道在 {duration} 秒内依次通过 {count} 个检查点并冲过终点"
        rules = "按顺序穿过检查点点亮进度；撞到护栏会减速；通过全部检查点后冲线完成"
        success = "通过全部检查点并冲过终点线，显示竞速完成"
        failure = "时间耗尽仍未冲过终点"
    elif mechanic == "avoid":
        duration = 30
        count = 3
        world = (
            f"开阔的躲避场地，{subject}在中央出生，周围布置 {count} 个巡逻敌人与掩体；"
            "场地边界清晰，灯光便于辨认敌人"
        )
        goal = f"在 {duration} 秒内躲开 {count} 个巡逻敌人并抵达出口"
        rules = "巡逻敌人沿固定路线往返，碰到敌人扣除生命"
        success = "生命耗尽前到达出口"
        failure = "生命耗尽或时间用完"
    else:  # collect
        duration = 60
        count = 5
        world = (
            f"小型开放庭院，{subject}在入口出生，场内散布 {count} 个可收集目标物；"
            "地面与障碍使用程序化构件搭建，关键目标物位置醒目"
        )
        goal = f"操控{subject}在 {duration} 秒内收集 {count} 个散落在场景中的目标物"
        rules = "靠近目标物即可拾取并计分；障碍会阻挡移动；倒计时归零时结算"
        success = f"收集数量达到 {count} 个，屏幕显示通关结果"
        failure = "时间耗尽仍未收集足够目标物"

    duration_match = re.search(r"(\d+)\s*(?:秒|seconds?)", text, re.I)
    count_match = re.search(r"(\d+)\s*(?:个|枚|颗|把|辆|coins?)", text, re.I)
    if duration_match or count_match:
        seconds = max(5, min(600, int(duration_match[1]))) if duration_match else duration
        total = max(1, min(12, int(count_match[1]))) if count_match else count

        def update_numbers(value):
            return re.sub(
                rf"{count} (?=[个枚颗把辆])",
                f"{total} ",
                value.replace(f"{duration} 秒", f"{seconds} 秒"),
            )

        goal, world, success = map(update_numbers, (goal, world, success))
        duration, count = seconds, total
    restart = "按 R 键重新开始一局，重置计时、分数、生命与目标物状态"
    checks = [
        f"确认{subject}保留 {color} 主色与轮廓特征",
        "检查关键目标物、锁门、检查点或终点位置清晰可达",
        "验证成功与失败条件都能触发并显示结果",
        "按 R 重开后计时、分数与关键状态复位",
    ]
    reductions = (
        "离线规划：保留轮廓、主色与核心互动机制，装饰细节、次要动作和音效采用程序化简化，"
        "后续可在方案中单独重做"
    )

    plan = {
        "title": title,
        "subject": subject,
        "features": features,
        "color": color,
        "role": role,
        "actions": actions,
        "core_action": bool(re.search("独立控制|肢体|骨骼|关节|independent limb", text, re.I)),
        "mechanic": mechanic,
        "camera": camera,
        "world": world,
        "controls": controls,
        "goal": goal,
        "rules": rules,
        "success": success,
        "failure": failure,
        "restart": restart,
        "speed": float(speed),
        "duration": int(duration),
        "count": int(count),
        "checks": checks,
        "reductions": reductions,
    }
    return _normalize_plan(plan, plan)


# ---------------------------------------------------------------------------
# OpenAI helpers
# ---------------------------------------------------------------------------


def _safe_resp_text(resp: Any, secret: str | None = None) -> str:
    try:
        text = resp.text
    except Exception:
        text = ""
    if not isinstance(text, str):
        text = str(text)
    text = re.sub(r"\s+", " ", text).strip()[:300]
    if secret:
        text = text.replace(secret, "***")
    return text or "无详细信息"


def _extract_openai_content(data: Any) -> str | None:
    try:
        message = data["choices"][0]["message"]
        content = message.get("content")
    except Exception:
        return None
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    parts.append(text)
        if parts:
            return "\n".join(parts)
    return None


def _cost_from_usage(usage: Any, s: dict[str, Any], fallback: float) -> float:
    if not isinstance(usage, dict):
        return float(fallback)
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    if not _is_number(prompt_tokens) or not _is_number(completion_tokens):
        return float(fallback)
    if float(prompt_tokens) < 0 or float(completion_tokens) < 0:
        return float(fallback)
    inp, out = _prices(s)
    cost = (float(prompt_tokens) * inp + float(completion_tokens) * out) / 1_000_000.0
    return round(cost, 8)


def _openai_call(
    root: Path,
    pid: str,
    op: str,
    model: str,
    messages: list[dict[str, Any]],
    max_tokens: int,
    kind: str,
    result_key: str,
    processor,
    s: dict[str, Any],
) -> Any:
    key = str(s.get("openai_key") or "").strip()
    # Cached result: already settled, no new content is sent.
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            cached = _get_result(conn, pid, result_key)
        if cached is not _MISSING:
            return cached

    if min(_prices(s)) <= 0:
        raise ValueError("请填写正数的模型输入和输出单价")
    # UTF-8 byte count bounds BPE tokens. Reserve extra headroom for image tiles
    # and chat framing, and fail closed for unusually long project context.
    text_size = sum(
        len(
            (
                m["content"]
                if isinstance(m["content"], str)
                else "".join(x.get("text", "") for x in m["content"])
            ).encode()
        )
        for m in messages
    )
    if text_size + (3000 if kind == "vision" else 512) > (
        VISION_INPUT_TOKENS if kind == "vision" else PLAN_INPUT_TOKENS
    ):
        raise ValueError("上下文太长，无法保证预留上界，请精简指令或方案")
    amount = _quote_openai_single(kind, s)
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            if (Path(root) / "projects" / pid / "stop").exists():
                raise InterruptedError()
            if _read_settings(conn) != s:
                raise ValueError("设置发生变化，请重新检查后继续")
            row = _get_row(conn, pid, op)
            meta = {"kind": kind, "model": model}
            if row is None:
                _check_budget(conn, pid, "openai", amount)
                _insert_pending(conn, pid, op, "openai", amount, meta)
            elif row["status"] == "failed":
                _check_budget(conn, pid, "openai", amount)
                _reset_pending(conn, pid, op, amount, meta)
            elif row["status"] in ACTIVE_STATUSES:
                raise ValueError(
                    f"操作 {op} 已有在途或状态未知的请求，已保留预留，不会重复发送。"
                    "请先对账或使用 settle_manual 确认实际费用。"
                )
            elif row["status"] == "settled":
                raise ValueError(f"操作 {op} 已结算但缺少可用结果，请更换操作标识或检查账目。")
            else:
                raise ValueError(f"操作 {op} 状态异常：{row['status']}")

    payload = {"model": model, "messages": messages, "max_tokens": int(max_tokens)}
    try:
        resp = requests.post(
            OPENAI_URL,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=90,
        )
    except (requests.RequestException, OSError, TimeoutError) as exc:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, f"网络异常：{type(exc).__name__}")
        raise ValueError(
            f"调用 OpenAI 服务网络异常，回执不明，已保留预留等待对账：{type(exc).__name__}"
        ) from None

    status_code = getattr(resp, "status_code", 200)
    if not isinstance(status_code, int):
        status_code = 200
    if status_code < 200 or status_code >= 300:
        body = _safe_resp_text(resp, key)
        if status_code == 408 or status_code >= 500:
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    _mark_unknown(conn, pid, op, f"HTTP {status_code}，回执不明：{body}")
            raise ValueError(
                f"OpenAI 服务返回 HTTP {status_code}，回执不明，已保留预留等待对账：{body}"
            )
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _fail(conn, pid, op, f"OpenAI HTTP {status_code}：{body}")
        raise ValueError(f"OpenAI 服务请求失败（HTTP {status_code}）：{body}")

    try:
        data = resp.json()
    except Exception:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, "响应无法解析")
        raise ValueError("OpenAI 服务返回无法解析的响应，回执不明，已保留预留等待对账") from None
    if not isinstance(data, dict):
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, "响应格式异常")
        raise ValueError("OpenAI 服务返回格式异常，回执不明，已保留预留等待对账")

    usage = data.get("usage")
    content = _extract_openai_content(data)
    if content is None:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, "响应缺少内容")
        raise ValueError("OpenAI 服务响应缺少内容，回执不明，已保留预留等待对账")

    if not isinstance(usage, dict) or not all(
        _is_number(usage.get(k)) and usage[k] >= 0 for k in ("prompt_tokens", "completion_tokens")
    ):
        with _DB_LOCK, closing(_connect(root)) as conn, _tx(conn):
            _mark_unknown(conn, pid, op, "缺少用量，保留预留待核对")
            result = processor(content)
            _set_result(conn, pid, result_key, result)
        return result
    actual = _cost_from_usage(usage, s, amount)
    token_updates: dict[str, Any] = {}
    if isinstance(usage, dict):
        if _is_number(usage.get("prompt_tokens")):
            token_updates["prompt_tokens"] = int(usage["prompt_tokens"])
        if _is_number(usage.get("completion_tokens")):
            token_updates["completion_tokens"] = int(usage["completion_tokens"])
    if actual > amount + 1e-9:
        token_updates["note"] = f"实际扣费 {_fmt(actual)} 超出预留上界 {_fmt(amount)}，已如实入账"

    try:
        result = processor(content)
    except Exception:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _settle(
                    conn,
                    pid,
                    op,
                    actual,
                    note=f"{kind} 已收到响应并结算",
                    extra_updates=token_updates,
                )
        raise

    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            _settle(
                conn,
                pid,
                op,
                actual,
                note=f"{kind} 已收到响应并结算",
                extra_updates=token_updates,
            )
            _set_result(conn, pid, result_key, result)
    return result


def _parse_json_object(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    fence = re.search(r"```(?:json|JSON)?\s*\n?(.*?)```", raw, flags=re.DOTALL)
    if fence:
        raw = fence.group(1).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("规划模型返回内容不是有效 JSON，无法生成方案")
    candidate = raw[start : end + 1]
    try:
        data = json.loads(candidate)
    except Exception:
        # Try removing trailing commas as a common model formatting slip.
        cleaned = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            data = json.loads(cleaned)
        except Exception as exc:
            raise ValueError(f"规划模型返回内容不是有效 JSON：{exc}") from None
    if not isinstance(data, dict):
        raise ValueError("规划模型返回内容不是 JSON 对象")
    return data


def _to_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "yes", "1", "是"):
            return True
        if low in ("false", "no", "0", "否"):
            return False
    return fallback


def _normalize_plan(raw: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raw = {}
    out: dict[str, Any] = {}
    text_fields = (
        "title",
        "subject",
        "features",
        "actions",
        "world",
        "controls",
        "goal",
        "rules",
        "success",
        "failure",
        "restart",
        "reductions",
    )
    for field in text_fields:
        value = raw.get(field)
        if isinstance(value, str) and value.strip():
            out[field] = value.strip()
        else:
            out[field] = str(fallback[field])

    color = raw.get("color")
    if isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color.strip()):
        out["color"] = color.strip().lower()
    else:
        out["color"] = str(fallback["color"])

    role = raw.get("role")
    out["role"] = role if role in ROLES else fallback["role"]
    mechanic = raw.get("mechanic")
    out["mechanic"] = mechanic if mechanic in MECHANICS else fallback["mechanic"]
    camera = raw.get("camera")
    out["camera"] = camera if camera in CAMERAS else fallback["camera"]
    out["core_action"] = _to_bool(raw.get("core_action"), bool(fallback["core_action"]))

    speed = raw.get("speed")
    if _is_number(speed) and 0.1 <= float(speed) <= 100:
        out["speed"] = float(speed)
    else:
        out["speed"] = float(fallback["speed"])

    duration = raw.get("duration")
    if _is_number(duration) and 5 <= float(duration) <= 3600:
        out["duration"] = int(round(float(duration)))
    else:
        out["duration"] = int(fallback["duration"])

    count = raw.get("count")
    if _is_number(count) and 1 <= float(count) <= 100:
        out["count"] = int(round(float(count)))
    else:
        out["count"] = int(fallback["count"])

    checks = raw.get("checks")
    if isinstance(checks, list):
        cleaned = [str(item).strip() for item in checks if str(item).strip()]
        out["checks"] = cleaned if cleaned else list(fallback["checks"])
    else:
        out["checks"] = list(fallback["checks"])

    return {key: out[key] for key in PLAN_KEYS}


_VISION_SYSTEM = (
    "你是游戏策划助手。请用中文简洁描述参考图中的主体：外观轮廓、主色（十六进制 #rrggbb）、"
    "可识别部件、材质与适合在游戏里承担的角色。只输出中文描述文本。"
)

_PLAN_SYSTEM = (
    "你是 3D 小游戏策划。根据参考图描述和创作者的玩法文字，用中文输出严格 JSON 方案。"
    "字段必须包含：title, subject, features, color(#rrggbb), role(player|item|vehicle|enemy), "
    "actions, core_action(bool, 只在必须有独立骨骼或部件动画才能实现玩法时为 true，普通移动、驾驶、拾取均为 false), mechanic(collect|unlock|race|avoid), camera(follow|top), "
    "world, controls, goal, rules, success, failure, restart, speed(number, m/s), "
    "duration(int, 秒), count(int), checks(string 数组), reductions。"
    "规则：图片决定主体特征，文字决定玩法功能；默认 item 开锁、enemy 躲避、vehicle 竞速、player 收集；"
    "所有文本使用中文；只输出 JSON 对象，不要输出解释或 Markdown。"
)

_CODE_SYSTEM = (
    "你是 Godot 4.4 GDScript 专家。只输出函数体代码，不要输出 func 签名、解释或 Markdown 代码块。"
    "函数签名为 func tick(delta: float) -> void:，可访问变量 game（主节点），"
    "game.player (Node3D)、game.speed (float)、game.score (int)、game.time_left (float)、"
    "game.finish(won: bool)、game.subject (Node3D)。"
    "不要读取密钥、不要联网、不要访问文件、不要使用其他未约定 API。"
)


def _truncate(text: Any, limit: int) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit]


def plan(root: Path, pid: str, op: str, image: Path, prompt: str) -> dict[str, Any]:
    """Plan a small game from a reference image and a text prompt."""
    _validate_pid(pid)
    _validate_op(op)
    s = _get_settings(root)
    if s.get("mode") != "live":
        return _offline_plan(Path(image), prompt)
    _require_auth(s, "plan")
    image_path = Path(image)

    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            cached = _get_result(conn, pid, f"plan:{op}")
        if cached is not _MISSING:
            return cached
    if not image_path.exists():
        raise ValueError(f"找不到参考图：{image_path}")

    prompt_text = _truncate(prompt, 3000)
    fallback = _offline_plan(image_path, prompt_text)
    data_uri = _image_data_uri(image_path)
    vision_messages = [
        {"role": "system", "content": _VISION_SYSTEM},
        {
            "role": "user",
            "content": [
                {
                    "type": "text",
                    "text": (
                        "请分析这张参考图的主体特征，并参考创作者玩法文字："
                        + (prompt_text or "（无额外文字）")
                    ),
                },
                {"type": "image_url", "image_url": {"url": data_uri}},
            ],
        },
    ]
    vision_text = _openai_call(
        root,
        pid,
        f"{op}:vision",
        str(s.get("vision_model")),
        vision_messages,
        VISION_OUTPUT_TOKENS,
        "vision",
        f"vision:{op}",
        lambda content: content.strip() or fallback["features"],
        s,
    )

    if (Path(root) / "projects" / pid / "stop").exists():
        raise InterruptedError()
    plan_messages = [
        {"role": "system", "content": _PLAN_SYSTEM},
        {
            "role": "user",
            "content": (
                "创作者玩法文字：\n"
                + (prompt_text or "（未填写，请给出稳妥的默认玩法）")
                + "\n\n参考图视觉描述：\n"
                + _truncate(vision_text, 6000)
                + "\n\n本地提取的主色参考："
                + fallback["color"]
                + "\n请输出完整 JSON 方案。"
            ),
        },
    ]

    def _process_plan(content: str) -> dict[str, Any]:
        raw = _parse_json_object(content)
        return _normalize_plan(raw, fallback)

    return _openai_call(
        root,
        pid,
        f"{op}:plan",
        str(s.get("plan_model")),
        plan_messages,
        PLAN_OUTPUT_TOKENS,
        "plan",
        f"plan:{op}",
        _process_plan,
        s,
    )


def _extract_gs_body(text: str) -> str:
    raw = (text or "").strip()
    fence = re.search(
        r"```(?:gdscript|gds|python)?\s*\n?(.*?)```",
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if fence:
        raw = fence.group(1).strip("\n")
    lines = raw.splitlines()
    for index, line in enumerate(lines):
        if re.match(r"^\s*func\s+tick\s*\(", line):
            lines = lines[index + 1 :]
            break
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return ""
    body = textwrap.dedent("\n".join(lines))
    return body.strip("\n")


def code(
    root: Path,
    pid: str,
    op: str,
    plan: dict[str, Any],
    instruction: str,
    context: str,
) -> str:
    """Return only a GDScript tick() function body, or '' offline."""
    _validate_pid(pid)
    _validate_op(op)
    s = _get_settings(root)
    if s.get("mode") != "live":
        return ""
    _require_auth(s, "code")
    plan_json = _truncate(json.dumps(plan or {}, ensure_ascii=False), 6000)
    instruction_text = _truncate(instruction, 3000)
    context_text = _truncate(context, 6000)
    messages = [
        {"role": "system", "content": _CODE_SYSTEM},
        {
            "role": "user",
            "content": (
                "当前方案 JSON：\n"
                + plan_json
                + "\n\n修改指令：\n"
                + (instruction_text or "按方案实现核心规则")
                + "\n\n工程上下文：\n"
                + (context_text or "（无）")
                + "\n请只输出 func tick(delta: float) -> void: 的函数体代码。"
            ),
        },
    ]

    def _process_code(content: str) -> str:
        body = _extract_gs_body(content)
        if not body.strip():
            raise ValueError("编程模型未返回可用的 GDScript 函数体")
        return body

    return _openai_call(
        root,
        pid,
        op,
        str(s.get("code_model")),
        messages,
        CODE_OUTPUT_TOKENS,
        "code",
        f"code:{op}",
        _process_code,
        s,
    )


# ---------------------------------------------------------------------------
# Meshy helpers
# ---------------------------------------------------------------------------


def _cache_file(root: Path, pid: str, op: str) -> Path:
    pid_hash = hashlib.sha256(pid.encode("utf-8")).hexdigest()[:24]
    op_hash = hashlib.sha256(op.encode("utf-8")).hexdigest()[:32]
    return Path(root) / "cache" / pid_hash / f"{op_hash}.glb"


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _deliver(cache_path: Path, dest_path: Path) -> None:
    try:
        data = cache_path.read_bytes()
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"读取本地模型缓存失败：{exc}") from None
    try:
        _write_atomic(dest_path, data)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"写入模型目标文件失败：{exc}") from None


def _task_status(data: dict[str, Any]) -> str:
    status = data.get("status")
    if not isinstance(status, str):
        return ""
    return status.strip().upper()


def _meshy_error_msg(err: Any) -> str:
    if isinstance(err, dict):
        message = err.get("message") or err.get("detail") or err.get("code")
        if message:
            return str(message)[:200]
        try:
            return json.dumps(err, ensure_ascii=False)[:200]
        except Exception:
            return "未知错误"
    if err:
        return str(err)[:200]
    return "未知错误"


def _meshy_fetch(s: dict[str, Any], task_id: str) -> dict[str, Any]:
    key = str(s.get("meshy_key") or "").strip()
    resp = requests.get(
        f"{MESHY_TASKS_URL}/{task_id}",
        headers={"Authorization": f"Bearer {key}"},
        timeout=30,
    )
    status_code = getattr(resp, "status_code", 200)
    if not isinstance(status_code, int):
        status_code = 200
    if status_code < 200 or status_code >= 300:
        body = _safe_resp_text(resp, key)
        raise RuntimeError(f"HTTP {status_code}: {body}")
    data = resp.json()
    if not isinstance(data, dict):
        raise RuntimeError("Meshy 响应格式异常")
    if isinstance(data.get("output"), dict):
        data["model_urls"] = data["output"].get("model_urls", {})
    return data


def _download_bytes(url: str) -> bytes:
    resp = requests.get(url, timeout=120)
    status_code = getattr(resp, "status_code", 200)
    if not isinstance(status_code, int):
        status_code = 200
    if status_code < 200 or status_code >= 300:
        raise RuntimeError(f"HTTP {status_code}")
    content = getattr(resp, "content", None)
    if not isinstance(content, (bytes, bytearray)) or len(content) == 0:
        raise RuntimeError("下载内容为空")
    return bytes(content)


def _poll_mesh(
    root: Path,
    pid: str,
    op: str,
    s: dict[str, Any],
    task_id: str,
    dest_path: Path,
    cache_path: Path,
) -> bool:
    try:
        data = _meshy_fetch(s, task_id)
    except Exception as exc:  # noqa: BLE001 - transient poll errors keep pending
        raise Pending(
            f"Meshy 任务状态暂时无法查询（{type(exc).__name__}），保留预留，稍后重试"
        ) from None
    status = _task_status(data)
    if status == "SUCCEEDED":
        urls = data.get("model_urls")
        if not isinstance(urls, dict):
            urls = {}
        glb_url = urls.get("glb") if isinstance(urls, dict) else None
        consumed = data.get("consumed_credits")
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _update_extra(
                    conn,
                    pid,
                    op,
                    {
                        "task_status": status,
                        "model_urls": urls,
                        "consumed_credits": consumed,
                    },
                )
        if not isinstance(glb_url, str) or not glb_url.strip():
            raise Pending("Meshy 任务已完成但尚未返回 GLB 下载地址，保留预留，稍后重试")
        try:
            content = _download_bytes(glb_url)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(
                f"下载 Meshy 模型失败，任务已完成但文件未保存，请稍后重试：{type(exc).__name__}"
            ) from None
        try:
            _write_atomic(cache_path, content)
            _write_atomic(dest_path, content)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"保存 Meshy 模型失败：{exc}") from None
        if consumed is not None:
            amount: float | None = None
            try:
                candidate = float(consumed)
                if math.isfinite(candidate) and candidate >= 0:
                    amount = candidate
            except Exception:
                amount = None
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    if amount is None:
                        _update_extra(
                            conn,
                            pid,
                            op,
                            {"note": "consumed_credits 无效，保留预留待对账"},
                        )
                    else:
                        _settle(
                            conn,
                            pid,
                            op,
                            amount,
                            task_id=task_id,
                            note="Meshy 任务结算",
                            extra_updates={"task_status": status, "model_urls": urls},
                        )
        else:
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    _update_extra(
                        conn,
                        pid,
                        op,
                        {"note": "模型已下载，等待 consumed_credits 对账"},
                    )
        return True
    if status in ("FAILED", "CANCELED", "CANCELLED"):
        err = data.get("task_error") or data.get("error") or {}
        message = _meshy_error_msg(err)
        consumed = data.get("consumed_credits")
        charged: float | None = None
        if consumed is not None:
            try:
                candidate = float(consumed)
                if math.isfinite(candidate) and candidate > 0:
                    charged = candidate
            except Exception:
                charged = None
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                if consumed is None:
                    _mark_unknown(conn, pid, op, "等待失败任务的净扣费回执")
                elif charged is not None:
                    _settle(
                        conn,
                        pid,
                        op,
                        charged,
                        task_id=task_id,
                        note=f"Meshy 任务{status}，按实际扣费入账",
                        extra_updates={"task_status": status},
                    )
                else:
                    _fail(
                        conn,
                        pid,
                        op,
                        note=f"Meshy 任务{status}：{message}",
                        extra_updates={"task_status": status},
                    )
        if consumed is None:
            raise ValueError("任务失败，净扣费未返回，保留预留待核对")
        if charged is not None:
            raise ValueError(
                f"Meshy 任务失败（{status}）：{message}。已按实际扣费 {_fmt(charged)} 入账。"
            )
        raise ValueError(f"Meshy 任务失败（{status}）：{message}。已释放预留。")
    if status in ("PENDING", "IN_PROGRESS", "QUEUED", "RUNNING", ""):
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _update_extra(conn, pid, op, {"task_status": status or "PENDING"})
        raise Pending(f"Meshy 任务仍在处理中（{status or 'PENDING'}），请稍后继续查询。")
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            _update_extra(conn, pid, op, {"task_status": status})
    raise Pending(f"Meshy 任务状态未知（{status}），保留预留，稍后继续查询。")


def mesh(root: Path, pid: str, op: str, image: Path, dest: Path) -> bool:
    """Generate a textured GLB from one image via Meshy; offline returns False."""
    _validate_pid(pid)
    _validate_op(op)
    s = _get_settings(root)
    if s.get("mode") != "live":
        return False
    _require_auth(s, "meshy")
    key = str(s.get("meshy_key") or "").strip()
    image_path = Path(image)
    dest_path = Path(dest)
    cache_path = _cache_file(root, pid, op)

    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            row = _get_row(conn, pid, op)
            row_dict = dict(row) if row is not None else None

    if cache_path.exists():
        if row_dict is None or row_dict["status"] == "settled":
            _deliver(cache_path, dest_path)
            return True
        if row_dict["status"] in ACTIVE_STATUSES:
            task_id = row_dict.get("task_id")
            if task_id:
                try:
                    data = _meshy_fetch(s, str(task_id))
                except Exception:  # noqa: BLE001 - asset already cached locally
                    _deliver(cache_path, dest_path)
                    return True
                status = _task_status(data)
                if status == "SUCCEEDED":
                    urls = data.get("model_urls")
                    if not isinstance(urls, dict):
                        urls = {}
                    consumed = data.get("consumed_credits")
                    with _DB_LOCK, closing(_connect(root)) as conn:
                        with _tx(conn):
                            _update_extra(
                                conn,
                                pid,
                                op,
                                {
                                    "task_status": status,
                                    "model_urls": urls,
                                    "consumed_credits": consumed,
                                },
                            )
                            if consumed is not None:
                                try:
                                    amount = float(consumed)
                                except Exception:
                                    amount = None
                                if amount is not None and math.isfinite(amount) and amount >= 0:
                                    _settle(
                                        conn,
                                        pid,
                                        op,
                                        amount,
                                        task_id=str(task_id),
                                        note="Meshy 任务结算",
                                        extra_updates={
                                            "task_status": status,
                                            "model_urls": urls,
                                        },
                                    )
                    _deliver(cache_path, dest_path)
                    return True
                if status in ("FAILED", "CANCELED", "CANCELLED"):
                    with _DB_LOCK, closing(_connect(root)) as conn:
                        with _tx(conn):
                            _fail(
                                conn,
                                pid,
                                op,
                                note=f"Meshy 任务{status}",
                                extra_updates={"task_status": status},
                            )
                    raise ValueError(f"Meshy 任务失败（{status}），已释放预留。")
            _deliver(cache_path, dest_path)
            return True
        # Failed row with cached file (should not normally happen): deliver.
        _deliver(cache_path, dest_path)
        return True

    if row_dict is not None and row_dict["status"] == "settled":
        task_id = row_dict.get("task_id")
        if not task_id:
            raise ValueError("该操作已结算但缺少模型文件，且没有任务标识可重新下载")
        try:
            data = _meshy_fetch(s, str(task_id))
        except Exception as exc:  # noqa: BLE001
            raise ValueError(f"重新获取 Meshy 模型失败：{type(exc).__name__}") from None
        status = _task_status(data)
        urls = data.get("model_urls")
        if status == "SUCCEEDED" and isinstance(urls, dict) and isinstance(urls.get("glb"), str):
            try:
                content = _download_bytes(urls["glb"])
                _write_atomic(cache_path, content)
                _write_atomic(dest_path, content)
            except Exception as exc:  # noqa: BLE001
                raise ValueError(f"重新下载 Meshy 模型失败：{type(exc).__name__}") from None
            return True
        raise ValueError("该操作已结算，但 Meshy 任务尚无可用模型文件，请稍后重试")

    if row_dict is not None and row_dict["status"] in ACTIVE_STATUSES:
        task_id = row_dict.get("task_id")
        if not task_id:
            raise ValueError(
                f"操作 {op} 的提交回执不明，已保留预留，不会重复提交。"
                "请先对账或使用 settle_manual 确认实际费用。"
            )
        return _poll_mesh(root, pid, op, s, str(task_id), dest_path, cache_path)

    # New attempt (row missing or previous failed).
    if not image_path.exists():
        raise ValueError(f"找不到参考图：{image_path}")
    data_uri = _image_data_uri(image_path)
    amount = s.get("meshy_price")
    if not _is_number(amount) or float(amount) < 30:
        raise ValueError("Meshy 7.5 带贴图报价低于 30 积分，请核对价格后继续")
    amount = float(amount)
    row_dict = None
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            if (Path(root) / "projects" / pid / "stop").exists():
                raise InterruptedError()
            if _read_settings(conn) != s:
                raise ValueError("设置发生变化，请重新检查后继续")
            row = _get_row(conn, pid, op)
            meta = {"kind": "mesh", "model": "image-to-3d"}
            if row is None:
                _check_budget(conn, pid, "meshy", amount)
                _insert_pending(conn, pid, op, "meshy", amount, meta)
            elif row["status"] == "failed":
                _check_budget(conn, pid, "meshy", amount)
                _reset_pending(conn, pid, op, amount, meta)
            elif row["status"] in ACTIVE_STATUSES:
                row_dict = dict(row)
            elif row["status"] == "settled":
                row_dict = dict(row)
            else:
                raise ValueError(f"操作 {op} 状态异常：{row['status']}")
    if row_dict is not None:
        # Another concurrent call created the ledger row while we read the image.
        if row_dict["status"] == "settled":
            return mesh(root, pid, op, image_path, dest_path)
        task_id = row_dict.get("task_id")
        if not task_id:
            raise ValueError(
                f"操作 {op} 的提交回执不明，已保留预留，不会重复提交。"
                "请先对账或使用 settle_manual 确认实际费用。"
            )
        return _poll_mesh(root, pid, op, s, str(task_id), dest_path, cache_path)

    try:
        resp = requests.post(
            MESHY_CREATE_URL,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json={
                "image_url": data_uri,
                "ai_model": "meshy-7.5",
                "should_texture": True,
                "texture_model": "meshy-7",
                "target_formats": ["glb"],
            },
            timeout=90,
        )
    except (requests.RequestException, OSError, TimeoutError) as exc:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, f"提交网络异常：{type(exc).__name__}")
        raise ValueError(
            f"提交 Meshy 任务时网络异常，回执不明，已保留预留等待对账：{type(exc).__name__}"
        ) from None

    status_code = getattr(resp, "status_code", 200)
    if not isinstance(status_code, int):
        status_code = 200
    if status_code < 200 or status_code >= 300:
        body = _safe_resp_text(resp, key)
        if status_code == 408 or status_code >= 500:
            with _DB_LOCK, closing(_connect(root)) as conn:
                with _tx(conn):
                    _mark_unknown(conn, pid, op, f"HTTP {status_code}，回执不明：{body}")
            raise ValueError(
                f"Meshy 服务返回 HTTP {status_code}，回执不明，已保留预留等待对账：{body}"
            )
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _fail(conn, pid, op, f"Meshy HTTP {status_code}：{body}")
        raise ValueError(f"Meshy 请求失败（HTTP {status_code}）：{body}")

    try:
        data = resp.json()
    except Exception:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, "提交响应无法解析")
        raise ValueError("Meshy 提交响应无法解析，回执不明，已保留预留等待对账") from None
    task_id = None
    if isinstance(data, dict):
        candidate = data.get("result") or data.get("id")
        if isinstance(candidate, str) and candidate.strip():
            task_id = candidate.strip()
    if not task_id:
        with _DB_LOCK, closing(_connect(root)) as conn:
            with _tx(conn):
                _mark_unknown(conn, pid, op, "Meshy 未返回任务标识")
        raise ValueError("Meshy 未返回任务标识，回执不明，已保留预留等待对账")
    with _DB_LOCK, closing(_connect(root)) as conn:
        with _tx(conn):
            _set_task_id(conn, pid, op, task_id, {"note": "任务已提交"})
    return _poll_mesh(root, pid, op, s, task_id, dest_path, cache_path)


# ---------------------------------------------------------------------------
# Non-billable checks
# ---------------------------------------------------------------------------


def check(root: Path) -> dict[str, str]:
    """Check provider configuration without making billable requests."""
    s = _get_settings(root)
    if s.get("mode") != "live":
        return {
            "openai": "离线模式：使用本地规划与规则，不调用 OpenAI，不产生费用。",
            "meshy": "离线模式：不调用 Meshy，不产生积分费用。",
        }
    key = str(s.get("openai_key") or "").strip()
    openai_issues: list[str] = []
    if not key:
        openai_issues.append("未配置 OpenAI API Key")
    if not s.get("allow_plan") and not s.get("allow_code"):
        openai_issues.append("未授权规划/看图或编程")
    if openai_issues:
        openai_status = "；".join(openai_issues)
    else:
        try:
            resp = requests.get(
                OPENAI_MODELS_URL,
                headers={"Authorization": f"Bearer {key}"},
                timeout=8,
            )
            status_code = getattr(resp, "status_code", 0)
            if isinstance(status_code, int) and 200 <= status_code < 300:
                openai_status = (
                    f"可用：模型 {s.get('vision_model')} / {s.get('plan_model')} / "
                    f"{s.get('code_model')} 已配置（非计费检查）"
                )
            else:
                openai_status = (
                    f"检查失败：OpenAI 返回 HTTP {status_code}（{_safe_resp_text(resp, key)}）"
                )
        except Exception as exc:  # noqa: BLE001
            openai_status = f"检查失败：无法连接 OpenAI（{type(exc).__name__}）"

    meshy_key = str(s.get("meshy_key") or "").strip()
    if not meshy_key:
        meshy_status = "未配置 Meshy API Key"
    elif not s.get("allow_meshy"):
        meshy_status = "未授权 Meshy 生成（allow_meshy 未开启）"
    else:
        try:
            resp = requests.get(
                MESHY_TASKS_URL + "?type=image-to-3d&page_size=1",
                headers={"Authorization": f"Bearer {meshy_key}"},
                timeout=8,
            )
            status_code = getattr(resp, "status_code", 0)
            if isinstance(status_code, int) and 200 <= status_code < 300:
                meshy_status = (
                    f"可用：积分单价按设置 {_fmt(s.get('meshy_price'))} 积分/次（非计费检查）"
                )
            else:
                meshy_status = (
                    f"检查失败：Meshy 返回 HTTP {status_code}（{_safe_resp_text(resp, meshy_key)}）"
                )
        except Exception as exc:  # noqa: BLE001
            meshy_status = f"检查失败：无法连接 Meshy（{type(exc).__name__}）"
    return {"openai": openai_status, "meshy": meshy_status}
