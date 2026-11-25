"""Exercise the real adapters, graph, API and exports with provider-shaped responses."""
import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from synovate import domain
from synovate.api import create_app
from synovate.config import Settings
from synovate.demo import DEMO_TEXT, DemoModels
from synovate.storage import Store
from synovate.transport import Transport
from synovate.workflow import worker


def test_uploaded_synopsis_through_real_adapters_with_recorded_responses(tmp_path, monkeypatch):
    settings = Settings(tmp_path, {"OPENROUTER_API_KEY": "offline-router", "GEMINI_API_KEY": "offline-gemini",
                                    "SYNOVATE_GEMINI_FREE_CONFIRMED": "true"})
    store = Store(settings)
    fixture = DemoModels()
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    response = client.post("/api/evaluations", data={"request_id": uuid4().hex},
        files={"file": ("scheduler.txt", DEMO_TEXT.encode(), "text/plain")})
    assert response.status_code == 201
    run = response.json()["id"]
    calls, schemas = [], []
    first_comparison = True
    def respond(req):
        nonlocal first_comparison
        host = req.url.host
        calls.append((req.method, host))
        if host == "generativelanguage.googleapis.com":
            assert req.url.path.endswith(":generateContent")
            data = fixture.direct(run, "intake", domain.Proposal, "", "text", "")
            return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
                "parts": [{"text": json.dumps(data)}]}}]})
        if host == "openrouter.ai":
            assert req.method == "POST"
            body = json.loads(req.content)
            assert body["provider"]["allow_fallbacks"] is True
            assert "max_price" not in body["provider"] and "only" not in body["provider"]
            assert body["temperature"] == 0
            name = body["response_format"]["json_schema"]["name"]
            prompt_contract = json.loads(body["messages"][0]["content"].split("OUTPUT JSON SCHEMA:\n")[1])
            assert prompt_contract["type"] == "object"
            if name == "AssertionVerification":
                assert "findings" in prompt_contract["properties"]
            schemas.append(name)
            records = json.loads(body["messages"][1]["content"][0]["text"].split("INPUT DATA (JSON):\n")[1])
            claims = records.get("proposal") or records.get("claims") or []
            active_run = claims[0]["id"].split(":", 1)[0] if isinstance(claims, list) and claims else run
            if name == "ReadingShortlist":
                data = {"selected": [{"work": records["works"][0]["id"],
                    "claims": [records["proposal"][0]["id"]], "reason": "Related scheduling mechanism"}]}
            else:
                data = fixture.reason(active_run, name, getattr(domain, name), "", records)
            if name == "PanelAssessment":
                assert body["max_tokens"] == 16_384
                assert "AssertionVerification" in schemas or store.result(active_run, "frozen_assessment")
                assert records["comparisons"][0]["relationship"] == "partial_overlap"
            if name == "MaterialChallenge":
                assert records["evidence"] and records["synopsis_text"]
            if name == "AssertionVerification" and all(r["type"] != "inference" for r in records["assertions"]):
                contract = body["response_format"]["json_schema"]["schema"]
                assert contract["properties"]["qualified_inferences"]["maxItems"] == 0
                assert "enum" not in contract["$defs"]["QualifiedInference"]["properties"]["assertion"]
            content = json.dumps(data)
            finish = "stop"
            if name == "Analysis" and first_comparison:
                first_comparison = False
                content, finish = content[:10], "length"
            events = [{"id": "gen-fixture", "model": settings.router, "provider": "fixture-provider",
                       "choices": [{"delta": {"content": content}, "finish_reason": finish}]},
                      {"usage": {"cost": 0.002, "total_tokens": 321}, "choices": []}]
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, content=(
                "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n").encode())
        if host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": [
                {"title": ["Queue aging"], "abstract": "Aging can reduce starvation."}]}})
        if host == "api.github.com":
            return httpx.Response(200, json={"items": [], "incomplete_results": False})
        if host == "export.arxiv.org":
            return httpx.Response(200, content=b'<feed xmlns="http://www.w3.org/2005/Atom"/>')
        raise AssertionError(host)
    from synovate.gateway import Gateway
    monkeypatch.setattr(Gateway, "pace", lambda *_: None)
    transport = Transport(httpx.Client(transport=httpx.MockTransport(respond)))
    assert worker(store, once=True, transport=transport) == run
    result = client.get(f"/api/evaluations/{run}/report").json()
    assert result["assessment_status"] == "complete", result
    assert result["review"]["verdict"] == "needs_revision"
    assert schemas.count("PanelAssessment") == 1 and schemas.count("MaterialChallenge") == 1
    assert "RubricVerification" not in schemas and "CounterevidenceAudit" not in schemas
    with store.db() as db:
        assert db.execute("SELECT SUM(charge) FROM attempts WHERE kind='paid'").fetchone()[0] == 2000 * len(schemas)
        failed = db.execute("SELECT id FROM attempts WHERE state='failed'").fetchone()[0]
    assert store.result(run, f"diagnostic:attempt:{failed}")["codes"] == ["output_limit"]
    assert not any("offline-router" in str(value) for value in [result, client.get(f"/api/evaluations/{run}").json()])
    assert all(client.get(f"/api/evaluations/{run}/downloads/{fmt}").status_code == 200 for fmt in ("pdf", "docx"))
    calls.clear()
    (store.directory(run) / "report.pdf").write_bytes(b"damaged artifact")
    store.request(run, "rebuild_reports")
    assert worker(store, once=True, transport=transport) == run
    assert client.get(f"/api/evaluations/{run}/downloads/pdf").status_code == 200
    assert not calls
    # Frozen trials hold comparisons and source selection fixed as well as the extracted evidence.
    from synovate.workflow import submit_frozen_assessment
    schemas.clear()
    frozen = submit_frozen_assessment(store, run, uuid4().hex)
    assert worker(store, once=True, transport=transport) == frozen
    assert store.get(frozen)["status"] == "completed"
    assert "Analysis" not in schemas and "ComparisonVerification" not in schemas
    assert schemas.count("PanelAssessment") == 1
