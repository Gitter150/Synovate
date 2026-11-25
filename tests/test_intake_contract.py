import io
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from synovate.api import create_app
from synovate.config import Blocked, Settings
from synovate.storage import Store
from synovate.transport import Transport
from synovate.workflow import Evaluation


@pytest.mark.parametrize("repairable", [True, False])
def test_upload_intake_repair_and_discovery_handoff(tmp_path, monkeypatch, repairable):
    settings = Settings(tmp_path, {"GEMINI_API_KEY": "offline", "SYNOVATE_GEMINI_FREE_CONFIRMED": "true"})
    store = Store(settings)
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as api:
        response = api.post("/api/evaluations", data={"request_id": uuid4().hex}, files={
            "file": ("example.md", b"Scheduling pilot\nReplay recorded demand\nwith fixed capacity.\n", "text/markdown"),
        })
        assert response.status_code == 201
        run = response.json()["id"]
    assert store.claim() == run
    requests = []

    def respond(request):
        assert request.url.path.endswith(":generateContent")
        parts = json.loads(request.content)["contents"][0]["parts"]
        requests.append(parts)
        if len(requests) == 1:
            assert "numbered 1 through 3" in parts[0]["text"]
            assert parts[1]["text"] == "1: Scheduling pilot\n2: Replay recorded demand\n3: with fixed capacity."
        else:
            assert "invalid page or line" in parts[-1]["text"]
        result = {
            "title": "Scheduling pilot", "summary": "A pilot using recorded demand.",
            "sections": [{"name": "Method", "locator": 2, "summary": "Replay inputs."}],
            "claims": [
                {"locator": 2 if repairable and len(requests) > 1 else 7,
                 "text": "Replay inputs", "passage": "Replay recorded demand with fixed capacity.",
                 "kind": "method", "origin": "explicit"},
                {"locator": 1, "text": "Capacity control", "passage": "with fixed capacity.",
                 "kind": "method", "origin": "inferred"},
            ],
            "visuals": [], "contradictions": [], "unknowns": ["Demand size is unknown."],
        }
        return httpx.Response(200, json={
            "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(result)}]}}],
        })

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        job = Evaluation(store, run, Transport(client))
        monkeypatch.setattr(job.models.gateway, "pace", lambda *_: None)
        store.verified("gemini_probe", job.models.signature("gemini"))
        if not repairable:
            with pytest.raises(Blocked, match="invalid page or line"):
                job.intake({})
            restarted = Evaluation(store, run, Transport(client))
            with pytest.raises(Blocked, match="invalid page or line"):
                restarted.intake({})
            assert job.get("proposal") is None and job.get("model:intake:v1") is None
            assert len(requests) == 2
            return
        job.intake({})
        job.intake({})
        assert len(requests) == 2
        evidence = job.get("proposal")["evidence"]
        assert [item["access"] for item in evidence] == ["verified_passage", "model_observation"]
        assert evidence[1]["passage"] == ""

        def plan_model(_, operation, schema, task, records):
            assert operation == "model:plan:v2"
            assert [claim["access"] for claim in records["claims"]] == ["verified_passage", "model_observation"]
            assert records["unknowns"] == ["Demand size is unknown."]
            return {"queries": [{"source": "arxiv", "terms": "recorded demand scheduling", "evidence": "overview"}]}

        monkeypatch.setattr(job.models, "reason", plan_model)
        job.plan({})
        assert job.get("plan")[0]["source"] == "arxiv"


def test_pdf_with_visible_evaluator_heading_stops_before_the_provider(tmp_path, monkeypatch):
    output = io.BytesIO()
    writer = canvas.Canvas(output)
    writer.drawString(50, 750, "PART 2 - PRIVATE EVALUATOR ANSWER KEY")
    writer.save()
    store = Store(Settings(tmp_path, {}))
    run = store.submit("evaluator", "proposal.pdf", output.getvalue(), "pdf", "")
    assert store.claim() == run
    job = Evaluation(store, run, Transport())

    def unexpected(*args, **kwargs):
        pytest.fail("Evaluator material must not be sent to the model.")

    monkeypatch.setattr(job.models, "direct", unexpected)
    with pytest.raises(Blocked, match="evaluator key") as error:
        job.intake({})
    assert error.value.status == "needs_input"
    assert job.get("proposal") is None
