"""The commentary endpoint reads the same aggregates the dashboard reads.

The single-source-of-truth test is the load-bearing one: a route that ran its
own SELECT could disagree with the numbers on the same page, which is the exact
failure `api/routes/reports.py`'s module docstring was written to prevent.
"""

import inspect

import pytest
from fastapi.testclient import TestClient

from invoice_agent.api.app import create_app
from invoice_agent.api.routes import reports


@pytest.fixture
def api():
    return TestClient(create_app())


def test_the_route_module_runs_no_sql_of_its_own():
    source = inspect.getsource(reports)
    for token in ("select(", "text(", "SELECT ", "sa.select"):
        assert token not in source, (
            f"{token!r} in the reports route: aggregates come from db/queries, "
            "so the narrative and the dashboard cannot disagree"
        )


def test_no_gateway_call_happens_on_the_commentary_route(api, monkeypatch):
    """ADR 0007 as a test: no model is called to render report commentary.

    This replaces a test that guarded nothing. Its first cut patched
    `reports.LLMGateway` and asserted `source == "template"` — but once ADR 0007
    made `render_template` the default, the route stopped constructing a gateway
    at all and `source` became a hardcoded literal, so the patch target was
    inert and the assertion was a tautology (review 2026-08-06). The import it
    needed was kept alive by a `# noqa: F401`, which is what a vacuum looks like
    from the outside.

    Patching all three `LLMGateway` entry points and driving the REAL route is
    the shape `tests/test_explain_flags.py` settled on for the same question.
    """
    from invoice_agent.llm import gateway as gw

    def _boom(*a, **k):
        raise AssertionError("report commentary must not call an LLM (ADR 0007)")

    monkeypatch.setattr(gw.LLMGateway, "generate", _boom)
    monkeypatch.setattr(gw.LLMGateway, "generate_with_model", _boom)
    monkeypatch.setattr(gw.LLMGateway, "generate_stream", _boom)

    response = api.get("/reports/commentary", params={"period": "2026-08"})
    assert response.status_code == 200
    assert response.json()["source"] == "template"


def test_the_commentary_route_imports_no_llm_gateway():
    """Structural half, mirroring `test_explain_module_imports_no_llm_gateway`.

    Behaviour alone only proves the gateway was not CALLED on this path; it
    cannot prove there is no import sitting there waiting to be used. The
    behavioural test above went green for a whole milestone precisely because
    nobody checked the difference.
    """
    source = inspect.getsource(reports)
    assert "LLMGateway" not in source


def test_commentary_returns_facts_beside_the_prose(api):
    """`facts` ships with the prose on purpose: a reader can check the sentence
    against the numbers it was built from."""
    body = api.get("/reports/commentary", params={"period": "2026-08"}).json()
    assert body["period"] == "2026-08"
    assert "facts" in body and "summary" in body
    assert isinstance(body["observations"], list)
