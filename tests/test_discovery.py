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
    assert sorted(called) == ["arxiv", "arxiv", "crossref"] and called[-1] == "arxiv"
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


def test_openalex_secondary_pdf_and_relaxed_arxiv_query(tmp_path, monkeypatch):
    from synovate.research import normalize

    works = normalize("openalex", {"results": [{
        "id": "https://openalex.org/W123",
        "title": "Primary location open PDF",
        "primary_location": {"pdf_url": "https://arxiv.org/pdf/2401.12345", "landing_page_url": "https://arxiv.org/abs/2401.12345"},
        "best_oa_location": None,
        "abstract_inverted_index": {"Calibration": [0], "baselines": [1]},
    }]})
    assert works[0]["pdf"] == "https://arxiv.org/pdf/2401.12345"

    seen = {}
    store = Store(Settings(tmp_path, {}))
    run = store.submit("arxiv-q", "fixture.txt", b"public fixture", "txt", "")
    assert store.claim() == run

    def respond(request):
        seen["search_query"] = request.url.params.get("search_query")
        return httpx.Response(200, content=b'<feed xmlns="http://www.w3.org/2005/Atom"/>')

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        research = Research(store, Transport(client))
        monkeypatch.setattr(research.gateway, "pace", lambda *_: None)
        res = research.search(run, "arxiv", "causal anomaly scoring trailing median")
    assert res["status"] == "success"
    assert seen["search_query"] == "(ti:causal OR abs:causal) AND (ti:anomaly OR abs:anomaly) AND (ti:scoring OR abs:scoring) AND (ti:trailing OR abs:trailing)"


def test_acquire_backfills_when_shortlisted_pdf_unavailable(tmp_path, monkeypatch):
    from synovate.domain import ReadingShortlist

    store = Store(Settings(tmp_path, {}))
    run = store.submit("backfill", "proposal.txt", b"Anomaly detection method", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    claim = {"id": f"{run}:S1", "kind": "contribution", "text": "Causal threshold calibration"}
    job.save("proposal", {"evidence": [claim], "content": {"unknowns": []}})
    p1 = paper("Shortlisted Blocked", identifier="p1", pdf="https://example.org/p1.pdf", text="Relevant baseline")
    p2 = paper("Backup Readable", identifier="p2", pdf="https://example.org/p2.pdf", text="Backup prior work")
    job.save("discovery:0", [{"id": "s", "source": "crossref", "terms": "calibration", "works": [p1, p2]}])

    class Model:
        def reason(self, evaluation, operation, schema, task, records):
            assert schema is ReadingShortlist
            target = next(w for w in records["works"] if w["title"] == "Shortlisted Blocked")
            return {"selected": [{"work": target["id"], "claims": [claim["id"]], "reason": "Closest abstract"}]}

    class Res:
        def resolve_pdf(self, _, work):
            return [work["pdf"]]

    def fake_read(run, work, research, models, store, questions=()):
        if work["title"] == "Shortlisted Blocked":
            return {"url": work["pdf"], "pages": [], "observations": [], "unread_reason": "No PDF on host"}
        return {"url": work["pdf"], "sha256": "abc", "page_count": 1, "pages": [{"page": 1, "status": "oriented"}], "observations": []}

    monkeypatch.setattr("synovate.workflow.read_paper", fake_read)
    job.models, job.research = Model(), Res()
    job.acquire({"round": 0})
    selected = job.get("works:0")["selected"]
    by_title = {w["title"]: w for w in selected}
    assert by_title["Shortlisted Blocked"]["comparison_selected"] is True
    assert by_title["Backup Readable"]["comparison_selected"] is True
    assert by_title["Backup Readable"].get("backfilled") is True
    assert by_title["Backup Readable"]["reading"]["pages"][0]["status"] == "oriented"


def test_openalex_multi_pdf_fallback_and_claim_linked_reserve_backfill(tmp_path, monkeypatch):
    from synovate.domain import ReadingShortlist
    from synovate.research import normalize

    works = normalize("openalex", {"results": [{
        "id": "https://openalex.org/W999",
        "title": "Multi-location paper",
        "best_oa_location": {"pdf_url": "https://example.org/broken.pdf"},
        "primary_location": {"pdf_url": "https://arxiv.org/pdf/2401.54321", "landing_page_url": "https://arxiv.org/abs/2401.54321"},
        "locations": [
            {"pdf_url": "https://example.org/broken.pdf"},
            {"pdf_url": "https://aclanthology.org/2021.naacl-main.58.pdf"},
        ],
        "abstract_inverted_index": {"Calibration": [0], "methods": [1]},
    }]})
    assert works[0]["pdf"] == "https://example.org/broken.pdf"
    store = Store(Settings(tmp_path, {}))
    run = store.submit("multi-pdf", "fixture.txt", b"fixture", "txt", "")
    research = Research(store, Transport())
    resolved = research.resolve_pdf(run, works[0])
    assert resolved == [
        "https://example.org/broken.pdf",
        "https://arxiv.org/pdf/2401.54321",
        "https://aclanthology.org/2021.naacl-main.58.pdf",
    ]

    # Verify reserve candidate from screening (positions 10..13) beats unscreened backup during backfill.
    run2 = store.submit("reserve", "fixture.txt", b"Calibration baseline", "txt", "")
    assert store.claim() == run
    store.finish(run, "completed")
    assert store.claim() == run2
    job = Evaluation(store, run2, None)
    claim = {"id": f"{run2}:S1", "kind": "contribution", "text": "Trailing quantile calibration"}
    job.save("proposal", {"evidence": [claim], "content": {"unknowns": []}})
    primaries = [paper(f"Primary {i}", identifier=f"p{i}", pdf=f"https://example.org/p{i}.pdf", text="Quantile") for i in range(10)]
    unscreened = paper("Unscreened Hint", identifier="u1", pdf="https://arxiv.org/pdf/2401.00002", text="Unrelated weather")
    reserve = paper("Reserve Match", identifier="r1", pdf="https://example.org/r1.pdf", text="Trailing quantile calibration")
    job.save("discovery:0", [{"id": "s", "source": "crossref", "terms": "q", "works": [*primaries, unscreened, reserve]}])

    class Model:
        def reason(self, evaluation, operation, schema, task, records):
            assert schema is ReadingShortlist
            by_t = {w["title"]: w["id"] for w in records["works"]}
            selected = [{"work": by_t[f"Primary {i}"], "claims": [claim["id"]], "reason": "Primary"} for i in range(10)]
            selected.append({"work": by_t["Reserve Match"], "claims": [claim["id"]], "reason": "Reserve"})
            return {"selected": selected}

    class Res:
        def resolve_pdf(self, _, work):
            return [work["pdf"]]

    read_order = []

    def fake_read(run_id, work, research, models, store, questions=()):
        read_order.append(work["title"])
        if work["title"] in ("Primary 0", "Primary 1", "Primary 2"):
            return {"url": work["pdf"], "pages": [], "observations": [], "unread_reason": "404"}
        return {"url": work["pdf"], "sha256": "ok", "page_count": 1, "pages": [{"page": 1, "status": "oriented"}], "observations": []}

    monkeypatch.setattr("synovate.workflow.read_paper", fake_read)
    job.models, job.research = Model(), Res()
    job.acquire({"round": 0})
    selected = {w["title"]: w for w in job.get("works:0")["selected"]}
    assert selected["Reserve Match"].get("backfilled") is True
    assert not selected["Unscreened Hint"].get("backfilled")


def test_openalex_versions_survive_fusion_cluster_merge_and_reader_recovery(tmp_path, monkeypatch):
    import io

    from reportlab.pdfgen.canvas import Canvas

    from synovate.reader import read_paper, work_evidence
    from synovate.research import normalize
    from synovate.storage import digest

    buf = io.BytesIO()
    c = Canvas(buf)
    c.drawString(54, 700, "Buffered calibration baseline proof " * 6)
    c.showPage()
    c.save()
    valid_pdf = buf.getvalue()

    oa_payload_a = {"results": [{
        "id": "https://openalex.org/W777",
        "title": "Clustered Versioned Paper",
        "doi": "10.1234/clustered.777",
        "best_oa_location": {"pdf_url": "https://example.org/broken-primary.pdf", "version": "submittedVersion"},
        "primary_location": {
            "pdf_url": "https://papers.example.org/working-alt.pdf",
            "landing_page_url": "https://papers.example.org/abs/777",
            "version": "acceptedVersion",
        },
        "abstract_inverted_index": {"Calibration": [0], "baselines": [1]},
    }]}
    oa_payload_b = {"results": [{
        "id": "https://openalex.org/W777-dup",
        "title": "Clustered Versioned Paper",
        "doi": "10.1234/clustered.777",
        "primary_location": {"pdf_url": "https://example.org/broken-primary.pdf", "version": "submittedVersion"},
        "locations": [{"pdf_url": "https://cdn.example.org/third-copy.pdf", "version": "publishedVersion"}],
        "abstract_inverted_index": {"Calibration": [0]},
    }]}
    works_a = normalize("openalex", oa_payload_a)
    works_b = normalize("openalex", oa_payload_b)
    fused, count = fuse([
        {"id": "a1", "source": "openalex", "works": works_a},
        {"id": "a2", "source": "semantic", "works": works_b},
    ], "run-merge")
    assert count == 1
    work = fused[0]
    assert work["pdf"] == "https://example.org/broken-primary.pdf"
    assert [v["pdf"] for v in work["versions"][:3]] == [
        "https://example.org/broken-primary.pdf",
        "https://papers.example.org/working-alt.pdf",
        "https://cdn.example.org/third-copy.pdf",
    ]
    assert [v["version"] for v in work["versions"][:3]] == [
        "submittedVersion", "acceptedVersion", "publishedVersion",
    ]

    store = Store(Settings(tmp_path, {}))
    run = store.submit("oa-rec", "fixture.txt", b"Calibration baseline", "txt", "")
    assert store.claim() == run
    work["id"] = f"{run}:W1"

    tried = []

    def respond(req):
        tried.append(str(req.url))
        if req.url.host == "example.org":
            return httpx.Response(404)
        return httpx.Response(200, content=valid_pdf)

    class Model:
        def direct(self, evaluation, operation, schema, task, medium, payload):
            return {"observations": [{
                "page": 1, "section": "Method", "description": "Calibration baseline",
                "quotation": "Buffered calibration baseline proof", "visual": False, "unknowns": [],
            }]}

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        research = Research(store, Transport(client))
        monkeypatch.setattr(research.gateway, "pace", lambda *_: None)
        resolved = research.resolve_pdf(run, work)
        assert resolved == [
            "https://example.org/broken-primary.pdf",
            "https://papers.example.org/working-alt.pdf",
            "https://cdn.example.org/third-copy.pdf",
        ]
        manifest = read_paper(run, work, research, Model(), store, ["Calibration"])

    assert tried == [
        "https://example.org/broken-primary.pdf",
        "https://papers.example.org/working-alt.pdf",
    ]
    assert manifest["url"] == "https://papers.example.org/working-alt.pdf"
    assert manifest["sha256"] == digest(valid_pdf)
    assert manifest["alternative_failures"][0]["url"] == "https://example.org/broken-primary.pdf"
    assert manifest["alternative_failures"][0]["reason"]
    full_ev = [e for e in work_evidence([{**work, "reading": manifest}]) if e["access"] == "full_text"]
    assert full_ev and full_ev[0]["url"] == "https://papers.example.org/working-alt.pdf#page=1"
    assert full_ev[0]["version"] == digest(valid_pdf)


def test_claim_coverage_backfill_prioritizes_lost_claim_handles_failures_and_empty_shortlist(tmp_path, monkeypatch):
    from synovate.domain import ReadingShortlist
    from synovate.reader import work_evidence

    store = Store(Settings(tmp_path, {}))
    run = store.submit("cov-backfill", "proposal.txt", b"Claim A and Claim B", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    claim_a = {"id": f"{run}:S1", "kind": "contribution", "text": "Claim A mechanism"}
    claim_b = {"id": f"{run}:S2", "kind": "contribution", "text": "Claim B threshold"}
    job.save("proposal", {"evidence": [claim_a, claim_b], "content": {"unknowns": []}})

    p_a = paper("Primary A Readable", identifier="pa", pdf="https://example.org/pa.pdf", text="Supports A")
    p_b = paper("Primary B Unreadable", identifier="pb", pdf="https://example.org/pb.pdf", text="Supports B abstract")
    res_a = paper("Reserve A High Rank", identifier="ra", pdf="https://example.org/ra.pdf", text="Reserve A")
    res_b_fail = paper("Reserve B Failing", identifier="rbf", pdf="https://example.org/rbf.pdf", text="Reserve B failing")
    res_b_ok = paper("Reserve B Working", identifier="rbo", pdf="https://example.org/rbo.pdf", text="Reserve B working")
    extra_primaries = [
        paper(f"Extra A {i}", identifier=f"ea{i}", pdf=f"https://example.org/ea{i}.pdf", text="Extra A")
        for i in range(6)
    ]
    extra_fail = [
        paper(f"Extra Fail A {i}", identifier=f"efa{i}", pdf=f"https://example.org/efa{i}.pdf", text="Extra fail A")
        for i in range(2)
    ]
    # 10 primaries: 7 readable covering A + 3 unreadable (2 for A covered by readable A peers, 1 for B NOT covered).
    # target_readable = 8, currently readable = 7 -> 1 reading slot left per batch; Reserve A is ranked above B reserves.
    all_works = [p_a, p_b, *extra_primaries, *extra_fail, res_a, res_b_fail, res_b_ok]
    job.save("discovery:0", [{"id": "s", "source": "crossref", "terms": "q", "works": all_works}])

    class ModelExact:
        def reason(self, evaluation, operation, schema, task, records):
            assert schema is ReadingShortlist
            by_t = {w["title"]: w["id"] for w in records["works"]}
            sel = [{"work": by_t["Primary A Readable"], "claims": [claim_a["id"]], "reason": "Primary A"}]
            sel.extend({"work": by_t[f"Extra A {i}"], "claims": [claim_a["id"]], "reason": "Extra A"} for i in range(6))
            sel.extend({"work": by_t[f"Extra Fail A {i}"], "claims": [claim_a["id"]], "reason": "Extra Fail A"} for i in range(2))
            sel.append({"work": by_t["Primary B Unreadable"], "claims": [claim_b["id"]], "reason": "Primary B"})
            # Reserve A ranked FIRST (#10), B reserves ranked LOWER (#11, #12)
            sel.append({"work": by_t["Reserve A High Rank"], "claims": [claim_a["id"]], "reason": "Reserve A #1"})
            sel.append({"work": by_t["Reserve B Failing"], "claims": [claim_b["id"]], "reason": "Reserve B #2"})
            sel.append({"work": by_t["Reserve B Working"], "claims": [claim_b["id"]], "reason": "Reserve B #3"})
            return {"selected": sel}

    class Res:
        def resolve_pdf(self, _, work):
            return [work["pdf"]]

    read_order = []

    def fake_read(run_id, work, research, models, store_arg, questions=()):
        read_order.append(work["title"])
        if "Unreadable" in work["title"] or "Fail" in work["title"]:
            return {"url": work["pdf"], "pages": [], "observations": [], "unread_reason": "404"}
        return {"url": work["pdf"], "sha256": f"sha-{work['title']}", "page_count": 1,
                "pages": [{"page": 1, "status": "oriented"}], "observations": []}

    monkeypatch.setattr("synovate.workflow.read_paper", fake_read)
    job.models, job.research = ModelExact(), Res()
    job.acquire({"round": 0})
    # Batch 1 had 1 slot left: B's failing reserve beaten Reserve A; batch 2 kept B outstanding and picked Reserve B Working!
    assert read_order[-2:] == ["Reserve B Failing", "Reserve B Working"]
    selected = {w["title"]: w for w in job.get("works:0")["selected"]}
    assert selected["Reserve B Working"].get("backfilled") is True
    assert not selected["Reserve A High Rank"].get("backfilled")
    assert job.get("screening_meta:0")["basis"] == "model"
    # Unavailable Primary B retains useful abstract evidence
    pb_ev = work_evidence([selected["Primary B Unreadable"]])
    assert any(e["access"] == "abstract_only" and "Supports B abstract" in e["passage"] for e in pb_ev)

    # Exhausted pool case: all remaining reserves fail cleanly without looping forever
    run2 = store.submit("exhausted", "proposal.txt", b"Claim A and B", "txt", "")
    store.finish(run, "completed")
    assert store.claim() == run2
    job2 = Evaluation(store, run2, None)
    job2.save("proposal", {"evidence": [claim_a], "content": {"unknowns": []}})
    job2.save("discovery:0", [{"id": "s", "source": "crossref", "terms": "q",
                               "works": [paper("Only Fail", identifier="of1", pdf="https://example.org/of1.pdf", text="Fail"),
                                         paper("Only Backup Fail", identifier="ob1", pdf="https://example.org/ob1.pdf", text="Fail 2")]}])
    job2.models = type("M", (), {"reason": lambda *a: {"selected": [{"work": a[5]["works"][0]["id"], "claims": [f"{run2}:S1"], "reason": "only"}]}})()
    job2.research = Res()
    job2.acquire({"round": 0})
    assert len(job2.get("works:0")["selected"]) == 2

    # Explicitly empty shortlist case: reads 0 papers and triggers no backfill
    run3 = store.submit("empty-sl", "proposal.txt", b"Claim A", "txt", "")
    store.finish(run2, "completed")
    assert store.claim() == run3
    job3 = Evaluation(store, run3, None)
    job3.save("proposal", {"evidence": [{"id": f"{run3}:S1", "kind": "contribution", "text": "Claim"}], "content": {"unknowns": []}})
    job3.save("discovery:0", [{"id": "s", "source": "crossref", "terms": "q",
                               "works": [paper("Candidate X", identifier="cx1", pdf="https://example.org/cx1.pdf", text="X")]}])
    empty_reads = []
    monkeypatch.setattr("synovate.workflow.read_paper", lambda *a, **kw: empty_reads.append(a[1]["title"]))
    job3.models = type("MEmpty", (), {"reason": lambda *a: {"selected": []}})()
    job3.research = Res()
    job3.acquire({"round": 0})
    assert empty_reads == []
    assert job3.get("screening_meta:0")["basis"] == "model"
    assert job3.get("screening_meta:0")["primary_papers"] == []


def test_scholar_related_retains_25_while_normal_search_slices_20(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {"SEMANTIC_SCHOLAR_API_KEY": "secret"}))
    run = store.submit("limits", "fixture.txt", b"public fixture", "txt", "")
    assert store.claim() == run

    def make_recs(n):
        return {"recommendedPapers": [{"paperId": f"rec-{i}", "title": f"Rec {i}"} for i in range(n)]}

    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
        200,
        json=make_recs(25) if "recommendations" in str(req.url)
        else {"data": [{"paperId": f"sch-{i}", "title": f"Sch {i}"} for i in range(25)]},
    ))) as client:
        research = Research(store, Transport(client))
        monkeypatch.setattr(research.gateway, "pace", lambda *_: None)
        rel = research.search(run, "related", "a" * 40, "discovery")
        sch = research.search(run, "scholar", "ordinary query", "discovery")
    assert len(rel["works"]) == 25 and rel["truncated"] is True
    assert len(sch["works"]) == 20 and sch["truncated"] is True

    run2 = store.submit("limits24", "fixture.txt", b"public fixture", "txt", "")
    store.finish(run, "completed")
    assert store.claim() == run2
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=make_recs(24)))) as client:
        research2 = Research(store, Transport(client))
        monkeypatch.setattr(research2.gateway, "pace", lambda *_: None)
        rel24 = research2.search(run2, "related", "b" * 40, "discovery")
    assert len(rel24["works"]) == 24 and rel24["truncated"] is False
