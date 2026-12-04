"""Structural and unit guards for M8-C deploy bundle, demo seeder, and load test."""

from __future__ import annotations

import pathlib
from typing import Any

import pytest
from scripts import load_test, seed_demo

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_dockerignore_excludes_real_vendor_samples() -> None:
    content = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
    lines = [line.strip() for line in content.splitlines() if line.strip() and not line.startswith("#")]
    assert "tests/fixtures/real_samples" in lines
    assert "tests/fixtures/real_samples*" in lines


def test_dockerfile_runs_replay_mode_with_mcp_write_disabled() -> None:
    content = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "LLM_MODE=replay" in content
    assert "MCP_ALLOW_APPROVALS=false" in content
    assert "EXPOSE 7860" in content
    for forbidden_secret in (
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "OPENROUTER_API_KEY",
        "OPENAI_API_KEY",
    ):
        assert forbidden_secret not in content


def test_seed_if_empty_skips_when_invoices_exist(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeScalar:
        def __init__(self, count: int) -> None:
            self._count = count

        def scalar_one(self) -> int:
            return self._count

    class _FakeConn:
        def __init__(self, count: int) -> None:
            self._count = count

        def execute(self, _stmt: Any) -> _FakeScalar:
            return _FakeScalar(self._count)

    called = False

    def _loader() -> dict[str, Any]:
        nonlocal called
        called = True
        return {}

    ran = seed_demo.seed_if_empty(conn=_FakeConn(5), loader=_loader)  # type: ignore[arg-type]
    assert ran is False
    assert called is False


def test_seed_if_empty_runs_loader_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    class _FakeScalar:
        def scalar_one(self) -> int:
            return 0

    class _FakeConn:
        def execute(self, _stmt: Any) -> _FakeScalar:
            return _FakeScalar()

    monkeypatch.setenv("LLM_MODE", "replay")
    from invoice_agent.config import get_settings

    get_settings.cache_clear()
    try:
        called = False

        def _loader() -> dict[str, Any]:
            nonlocal called
            called = True
            return {"persisted": [1], "posted": [], "opened": [1]}

        ran = seed_demo.seed_if_empty(conn=_FakeConn(), loader=_loader)  # type: ignore[arg-type]
        assert ran is True
        assert called is True
    finally:
        get_settings.cache_clear()


def test_load_test_percentile_and_subset_cap() -> None:
    assert load_test.percentile([], 50) == 0.0
    assert load_test.percentile([10.0, 20.0, 30.0, 40.0], 50) == 20.0
    assert load_test.percentile([10.0, 20.0, 30.0, 40.0], 95) == 40.0
    assert load_test.select_batch_size(covered_count=47, target_n=100) == 47
    assert load_test.select_batch_size(covered_count=285, target_n=100) == 100
    with pytest.raises(SystemExit):
        load_test.select_batch_size(covered_count=0, target_n=100)


def test_streamlit_theme_and_entrypoint_replay_seed_present() -> None:
    assert (REPO_ROOT / ".streamlit" / "config.toml").is_file()
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY .streamlit ./.streamlit" in dockerfile
    entrypoint = (REPO_ROOT / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "LLM_MODE=replay .venv/bin/python -m scripts.seed_demo" in entrypoint
