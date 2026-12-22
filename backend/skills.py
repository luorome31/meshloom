"""On-demand Godot 4.4 domain skills registry."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import REPO_ROOT

SKILLS_DIR = REPO_ROOT / "skills"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")


def _skills_root() -> Path:
    return SKILLS_DIR


def _parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    lines = text.splitlines()
    meta: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip().strip("\"'")
    return meta


def _first_heading(text: str) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return ""


def _load_index() -> list[dict[str, Any]]:
    index_path = _skills_root() / "index.json"
    if not index_path.is_file():
        return []
    try:
        raw = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries: list[Any]
    if isinstance(raw, list):
        entries = raw
    elif isinstance(raw, dict):
        if isinstance(raw.get("skills"), list):
            entries = raw["skills"]
        else:
            entries = []
            for name, info in raw.items():
                if isinstance(info, dict):
                    item = dict(info)
                    item.setdefault("name", name)
                    entries.append(item)
                elif isinstance(info, str):
                    entries.append({"name": name, "summary": info})
    else:
        entries = []
    normalized: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in entries:
        if isinstance(entry, str):
            entry = {"name": entry}
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or entry.get("id") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        normalized.append(
            {
                "name": name,
                "title": str(entry.get("title") or name),
                "category": str(entry.get("category") or "general"),
                "summary": str(entry.get("summary") or entry.get("description") or ""),
            }
        )
    return normalized


def _scan_skill_dirs() -> list[dict[str, Any]]:
    """Fallback when index.json is absent: derive metadata from SKILL.md files."""
    root = _skills_root()
    if not root.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for skill_md in sorted(root.glob("*/SKILL.md")):
        name = skill_md.parent.name
        if not _NAME_RE.fullmatch(name):
            continue
        try:
            content = skill_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        meta = _parse_frontmatter(content)
        summary = meta.get("summary") or meta.get("description") or ""
        if not summary:
            for line in content.splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith(("#", "---", "```")):
                    summary = stripped[:180]
                    break
        entries.append(
            {
                "name": name,
                "title": meta.get("title") or _first_heading(content) or name,
                "category": meta.get("category") or "general",
                "summary": summary,
            }
        )
    return entries


def list_skills() -> list[dict[str, Any]]:
    """List registered skills. Missing ``skills/index.json`` falls back to scanning SKILL.md."""
    entries = _load_index()
    if not entries:
        entries = _scan_skill_dirs()
    return entries


def _resolve_skill_name(name: str) -> str:
    candidate = str(name or "").strip()
    if candidate.lower().endswith("skill.md"):
        candidate = candidate[:-7].rstrip("/")
    candidate = candidate.removeprefix("skills/")
    candidate = candidate.strip("/")
    if not _NAME_RE.fullmatch(candidate):
        raise ValueError("技能名称无效")
    return candidate


def read_skill(name: str) -> dict[str, Any]:
    """Read ``skills/<name>/SKILL.md``. Raises ``FileNotFoundError`` if unknown."""
    skill_name = _resolve_skill_name(name)
    root = _skills_root().resolve()
    skill_dir = (root / skill_name).resolve()
    if skill_dir.parent != root:
        raise ValueError("技能名称无效")
    path = skill_dir / "SKILL.md"
    if not path.is_file():
        raise FileNotFoundError(f"技能不存在：{skill_name}")
    content = path.read_text(encoding="utf-8", errors="replace")
    meta = _parse_frontmatter(content)
    index_entry = next((item for item in _load_index() if item["name"] == skill_name), None)
    title = (
        (index_entry or {}).get("title")
        or meta.get("title")
        or _first_heading(content)
        or skill_name
    )
    return {"name": skill_name, "title": title, "content": content}
