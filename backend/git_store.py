"""Per-project local Git repository management (inside ``work/``)."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

GIT_NAME = "Zaojingtai Studio"
GIT_EMAIL = "studio@local"
_SHA_RE = re.compile(r"^[0-9a-fA-F]{4,40}$")
_SEP = "\x1f"
_REC = "\x1e"
MAX_DIFF_CHARS = 40000


class GitError(RuntimeError):
    """Raised when a git command fails unexpectedly."""


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("LC_ALL", "C.UTF-8")
    return env


def _run(work_dir: str | os.PathLike[str], args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["git", "-c", "core.quotepath=false", *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(work_dir),
            env=_env(),
            capture_output=True,
            check=False,
            text=True,
            errors="replace",
            timeout=60,
        )
    except FileNotFoundError:
        raise GitError("系统缺少 git 命令") from None
    except subprocess.TimeoutExpired:
        raise GitError("Git 命令执行超时") from None
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-500:]
        raise GitError(detail or f"Git 命令失败：{' '.join(args)}")
    return proc


def _is_repo(work_dir: Path) -> bool:
    return (work_dir / ".git").exists()


def _require_repo(work_dir: Path) -> None:
    if not _is_repo(work_dir):
        raise ValueError("工程尚未初始化 Git 仓库")


def _has_commits(work_dir: Path) -> bool:
    proc = _run(work_dir, ["rev-parse", "--verify", "--quiet", "HEAD"], check=False)
    return proc.returncode == 0


def _ensure_gitignore(work_dir: Path) -> None:
    path = work_dir / ".gitignore"
    if path.is_file():
        text = path.read_text(encoding="utf-8", errors="replace")
    else:
        text = ""
    lines = {line.strip() for line in text.splitlines()}
    if ".godot/" not in lines and ".godot" not in lines:
        if text and not text.endswith("\n"):
            text += "\n"
        text += ".godot/\n"
        path.write_text(text, encoding="utf-8")


def init_repo(work_dir: str | os.PathLike[str]) -> dict[str, Any] | None:
    """Initialize the project repo with an initial ``v1`` commit."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    if not _is_repo(work):
        proc = _run(work, ["init", "-q", "-b", "main"], check=False)
        if proc.returncode != 0:
            _run(work, ["init", "-q"])
            _run(work, ["symbolic-ref", "HEAD", "refs/heads/main"], check=False)
    _run(work, ["config", "user.name", GIT_NAME])
    _run(work, ["config", "user.email", GIT_EMAIL])
    _ensure_gitignore(work)
    _run(work, ["add", "-A"])
    if _has_commits(work):
        staged = _run(work, ["diff", "--cached", "--quiet"], check=False)
        if staged.returncode == 0:
            return _head_info(work)
    else:
        staged = _run(work, ["diff", "--cached", "--quiet"], check=False)
    _run(
        work,
        [
            "-c",
            f"user.name={GIT_NAME}",
            "-c",
            f"user.email={GIT_EMAIL}",
            "commit",
            "-q",
            "-m",
            "v1: 初始化工程",
        ],
    )
    return _head_info(work)


def _commit_info(work: Path, sha: str, message: str, timestamp: str, files_changed: list[str]) -> dict[str, Any]:
    short = _run(work, ["rev-parse", "--short", sha]).stdout.strip()
    count = _run(work, ["rev-list", "--count", sha]).stdout.strip()
    try:
        n = int(count)
    except ValueError:
        n = 0
    return {
        "n": n,
        "sha": sha,
        "short_sha": short,
        "message": message,
        "timestamp": timestamp,
        "files_changed": files_changed,
    }


def _head_info(work: Path) -> dict[str, Any] | None:
    if not _has_commits(work):
        return None
    proc = _run(work, ["log", "-1", f"--format=%H{_SEP}%s{_SEP}%cI"])
    parts = proc.stdout.strip().split(_SEP)
    if len(parts) < 3:
        return None
    sha, message, timestamp = parts[0], parts[1], parts[2]
    files = _changed_files(work, sha)
    return _commit_info(work, sha, message, timestamp, files)


def _changed_files(work: Path, sha: str) -> list[str]:
    proc = _run(work, ["diff-tree", "--no-commit-id", "--name-only", "-r", "-z", sha], check=False)
    if proc.returncode != 0:
        return []
    return [name for name in proc.stdout.split("\0") if name]


def commit_turn(work_dir: str | os.PathLike[str], message: str) -> dict[str, Any] | None:
    """Stage all changes and create a commit if the working tree is dirty."""
    work = Path(work_dir)
    _require_repo(work)
    text = str(message or "").strip() or "更新工程"
    _run(work, ["add", "-A"])
    if _has_commits(work):
        staged = _run(work, ["diff", "--cached", "--quiet"], check=False)
        if staged.returncode == 0:
            return None
    _run(
        work,
        [
            "-c",
            f"user.name={GIT_NAME}",
            "-c",
            f"user.email={GIT_EMAIL}",
            "commit",
            "-q",
            "-m",
            text,
        ],
    )
    info = _head_info(work)
    if info is None:
        return None
    info["message"] = text
    return info


def has_uncommitted_changes(work_dir: str | os.PathLike[str]) -> bool:
    work = Path(work_dir)
    if not _is_repo(work):
        return False
    proc = _run(work, ["status", "--porcelain"], check=False)
    return bool(proc.stdout.strip())


def list_versions(work_dir: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """List commits newest-first with chronological version numbers (v1 = initial)."""
    work = Path(work_dir)
    if not _is_repo(work) or not _has_commits(work):
        return []
    proc = _run(work, ["log", f"--format=%H{_SEP}%h{_SEP}%s{_SEP}%cI{_REC}"])
    records: list[dict[str, Any]] = []
    for chunk in proc.stdout.split(_REC):
        cleaned = chunk.strip("\n")
        if not cleaned.strip():
            continue
        parts = cleaned.split(_SEP)
        if len(parts) < 4:
            continue
        records.append(
            {
                "sha": parts[0],
                "short_sha": parts[1],
                "message": parts[2],
                "timestamp": parts[3].strip(),
            }
        )
    total = len(records)
    versions: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        versions.append(
            {
                "n": total - index,
                "sha": record["sha"],
                "short_sha": record["short_sha"],
                "message": record["message"],
                "timestamp": record["timestamp"],
            }
        )
    return versions


def _resolve_commit(work: Path, commit_sha: str) -> str:
    raw = str(commit_sha or "").strip()
    if not _SHA_RE.fullmatch(raw):
        raise ValueError("提交 SHA 无效")
    proc = _run(work, ["rev-parse", "--verify", "--quiet", f"{raw}^{{commit}}"], check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise FileNotFoundError(f"提交不存在：{raw}")
    return proc.stdout.strip()


def get_diff(work_dir: str | os.PathLike[str], commit_sha: str) -> str:
    """Return ``git show --stat --patch`` output (text only, capped at 40 KB)."""
    work = Path(work_dir)
    _require_repo(work)
    full = _resolve_commit(work, commit_sha)
    proc = _run(
        work,
        [
            "show",
            "--stat",
            "--patch",
            "--no-color",
            "--no-ext-diff",
            "--format=fuller",
            full,
        ],
    )
    text = proc.stdout or ""
    if len(text) > MAX_DIFF_CHARS:
        return text[:MAX_DIFF_CHARS] + "\n…（差异过长，已截断）"
    return text


def _tree_files(work: Path, rev: str) -> set[str]:
    proc = _run(work, ["ls-tree", "-r", "-z", "--name-only", rev], check=False)
    if proc.returncode != 0:
        return set()
    return {name for name in proc.stdout.split("\0") if name}


def rollback_to(work_dir: str | os.PathLike[str], commit_sha: str) -> dict[str, Any]:
    """Restore the working tree to an old commit and record a new rollback commit."""
    work = Path(work_dir)
    _require_repo(work)
    target = _resolve_commit(work, commit_sha)
    short = _run(work, ["rev-parse", "--short", target]).stdout.strip() or target[:7]
    _run(work, ["checkout", target, "--", "."])
    head_files = _tree_files(work, "HEAD")
    target_files = _tree_files(work, target)
    work_resolved = work.resolve()
    for rel in sorted(head_files - target_files):
        path = (work_resolved / rel).resolve()
        if work_resolved not in path.parents:
            continue
        if path.is_file() or path.is_symlink():
            path.unlink()
    _run(work, ["add", "-A"])
    staged = _run(work, ["diff", "--cached", "--quiet"], check=False)
    if staged.returncode == 0:
        info = _head_info(work) or {}
        info.update({"changed": False, "target": short, "target_sha": target})
        return info
    info = commit_turn(work, f"回退至 {short}") or {}
    info.update({"changed": True, "target": short, "target_sha": target})
    return info


def list_files(work_dir: str | os.PathLike[str]) -> list[dict[str, Any]]:
    """Flat, sorted file listing excluding ``.git/`` and ``.godot/``."""
    work = Path(work_dir)
    if not work.is_dir():
        return []
    skip_dirs = {".git", ".godot"}
    files: list[dict[str, Any]] = []
    for root, dirs, names in os.walk(work):
        dirs[:] = sorted(d for d in dirs if d not in skip_dirs)
        root_path = Path(root)
        for name in sorted(names):
            path = root_path / name
            if path.is_symlink() or not path.is_file():
                continue
            try:
                size = path.stat().st_size
            except OSError:
                size = 0
            rel = path.relative_to(work).as_posix()
            files.append(
                {
                    "path": rel,
                    "name": name,
                    "size": size,
                    "ext": path.suffix.lower().lstrip("."),
                }
            )
    files.sort(key=lambda item: item["path"])
    return files


def head_sha(work_dir: str | os.PathLike[str]) -> str | None:
    work = Path(work_dir)
    if not _is_repo(work) or not _has_commits(work):
        return None
    proc = _run(work, ["rev-parse", "HEAD"], check=False)
    return proc.stdout.strip() or None


def head_short_sha(work_dir: str | os.PathLike[str]) -> str | None:
    work = Path(work_dir)
    if not _is_repo(work) or not _has_commits(work):
        return None
    proc = _run(work, ["rev-parse", "--short", "HEAD"], check=False)
    return proc.stdout.strip() or None
