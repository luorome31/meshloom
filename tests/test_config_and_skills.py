"""Settings persistence/redaction and Godot domain skill registry tests."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from backend import config, skills

EXPECTED_SKILL_NAMES = {
    "godot44-webgl-craft",
    "glb-asset-integration",
    "game-feel-juice",
    "archetype-adventure",
    "archetype-driving",
    "visual-qa-loop",
}


def test_default_settings_are_redacted_and_secret_fields_absent(tmp_path: Path) -> None:
    settings = config.get_settings(tmp_path)
    assert settings["llm_protocol"] == "openai"
    assert settings["llm_base_url"] == "https://api.openai.com/v1"
    assert settings["llm_model"] == "gpt-4o"
    assert settings["meshy_limit_credits"] == 100
    assert settings["auto_approve_plan"] is False
    assert settings["theme"] == "dark"
    assert settings["has_llm_key"] is False
    assert settings["has_meshy_key"] is False
    assert "llm_api_key" not in settings
    assert "meshy_api_key" not in settings
    raw = config.get_settings(tmp_path, redact=False)
    assert raw["llm_api_key"] == ""
    assert raw["meshy_api_key"] == ""
    assert not (tmp_path / "settings.json").exists()


def test_settings_update_persists_redacts_and_uses_0600_permissions(tmp_path: Path) -> None:
    data_dir = tmp_path / "nested" / "data"
    updated = config.update_settings(
        data_dir,
        {
            "llm_protocol": "anthropic",
            "llm_base_url": "https://api.example.com/v1/",
            "llm_api_key": "  sk-ant-secret  ",
            "llm_model": "claude-sonnet-4",
            "meshy_api_key": "msy-secret",
            "meshy_limit_credits": 60,
            "auto_approve_plan": "true",
            "theme": "light",
            "unknown_field": "ignored",
        },
    )
    assert updated["llm_protocol"] == "anthropic"
    assert updated["llm_base_url"] == "https://api.example.com/v1"
    assert updated["llm_model"] == "claude-sonnet-4"
    assert updated["meshy_limit_credits"] == 60
    assert updated["auto_approve_plan"] is True
    assert updated["theme"] == "light"
    assert updated["has_llm_key"] is True
    assert updated["has_meshy_key"] is True
    assert "llm_api_key" not in updated
    assert "meshy_api_key" not in updated
    assert "unknown_field" not in updated
    assert "sk-ant-secret" not in json.dumps(updated)
    assert "msy-secret" not in json.dumps(updated)

    settings_path = data_dir / "settings.json"
    assert settings_path.is_file()
    assert stat.S_IMODE(settings_path.stat().st_mode) == 0o600
    stored = json.loads(settings_path.read_text(encoding="utf-8"))
    assert stored["llm_api_key"] == "sk-ant-secret"
    assert stored["meshy_api_key"] == "msy-secret"

    raw = config.get_settings(data_dir, redact=False)
    assert raw["llm_api_key"] == "sk-ant-secret"
    assert raw["meshy_api_key"] == "msy-secret"
    reloaded = config.get_settings(data_dir)
    assert reloaded["llm_protocol"] == "anthropic"
    assert reloaded["has_llm_key"] is True
    assert reloaded["has_meshy_key"] is True


def test_empty_secret_keeps_existing_and_none_clears_it(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    config.update_settings(
        data_dir,
        {"llm_api_key": "llm-secret", "meshy_api_key": "meshy-secret"},
    )
    unchanged = config.update_settings(data_dir, {"llm_api_key": "   ", "meshy_api_key": ""})
    assert unchanged["has_llm_key"] is True
    assert unchanged["has_meshy_key"] is True

    cleared = config.update_settings(data_dir, {"llm_api_key": None})
    assert cleared["has_llm_key"] is False
    assert cleared["has_meshy_key"] is True
    raw = config.get_settings(data_dir, redact=False)
    assert raw["llm_api_key"] == ""
    assert raw["meshy_api_key"] == "meshy-secret"

    cleared_meshy = config.update_settings(data_dir, {"meshy_api_key": None})
    assert cleared_meshy["has_meshy_key"] is False


def test_settings_expose_modes_and_settings_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("STUDIO_MOCK_LLM", raising=False)
    monkeypatch.delenv("STUDIO_MOCK_MESHY", raising=False)
    settings = config.get_settings(tmp_path)
    assert settings["llm_mode"] == "unconfigured"
    assert settings["meshy_mode"] == "unconfigured"
    assert settings["settings_path"] == str((tmp_path / "settings.json").resolve())

    live = config.update_settings(
        tmp_path, {"llm_api_key": "sk-live", "meshy_api_key": "msy-live"}
    )
    assert live["llm_mode"] == "live"
    assert live["meshy_mode"] == "live"

    mock_llm = config.update_settings(tmp_path, {"llm_protocol": "mock"})
    assert mock_llm["llm_mode"] == "mock"
    assert mock_llm["meshy_mode"] == "live"

    monkeypatch.setenv("STUDIO_MOCK_MESHY", "1")
    assert config.get_settings(tmp_path)["meshy_mode"] == "mock"


def test_null_meshy_limit_is_allowed_and_persisted(tmp_path: Path) -> None:
    updated = config.update_settings(tmp_path, {"meshy_limit_credits": None})
    assert updated["meshy_limit_credits"] is None
    assert config.get_settings(tmp_path)["meshy_limit_credits"] is None


@pytest.mark.parametrize(
    "patch",
    [
        {"llm_protocol": "grpc"},
        {"llm_base_url": "ftp://example.com"},
        {"llm_model": "   "},
        {"theme": "solarized"},
        {"meshy_limit_credits": -1},
        {"meshy_limit_credits": "many"},
        {"auto_approve_plan": "maybe"},
        {"llm_api_key": 123},
    ],
)
def test_invalid_settings_raise_value_error(tmp_path: Path, patch: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        config.update_settings(tmp_path, patch)
    assert not (tmp_path / "settings.json").exists()


def test_non_dict_patch_and_corrupt_settings_file_are_handled(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        config.update_settings(tmp_path, ["not", "a", "dict"])  # type: ignore[arg-type]
    (tmp_path / "settings.json").write_text("{broken json", encoding="utf-8")
    settings = config.get_settings(tmp_path)
    assert settings["llm_protocol"] == "openai"
    assert settings["has_llm_key"] is False


def test_list_skills_returns_all_six_domain_skills() -> None:
    listed = skills.list_skills()
    assert len(listed) == 6
    names = [item["name"] for item in listed]
    assert set(names) == EXPECTED_SKILL_NAMES
    assert len(names) == len(set(names))
    for item in listed:
        assert item["name"]
        assert item["title"]
        assert item["category"]
        assert item["summary"]


@pytest.mark.parametrize("name", sorted(EXPECTED_SKILL_NAMES))
def test_read_skill_returns_non_empty_markdown(name: str) -> None:
    skill = skills.read_skill(name)
    assert skill["name"] == name
    assert skill["title"]
    assert len(skill["content"]) > 200
    assert "# " in skill["content"] or "## " in skill["content"]
    skill_file = skills.SKILLS_DIR / name / "SKILL.md"
    assert skill_file.is_file()
    assert skill_file.stat().st_size > 0


def test_read_skill_normalizes_prefix_and_rejects_invalid_names() -> None:
    skill = skills.read_skill("skills/godot44-webgl-craft")
    assert skill["name"] == "godot44-webgl-craft"
    assert skills.read_skill("godot44-webgl-craft/")["name"] == "godot44-webgl-craft"
    with pytest.raises(FileNotFoundError):
        skills.read_skill("does-not-exist")
    for bad in ("", "../escape", "bad name", "bad/name"):
        with pytest.raises(ValueError):
            skills.read_skill(bad)


def test_skill_index_fallback_scans_directories(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "skills"
    skill_dir = root / "custom-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "title: 自定义技能\n"
        "category: test\n"
        "summary: 一句话摘要\n"
        "---\n"
        "# 自定义技能\n\n"
        "正文内容。\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(skills, "SKILLS_DIR", root)
    listed = skills.list_skills()
    assert listed == [
        {
            "name": "custom-skill",
            "title": "自定义技能",
            "category": "test",
            "summary": "一句话摘要",
        }
    ]
    loaded = skills.read_skill("custom-skill")
    assert loaded["name"] == "custom-skill"
    assert loaded["title"] == "自定义技能"
    assert "正文内容" in loaded["content"]
