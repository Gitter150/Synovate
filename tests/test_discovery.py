import time

import httpx
import pytest

from synovate.config import Blocked, Settings
from synovate.research import Research, fuse, paper
from synovate.storage import Store
from synovate.transport import Transport
from synovate.workflow import Evaluation


def test_bridge_merge_keeps_richer_metadata_and_ranks_once_per_search():
    preprint = paper("Preprint", url="https://arxiv.org/abs/2401.00001")
    journal = paper("Journal", doi="10.1234/example", text="Fuller abstract", scholar="scholar-id",
                    pdf="https://example.org/paper.pdf")
    bridge = {**preprint, "keys": preprint["keys"] + journal["keys"]}
    results, count = fuse([
        {"id": "general", "works": [preprint, journal, journal]},
        {"id": "bridge", "source": "arxiv-id", "works": [bridge]},
        {"id": "doi", "source": "crossref-id", "works": [journal]},
    ], "r")
    assert count == 1
    result = results[0]
    assert result["text"] == "Fuller abstract" and result["pdf"] == journal["pdf"]
    assert result["scholar"] == "scholar-id"
    assert len(result["provenance"]) == 3
    assert result["rank_score"] == pytest.approx(1 + 3 / 61, abs=1e-5)


def test_discovery_retries_timed_out_source_without_repeating_completed_search(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("discovery", "fixture.txt", b"public fixture", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    job.save("proposal", {})
    job.save("plan", [{"source": "arxiv", "terms": "a paper"}, {"source": "crossref", "terms": "a paper"}])
    called = []

    def source(_, key, route, terms, counter):
        called.append(route)
        if route == "arxiv" and called.count(route) == 1:
            raise Blocked("Retry later", "waiting_retry", time.time() + 60)
        return {"works": [paper("Recovered")] if route == "arxiv" else [], "truncated": False}

    monkeypatch.setattr(job.research, "_search", source)
    with pytest.raises(Blocked, match="waiting for a source"):
        job.discover({"round": 0})
    assert job.get("discovery:0") is None
    job.discover({"round": 0})
    assert called == ["arxiv", "crossref", "arxiv"]
    assert job.get("discovery:0")[0]["works"][0]["title"] == "Recovered"


def test_wrong_provider_envelope_is_failure_not_empty_success(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("envelope", "fixture.txt", b"public fixture", "txt", "")
    assert store.claim() == run
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"message": {}}))) as client:
        research = Research(store, Transport(client))
        monkeypatch.setattr(research.gateway, "pace", lambda *_: None)
        result = research.search(run, "crossref", "public scholarly work")
    assert result["status"] == "failed" and result["works"] == []
    assert "invalid_source_payload" in result["error"]
