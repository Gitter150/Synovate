import json
import logging
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TypedDict

import portalocker
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .assessment import (
    RUBRIC,
    adjudicate,
    anchor_confirmations,
    apply_comparison_checks,
    challenge_judgments,
    challenged_findings,
    checks,
    comparison_inputs,
    concern_records,
    final_judgments,
    ground_analysis,
    record_unresolved_concerns,
    recover_comparison_sources,
    resolve_judgments,
    rubric_judgments,
)
from .config import VERSION, Blocked
from .demo import DemoModels, DemoResearch
from .domain import (
    Analysis,
    AssertionVerification,
    CandidateProposals,
    MaterialChallenge,
    PanelAssessment,
    Plan,
    Proposal,
    ReadingShortlist,
)
from .evidence import evidence_packet, record_batches
from .intake import (
    EVALUATOR_HEADING,
    EVALUATOR_MESSAGE,
    pdf_citation_links,
    pdf_text_index,
    prepare,
    proposal_evidence,
    synopsis_text_evidence,
)
from .models import INTAKE, Models
from .planning import compile_plan, planning_context
from .reader import confirm_observations, read_paper, read_pdf, render_original_page, work_evidence
from .reporting import read_artifact, render, write_manifest
from .research import REPO_LINK, Research, fuse, public_citation_queries
from .storage import atomic, digest, fingerprint
from .transport import Transport

LOG = logging.getLogger(__name__)
STAGES = dict(
    intake="Interpret synopsis",
    plan="Plan discovery",
    discover="Discover related work",
    acquire="Inspect source evidence",
    compare="Compare contributions",
    counter="Challenge recommendations",
    assess="Apply the rubric",
    verify="Verify evidence",
    report="Prepare local reports",
)
FROZEN_STAGES = {"intake", "plan", "discover", "acquire", "compare", "counter"}
COMPARE_TASK = (
    "Compare every material synopsis contribution with this work, separating problem, mechanism, "
    "inputs, outputs, assumptions, deployment and evaluation. Return a row for each relevant "
    "contribution that this work actually addresses, including unknown when its material relation "
    "is unresolved. Omit unrelated constraints rather than filling an all-to-all matrix. "
    "Compare the documented feature, not whether the paper describes this particular proposal. "
    "A shared metric or mechanism is partial_overlap even when other settings differ; quote the "
    "matching portion on each side. For example, two documents explicitly using calibration-only "
    "thresholds share that feature even if their datasets and calibration fractions differ. "
    "A documented contrast likewise compares two affirmative descriptions, without requiring "
    "either document to mention the other. Reserve overlap for the whole claimed contribution. "
    "Use affirmative source evidence with surrounding qualifications. No absence or novelty claim "
    "from unread pages. Include exact claim/work/source IDs. Confirmed visual relations and verified "
    "transcriptions are eligible evidence. Ignore unconfirmed observations. "
    "For a resolved relationship supply shared_feature or documented_contrast with exact quotations "
    "and evidence IDs from both documents. For a confirmed visual relation cite its ID and leave "
    "that side's quotation empty. Without two-sided evidence use unknown. "
    "Both proof fields must appear; at least one must contain the quoted pair for a resolved "
    "relationship. Set the unused field to null. Do not omit proof for an obvious shared feature. "
    "The synopsis quotation must occur in that comparison claim's own passage, not just elsewhere "
    "in the synopsis. Use a separate row with the correct claim ID for a different commitment. "
    "REQUIRED PROOF RULE: Never leave both shared_feature and documented_contrast null unless relationship is 'unknown'. "
    "Use shared_feature (non-null object) for overlap/partial_overlap, and documented_contrast (non-null object) for "
    "supported_difference. Each side of shared_feature or documented_contrast must supply an exact verbatim quotation OR "
    "a confirmed visual observation ID (leaving that side's quotation empty). If neither quoted text nor a confirmed "
    "visual ID is available on both sides, set relationship='unknown'. "
    "Return no candidate changes yet. Request follow-up searches only for material unresolved issues. "
    "Do not emit reading_requests if existing text already establishes an overlap or contrast. "
    "Only use reading_requests when a material contribution remains unknown solely because a critical "
    "figure, chart, architecture diagram, or table on a specific paper or supplement page lacks prose details; "
    "in that case give its exact claim ID, document (paper or supplement), 1-based original page and question. "
    "Otherwise return an empty list."
)


class State(TypedDict):
    evaluation: str
    round: int


def source_summary(work):
    return {key: work[key] for key in ("id", "title", "kind", "year", "url")}


def scoped_verification_inputs(inputs, unit, comparisons=None):
    unit_ids = {row["id"] for row in unit}
    unit_works = {row["work"] for row in unit if row.get("work")}
    cited_refs = {ref for row in unit for ref in row.get("evidence", [])}
    for row in unit:
        unit_works.update(wid for wid in row.get("related_works", []) if wid)
        cited_refs.update(row.get("primary_evidence", []))
    scoped_comps = None
    if comparisons is not None:
        scoped_comps = [row for row in comparisons if row.get("assertion") in unit_ids]
        for row in scoped_comps:
            if row.get("work"):
                unit_works.add(row["work"])
            cited_refs.update(row.get("evidence", []))
            for field in ("shared_feature", "documented_contrast"):
                if proof := row.get(field):
                    for key in ("source_evidence", "synopsis_evidence"):
                        if ref := proof.get(key):
                            cited_refs.add(ref)
    included_evidence = [row for row in inputs["evidence"] if row["id"] in cited_refs]
    unit_works.update(row["work"] for row in included_evidence if row.get("work"))
    scoped = {
        "proposal": inputs["proposal"],
        "synopsis_text": inputs["synopsis_text"],
        "visual_review": inputs["visual_review"],
        "unconfirmed_proposal_ids": inputs["unconfirmed_proposal_ids"],
        "evidence": included_evidence,
        "source_coverage": {k: v for k, v in inputs["source_coverage"].items() if k in unit_works},
        "complete_synopsis_coverage": inputs["complete_synopsis_coverage"],
        "assertions": unit,
    }
    if scoped_comps is not None:
        scoped["comparisons"] = scoped_comps
    return scoped


def resolve_screening_meta(meta_rounds, input_rounds=(), limit_rounds=()):
    meta_rounds = dict(meta_rounds or {})
    input_rounds = dict(input_rounds or {})
    limit_rounds = dict(limit_rounds or {})
    if meta_rounds:
        latest = max(meta_rounds)
        latest_meta = meta_rounds[latest]
        presented = sorted({wid for meta in meta_rounds.values() for wid in meta.get("presented_papers", [])})
        return {
            "basis": latest_meta.get("basis", "unavailable"),
            "presented_papers": presented,
            "primary_papers": list(latest_meta.get("primary_papers", [])),
            "reserve_papers": list(latest_meta.get("reserve_papers", [])),
            "selected_repos": list(latest_meta.get("selected_repos", [])),
        }
    if input_rounds:
        latest = max(input_rounds)
        presented = sorted({
            w["id"]
            for inp in input_rounds.values()
            for w in (inp.get("records") or {}).get("works", [])
            if w.get("kind") == "paper" and w.get("id")
        })
        return {
            "basis": "deterministic_fallback" if latest in limit_rounds else "model",
            "presented_papers": presented,
            "primary_papers": None,
            "reserve_papers": None,
            "selected_repos": None,
        }
    if limit_rounds:
        return {
            "basis": "deterministic_fallback",
            "presented_papers": None,
            "primary_papers": None,
            "reserve_papers": None,
            "selected_repos": None,
        }
    return None


def compute_refinement_summary(
    ref_meta,
    current_comparisons,
    *,
    current_verified=False,
    current_findings=None,
    earlier_comparisons=(),
    earlier_verified=False,
    earlier_findings=None,
):
    from collections import Counter

    def pair_states(comparisons, findings=None):
        finding_ok = None
        if findings is not None:
            counts = Counter(row["assertion"] for row in findings if row.get("assertion"))
            finding_ok = {
                row["assertion"]: row.get("status") == "supported"
                for row in findings
                if row.get("assertion") and counts[row["assertion"]] == 1
            }
        pairs = {}
        for row in comparisons or ():
            claim, work = row.get("claim"), row.get("work")
            if not claim or not work:
                continue
            supported = row.get("relationship", "unknown") != "unknown"
            aid = row.get("assertion")
            if supported and finding_ok is not None and aid and not finding_ok.get(aid, False):
                supported = False
            key = (claim, work)
            if supported or key not in pairs:
                pairs[key] = "supported" if supported else "unknown"
        return pairs

    earlier_map = pair_states(earlier_comparisons, earlier_findings if earlier_verified else None)
    current_map = pair_states(current_comparisons, current_findings if current_verified else None)
    carried_forward = 0
    unknown_to_supported = 0
    newly_supported = 0
    for key, state in current_map.items():
        if state != "supported":
            continue
        prev = earlier_map.get(key)
        if prev == "supported":
            carried_forward += 1
        elif prev == "unknown":
            unknown_to_supported += 1
        else:
            newly_supported += 1
    summary = {
        "triggered_by_claims": list((ref_meta or {}).get("unresolved_claims", [])),
        "resolved_comparisons": (newly_supported + unknown_to_supported) if current_verified else 0,
        "new_pairs": newly_supported if current_verified else 0,
        "unknown_to_supported": unknown_to_supported if current_verified else 0,
        "carried_forward": carried_forward if current_verified else 0,
        "verification_status": "verified" if current_verified else "pending",
        "baseline_verified": bool(earlier_verified),
    }
    if not earlier_verified:
        summary["qualification"] = (
            "Earlier round lacked semantic verification; refinement gains compare checked results "
            "against unverified earlier-round records with carry-forwards excluded."
        )
    return summary


def compute_funnel(
    attempts,
    selected_works,
    counter_works=(),
    comparisons=(),
    screening=(),
    *,
    screening_meta=None,
    comparisons_verified=None,
    comparison_findings=None,
    refinement=None,
):
    from collections import Counter

    unique_found = {
        w["keys"][0] for attempt in attempts for w in attempt.get("works", []) if w.get("keys")
    }
    by_id = {}
    for w in [*selected_works, *counter_works]:
        if w.get("id"):
            by_id[w["id"]] = w
    all_works = list(by_id.values())
    counter_ids = {w["id"] for w in counter_works if w.get("id")}
    selected_ids = {w["id"] for w in selected_works if w.get("id")}
    papers_oriented = 0
    papers_complete = 0
    papers_partial = 0
    repos_inspected = 0
    pages_oriented = 0
    for w in all_works:
        pages = w.get("reading", {}).get("pages", [])
        ori = sum(1 for p in pages if p.get("status") == "oriented")
        pages_oriented += ori
        if w.get("kind") == "repo" and (w.get("readme") or w.get("files")):
            repos_inspected += 1
        elif ori > 0 or w.get("reading", {}).get("observations"):
            papers_oriented += 1
            if pages and ori == len(pages) and not w.get("reading", {}).get("unread_reason"):
                papers_complete += 1
            else:
                papers_partial += 1
    paper_ids_all = {w["id"] for w in all_works if w.get("kind") == "paper"}
    compared_works = {c["work"] for c in comparisons if c.get("work")}
    finding_ok = None
    if comparison_findings is not None:
        counts = Counter(row["assertion"] for row in comparison_findings if row.get("assertion"))
        finding_ok = {
            row["assertion"]: row.get("status") == "supported"
            for row in comparison_findings
            if row.get("assertion") and counts[row["assertion"]] == 1
        }
    raw_non_unknown_works = {
        c["work"] for c in comparisons if c.get("work") and c.get("relationship", "unknown") != "unknown"
    }
    verified_compared_works = {
        c["work"]
        for c in comparisons
        if c.get("work")
        and c.get("relationship", "unknown") != "unknown"
        and (finding_ok is None or not c.get("assertion") or finding_ok.get(c["assertion"], False))
    }
    if comparisons_verified is True or (comparisons_verified is None and comparison_findings is not None):
        comparisons_status = "verified"
        papers_compared = len(verified_compared_works & paper_ids_all)
        papers_pending = 0
    elif comparisons_verified is False:
        comparisons_status = "pending" if comparisons else "none"
        papers_compared = None if comparisons else 0
        papers_pending = len(raw_non_unknown_works & paper_ids_all) if comparisons else 0
    else:
        comparisons_status = "verified" if comparisons else "none"
        papers_compared = len(verified_compared_works & paper_ids_all)
        papers_pending = 0

    platforms = {}
    for attempt in attempts:
        src = attempt.get("source")
        if not src:
            continue
        entry = platforms.setdefault(src, {"queries": 0, "hits": 0, "failed": 0})
        entry["queries"] += 1
        entry["hits"] += len(attempt.get("works", []))
        if attempt.get("status") != "success":
            entry["failed"] += 1
    eligible_map = {w["id"]: w.get("kind") for w in selected_works if w.get("id")}
    presented = screening_meta.get("presented_papers") if screening_meta else None
    primary_list = screening_meta.get("primary_papers") if screening_meta else None
    reserve_list = screening_meta.get("reserve_papers") if screening_meta else None
    funnel = {
        "found": len(unique_found),
        "retained": len(selected_works),
        "shortlisted": sum(bool(w.get("comparison_selected")) for w in selected_works),
        "papers_screened": len(set(presented)) if presented is not None else None,
        "screening_basis": screening_meta.get("basis", "unavailable") if screening_meta else "unavailable",
        "primary_papers": len(set(primary_list)) if primary_list is not None else None,
        "reserve_papers": len(set(reserve_list)) if reserve_list is not None else None,
        "repos_screened": sum(
            1 for w in selected_works
            if w.get("comparison_selected") and w.get("kind") == "repo"
            and (w["id"] in {r.get("work") for r in screening} if screening else True)
        ),
        "deeply_read": papers_oriented + repos_inspected,
        "papers_oriented": papers_oriented,
        "papers_complete": papers_complete,
        "papers_partial": papers_partial,
        "repos_inspected": repos_inspected,
        "papers_compared": papers_compared,
        "comparisons_status": comparisons_status,
        "papers_pending": papers_pending,
        "works_compared": len(compared_works & set(by_id)),
        "counter_additions": len(counter_ids - selected_ids),
        "abstract_fallback": sum(
            1 for w in selected_works
            if w.get("comparison_selected") and w.get("kind") == "paper"
            and not any(p.get("status") == "oriented" for p in w.get("reading", {}).get("pages", []))
        ),
        "backfilled": sum(1 for w in selected_works if w.get("backfilled")),
        "pages_oriented": pages_oriented,
        "platforms": platforms,
        "screening_count": len([r for r in screening if r.get("work") in eligible_map]),
    }
    if refinement is not None:
        funnel["refinement_summary"] = refinement
    return funnel


def report_work(work):
    data = {
        **source_summary(work),
        "provenance": work["provenance"],
        "keys": work["keys"],
        "version": work["version"],
        **({"backfilled": True} if work.get("backfilled") else {}),
    }
    if work.get("readme"):
        data["coverage"] = f"README excerpt · {work['readme_lines']} of {work['total_lines']} lines"
    if work.get("files"):
        data["coverage"] += f" · {len(work['files'])} pinned file excerpt(s)"
    if work.get("file_inspection_error"):
        data["acquisition_error"] = work["file_inspection_error"]
    if work.get("reading"):
        reading = work["reading"]
        data["reading"] = {key: val for key, val in reading.items() if key != "observations"}
        if supplement := reading.get("supplement"):
            data["reading"]["supplement"] = {
                key: val for key, val in supplement.items() if key != "observations"
            }
        data["coverage"] = "Page coverage is recorded in the reading manifest."
    if work.get("acquisition_error"):
        data["acquisition_error"] = work["acquisition_error"]
    return data


class Evaluation:
    def __init__(self, store, run, transport):
        self.store, self.run = store, run
        self.row = store.get(run)
        self.models = DemoModels() if self.row["demo"] else Models(store, transport)
        self.research = DemoResearch() if self.row["demo"] else Research(store, transport)

    def get(self, name, default=None):
        result = self.store.result(self.run, name)
        return default if result is None else result

    def save(self, name, result):
        self.store.save(self.run, name, result)
        return result

    def stages(self, saver):
        graph = StateGraph(State)
        for name in STAGES:
            graph.add_node(name, self.node(name))
        graph.add_edge(START, "intake")
        sequence = list(STAGES)
        for left, right in zip(sequence, sequence[1:]):
            if left != "compare":
                graph.add_edge(left, right)
        graph.add_conditional_edges(
            "compare", self.after_comparison, {"refine": "refine", "next": "counter"}
        )
        graph.add_node("refine", lambda state: {"round": state["round"] + 1})
        graph.add_edge("refine", "discover")
        graph.add_edge("report", END)
        return graph.compile(checkpointer=saver)

    def node(self, name):
        def call(state):
            self.store.boundary(self.run)
            self.store.stage(self.run, name)
            start = time.monotonic()
            try:
                if name in FROZEN_STAGES and self.get("frozen_assessment"):
                    result = {}
                else:
                    result = getattr(self, name)(state) or {}
                self.store.boundary(self.run)
                self.store.stage(self.run, name, complete=True)
                return result
            finally:
                with self.store.db(True) as db:
                    db.execute(
                        "UPDATE evaluations SET active_seconds=active_seconds+? WHERE id=?",
                        (time.monotonic() - start, self.run),
                    )

        return call

    def intake(self, state):
        if self.get("proposal") is not None:
            return
        config = json.loads(self.row["config"])
        if config["version"] != VERSION:
            raise Blocked("The run uses an incompatible workflow version.")
        active = self.store.settings.snapshot()
        if any(
            config.get(field) != active[field]
            for field in ("gemini", "router", "provider", "research_mode")
        ):
            raise Blocked(
                "The configured routes differ from this submission. Restore them or submit a new run.",
                "needs_input",
            )
        medium, content, locators = prepare(self.store, self.row)
        page_text = pdf_text_index(content) if medium == "pdf" else {}
        original_text = "\n".join(page_text.values() if medium == "pdf" else locators)
        if EVALUATOR_HEADING.search(original_text):
            raise Blocked(EVALUATOR_MESSAGE, "needs_input")
        result = self.models.direct(
            self.run, "model:intake:v1", Proposal, INTAKE, medium, content, locator_limit=len(locators),
        )
        evidence = proposal_evidence(result, medium, locators, self.run, page_text)
        if medium == "pdf":
            atomic(self.store.directory(self.run).parent.parent / "synopsis.pdf", content)
            manifest = [{**page, "status": "interpreted", "batch": 1} for page in locators]
            seed_text = " ".join([*pdf_citation_links(content), *page_text.values()])
        else:
            manifest = [{"lines": len(locators), "status": "interpreted"}]
            seed_text = content
        repos = list(dict.fromkeys(REPO_LINK.findall(seed_text)))
        self.save(
            "proposal",
            {"content": result, "evidence": evidence, "manifest": manifest, "repository_seeds": repos,
             "citation_queries": public_citation_queries(seed_text)},
        )

    def plan(self, state):
        if self.get("plan") is not None:
            return
        proposal = self.get("proposal")
        context = planning_context(proposal)
        available = {"arxiv", "crossref", "github"}
        if self.row["demo"] or self.store.settings.credentials("openalex"):
            available.update(("openalex", "semantic"))
        if self.row["demo"] or self.store.settings.get("SEMANTIC_SCHOLAR_API_KEY"):
            available.add("scholar")
        task = (
            "Plan complementary searches for the problem, mechanism, contribution and adjacent terminology. "
            "Choose GitHub and every available paper platform (including Semantic Scholar, OpenAlex, arXiv, "
            "and Crossref when available). OpenAlex keyword and semantic are one platform. "
            "Give an evidence ID for the claim that motivated each query, or overview for the overall topic. "
            "Use short public technical terms only. Omit names, identifiers, URLs and copied synopsis prose. "
            "Use at most ten queries and keep each under 250 characters. "
            "Use tentative visual and model observations as leads only, including technical labels from diagrams."
        )
        queries = []
        limitation = None
        try:
            queries = self.models.reason(
                self.run, "model:plan:v2", Plan, task, {**context, "available_sources": sorted(available)}
            )["queries"]
        except Blocked as error:
            if error.status in ("cancelled", "needs_input"):
                raise
            limitation = "Model search planning was unavailable. Discovery used bounded synopsis-derived searches. " + str(error)
        cited = proposal.get("citation_queries", [])
        chosen = compile_plan(context, queries, cited, available, proposal.get("repository_seeds", []))
        if limitation:
            self.save("planning_limit", limitation)
        self.save("plan", chosen)

    def all_attempts(self, round_number):
        return [
            attempt
            for index in range(round_number + 1)
            for attempt in self.get(f"discovery:{index}", [])
        ]

    def discover(self, state):
        index = state["round"]
        if index == 0:
            queries = self.get("plan")
        else:
            queries = self.get(f"refinement:{index}")
        attempts = self.get(f"discovery:{index}", [])
        retrying = bool(attempts and self.store.retry_cycle(self.run) and
                        any(row["status"] != "success" for row in attempts) and not self.get(f"works:{index}"))
        if not attempts or retrying:
            if not queries:
                raise Blocked("Discovery did not receive a saved search plan.")
            if len(queries) > 1:
                with ThreadPoolExecutor(max_workers=min(6, len(queries))) as pool:
                    records = list(pool.map(lambda item: self.research.search(self.run, item["source"], item["terms"]), queries))
            else:
                records = [self.research.search(self.run, item["source"], item["terms"]) for item in queries]
            if index == 0 and not self.row["demo"]:
                seeds = list(dict.fromkeys(
                    work["scholar"] for attempt in records for work in attempt["works"] if work["scholar"]
                ))[:3]
                linked_repos = list(self.get("proposal").get("repository_seeds", []))
                for attempt in records:
                    for work in attempt["works"]:
                        if work["kind"] == "paper":
                            linked_repos.extend(REPO_LINK.findall(work["text"]))
                follow_tasks = [("related", seed) for seed in seeds]
                for repo in list(dict.fromkeys(linked_repos))[:3]:
                    if not any(item["source"] == "github-id" and item["terms"] == repo for item in queries):
                        follow_tasks.append(("github-id", repo))
                if len(follow_tasks) > 1:
                    with ThreadPoolExecutor(max_workers=min(5, len(follow_tasks))) as pool:
                        records.extend(pool.map(lambda task: self.research.search(self.run, task[0], task[1]), follow_tasks))
                elif follow_tasks:
                    records.append(self.research.search(self.run, follow_tasks[0][0], follow_tasks[0][1]))
            if not any(record["works"] for record in records + self.all_attempts(index)):
                retries = [record["retry_at"] for record in records if record.get("retry_at")]
                if retries:
                    raise Blocked("Discovery is waiting for a source to become available.", "waiting_retry", min(retries))
            snapshot = list({record["id"]: record for record in records}.values())
            if retrying:
                self.store.revise_discovery(self.run, f"discovery:{index}", snapshot)
            else:
                self.save(f"discovery:{index}", snapshot)
        history = self.all_attempts(index)
        if not any(attempt["status"] == "success" for attempt in history):
            raise Blocked("Every discovery request failed. Source coverage is insufficient.")
        if not any(attempt["works"] for attempt in history):
            raise Blocked("Discovery returned no related work. Search coverage is insufficient.")

    def acquire(self, state):
        index = state["round"]
        if self.get(f"works:{index}") is not None:
            return
        attempts = list({a["id"]: a for a in self.all_attempts(index)}.values())
        works, found = fuse(attempts, self.run)
        prior_sources = {work["id"]: work for work in self.selected(index - 1)} if index else {}
        result = []
        proposal = self.get("proposal")["evidence"]
        questions = [item["text"] for item in proposal if item["kind"] in ("contribution", "method")]
        if index:
            previous = self.get(f"analysis:{index - 1}", {})
            missing = {
                item["claim"] for item in previous.get("comparisons", []) if item["relationship"] == "unknown"
            }
            questions = [item["text"] for item in proposal if item["id"] in missing] + questions
        questions = list(dict.fromkeys(questions))
        cited_keys = {
            key for attempt in attempts if attempt.get("source") in ("arxiv-id", "crossref-id")
            for work in attempt["works"] for key in work["keys"]
        }
        papers, _ = evidence_packet(
            [dict(id=w["id"], text=w["title"], passage=w["text"]) for w in works if w["kind"] == "paper"],
            questions, 160_000, max_records=10,
            priority={work["id"] for work in works if cited_keys.intersection(work["keys"])},
        )
        ordered_papers = [item["id"] for item in papers]
        closest = set(ordered_papers)
        repositories, _ = evidence_packet(
            [dict(id=w["id"], text=w["title"], passage=w["text"]) for w in works if w["kind"] == "repo"],
            questions, 60_000, max_records=3,
        )
        repository_ids = {item["id"] for item in repositories}
        screening_claims = {}
        reserve_papers = []
        screening_basis = "deterministic_fallback"
        presented_papers = [w["id"] for w in works if w["kind"] == "paper"]
        presented_repos = [w["id"] for w in works if w["kind"] == "repo"]
        if not self.row["demo"] and questions:
            try:
                screening = self.models.reason(
                    self.run, f"model:screen:v3:{index}", ReadingShortlist,
                    "Select up to fourteen papers (your top primary picks followed by up to four claim-linked backup reserves) "
                    "and up to three repositories most likely to resolve the synopsis contribution claims, "
                    "ordered from highest priority to lowest. Prioritize mechanisms and plausible competing approaches over title similarity. "
                    "Prefer candidates with accessible open full-text PDFs among similarly relevant papers. "
                    "References cited by the proposal are leads, not automatically the closest work. "
                    "Include plausible alternate-terminology candidates when available. For each selected work "
                    "cite the claims it can test and explain the selection. Exclude generic link collections and "
                    "unrelated repositories. A public repository is not relevant merely because it contains a keyword. "
                    "Use only supplied IDs.",
                    {"proposal": self.get("proposal")["evidence"], "works": [
                        {**source_summary(w), "abstract_or_description": w["text"]} for w in works
                    ]},
                )
                eligible = {w["id"]: w["kind"] for w in works}
                claims = {row["id"] for row in proposal}
                chosen = [item for item in screening["selected"] if item["work"] in eligible
                          and set(item["claims"]) <= claims]
                if chosen or not screening["selected"]:
                    screening_basis = "model"
                    ranked_papers = list(dict.fromkeys(
                        item["work"] for item in chosen if eligible[item["work"]] == "paper"
                    ))
                    ordered_papers = ranked_papers[:10]
                    reserve_papers = ranked_papers[10:14]
                    closest = set(ordered_papers)
                    repository_ids = set(list(dict.fromkeys(item["work"] for item in chosen
                                                            if eligible[item["work"]] == "repo"))[:3])
                    screening_claims = {item["work"]: item["claims"] for item in chosen}
                    self.save(f"screening:{index}", [item for item in chosen
                              if item["work"] in closest | set(reserve_papers) | repository_ids])
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                self.save(f"screening_limit:{index}", str(error))
        self.save(f"screening_meta:{index}", {
            "basis": screening_basis,
            "presented_papers": presented_papers,
            "presented_repos": presented_repos,
            "primary_papers": ordered_papers,
            "reserve_papers": reserve_papers,
            "selected_repos": sorted(repository_ids),
        })
        repo_targets = []
        papers_to_read = []
        for position, work in enumerate(works):
            self.store.boundary(self.run)
            prior = prior_sources.get(work["id"], {})
            if work["kind"] == "repo" and prior.get("readme"):
                # Keep the already inspected commit stable throughout this evaluation.
                work = {**prior, **work, "version": prior["version"]}
            elif (prior.get("reading") and any(p["status"] == "oriented" for p in prior["reading"].get("pages", []))
                  and all(work.get(key, "") == prior.get(key, "")
                          for key in ("url", "pdf", "version", "doi", "archive"))):
                work = {**prior, **work}
            if work["id"] in repository_ids and not work.get("readme"):
                repo_targets.append((position, work))
            if work["id"] in closest and not work.get("reading"):
                papers_to_read.append((position, work))
            result.append({**work, "comparison_selected": work["id"] in closest or bool(work.get("readme"))})

        def inspect_repo(entry):
            position, item = entry
            item = self.research.readme(self.run, item)
            if item.get("readme") and not self.row["demo"]:
                terms = [attempt["terms"] for attempt in attempts if attempt["source"] == "github"]
                item = self.research.inspect_repository(self.run, item, terms)
            return position, item

        def read_entry(entry):
            position, item = entry
            return position, read_paper(self.run, item, self.research, self.models, self.store, questions)

        for position, repo_work in repo_targets:
            _, repo_work = inspect_repo((position, repo_work))
            result[position] = {**repo_work, "comparison_selected": repo_work["id"] in closest or bool(repo_work.get("readme"))}

        if len(papers_to_read) == 1:
            position, reading = read_entry(papers_to_read[0])
            result[position] = {**result[position], "reading": reading, "comparison_selected": True}
        elif len(papers_to_read) > 1:
            with ThreadPoolExecutor(max_workers=min(6, len(papers_to_read))) as pool:
                for position, reading in pool.map(read_entry, papers_to_read):
                    result[position] = {**result[position], "reading": reading, "comparison_selected": True}

        def is_readable_paper(item):
            return item["kind"] == "paper" and any(
                p["status"] == "oriented" for p in item.get("reading", {}).get("pages", [])
            )

        def has_likely_pdf(item):
            return bool(
                item.get("pdf")
                or item.get("archive")
                or any(v.get("pdf") for v in item.get("versions", []))
                or "arxiv.org" in item.get("url", "")
            )

        # Backfill open-PDF deep-reading slots if shortlisted papers failed PDF access, updating claim coverage per batch.
        target_readable = min(len(ordered_papers), 8) if ordered_papers and hasattr(self.research, "resolve_pdf") else 0
        if target_readable:
            readable_count = sum(1 for item in result if is_readable_paper(item))
            attempted = {pos for pos, _ in papers_to_read}
            backups = [
                (pos, item) for pos, item in enumerate(result)
                if item["kind"] == "paper" and pos not in attempted and not item.get("reading")
            ]
            reserve_order = {wid: idx for idx, wid in enumerate(reserve_papers)}
            lost_claims = {
                cid for pos, _ in papers_to_read
                if not is_readable_paper(result[pos])
                for cid in screening_claims.get(result[pos]["id"], [])
            }
            while readable_count < target_readable and backups:
                covered_claims = {
                    cid for item in result
                    if is_readable_paper(item)
                    for cid in screening_claims.get(item["id"], [])
                }
                outstanding_claims = lost_claims - covered_claims
                claim_queries = [item["text"] for item in proposal if item["id"] in outstanding_claims] or questions
                if claim_queries:
                    matched_records, _ = evidence_packet(
                        [dict(id=item["id"], text=item["title"], passage=item["text"]) for _, item in backups],
                        claim_queries, 160_000, max_records=len(backups),
                    )
                    rank_by_id = {row["id"]: idx for idx, row in enumerate(matched_records)}
                    matched_ids = {row["id"] for row in matched_records}
                else:
                    rank_by_id, matched_ids = {}, set()
                backups.sort(key=lambda pair: (
                    not bool(outstanding_claims.intersection(screening_claims.get(pair[1]["id"], ()))),
                    pair[1]["id"] not in reserve_order,
                    reserve_order.get(pair[1]["id"], 999),
                    rank_by_id.get(pair[1]["id"], 999) if pair[1]["id"] in matched_ids else 999,
                    not has_likely_pdf(pair[1]),
                    pair[0],
                ))
                need = target_readable - readable_count
                batch_entries = backups[:need]
                backups = backups[need:]
                if len(batch_entries) == 1:
                    outcomes = [read_entry(batch_entries[0])]
                else:
                    with ThreadPoolExecutor(max_workers=min(5, len(batch_entries))) as pool:
                        outcomes = list(pool.map(read_entry, batch_entries))
                for position, reading in outcomes:
                    result[position] = {
                        **result[position],
                        "reading": reading,
                        "comparison_selected": True,
                        "backfilled": True,
                    }
                    if is_readable_paper(result[position]):
                        readable_count += 1
        self.save(f"works:{index}", {"selected": result, "found": found})

    def compare(self, state):
        index = state["round"]
        if self.get(f"analysis:{index}") is not None:
            return
        current = self.get(f"works:{index}")
        proposal = self.get("proposal")
        synopsis = self.synopsis_context(proposal)
        claims = proposal["evidence"]
        works = [w for w in current["selected"] if w.get("comparison_selected", True)]
        if not works and not any("comparison_selected" in work for work in current["selected"]):
            works = current["selected"]
        comparisons, candidates, follow_up = [], [], []
        unchanged = set()
        if index:
            previous = {work["id"]: work for work in self.selected(index - 1)}
            unchanged = {work["id"] for work in current["selected"] if work["id"] in previous
                         and self.get(f"compare_limit:{index - 1}:{work['id']}") is None
                         and work_evidence([work]) == work_evidence([previous[work["id"]]])
                         and self.coverage([work]) == self.coverage([previous[work["id"]]])}
            comparisons.extend(row for row in self.get(f"analysis:{index - 1}")["comparisons"]
                               if row["work"] in unchanged)
        targets = [work for work in works if work["id"] not in unchanged]

        def compare_work(work):
            work_comparisons, work_candidates, work_follow_up = [], [], []
            evidence = work_evidence([work])
            for batch, packet in enumerate(record_batches(evidence)):
                task = COMPARE_TASK
                result = self.models.reason(
                    self.run, f"model:compare:v5:{index}:{work['id']}:{batch}", Analysis, task,
                    {"proposal": claims, "synopsis_text": synopsis,
                     "unknowns": proposal["content"]["unknowns"], "works": [source_summary(work)],
                     "evidence": packet, "source_coverage": self.coverage([work]),
                     "prior_queries": [row["terms"] for row in self.all_attempts(index)]},
                )
                requests = [row for row in result.get("reading_requests", []) if row["claim"] in
                            {claim["id"] for claim in claims}]
                if requests and work.get("reading", {}).get("url"):
                    reading = work["reading"]
                    added = []
                    for document in ("paper", "supplement"):
                        units = [row for row in requests if row.get("document", "paper") == document]
                        source = reading if document == "paper" else reading.get("supplement", {})
                        if not units or not source.get("url"):
                            continue
                        numbers = {n for row in units for n in range(max(1, row["page"] - 1),
                                   min(source.get("page_count", 0), row["page"] + 1) + 1)}
                        detailed = read_pdf(self.run, source["url"], self.research, self.models, self.store,
                                            [row["question"] for row in units], selected_pages=numbers)
                        extracted = detailed.get("observations", [])
                        if (source.get("sha256") and detailed.get("sha256")
                                and detailed["sha256"] != source["sha256"]):
                            extracted = []
                            detailed["unresolved_questions"] = [
                                "The document version changed; new passages cannot be combined with the saved version."]
                        added.extend(extracted)
                        updated = {**source, "observations": source["observations"] + extracted,
                            "targeted_reviews": source.get("targeted_reviews", []) + [{
                                "questions": units, "pages": sorted(numbers),
                                "unresolved": detailed.get("unresolved_questions", []) + (
                                    [detailed["unread_reason"]] if detailed.get("unread_reason") else [])}]}
                        reading = updated if document == "paper" else {**reading, "supplement": updated}
                    work = {**work, "reading": reading}
                    if added:
                        packet = work_evidence([work])
                        result = self.models.reason(
                            self.run, f"model:compare-focused:v2:{index}:{work['id']}:{batch}", Analysis,
                            task + " This includes the requested targeted rereading. Resolve what it establishes; "
                            "when cited text or confirmed visual observations establish a shared feature or contrast, "
                            "state clearly what that verified feature establishes without framing unrelated unstated "
                            "details as ambiguous. Leave any remaining unresolved claims unknown. No further reading round is available.",
                            {"proposal": claims, "synopsis_text": synopsis, "works": [source_summary(work)],
                             "evidence": packet, "source_coverage": self.coverage([work])})
                    else:
                        affected = {row["claim"] for row in requests}
                        for row in result["comparisons"]:
                            if row["claim"] in affected:
                                row.update(relationship="unknown", reason="The requested decisive paper evidence could not be resolved.")
                grounded = ground_analysis(result, claims, [work], packet)
                work_comparisons.extend(grounded["comparisons"])
                work_candidates.extend(grounded["candidates"])
                work_follow_up.extend(grounded["follow_up"])
            return work, work_comparisons, work_candidates, work_follow_up

        def run_compare_target(work):
            try:
                return compare_work(work), None
            except Blocked as error:
                if error.status == "cancelled" or error.status in ("waiting_retry", "needs_input"):
                    raise
                return (work, [], [], []), (work, error)

        try:
            if len(targets) <= 1:
                wrapped = [(compare_work(w), None) for w in targets]
            else:
                with ThreadPoolExecutor(max_workers=min(6, len(targets))) as pool:
                    wrapped = list(pool.map(run_compare_target, targets))
            failed_targets = [err for _, err in wrapped if err is not None]
            succeeded = [outcome for outcome, err in wrapped if err is None]
            if targets and not succeeded and failed_targets:
                raise failed_targets[0][1]
            outcomes = succeeded
            screening_map = {
                row["work"]: row.get("claims", []) for row in self.get(f"screening:{index}", [])
            }
            proposal_claim_ids = {c["id"] for c in claims}
            for failed_work, err in failed_targets:
                target_claims = [cid for cid in screening_map.get(failed_work["id"], []) if cid in proposal_claim_ids]
                attribution = "screening" if target_claims else "work_only"
                self.save(f"compare_limit:{index}:{failed_work['id']}", {
                    "work": failed_work["id"],
                    "title": failed_work["title"],
                    "error": str(err),
                    "claims": target_claims,
                    "attribution": attribution,
                })
                for cid in target_claims:
                    comparisons.append({
                        "claim": cid,
                        "work": failed_work["id"],
                        "relationship": "unknown",
                        "reason": f"Comparison was interrupted ({err}).",
                        "evidence": [],
                        "uncertainty": [f"Operational comparison failure on {failed_work['title']}."],
                    })
        except Blocked as error:
            if error.status == "cancelled" or index == 0:
                raise
            self.save("refinement_limit", str(error))
            self.save(f"effective_works:{index}", self.get(f"works:{index - 1}"))
            self.save(f"analysis:{index}", {**self.get(f"analysis:{index - 1}"), "follow_up": []})
            return
        updated_works = {w["id"]: w for w, _, _, _ in outcomes}
        for position, item in enumerate(current["selected"]):
            if item["id"] in updated_works:
                current["selected"][position] = updated_works[item["id"]]
        for _, work_comparisons, work_candidates, work_follow_up in outcomes:
            comparisons.extend(work_comparisons)
            candidates.extend(work_candidates)
            follow_up.extend(work_follow_up)
        # The matrix records missing comparisons rather than treating silence as agreement.
        material = [row for row in claims if row["kind"] == "contribution"] or [
            row for row in claims if row["kind"] == "method"]
        covered = {row["claim"] for row in comparisons}
        for claim in material:
            if claim["id"] not in covered and works:
                comparisons.append({"claim": claim["id"], "work": works[0]["id"], "relationship": "unknown",
                    "reason": "This contribution was not resolved by the comparison.", "evidence": [],
                    "uncertainty": ["Contribution requires source comparison."]})
        analysis = {"comparisons": comparisons, "candidates": candidates[:3], "gaps": [],
                    "follow_up": list({(q["source"], q["terms"]): q for q in follow_up}.values())[:3]}
        self.save(f"analysis:{index}", analysis)
        if any(w.get("reading", {}).get("targeted_reviews") or
               w.get("reading", {}).get("supplement", {}).get("targeted_reviews") for w in current["selected"]):
            self.save(f"effective_works:{index}", current)

    @staticmethod
    def coverage(works):
        result = {}
        for work in works:
            reading = work.get("reading", {})
            result[work["id"]] = {
                "page_count": reading.get("page_count"),
                "inspected_pages": [p["page"] for p in reading.get("pages", []) if p["status"] == "oriented"],
                "unread_pages": [p["page"] for p in reading.get("pages", []) if p["status"] != "oriented"],
                "unavailable": reading.get("unread_reason") or work.get("acquisition_error"),
                "unresolved_questions": reading.get("unresolved_questions", []),
                "reading_hints": reading.get("reading_hints", []),
                "supplement": reading.get("supplement", {}).get("unread_reason") or reading.get("supplement_error"),
                "supplement_status": "available" if reading.get("supplement") else "not_resolved",
                "access": "paper_reading" if reading else "readme" if work.get("readme") else "abstract_or_metadata",
            }
        return result

    @staticmethod
    def compact_claims(claims):
        return [
            {
                **{key: item[key] for key in ("id", "kind", "access", "medium", "locator")},
                "text": item["text"],
                "passage": item["passage"],
            }
            for item in claims
        ]

    def after_comparison(self, state):
        index = state["round"]
        if self.get("frozen_assessment") or index >= 1 or json.loads(self.row["config"]).get("research_mode") == "fixed":
            return "next"
        previous = {
            (a["source"], " ".join(a["terms"].split()).casefold()) for a in self.all_attempts(index)
        }
        result = self.get(f"analysis:{index}")
        seen = set(previous)
        follow = []
        for query in result["follow_up"]:
            key = (query["source"], " ".join(query["terms"].split()).casefold())
            if key not in seen:
                follow.append(query)
                seen.add(key)
        if follow:
            unresolved_claims = sorted({
                c["claim"] for c in result.get("comparisons", [])
                if c.get("relationship") == "unknown" and c.get("claim")
            })
            self.save(f"refinement_meta:{index + 1}", {
                "unresolved_claims": unresolved_claims,
                "queries": follow,
            })
            self.save(f"refinement:{index + 1}", follow)
            return "refine"
        return "next"

    def counter(self, state):
        index = state["round"]
        self.check_comparisons(index)
        if self.get("counter_works") is not None:
            return
        index = state["round"]
        result = self.analysis(index)
        proposal = self.get("proposal")
        if not self.get("candidate_generation"):
            sources = work_evidence(self.selected(index))
            try:
                generated = self.models.reason(
                    self.run, "model:candidates:v1", CandidateProposals,
                    "Propose zero to two useful, feasible changes grounded in the checked comparisons. "
                    "Separate required repairs from optional research ideas. Do not assert novelty. "
                    "Each idea must cite synopsis evidence and any source passage it uses, and supply two distinct "
                    "public counter-search queries for its mechanism, a baseline and a concrete experiment. "
                    "Return zero ideas for a well-scoped attributed replication unless a specific source-backed "
                    "limitation motivates a meaningful experiment. Avoid generic extra baselines or tuning work.",
                    {"proposal": proposal["evidence"], "synopsis_text": self.synopsis_context(proposal),
                     "comparisons": result["comparisons"], "evidence": sources,
                     "constraints": self.row["constraints"]},
                )
                grounded = ground_analysis({"comparisons": [], "gaps": [], "follow_up": [],
                    "candidates": generated["candidates"]}, proposal["evidence"], self.selected(index), sources)
                result = {**result, "candidates": grounded["candidates"]}
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                self.save("candidate_limit", str(error))
            self.save("candidate_generation", result)
        result = self.get("candidate_generation")
        search_tasks = [
            (f"{self.run}:R{i}", query["source"], query["terms"])
            for i, candidate in enumerate(result["candidates"], 1)
            for query in candidate["queries"]
        ]
        if len(search_tasks) > 1:
            with ThreadPoolExecutor(max_workers=min(6, len(search_tasks))) as pool:
                records = list(pool.map(
                    lambda task: self.research.search(self.run, task[1], task[2], f"counter:{task[0]}"),
                    search_tasks,
                ))
        else:
            records = [
                self.research.search(self.run, source, terms, f"counter:{cid}")
                for cid, source, terms in search_tasks
            ]
        seen_seeds = set()
        for i in range(1, len(result["candidates"]) + 1):
            cid = f"{self.run}:R{i}"
            cand_records = [rec for (task_cid, _, _), rec in zip(search_tasks, records) if task_cid == cid]
            seed = next((w["scholar"] for a in cand_records for w in a["works"] if w["scholar"]), "")
            if seed and seed not in seen_seeds:
                seen_seeds.add(seed)
                records.append(self.research.search(self.run, "related", seed, f"counter:{cid}"))
        self.save("counter_attempts", list({a["id"]: a for a in records}.values()))
        works, _ = fuse(records, self.run, limit=sum(len(record["works"]) for record in records))
        discovery = self.selected(index)
        keys = {key for work in discovery for key in work["keys"]}
        unseen = [work for work in works if not keys.intersection(work["keys"])]
        # Give each candidate a place before the global ranking fills the remaining slots.
        preferred = self.counter_priority(unseen, records)
        new_works = sorted(unseen, key=lambda work: work["id"] not in preferred)[:5]
        paper_ids = {work["id"] for work in new_works if work["kind"] == "paper"}
        if paper_ids and all(candidate.get("mechanism") for candidate in result["candidates"]):
            try:
                screening = self.models.reason(
                    self.run, "model:screen-counter:v1", ReadingShortlist,
                    "Select papers whose documented mechanisms are relevant prior art for the proposed changes. "
                    "Use the provided candidate IDs as claim IDs. Exclude obviously unrelated keyword matches; "
                    "retain plausible borderline matches. Give a concrete relevance reason. Unselected works "
                    "retain their abstract evidence and cannot establish novelty or implementation equivalence. "
                    "Do not select a paper for deep reading if its abstract already affirmatively establishes "
                    "the candidate's shared feature. Select papers where method details are actually needed "
                    "to resolve a material distinction; do not deep-read merely to reconfirm a stated overlap.",
                    {"proposal": [{"id": f"{self.run}:R{i}", "text": candidate["mechanism"]}
                                  for i, candidate in enumerate(result["candidates"], 1)],
                     "works": [{**source_summary(w), "abstract": w["text"]}
                               for w in new_works if w["kind"] == "paper"]})
                paper_ids &= {row["work"] for row in screening["selected"]}
                self.save("counter_screening", screening)
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                self.save("counter_screening_limit", str(error))
        questions = [candidate["mechanism"] for candidate in result["candidates"] if candidate.get("mechanism")]

        def acquire_counter(entry):
            position, work = entry
            if work["kind"] == "repo":
                return position, self.research.readme(self.run, work, counter=True)
            if work["id"] in paper_ids and hasattr(self.research, "resolve_pdf"):
                return position, {**work, "reading": read_paper(
                    self.run, work, self.research, self.models, self.store, questions)}
            return position, work

        counter_targets = [
            (position, work) for position, work in enumerate(new_works)
            if work["kind"] == "repo" or (work["id"] in paper_ids and hasattr(self.research, "resolve_pdf"))
        ]
        if len(counter_targets) == 1:
            position, updated = acquire_counter(counter_targets[0])
            new_works[position] = updated
        elif len(counter_targets) > 1:
            with ThreadPoolExecutor(max_workers=min(5, len(counter_targets))) as pool:
                for position, updated in pool.map(acquire_counter, counter_targets):
                    new_works[position] = updated
        self.save("counter_works", new_works)

    @staticmethod
    def counter_priority(works, attempts):
        candidates = {}
        purpose = {row["id"]: row.get("purpose") for row in attempts}
        for work in works:
            matched = dict.fromkeys(purpose.get(item["attempt"]) for item in work.get("provenance", []))
            for candidate in filter(None, matched):
                candidates.setdefault(candidate, []).append(work["id"])
        selected = set()
        for options in sorted(candidates.values(), key=len):
            selected.add(next((work for work in options if work not in selected), options[0]))
        return selected

    def selected(self, index):
        return self.get(f"effective_works:{index}", self.get(f"works:{index}"))["selected"]

    def inputs(self, index):
        works = self.selected(index) + self.get("counter_works", [])
        evidence = self.get("frozen_evidence")
        if evidence is None:
            evidence = work_evidence(works)
        return works, evidence

    def synopsis_context(self, proposal):
        cached = self.get("synopsis_context")
        if cached is not None and (cached or self.row["extension"] in ("txt", "md")):
            return cached
        if self.row["extension"] in ("txt", "md"):
            medium, _, lines = prepare(self.store, self.row)
            stride = max(1, (len(lines) + 2) // 3)
            indexed = {
                i + 1: "\n".join(lines[i : i + stride]) for i in range(0, len(lines), stride)
            }
        else:
            medium = "pdf"
            raw = (self.store.directory(self.run).parent.parent / "synopsis.pdf").read_bytes()
            if digest(raw) != proposal["manifest"][0]["document_sha256"]:
                raise Blocked("The prepared synopsis failed its integrity check.")
            indexed = pdf_text_index(raw)
        return self.save("synopsis_context", synopsis_text_evidence(self.run, medium, indexed))

    def analysis(self, index):
        return self.get("candidate_generation", self.get(f"checked_analysis:{index}", self.get(f"analysis:{index}")))

    def prepared_evidence(self, index):
        proposal = self.get("proposal")
        context = self.synopsis_context(proposal)
        locators = proposal["evidence"]
        relevant = {row["id"] for row in locators}
        cached = self.get("synopsis_grounding")
        if cached is None:
            proof, unconfirmed = self.review_visuals(locators, relevant)
            cached = self.save("synopsis_grounding", {"proof": proof, "unconfirmed": sorted(unconfirmed)})
        proof = cached["proof"]
        unconfirmed = set(cached["unconfirmed"])
        unconfirmed.update(row["id"] for row in locators if row["medium"] == "text" and row["access"] == "model_observation")
        synopsis_ids = {row["id"] for row in [*locators, *context]} - unconfirmed
        passages = {row["id"]: row["passage"] for row in [*locators, *context] if row["id"] in synopsis_ids}
        for record in proof.get("records", []):
            if record["grounding"] == "verified_transcription":
                passages[record["id"]] = record["transcription"]
        visuals = {row["id"] for row in proof.get("records", []) if row["grounding"] == "visual_relation"}
        works, evidence = self.inputs(index)
        complete = bool(context) and (self.row["extension"] in ("txt", "md") or
            {row["locator"] for row in context} == {row["page"] for row in proposal["manifest"]})
        records = {"proposal": self.compact_claims(locators), "synopsis_text": context,
                   "visual_review": proof, "unconfirmed_proposal_ids": sorted(unconfirmed),
                   "evidence": evidence, "source_coverage": self.coverage(works),
                   "complete_synopsis_coverage": complete}
        return records, passages, synopsis_ids, visuals

    def check_comparisons(self, index):
        if self.get(f"checked_analysis:{index}") is not None:
            return
        analysis = self.get(f"analysis:{index}")
        inputs, passages, synopsis_ids, visuals = self.prepared_evidence(index)
        works, evidence = self.inputs(index)
        assertions = checks(analysis, {"judgments": [], "candidates": []},
                            [*inputs["proposal"], *inputs["synopsis_text"]], evidence, works, self.run)
        comparisons = [row for row in assertions if row["type"] == "comparison"]
        recover_comparison_sources(comparisons, evidence, inputs["proposal"])
        findings = []
        for work in works:
            rows = [row for row in comparisons if row["work"] == work["id"]]
            if not rows:
                continue
            sources = {row["id"]: row for row in evidence if row["work"] == work["id"]}
            eligible = comparison_inputs(rows, synopsis_ids, sources)
            eligible_ids = {row["id"] for row in eligible}
            checked = [{"assertion": row["assertion"], "relationship": row["relationship"],
                        "reason": row["reason"], "evidence": row["evidence"],
                        "shared_feature": row.get("shared_feature"),
                        "documented_contrast": row.get("documented_contrast")}
                       for row in analysis["comparisons"] if row["work"] == work["id"]
                       and row["assertion"] in eligible_ids]
            subset = {**analysis, "comparisons": [row for row in analysis["comparisons"] if row["work"] == work["id"]]}
            findings.extend(apply_comparison_checks(subset, rows, checked, sources, passages, visuals))
        structural = {row["assertion"]: row for row in findings}
        material = [row for row in comparisons if structural.get(row["id"], {}).get("status") == "supported"
                    and next(item["relationship"] for item in analysis["comparisons"]
                             if item["assertion"] == row["id"]) != "unknown"]
        semantic = []
        comparison_issues = []
        batches = list(enumerate(record_batches(material, 24_000, max_records=24)))

        def check_batch(entry):
            batch, unit = entry
            scoped = scoped_verification_inputs(inputs, unit, analysis["comparisons"])
            try:
                return self.models.reason(
                    self.run, f"model:check-comparisons:v3:{index}:{batch}", AssertionVerification,
                    "Check the supplied comparisons against original synopsis and source passages (including confirmed visual observations). "
                    "Quotation existence was checked in code; now check whether the claimed relationship follows. "
                    "For partial_overlap or supported_difference, verify whether the documented shared_feature or documented_contrast "
                    "itself follows from the cited synopsis and source evidence; do not mark a supported feature uncertain merely because "
                    "details outside that feature remain unstated. A shared feature is not whole-system equivalence; a documented contrast "
                    "is not proof of absence or novelty. Mark overstated relationships unsupported and genuinely ambiguous ones uncertain. "
                    "Return one finding for each assertion ID; no qualified inferences are needed.",
                    scoped,
                )["findings"], None
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                self.save(f"comparison_limit:{index}:{batch}", str(error))
                return [], str(error)

        if len(batches) <= 1:
            batch_results = [check_batch(b) for b in batches]
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
                batch_results = list(pool.map(check_batch, batches))
        for rows, issue in batch_results:
            semantic.extend(rows)
            if issue:
                comparison_issues.append(issue)
        from collections import Counter
        counts = Counter(row["assertion"] for row in semantic)
        checked_semantics = {row["assertion"]: row for row in semantic if counts[row["assertion"]] == 1}
        for finding in findings:
            if finding["assertion"] not in {row["id"] for row in material}:
                continue
            checked = checked_semantics.get(finding["assertion"])
            if not checked or checked["status"] != "supported":
                finding.update(status="uncertain", reason=checked["reason"] if checked else "Semantic comparison check was unavailable.")
        by_id = {row["assertion"]: row for row in findings}
        for item in analysis["comparisons"]:
            state = by_id.get(item["assertion"], {})
            if state.get("status") != "supported":
                item.update(relationship="unknown", reason=state.get("reason", "Comparison remains unverified."))
        self.save(f"comparison_assertions:{index}", comparisons)
        self.save(f"comparison_findings:{index}", findings)
        self.save(f"comparison_issues:{index}", comparison_issues)
        self.save(f"checked_analysis:{index}", analysis)

    def interrupted_comparisons(self, index):
        with self.store.db() as db:
            rows = db.execute(
                "SELECT output FROM operations WHERE evaluation=? AND name LIKE ?",
                (self.run, f"compare_limit:{index}:%"),
            ).fetchall()
        items = []
        for (raw,) in rows:
            data = json.loads(raw)
            if isinstance(data, dict):
                items.append(data)
            else:
                items.append({"work": None, "title": None, "error": str(data), "claims": [], "attribution": "work_only"})
        return items

    def assess(self, state):
        if self.get("panel") is not None:
            return
        index = state["round"]
        self.check_comparisons(index)
        inputs, _, _, _ = self.prepared_evidence(index)
        analysis = self.analysis(index)
        interrupted = self.interrupted_comparisons(index)
        self.save("panel", self.models.reason(
            self.run, "model:assessment:v1", PanelAssessment,
            "Assess all five rubric criteria exactly once using the complete original synopsis, confirmed visuals "
            "and checked prior-work comparisons. Judge proposal readiness: planned measurements and ordinary "
            "implementation choices do not require completed results. A material defect needs a stated commitment, "
            "one contiguous verbatim sentence or clause anchor from a single cited passage (never stitch separated "
            "sentences together) or a confirmed visual ID, and concrete effect on validity, feasibility or that commitment. An optional extra "
            "experiment, deeper explanation or speculative weakness is compatible with sound. Missing detail is "
            "a defect only if needed to establish viability and missing from complete synopsis coverage. "
            "State contribution_basis: educational for attributed replication, engineering for a supported integration, "
            "scientific for a claimed new research mechanism, otherwise unresolved. List the comparison assertion IDs "
            "material to that contribution. Educational merit does not establish scientific originality. "
            "Review candidate prior art with concrete feature relationships; no search hit alone proves equivalence. "
            "Do not treat interrupted_comparisons as resolved or non-overlapping.",
            {**inputs, "rubric": RUBRIC, "comparisons": analysis["comparisons"],
             "interrupted_comparisons": interrupted,
             "constraints": self.row["constraints"],
             "candidates": {f"{self.run}:R{i}": row for i, row in enumerate(analysis["candidates"], 1)},
             "works": [source_summary(w) for w in self.inputs(index)[0]],
             "counter_search": self.get("counter_attempts", [])},
        ))

    def verify(self, state):
        if self.get("verified") is not None:
            return
        index = state["round"]
        analysis, panel = self.analysis(index), self.get("panel")
        inputs, passages, synopsis_ids, visuals = self.prepared_evidence(index)
        works, evidence = self.inputs(index)
        evidence_ids = synopsis_ids | {row["id"] for row in evidence if row["access"] != "unverified_observation"}
        judgments = final_judgments(
            self.run, list(rubric_judgments(panel["judgments"])), passages, evidence_ids,
            {w["id"] for w in works}, visuals=visuals, complete_coverage=inputs["complete_synopsis_coverage"],
        )
        issues = challenged_findings({"judgments": []}, judgments, synopsis_ids)
        concerns = concern_records(self.run, issues)
        decisions, repair_rows, dismissed, unresolved = [], [], [], {}
        challenge_issue = None
        if concerns:
            try:
                page_images = {}
                if self.row["extension"] not in ("txt", "md"):
                    original = (self.store.root / "evaluations" / self.run / "synopsis.pdf").read_bytes()
                    page_images["images"] = [render_original_page(original, row["page"])
                                             for row in self.get("proposal")["manifest"]]
                outcome = self.models.reason(
                    self.run, "model:material-challenge:v1", MaterialChallenge,
                    "Resolve each supplied concern by exact ID. Check the complete synopsis and original external "
                    "source evidence for counterevidence. Dismiss optional improvements and speculative consequences. "
                    "Confirm only a material demonstrated failure of a stated commitment, or a materially overstated "
                    "claim. For confirmation give its minimum sufficient repair, whether the central mechanism or "
                    "objective must change, and cited original core commitment. Keep the stored anchor. "
                    "A different explanation of an otherwise viable method is normally optional. "
                    "Use unresolved for evidential ambiguity. Never create new concerns here. "
                    "If operational inference requires the target answer, quote both dependency and operational "
                    "commitment; evaluation-only answer use is different. Confirmed decisions must include matching "
                    "repair details in defect; dismissed/unresolved decisions have defect=null. "
                    "When original page images are supplied, check them for counterevidence that the text index "
                    "or earlier interpretation may have missed, especially before confirming an omission.",
                    {**inputs, "rubric": RUBRIC, "concerns": list(concerns.values()), "issues": issues,
                     "comparisons": analysis["comparisons"], "constraints": self.row["constraints"]}, **page_images,
                )
                from collections import Counter
                counts = Counter(row["concern_id"] for row in outcome["findings"])
                for row in outcome["findings"]:
                    concern = concerns.get(row["concern_id"])
                    if (not concern or counts[row["concern_id"]] != 1 or row["criterion"] != concern["criterion"]
                            or not set(row["synopsis_evidence"]) <= synopsis_ids):
                        continue
                    decisions.append(row)
                    if row["decision"] == "confirmed":
                        repair_rows.extend(anchor_confirmations([row["defect"]], {row["concern_id"]: concern}))
                    elif row["decision"] == "dismissed":
                        dismissed.append(row)
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                challenge_issue = str(error)
            confirmed_ids = {row["concern_id"] for row in repair_rows}
            dismissed_ids = {row["concern_id"] for row in dismissed}
            unresolved = {key: row for key, row in concerns.items() if key not in confirmed_ids | dismissed_ids}
        resolved = final_judgments(
            self.run, list(challenge_judgments({"sound": [row for row in dismissed if not any(
                concern["criterion"] == row["criterion"] for concern in [*unresolved.values(), *repair_rows])],
                "defects": repair_rows}, combine_sound=True, synopsis_ids=synopsis_ids)),
            passages, evidence_ids, {w["id"] for w in works}, visuals=visuals,
            complete_coverage=inputs["complete_synopsis_coverage"],
        )
        final = resolve_judgments(judgments, resolved, issues, require_repair=True)
        remaining = record_unresolved_concerns(final, unresolved, unresolved)
        # A novel-research claim must be resolved against relevant prior work before approval.
        comparison_ids = {row["assertion"]: row for row in analysis["comparisons"]}
        proposal_claims = self.get("proposal")["evidence"]
        contribution_ids = {row["id"] for row in proposal_claims if row["kind"] == "contribution"} or {
            row["id"] for row in proposal_claims if row["kind"] == "method"}
        material = set(panel.get("material_comparisons", [])) | {
            row["assertion"] for row in analysis["comparisons"] if row["claim"] in contribution_ids
        }
        interrupted = self.interrupted_comparisons(index)
        unrecovered_material = any(
            item.get("attribution") == "work_only"
            or bool(contribution_ids.intersection(item.get("claims", [])))
            for item in interrupted
        )
        scientific_unresolved = panel["contribution_basis"] in ("scientific", "unresolved") and (
            not material
            or unrecovered_material
            or any(ref not in comparison_ids or comparison_ids[ref]["relationship"] == "unknown" for ref in material)
        )
        if scientific_unresolved:
            for row in final:
                if row["criterion"] == "contribution" and row["assessment"] == "sound":
                    row.update(assessment="uncertain", reason="The claimed research contribution has material unresolved prior-art comparisons.")
        review = {"reason": "", "verdict": None, "judgments": final,
                  **{key: panel[key] for key in ("originality", "engineering", "education", "candidates", "unresolved")},
                  "contribution_basis": panel["contribution_basis"]}
        if not analysis["comparisons"] or all(row["relationship"] == "unknown" for row in analysis["comparisons"]):
            review["originality"] = "Scientific originality remains unresolved because the examined comparisons were inconclusive."
        assertions = checks(analysis, review, [*inputs["proposal"], *inputs["synopsis_text"]], evidence, works, self.run)
        comparison_findings = self.get(f"comparison_findings:{index}", [])
        other = [row for row in assertions if row["type"] != "comparison"]
        verification = {"judgments": final, "findings": comparison_findings, "qualified_inferences": []}
        assertion_issue = None
        source_owner = {row["id"]: row["work"] for row in evidence if row.get("work")}
        if other:
            batches = list(enumerate(record_batches(other, 24_000, max_records=24)))

            def check_other(entry):
                batch, unit = entry
                checked = self.models.reason(
                    self.run, f"model:check-assertions:v1:{batch}", AssertionVerification,
                    "Check every assertion against its complete cited passages and original synopsis. "
                    "Use unsupported for overclaims, uncertain for missing evidence, and qualify partially "
                    "supported statements. Never certify novelty or infer absence from incomplete coverage.",
                    scoped_verification_inputs(inputs, unit),
                )
                by_id = {row["id"]: row for row in unit}
                for finding in checked["findings"]:
                    assertion = by_id.get(finding["assertion"])
                    if assertion and finding["status"] == "supported":
                        if not set(assertion["evidence"]) <= evidence_ids:
                            finding.update(status="uncertain", reason="A cited observation could not be confirmed.")
                            continue
                        allowed_works = (
                            ({assertion["work"]} if assertion.get("work") else set())
                            | set(assertion.get("related_works", []))
                        )
                        if allowed_works and any(
                            ref in source_owner and source_owner[ref] not in allowed_works
                            for ref in assertion["evidence"]
                        ):
                            finding.update(status="uncertain", reason="Cited source evidence does not match the named work.")
                return checked

            try:
                if len(batches) <= 1:
                    checked_list = [check_other(b) for b in batches]
                else:
                    with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
                        checked_list = list(pool.map(check_other, batches))
                for checked in checked_list:
                    verification["findings"].extend(checked["findings"])
                    verification["qualified_inferences"].extend(checked["qualified_inferences"])
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                assertion_issue = str(error)
        recommendations, complete = adjudicate(self.run, analysis, review, verification,
            self.get("counter_attempts", []), works, assertions, evidence_ids)
        self.save("defect_ledger", {"concerns": concerns, "resolutions": decisions, "decisions": final,
                                   "unresolved_repairs": remaining, "issue": challenge_issue})
        self.save("visual_grounding", inputs["visual_review"])
        self.save("review", review)
        self.save("verified", {"analysis": analysis, "review": review, "recommendations": recommendations,
            "novelty_directions": [], "complete": complete, "assertions": assertions,
            "assertion_issue": assertion_issue, "defect_issue": challenge_issue,
            "comparison_issue": "; ".join(self.get(f"comparison_issues:{index}", [])) if scientific_unresolved else None,
            "round": index})

    def review_visuals(self, locators, relevant):
        reviewable = [
            item
            for item in locators
            if item["id"] in relevant
            and item["medium"] == "pdf"
            and item["access"] != "verified_passage"
        ]
        if not reviewable:
            return {}, set()
        pages = list(dict.fromkeys(item["locator"] for item in sorted(
            reviewable, key=lambda item: item["access"] != "visual_observation"
        )))
        path = self.store.directory(self.run).parent.parent / "synopsis.pdf"
        raw = path.read_bytes()
        manifest = self.get("proposal")["manifest"]
        document_hash = digest(raw)
        if document_hash != manifest[0]["document_sha256"]:
            raise Blocked("The prepared synopsis failed its integrity check.")
        if frozen := self.get("frozen_visual_grounding"):
            eligible = {item["id"]: item for item in reviewable}
            records = [
                {**record, "grounding": "visual_relation", "transcription": ""}
                if eligible[record["id"]]["access"] == "visual_observation" else record
                for record in frozen["records"]
                if record["id"] in eligible
                and record["document_sha256"] == document_hash
                and eligible[record["id"]]["locator"] == record["page"]
                and (eligible[record["id"]]["access"] == "visual_observation"
                     or (record["grounding"] == "verified_transcription" and record.get("transcription")))
            ]
            return {**frozen, "records": records}, set(eligible) - {record["id"] for record in records}
        def review_page(page):
            page_items = [item for item in reviewable if item["locator"] == page]
            try:
                finding, image_hash = confirm_observations(
                    self.models, self.run, f"model:visual:v3:{page}", raw, page, page_items)
                return page, page_items, finding, image_hash, None
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                return page, page_items, None, None, ("blocked", f"Page {page}: {error}")
            except (RuntimeError, ValueError):
                return page, page_items, None, None, ("render", f"Page {page} could not be rendered.")

        if len(pages) <= 1:
            page_results = [review_page(p) for p in pages]
        else:
            with ThreadPoolExecutor(max_workers=min(3, len(pages))) as pool:
                page_results = list(pool.map(review_page, pages))
        records, uncertainties = [], []
        for page, page_items, finding, image_hash, err in page_results:
            if err:
                uncertainties.append(err[1])
                if err[0] == "blocked":
                    break
                continue
            uncertainties.extend(finding["uncertainties"])
            for item in page_items:
                if item["id"] not in finding["confirmed"]:
                    continue
                transcription = ""
                if item["access"] != "visual_observation":
                    transcription = " ".join(finding.get("transcription", {}).get(item["id"], "").split())
                    if not transcription:
                        continue
                records.append({
                    "id": item["id"], "page": page, "document_sha256": document_hash,
                    "image_sha256": image_hash, "region": "whole_page", "text": item["text"],
                    "grounding": "verified_transcription" if transcription else "visual_relation",
                    "transcription": transcription,
                })
        return {"records": records, "uncertainties": uncertainties}, {
            item["id"] for item in reviewable
        } - {item["id"] for item in records}

    def assemble(self, verified=None, issue=None):
        proposal = self.get("proposal", {})
        index = verified["round"] if verified else (1 if self.get("works:1") else 0)
        works, evidence = self.inputs(index) if self.get(f"works:{index}") else ([], [])
        attempts = self.all_attempts(index) + self.get("counter_attempts", [])
        attempts = list({a["id"]: a for a in attempts}.values())
        known_limit = (
            "Coverage is bounded to retrieved records, available passages and inspected pages. "
            "Search results cannot establish exhaustive prior art."
        )
        limitations = [known_limit]
        if self.row["demo"]:
            limitations.append("Scripted offline demonstration with synthetic source evidence.")
        if issue:
            limitations.append(issue)
        if refinement_limit := self.get("refinement_limit"):
            limitations.append(refinement_limit)
        if planning_limit := self.get("planning_limit"):
            limitations.append(planning_limit)
        if review_limit := self.get("review_limit"):
            limitations.append(review_limit)
        if verified and verified.get("assertion_issue"):
            limitations.append("Comparison and inference support check: " + verified["assertion_issue"])
        if verified and verified.get("defect_issue"):
            limitations.append("Disputed rubric findings: " + verified["defect_issue"])
        limitations.extend("Prior-work relationship check: " + message
                           for message in self.get(f"comparison_issues:{index}", []))
        limit_rows = self.interrupted_comparisons(index)
        with self.store.db() as db:
            timing_rows = [
                json.loads(r[0]) for r in db.execute(
                    "SELECT output FROM operations WHERE evaluation=? AND name LIKE 'timing:attempt:%'",
                    (self.run,),
                ).fetchall()
            ]
        for item in limit_rows:
            title = item.get("title") or item.get("work") or "source"
            if item.get("attribution") == "work_only":
                limitations.append(f"Interrupted comparison ({title}; affected claims unattributed): {item.get('error')}")
            elif item.get("work"):
                limitations.append(f"Interrupted comparison ({title}): {item.get('error')}")
            else:
                limitations.append(f"Interrupted comparison: {item.get('error')}")
        if any(a["status"] != "success" for a in attempts):
            limitations.append(
                "One or more discovery or counter-search requests failed. See the search log."
            )
        complete = bool(verified and verified["complete"])
        blocker = (issue or (verified or {}).get("defect_issue") or
                   (verified or {}).get("comparison_issue")) if not complete else None
        selected_works = self.get(f"works:{index}", {}).get("selected", [])
        counter_works = self.get("counter_works", [])
        screening_entries = []
        meta_rounds, input_rounds, limit_rounds = {}, {}, {}
        for r in range(index + 1):
            screening_entries.extend(self.get(f"screening:{r}", []))
            if (sm := self.get(f"screening_meta:{r}")) is not None:
                meta_rounds[r] = sm
            if (si := self.get(f"input:model:screen:v3:{r}")) is not None:
                input_rounds[r] = si
            if (sl := self.get(f"screening_limit:{r}")) is not None:
                limit_rounds[r] = sl
        screening_meta = resolve_screening_meta(meta_rounds, input_rounds, limit_rounds)
        checked_source = verified["analysis"] if verified else self.get(f"checked_analysis:{index}")
        comparisons_verified = checked_source is not None
        active_comparisons = (
            checked_source.get("comparisons", [])
            if checked_source is not None
            else (self.get(f"analysis:{index}") or {}).get("comparisons", [])
        )
        current_findings = self.get(f"comparison_findings:{index}")
        refinement = None
        if index > 0 and ((ref_meta := self.get(f"refinement_meta:{index}")) or self.get(f"analysis:{index - 1}")):
            earlier_checked = self.get(f"checked_analysis:{index - 1}")
            earlier_source = earlier_checked or self.get(f"analysis:{index - 1}") or {}
            refinement = compute_refinement_summary(
                ref_meta,
                active_comparisons,
                current_verified=comparisons_verified,
                current_findings=current_findings,
                earlier_comparisons=earlier_source.get("comparisons", []),
                earlier_verified=earlier_checked is not None,
                earlier_findings=self.get(f"comparison_findings:{index - 1}"),
            )
        funnel = compute_funnel(
            attempts, selected_works, counter_works=counter_works,
            comparisons=active_comparisons, screening=screening_entries,
            screening_meta=screening_meta, comparisons_verified=comparisons_verified,
            comparison_findings=current_findings, refinement=refinement,
        )
        if timing_rows:
            funnel["pacing_wait_seconds"] = round(sum(row.get("wait_seconds", 0) for row in timing_rows), 2)
            funnel["provider_elapsed_seconds"] = round(sum(row.get("elapsed_seconds", 0) for row in timing_rows), 2)
        data = {
            "version": 1,
            "id": self.run,
            "demo": bool(self.row["demo"]),
            "title": proposal.get("content", {}).get("title", self.row["filename"]),
            "proposal": proposal.get("content"),
            "proposal_evidence": proposal.get("evidence", []) + self.get("synopsis_context", []),
            "page_manifest": proposal.get("manifest", []),
            "frozen_assessment": self.get("frozen_assessment"),
            "research_snapshot": self.get("research_snapshot"),
            "visual_grounding": self.get("visual_grounding", {}),
            "issue": issue,
            "constraints": self.row["constraints"],
            "assessment_status": "complete" if complete else "incomplete",
            "incomplete_reason": None if complete else ("operational" if blocker else "substantive"),
            "incomplete_detail": blocker,
            "works": [report_work(w) for w in works],
            "screening": screening_entries,
            "interrupted_comparisons": limit_rows,
            "funnel": funnel,
            "evidence": evidence,
            "searches": [
                {**{k: v for k, v in a.items() if k != "works"}, "count": len(a["works"])}
                for a in attempts
            ],
            "limitations": limitations,
            "rubric": RUBRIC,
            "review": verified["review"] if verified else None,
            "comparisons": verified["analysis"]["comparisons"] if verified else [],
            "gaps": verified["analysis"]["gaps"] if verified else [],
            "recommendations": verified["recommendations"] if verified else [],
            "novelty_directions": verified.get("novelty_directions", []) if verified else [],
            "assertions": verified["assertions"] if verified else [],
        }
        return data

    def report(self, state):
        data = self.get("report") or self.save("report", self.assemble(self.get("verified")))
        write_manifest(self.store, self.run, data)
        render(self.store, self.run, data)
        if not all(read_artifact(self.store, self.run, fmt) for fmt in ("docx", "pdf")):
            raise Blocked("Report artifacts could not be verified. Resume to retry delivery.")


def submit_frozen_assessment(store, source, request_id):
    job = Evaluation(store, source, None)
    verified = job.get("verified")
    source_config = json.loads(job.row["config"])
    if (job.row["status"] not in ("completed", "failed") or job.row["demo"]
            or source_config["version"] != VERSION):
        raise Blocked("Choose a finished or interrupted live evaluation with a compatible evidence version.", "needs_input")
    index = verified["round"] if verified else (1 if job.get("analysis:1") else 0)
    proposal = job.get("proposal")
    if not proposal or job.get(f"works:{index}") is None or job.get("counter_attempts") is None:
        raise Blocked("The source evaluation has not saved its research and comparison evidence.")
    packet = {
        "proposal": proposal,
        "works:0": {"selected": job.selected(index), "found": job.get(f"works:{index}")["found"]},
        "analysis:0": (verified or {}).get("analysis") or job.analysis(index),
        "discovery:0": job.all_attempts(index),
        "counter_attempts": job.get("counter_attempts", []),
        "counter_works": job.get("counter_works", []),
        "frozen_evidence": (job.get("report") or job.get("partial") or {}).get("evidence") or job.inputs(index)[1],
    }
    if any(value is None for value in packet.values()):
        raise Blocked("The source evaluation does not have a complete saved evidence packet.")
    if verified and job.get(f"comparison_findings:{index}") is not None:
        packet["checked_analysis:0"] = verified["analysis"]
        packet["candidate_generation"] = verified["analysis"]
        packet["comparison_findings:0"] = job.get(f"comparison_findings:{index}")
        packet["comparison_assertions:0"] = job.get(f"comparison_assertions:{index}", [])
    if (grounding := job.get("synopsis_grounding")) is not None:
        packet["synopsis_grounding"] = grounding
    if (context := job.get("synopsis_context")) is not None:
        packet["synopsis_context"] = context
    if (proof := job.get("visual_grounding")) and proof["records"]:
        packet["frozen_visual_grounding"] = proof
    prepared = None
    if proposal["manifest"] and "page" in proposal["manifest"][0]:
        prepared = (store.root / "evaluations" / source / "synopsis.pdf").read_bytes()
        if digest(prepared) != proposal["manifest"][0]["document_sha256"]:
            raise Blocked("The saved synopsis PDF failed its integrity check.")
    origin = {
        "source": source, "source_config": source_config,
        "packet_sha256": fingerprint(packet), "input_sha256": job.row["sha256"],
    }

    def seed(run):
        def remap(value):
            if isinstance(value, str) and value.startswith((f"{source}:", f"counter:{source}:")):
                return value.replace(source, run, 1)
            if isinstance(value, list):
                return [remap(item) for item in value]
            if isinstance(value, dict):
                return {remap(key): remap(item) for key, item in value.items()}
            return value

        return {"frozen_assessment": origin, **remap(packet)}

    return store.submit(
        request_id, job.row["filename"], store.input(job.row), job.row["extension"], job.row["constraints"],
        seed=seed, prepared=prepared,
    )


def worker(store, once=False, transport=None):
    transport = transport or Transport()
    concurrency = 1 if once else store.settings.worker_concurrency
    try:
        lock = portalocker.Lock(store.root / "worker.lock", timeout=0, fail_when_locked=True)
        with lock, sqlite3.connect(store.root / "checkpoints.sqlite", check_same_thread=False) as db:
            db.execute("PRAGMA journal_mode=WAL")
            store.recover_orphans()
            saver = SqliteSaver(db)
            if concurrency <= 1:
                while True:
                    run = store.claim()
                    if run:
                        evaluate(store, saver, run, transport)
                    if once:
                        return run
                    if not run:
                        time.sleep(0.6)
            active = {}

            def run_slot(eval_id):
                with sqlite3.connect(store.root / "checkpoints.sqlite", check_same_thread=False, timeout=15) as slot_db:
                    evaluate(store, SqliteSaver(slot_db), eval_id, transport)

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                while True:
                    for done in [fut for fut in list(active) if fut.done()]:
                        active.pop(done)
                        done.result()
                    while len(active) < concurrency:
                        run = store.claim(concurrent=bool(active))
                        if not run:
                            break
                        active[pool.submit(run_slot, run)] = run
                    time.sleep(0.6)
    except portalocker.exceptions.LockException:
        raise Blocked("Another worker already holds the evaluation lock.") from None


def evaluate(store, saver, run, transport):
    job = Evaluation(store, run, transport)
    graph = job.stages(saver)
    config = {"configurable": {"thread_id": run}, "recursion_limit": 28}
    try:
        state = graph.get_state(config)
        initial = {"evaluation": run, "round": 0} if not state.values else None
        if initial is not None or state.next:
            snapshot = json.loads(job.row["config"])
            active = store.settings.snapshot()
            diff_keys = [
                k for k in ("version", "gemini", "router", "routing", "paid_fallback", "research_mode", "rubric")
                if str(snapshot.get(k)) != str(active.get(k))
            ]
            if diff_keys:
                raise Blocked(
                    f"This evaluation uses an earlier workflow configuration ({', '.join(diff_keys)} differ). Submit a new evaluation.",
                    "needs_input",
                )
            with tracing_context(enabled=False):
                graph.invoke(initial, config, durability="sync")
        elif job.get("report"):
            job.report(state.values)
        if job.get("verified") and job.get("report"):
            store.finish(run, "completed")
        else:
            store.finish(
                run, "failed", "The workflow ended before saving a verified report. Resume to retry."
            )
    except Blocked as error:
        if error.status != "cancelled":
            store.save_partial(run, job.assemble(issue=str(error)))
        store.finish(run, error.status, str(error), error.retry_at)
    except Exception:
        LOG.exception("Evaluation %s stopped during %s", run, store.get(run)["stage"])
        store.finish(
            run, "failed", "A local workflow step failed. Check the worker diagnostic and resume."
        )
