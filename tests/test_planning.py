from uuid import uuid4

import pytest

from synovate.config import Blocked, Settings
from synovate.planning import compile_plan, planning_context
from synovate.research import normalize
from synovate.storage import Store
from synovate.workflow import Evaluation


def make_proposal(run):
    return {
        "content": {"title": "Tactile navigation", "summary": "Contact: Ada Example; sparse indoor localization.",
                    "unknowns": ["Roll number: CS2024123"]},
        "evidence": [
            {"id": f"{run}:S1", "text": "Use map matching; Student ID: CS2024123",
             "access": "verified_passage", "kind": "method", "origin": "explicit", "locator": 1},
            {"id": f"{run}:V1", "text": "Sensor fusion pipeline", "access": "visual_observation",
             "kind": "diagram", "origin": "observed", "locator": 2,
             "details": {"labels": ["Particle filter", "ada@example.invalid"], "edges": ["IMU to pose estimator"]}},
        ],
        "citation_queries": [{"source": "arxiv-id", "terms": "2401.00001"},
                             {"source": "crossref-id", "terms": "10.1234/test"}],
        "repository_seeds": ["public/navigation"],
    }


def test_diversity_survives_ordered_duplicates_citations_and_unavailable_routes():
    proposal = make_proposal("run")
    context = planning_context(proposal)
    assert "Ada Example" not in str(context) and "CS2024123" not in str(context)
    assert "ada@example.invalid" not in str(context)
    diagram = context["claims"][1]
    assert diagram["access"] == "visual_observation" and "Particle filter" in diagram["text"]
    outputs = [
        {"source": source, "terms": text, "evidence": evidence}
        for source, text, evidence in [
            ("openalex", "mobile localization", "overview"),
            ("openalex", "  MOBILE localization ", "overview"),
            ("semantic", "inertial sensing indoor guidance", "run:S1"),
            ("openalex", "non-public/path", "run:S1"),
            ("scholar", "unavailable technical connector", "overview"),
            ("github", "author Ada contact ada@example.invalid", "overview"),
            ("arxiv", "unrelated claim source", "other:V1"),
            ("crossref", "particle filter indoor localization", "run:V1"),
            ("github", "inertial navigation particle filter", "run:V1"),
        ]
    ]
    plan = compile_plan(context, outputs, proposal["citation_queries"],
                        {"arxiv", "crossref", "openalex", "semantic", "github"})
    assert len(plan) == 6
    assert [item["source"] for item in plan] == ["arxiv-id", "crossref-id", "openalex", "crossref", "github", "semantic"]
    assert plan[4]["terms"] == "inertial navigation particle filter"
    assert "unrelated claim" not in str(plan) and "non-public" not in str(plan)


def test_diagram_only_and_reference_only_inputs_still_provide_search_leads():
    proposal = make_proposal("run")
    proposal["content"].update(title="", summary="")
    proposal["evidence"] = proposal["evidence"][1:]
    plan = compile_plan(planning_context(proposal), [], [], {"arxiv", "crossref", "github"})
    assert {query["source"] for query in plan} == {"arxiv", "crossref", "github"}
    assert any("particle filter" in row["terms"] for row in plan)
    proposal["evidence"] = []
    assert compile_plan(planning_context(proposal), [], [], {"github"}, ["public/navigation"]) == [
        {"source": "github-id", "terms": "public/navigation"}
    ]


def test_discovery_rejects_nonpublic_repository_results():
    results = normalize("github", {"items": [
        {"full_name": "public/navigation", "private": False, "visibility": "public"},
        {"full_name": "private/navigation", "private": True, "visibility": "private"},
        {"full_name": "org/navigation", "private": False, "visibility": "internal"},
    ]})
    assert [item["title"] for item in results] == ["public/navigation"]


@pytest.mark.parametrize("search_status", ["success", "failed"])
def test_bounded_planning_fallback_hands_off_to_discovery_and_caches_failure(tmp_path, monkeypatch, search_status):
    store = Store(Settings(tmp_path, {}))
    run = store.submit(uuid4().hex, "pilot.txt", b"Pilot text", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    job.save("proposal", make_proposal(run))
    planning_calls = []
    search_calls = []

    def unreachable(*_):
        planning_calls.append(True)
        raise Blocked("Synthetic routing timeout.")

    def search(_, source, terms):
        search_calls.append((source, terms))
        return {"id": str(len(search_calls)), "source": source, "status": search_status, "works": []}

    monkeypatch.setattr(job.models, "reason", unreachable)
    monkeypatch.setattr(job.research, "search", search)
    job.plan({})
    job.plan({})
    assert planning_calls == [True] and "timeout" in job.get("planning_limit")
    assert {item["source"] for item in job.get("plan")} == {"arxiv-id", "crossref-id", "arxiv", "crossref", "github"}
    message = "returned no related work" if search_status == "success" else "Every discovery request failed"
    for _ in range(2):
        with pytest.raises(Blocked, match=message):
            job.discover({"round": 0})
    assert search_calls[-1] == ("github-id", "public/navigation")
    assert len(search_calls) == 6 and "CS2024123" not in str(search_calls)
