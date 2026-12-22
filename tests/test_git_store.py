"""Per-project Git repository, version history, diff and rollback tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend import git_store


def _write(work: Path, rel: str, content: str) -> None:
    path = work / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_init_repo_creates_initial_commit_and_versions(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write(work, "project.godot", "config_version=5\n")
    _write(work, "scripts/main.gd", "extends Node3D\n")
    info = git_store.init_repo(work)
    assert info is not None
    assert info["n"] == 1
    assert info["message"] == "v1: 初始化工程"
    assert len(info["sha"]) == 40
    assert info["sha"] == git_store.head_sha(work)
    assert info["short_sha"] == git_store.head_short_sha(work)
    assert (work / ".git").is_dir()
    assert ".godot/" in (work / ".gitignore").read_text(encoding="utf-8")
    versions = git_store.list_versions(work)
    assert len(versions) == 1
    assert versions[0]["n"] == 1
    assert versions[0]["sha"] == info["sha"]

    again = git_store.init_repo(work)
    assert again is not None
    assert again["sha"] == info["sha"]
    assert len(git_store.list_versions(work)) == 1


def test_commits_diff_and_non_destructive_rollback(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write(work, "project.godot", "config_version=5\n")
    _write(work, "scripts/main.gd", "extends Node3D\n# v1\n")
    _write(work, "README.txt", "keep me\n")
    first = git_store.init_repo(work)
    assert first is not None
    first_sha = first["sha"]
    assert not git_store.has_uncommitted_changes(work)
    assert git_store.commit_turn(work, "v2: no change") is None

    _write(work, "scripts/main.gd", "extends Node3D\n# v2\n")
    _write(work, "new_note.txt", "added in v2\n")
    (work / "README.txt").unlink()
    assert git_store.has_uncommitted_changes(work)
    second = git_store.commit_turn(work, "v2: 修改场景")
    assert second is not None
    assert second["n"] == 2
    assert second["message"] == "v2: 修改场景"
    assert not git_store.has_uncommitted_changes(work)
    assert git_store.commit_turn(work, "noop") is None

    versions = git_store.list_versions(work)
    assert [item["n"] for item in versions] == [2, 1]
    assert versions[0]["sha"] == second["sha"]
    assert versions[1]["sha"] == first_sha

    diff = git_store.get_diff(work, second["sha"])
    assert "v2: 修改场景" in diff
    assert "new_note.txt" in diff
    assert "+added in v2" in diff
    assert "# v2" in diff
    first_diff = git_store.get_diff(work, first_sha[:8])
    assert "v1: 初始化工程" in first_diff
    assert "scripts/main.gd" in first_diff

    with pytest.raises(ValueError):
        git_store.get_diff(work, "not-a-sha")
    with pytest.raises(FileNotFoundError):
        git_store.get_diff(work, "deadbeef")

    rollback = git_store.rollback_to(work, first_sha)
    assert rollback["changed"] is True
    assert rollback["target_sha"] == first_sha
    assert rollback["n"] == 3
    assert "回退至" in rollback["message"]
    assert (work / "scripts/main.gd").read_text(encoding="utf-8") == "extends Node3D\n# v1\n"
    assert (work / "README.txt").read_text(encoding="utf-8") == "keep me\n"
    assert not (work / "new_note.txt").exists()
    assert len(git_store.list_versions(work)) == 3
    assert git_store.get_diff(work, second["sha"]) != ""

    noop = git_store.rollback_to(work, first_sha)
    assert noop["changed"] is False
    assert len(git_store.list_versions(work)) == 3


def test_list_files_excludes_git_and_godot(tmp_path: Path) -> None:
    work = tmp_path / "work"
    _write(work, "project.godot", "config_version=5\n")
    _write(work, "scripts/main.gd", "extends Node3D\n")
    _write(work, "assets/models/hero.glb", "glb")
    _write(work, ".godot/cache.bin", "cache")
    git_store.init_repo(work)
    _write(work, ".git/ignored.txt", "ignored")
    files = git_store.list_files(work)
    paths = [item["path"] for item in files]
    assert paths == sorted(paths)
    assert "project.godot" in paths
    assert "scripts/main.gd" in paths
    assert "assets/models/hero.glb" in paths
    assert all(not path.startswith((".git/", ".godot/")) for path in paths)
    assert all(set(item) >= {"path", "name", "size", "ext"} for item in files)
    gd = next(item for item in files if item["path"] == "scripts/main.gd")
    assert gd["ext"] == "gd"
    assert gd["size"] > 0


def test_git_helpers_handle_missing_repo_and_bad_commits(tmp_path: Path) -> None:
    work = tmp_path / "not-a-repo"
    work.mkdir()
    assert git_store.list_versions(work) == []
    assert git_store.list_files(work) == []
    assert git_store.has_uncommitted_changes(work) is False
    assert git_store.head_sha(work) is None
    assert git_store.head_short_sha(work) is None
    with pytest.raises(ValueError):
        git_store.commit_turn(work, "should fail")
    with pytest.raises(ValueError):
        git_store.get_diff(work, "abc1234")
    with pytest.raises(ValueError):
        git_store.rollback_to(work, "abc1234")

    git_store.init_repo(work)
    with pytest.raises(ValueError):
        git_store.get_diff(work, "xyz")
    with pytest.raises(ValueError):
        git_store.rollback_to(work, "")
