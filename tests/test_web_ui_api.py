"""Tests for the built-in FastAPI SaaS Web UI, security headers, and Render blueprint."""

from __future__ import annotations

import pathlib

import pytest
import yaml
from fastapi.testclient import TestClient

from invoice_agent.api.app import create_app

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
STATIC_DIR = REPO_ROOT / "src" / "invoice_agent" / "api" / "static"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())


def test_root_serves_web_ui_with_security_headers(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/html")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert "Trợ lý Hóa đơn" in resp.text


def test_static_assets_are_served(client: TestClient) -> None:
    css = client.get("/static/styles.css")
    js = client.get("/static/app.js")
    png = client.get("/static/favicon.png")
    ico = client.get("/favicon.ico")
    assert css.status_code == 200
    assert js.status_code == 200
    assert png.status_code == 200
    assert ico.status_code == 200


def test_meta_returns_mode_departments_and_samples(client: TestClient) -> None:
    resp = client.get("/meta")
    assert resp.status_code == 200
    body = resp.json()
    assert body["llm_mode"] in ("live", "record", "replay")
    assert isinstance(body["departments"], list) and len(body["departments"]) >= 5
    assert isinstance(body["sample_files"], list)


def test_samples_rejects_unlisted_and_traversal_paths(client: TestClient) -> None:
    assert client.get("/samples/not-allowed.xml").status_code == 404
    assert client.get("/samples/..%2Fpyproject.toml").status_code == 404


def test_web_ui_js_avoids_dangerous_dom_sinks() -> None:
    source = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    for sink in ("innerHTML", "outerHTML", "document.write", "eval("):
        assert sink not in source, f"app.js must not use dangerous sink {sink!r}"
    assert "BUDGET_UNRECONCILED" in source
    assert "AI gợi ý" in source


def test_render_blueprint_matches_free_tier_requirements() -> None:
    render_file = REPO_ROOT / "render.yaml"
    assert render_file.is_file()
    data = yaml.safe_load(render_file.read_text(encoding="utf-8"))
    service = data["services"][0]
    assert service["runtime"] == "docker"
    assert service["plan"] == "free"
    assert service["healthCheckPath"] == "/health"

    env_map = {item["key"]: item for item in service["envVars"]}
    assert env_map["WEB_UI"]["value"] == "fastapi"
    for secret_key in ("DATABASE_URL", "RUNTIME_DATABASE_URL", "GROQ_API_KEY", "GEMINI_API_KEY"):
        assert env_map[secret_key]["sync"] is False
