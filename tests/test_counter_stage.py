from synovate.assessment import adjudicate
from synovate.config import Settings
from synovate.research import paper
from synovate.storage import Store
from synovate.workflow import Evaluation


def test_counter_search_deduplicates_before_cap_and_keeps_both_candidates(tmp_path):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("counter", "proposal.txt", b"Public fixture", "txt", "")
    job = Evaluation(store, run, None)
    known = [paper(f"Initial {i}") for i in range(6)]
    alternatives = [paper(f"Candidate one {i}") for i in range(6)]
    candidate_two = paper("Candidate two")
    queries = [{"source": "crossref", "terms": "alternative method"},
               {"source": "arxiv", "terms": "alternative metric"}]
    job.save("works:0", {"selected": known})
    job.save("analysis:0", {"candidates": [{"queries": queries}, {"queries": queries}]})
    calls = []

    class Research:
        def search(self, _, source, terms, purpose):
            calls.append(purpose)
            return {"id": f"{purpose}:{source}", "purpose": purpose, "source": source,
                    "terms": terms, "status": "success",
                    "works": known + (alternatives if purpose.endswith(":R1") else [candidate_two])}

    job.save("checked_analysis:0", {"comparisons": []})
    job.save("candidate_generation", job.get("analysis:0"))
    job.research = Research()
    job.counter({"round": 0})
    job.counter({"round": 0})
    assert len(calls) == 4
    result = job.get("counter_works")
    assert len(result) == 5
    assert candidate_two["keys"] in [item["keys"] for item in result]
    assert not {key for item in result for key in item["keys"]} & {key for item in known for key in item["keys"]}


def test_incomplete_counter_search_keeps_verified_overlap_but_does_not_infer_novelty():
    run, cid = "run", "run:R1"
    hit = {"id": "known", "keys": ["known"]}
    other = {"id": "unexamined", "keys": ["unexamined"]}
    sources = [{"id": "s1", "purpose": f"counter:{cid}", "terms": "first search", "source": "crossref",
                "status": "success", "works": [hit, other]},
               {"id": "s2", "purpose": f"counter:{cid}", "terms": "second search", "source": "arxiv",
                "status": "success", "works": [hit]}]
    relation = f"{cid}:prior:1"
    verified = {"judgments": [], "findings": [
        {"assertion": key, "status": "supported", "reason": "Checked"} for key in (cid, relation)
    ]}

    def classify(relationship, searches):
        review = {"candidates": [{"candidate": cid, "status": "potentially_original", "related": [],
                                  "prior_art": [{"assertion": relation, "relationship": relationship,
                                                 "work": hit["id"]}]}]}
        assertions = [{"id": key, "type": "recommendation", "text": "Test candidate"} for key in (cid, relation)]
        return adjudicate(run, {"comparisons": [], "candidates": [{"change": "Test"}]}, review,
                          verified, searches, [hit], assertions)[0][0]

    result = classify("documented_difference", sources)
    assert result["status"] == "unresolved" and "outside" in result["distinction"]
    assert classify("overlap", [sources[0], {**sources[1], "status": "failed"}])["status"] == "adaptation"


def test_counter_scholar_seed_attributed_to_originating_candidate(tmp_path):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("cand-attr", "proposal.txt", b"Public fixture", "txt", "")
    job = Evaluation(store, run, None)
    queries = [{"source": "scholar", "terms": "cand query"}]
    job.save("works:0", {"selected": []})
    job.save("checked_analysis:0", {"comparisons": []})
    job.save("candidate_generation", {"candidates": [{"queries": queries}, {"queries": [{"source": "scholar", "terms": "cand two"}]}]})
    recorded = []

    class Research:
        def search(self, _, source, terms, purpose):
            recorded.append((source, terms, purpose))
            works = []
            if source == "scholar" and purpose == f"counter:{run}:R2":
                works = [{**paper("Candidate Two Seed"), "scholar": "b" * 40}]
            return {"id": f"{purpose}:{source}:{terms}", "purpose": purpose, "source": source,
                    "terms": terms, "status": "success", "works": works}

    job.research = Research()
    job.counter({"round": 0})
    related = [item for item in recorded if item[0] == "related"]
    assert related == [("related", "b" * 40, f"counter:{run}:R2")]
