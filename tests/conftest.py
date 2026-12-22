"""Shared pytest fixtures and environment isolation for 造境台 Studio tests."""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_IMPORT_DATA_DIR = tempfile.mkdtemp(prefix="zaojingtai-pytest-import-")
atexit.register(shutil.rmtree, _IMPORT_DATA_DIR, True)

# Ensure module-level app creation during test collection never needs real keys
# and never touches the user's real data directory.
os.environ.setdefault("STUDIO_MOCK_LLM", "1")
os.environ.setdefault("STUDIO_MOCK_MESHY", "1")
os.environ.setdefault("STUDIO_DATA_DIR", _IMPORT_DATA_DIR)


@pytest.fixture(autouse=True)
def _isolate_studio_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Run every test in mock mode with its own temporary data directory."""
    monkeypatch.setenv("STUDIO_MOCK_LLM", "1")
    monkeypatch.setenv("STUDIO_MOCK_MESHY", "1")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path / "studio-data"))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return REPO_ROOT
