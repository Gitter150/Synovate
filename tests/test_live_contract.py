"""Recorded API shapes exercise the real workflow with no network."""

import json
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from synovate.api import create_app
from synovate.config import Settings
from synovate.demo import DEMO_TEXT, DemoModels
from synovate.domain import (
    Analysis,
    AssertionVerification,
    ComparisonVerification,
    CounterevidenceAudit,
    DefectCheck,
    Proposal,
    Review,
    RubricVerification,
)
from synovate.models import Models
from synovate.storage import Store
from synovate.transport import Transport
from synovate.workflow import worker


def test_uploaded_synopsis_through_real_adapters_with_recorded_responses(tmp_path):
    settings = Settings(
        tmp_path,
        {
            "OPENROUTER_API_KEY": "offline-router",
            "GEMINI_API_KEY": "offline-gemini",
            "SYNOVATE_GEMINI_FREE_CONFIRMED": "true",
        },
    )
    store = Store(settings)
    fixture = DemoModels()
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    upload = client.post(
        "/api/evaluations",
        data={"request_id": uuid4().hex},
        files={"file": ("scheduler.txt", DEMO_TEXT.encode(), "text/plain")},
    )
    assert upload.status_code == 201
    run = upload.json()["id"]
    calls = []
    analysis_responses = 0

    def respond(req):
        nonlocal analysis_responses
        host, path = req.url.host, req.url.path
        calls.append((req.method, host, path))
        if host == "generativelanguage.googleapis.com":
            assert req.headers["x-goog-api-key"] == "offline-gemini"
            data = fixture.direct(run, "intake", Proposal, "", "text", "")
            return httpx.Response(
                200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(data)}]}}]}
            )
        if host == "openrouter.ai" and path.endswith("/key"):
            return httpx.Response(
                200, json={"data": {"limit": 1, "limit_remaining": 1, "limit_reset": None}}
            )
        if host == "openrouter.ai":
            body = json.loads(req.content)
            assert body["stream"] is True
            assert body["provider"]["allow_fallbacks"] is False
            assert not any(key in body for key in ("tools", "plugins"))
            schema = body["response_format"]["json_schema"]["name"]
            inputs = body["messages"][1]["content"][0]["text"].split("INPUT DATA (JSON):\n")[1]
            records = json.loads(inputs)
            definitions = body["response_format"]["json_schema"]["schema"]["$defs"]
            if schema == "Plan":
                assert body["reasoning"] == {"enabled": False}
                assert body["max_tokens"] == 2048
                result = {"queries": [{"source": "crossref", "terms": "scheduling using queue aging"}]}
            else:
                comparison_first_attempt = schema == "Analysis" and analysis_responses == 0
                expected_reasoning = (
                    {"effort": "low", "exclude": True} if comparison_first_attempt else {"enabled": False}
                )
                assert body["reasoning"] == expected_reasoning
                expected_maximum = 16_384 if schema == "Analysis" else 8192
                assert body["max_tokens"] == expected_maximum
                assert req.extensions["timeout"]["read"] == (150 if comparison_first_attempt else 60)
                with store.db() as db:
                    reservation = db.execute(
                        "SELECT charge FROM attempts WHERE evaluation=? ORDER BY id DESC LIMIT 1",
                        (run,),
                    ).fetchone()
                assert reservation["charge"] >= 2 * expected_maximum
                result = fixture.reason(
                    run,
                    schema,
                    {"Analysis": Analysis, "Review": Review, "RubricVerification": RubricVerification,
                     "AssertionVerification": AssertionVerification,
                     "ComparisonVerification": ComparisonVerification,
                     "CounterevidenceAudit": CounterevidenceAudit,
                     "DefectCheck": DefectCheck}[schema],
                    "",
                    records,
                )
                if schema == "Analysis":
                    fields = definitions["Comparison"]["properties"]
                    assert fields["claim"]["enum"] == [row["id"] for row in records["proposal"]]
                    assert fields["work"]["enum"] == [row["id"] for row in records["works"]]
                    assert fields["evidence"]["items"]["enum"] == [row["id"] for row in records["evidence"]]
                    result["follow_up"] = [
                        {"source": "crossref", "terms": "older queue starvation terminology"}
                    ]
                if schema == "AssertionVerification":
                    values = definitions["Support"]["properties"]["assertion"]["enum"]
                    assert values == [row["id"] for row in records["assertions"]]
                    assert all(row["type"] != "comparison" for row in records["assertions"])
                if schema == "ComparisonVerification":
                    fields = definitions["CheckedComparison"]["properties"]
                    assert fields["assertion"]["enum"] == [row["id"] for row in records["assertions"]]
                    assert fields["evidence"]["items"]["enum"] == [row["id"] for row in records["evidence"]]
                if schema == "RubricVerification":
                    evidence_ids = definitions["ResolvedCriterion"]["properties"]["synopsis_evidence"]["items"]["enum"]
                    assert f"{run}:S1" in evidence_ids
                    assert all(row["id"] in evidence_ids for row in records["synopsis_text"])
                    # A contradictory approval cannot suppress the provisional evaluation defect.
                    defect = result["defects"].pop()
                    result["sound"].append({key: defect[key] for key in ("criterion", "reason", "synopsis_evidence")})
                if schema == "DefectCheck":
                    assert set(records["issues"]) == {"evaluation"}
            content = json.dumps(result)
            finish = "stop"
            usage = {"cost": 0.002, "total_tokens": 321}
            if schema == "Analysis":
                analysis_responses += 1
                if analysis_responses == 1:
                    content = content[: len(content) // 2]
                    finish = "length"
                    usage = {
                        "cost": 0.001,
                        "total_tokens": 17_000,
                        "completion_tokens": 16_384,
                        "completion_tokens_details": {"reasoning_tokens": 16_000},
                    }
                else:
                    retry = body["messages"][2]["content"]
                    assert "output limit" in retry and "one short sentence" in retry
            point = len(content) // 2
            events = [
                {"id": "gen-fixture", "choices": [{"delta": {"content": content[:point]}}]},
                {"choices": [{"delta": {"content": content[point:]}, "finish_reason": finish}]},
                {"usage": usage, "choices": []},
            ]
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                content=(
                    ": OPENROUTER PROCESSING\n\n"
                    + "".join(f"data: {json.dumps(event)}\n\n" for event in events)
                    + "data: [DONE]\n\n"
                ).encode(),
            )
        if host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [{"title": ["Queue aging"], "abstract": "Aging can reduce starvation."}]
                    }
                },
            )
        if host == "api.github.com":
            return httpx.Response(200, json={"items": [], "incomplete_results": False})
        raise AssertionError(f"Unexpected adapter call to {host}")

    transport = Transport(httpx.Client(transport=httpx.MockTransport(respond)))
    models = Models(store, transport)
    for route in ["gemini", "router"]:
        store.verified(f"{route}_probe", models.signature(route))
    assert worker(store, once=True, transport=transport) == run
    result = client.get(f"/api/evaluations/{run}/report").json()
    assert result["assessment_status"] == "complete", result
    assert result["demo"] is False
    assert result["evidence"][0]["access"] == "abstract_only"
    data = client.get(f"/api/evaluations/{run}").json()
    assert data["usage"]["cost_microus"] == 17000
    with store.db() as db:
        assert (
            db.execute(
                "SELECT SUM(tokens) FROM attempts WHERE evaluation=? AND route='router'", (run,)
            ).fetchone()[0]
            == 8 * 321 + 17_000
        )
        failed = db.execute(
            "SELECT id,repair FROM attempts WHERE evaluation=? AND state='failed'", (run,)
        ).fetchone()
    assert failed["repair"] == 0
    assert store.result(run, f"diagnostic:attempt:{failed['id']}") == {
        "codes": ["output_limit"],
        "finish_reason": "length",
        "generation_id": "gen-fixture",
        "output_tokens": 16_384,
        "reasoning_tokens": 16_000,
    }
    assert data["status"] == "completed"
    assert any(item["terms"] == "older queue starvation terminology" for item in result["searches"])
    assert [name for method, name, _ in calls if method == "POST"].count("openrouter.ai") == 9
    assert not any("offline-router" in str(value) for value in (result, data))
    calls.clear()
    (store.directory(run) / "report.pdf").write_bytes(b"damaged local artifact")
    store.request(run, "rebuild_reports")
    assert worker(store, once=True, transport=transport) == run
    assert client.get(f"/api/evaluations/{run}/downloads/pdf").status_code == 200
    assert not calls
