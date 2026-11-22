import json
import logging
import sqlite3
import time
from typing import TypedDict

import portalocker
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from .assessment import (
    RUBRIC,
    adjudicate,
    apply_comparison_checks,
    challenge_judgments,
    challenged_findings,
    checks,
    comparison_inputs,
    final_judgments,
    recover_comparison_sources,
    resolve_judgments,
)
from .config import VERSION, Blocked
from .demo import DemoModels, DemoResearch
from .domain import (
    Analysis,
    AssertionVerification,
    ComparisonVerification,
    CounterevidenceAudit,
    DefectCheck,
    Plan,
    Proposal,
    Review,
    RubricVerification,
    VisualCheck,
)
from .evidence import evidence_packet
from .gateway import ACTIVE_LIMIT, AssessmentReserve
from .intake import pdf_text_index, prepare, proposal_evidence, synopsis_text_evidence
from .models import INTAKE, Models
from .reader import read_paper, render_original_page, work_evidence
from .reporting import read_artifact, render, write_manifest
from .research import REPO_LINK, Research, fuse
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


class State(TypedDict):
    evaluation: str
    round: int


def source_summary(work):
    return {key: work[key] for key in ("id", "title", "kind", "year", "url")}


def report_work(work):
    data = {
        **source_summary(work),
        "provenance": work["provenance"],
        "keys": work["keys"],
        "version": work["version"],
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
            if self.store.get(self.run)["active_seconds"] >= ACTIVE_LIMIT:
                raise Blocked("The evaluation reached its active runtime limit.")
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
            for field in ("gemini", "router", "provider", "limits", "research_mode")
        ):
            raise Blocked(
                "The configured routes or caps differ from this submission. Restore them or submit a new run.",
                "needs_input",
            )
        medium, content, locators = prepare(self.store, self.row)
        result = self.models.direct(self.run, "model:intake:v1", Proposal, INTAKE, medium, content)
        page_text = pdf_text_index(content) if medium == "pdf" else {}
        evidence = proposal_evidence(result, medium, locators, self.run, page_text)
        if medium == "pdf":
            atomic(self.store.directory(self.run).parent.parent / "synopsis.pdf", content)
            manifest = [{**page, "status": "interpreted", "batch": 1} for page in locators]
            seed_text = " ".join(page_text.values())
        else:
            manifest = [{"lines": len(locators), "status": "interpreted"}]
            seed_text = content
        repos = list(dict.fromkeys(REPO_LINK.findall(seed_text)))[:2]
        self.save(
            "proposal",
            {"content": result, "evidence": evidence, "manifest": manifest, "repository_seeds": repos},
        )

    def plan(self, state):
        proposal = self.get("proposal")
        task = (
            "Plan complementary searches for the problem, mechanism, contribution and adjacent terminology. "
            "Use openalex keyword and semantic descriptions, Semantic Scholar lexical terms, arXiv where relevant, "
            "Crossref bibliographic terms, and short GitHub repository terms. Include GitHub and at least two "
            "paper sources. Use public technical terms only; omit names, private identifiers and copied prose. "
            "Use no more than eight queries. Keep each query under 250 characters. "
            "Include named public works as seed searches if relevant."
        )
        planning_context = {
            "title": proposal["content"]["title"],
            "summary": proposal["content"]["summary"],
            "claims": [claim["text"] for claim in proposal["content"]["claims"]],
            "repository_seeds": proposal.get("repository_seeds", []),
        }
        queries = self.models.reason(self.run, "model:plan:v1", Plan, task, planning_context)["queries"]
        chosen = queries[:6]
        terms = queries[0]["terms"]
        if not any(query["source"] == "github" for query in chosen):
            chosen.append({"source": "github", "terms": terms})
        if all(query["source"] == "github" for query in chosen):
            chosen.append({"source": "crossref", "terms": terms})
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
        if attempts:
            if not any(a["status"] == "success" for a in self.all_attempts(index)):
                raise Blocked("Every discovery request failed. Source coverage is insufficient.")
            return
        records = [self.research.search(self.run, item["source"], item["terms"]) for item in queries]
        if index == 0 and not self.row["demo"]:
            seeds = [
                work["scholar"] for attempt in records for work in attempt["works"] if work["scholar"]
            ]
            if seeds:
                records.append(self.research.search(self.run, "related", seeds[0]))
            linked_repos = self.get("proposal")["repository_seeds"][:]
            for attempt in records:
                for work in attempt["works"]:
                    if work["kind"] == "paper":
                        linked_repos.extend(REPO_LINK.findall(work["text"]))
            for repo in list(dict.fromkeys(linked_repos))[:2]:
                records.append(self.research.search(self.run, "github-id", repo))
        self.save(f"discovery:{index}", list({record["id"]: record for record in records}.values()))
        if not any(a["status"] == "success" for a in self.all_attempts(index)):
            raise Blocked("Every discovery request failed. Source coverage is insufficient.")

    def acquire(self, state):
        index = state["round"]
        if self.get(f"works:{index}") is not None:
            return
        attempts = list({a["id"]: a for a in self.all_attempts(index)}.values())
        works, found = fuse(attempts, self.run)
        repo_count = paper_count = 0
        result = []
        proposal = self.get("proposal")["evidence"]
        questions = [item["text"] for item in proposal if item["kind"] in ("contribution", "method")]
        if index:
            previous = self.get(f"analysis:{index - 1}", {})
            missing = {
                item["claim"] for item in previous.get("comparisons", []) if item["relationship"] == "unknown"
            }
            questions = [item["text"] for item in proposal if item["id"] in missing] + questions
        questions = list(dict.fromkeys(questions))[:6]
        papers, _ = evidence_packet(
            [dict(id=w["id"], text=w["title"], passage=w["text"]) for w in works if w["kind"] == "paper"],
            questions, 24_000, max_records=2,
        )
        closest = {item["id"] for item in papers}
        for work in works:
            self.store.boundary(self.run)
            if work["kind"] == "repo" and repo_count < 3:
                work = self.research.readme(self.run, work)
                if repo_count == 0 and work.get("readme") and not self.row["demo"]:
                    terms = [attempt["terms"] for attempt in attempts if attempt["source"] == "github"]
                    work = self.research.inspect_repository(self.run, work, terms)
                repo_count += 1
            if work["id"] in closest and paper_count < 2:
                reading = read_paper(
                    self.run, work, self.research, self.models, self.store, questions
                )
                work = {**work, "reading": reading}
                paper_count += 1
            result.append(work)
        self.save(f"works:{index}", {"selected": result, "found": found})

    def compare(self, state):
        index = state["round"]
        current = self.get(f"works:{index}")
        proposal = self.get("proposal")
        evidence = work_evidence(current["selected"])
        if not evidence:
            raise Blocked("Searches yielded no usable related-work evidence.")
        if index:
            earlier = self.get(f"works:{index - 1}")["selected"]
            early_keys = {key for work in earlier for key in work["keys"]}
            earlier_passages = {
                (e["work"], e["access"], e["locator"], e["passage"]) for e in work_evidence(earlier)
            }
            current_passages = {(e["work"], e["access"], e["locator"], e["passage"]) for e in evidence}
            if {
                key for work in current["selected"] for key in work["keys"]
            } <= early_keys and current_passages <= earlier_passages:
                previous = self.get(f"analysis:{index - 1}")
                # Reuse the exact preceding evidence set to retain referenced records.
                self.save(
                    f"effective_works:{index}",
                    self.get(
                        f"effective_works:{index - 1}",
                        {"selected": earlier, "found": self.get(f"works:{index - 1}")["found"]},
                    ),
                )
                self.save(f"analysis:{index}", {**previous, "follow_up": []})
                return
        task = (
            "Compare each contribution's problem, mechanism, data, deployment and evaluation against the "
            "closest sources. Copy one exact proposal ID into claim and one exact work ID into work. "
            "Put only related-work passage IDs into evidence. Prefer unknown when coverage "
            "is shallow, and never claim absence from partial sources. Put grounded limitations in the "
            "corresponding comparisons and leave the gaps list empty. "
            "Return at most eight comparisons and two candidate changes with feasibility and experiments. "
            "Keep explanations short. For each candidate "
            "supply two distinct public search queries challenging its mechanism, with synonyms. Suggest "
            "follow-up queries only for material unresolved comparisons and only when different from previous terms."
        )
        packet, coverage = self.packet(
            f"compare:{index}", evidence, [item["text"] for item in proposal["evidence"]], 13_000, 20
        )
        try:
            result = self.models.reason(
                self.run,
                f"model:compare:v1:{index}",
                Analysis,
                task,
                {
                    "proposal": proposal["evidence"],
                    "unknowns": proposal["content"]["unknowns"],
                    "evidence": packet,
                    "source_coverage": coverage,
                    "works": [source_summary(w) for w in current["selected"]],
                    "prior_queries": [a["terms"] for a in self.all_attempts(index)],
                },
            )
        except AssessmentReserve:
            if not index:
                raise
            previous = self.get(f"analysis:{index - 1}")
            self.save(f"effective_works:{index}", self.get(f"works:{index - 1}"))
            self.save("refinement_limit", "Optional comparison refinement stopped at the assessment reserve.")
            result = {**previous, "follow_up": []}
        self.save(f"analysis:{index}", result)

    def packet(self, name, records, queries, limit, count=None, priority=()):
        selected, coverage = evidence_packet(records, queries, limit, max_records=count, priority=priority)
        self.store.bind_request(self.run, f"evidence:{name}", coverage)
        return selected, {key: coverage[key] for key in ("available", "complete", "sha256")}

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
            self.save(f"refinement:{index + 1}", follow)
            return "refine"
        return "next"

    def counter(self, state):
        index = state["round"]
        result = self.get(f"analysis:{index}")
        records = []
        expanded = False
        for i, candidate in enumerate(result["candidates"], 1):
            cid = f"{self.run}:R{i}"
            primary = [
                self.research.search(self.run, query["source"], query["terms"], f"counter:{cid}")
                for query in candidate["queries"]
            ]
            records.extend(primary)
            if not expanded:
                seed = next((w["scholar"] for a in primary for w in a["works"] if w["scholar"]), "")
                if seed:
                    records.append(self.research.search(self.run, "related", seed, f"counter:{cid}"))
                    expanded = True
        self.save("counter_attempts", list({a["id"]: a for a in records}.values()))
        works, _ = fuse(records, self.run, limit=5)
        discovery = self.selected(index)
        keys = {key for work in discovery for key in work["keys"]}
        new_works = [work for work in works if not keys.intersection(work["keys"])]
        for position, work in enumerate(new_works):
            if work["kind"] == "repo":
                new_works[position] = self.research.readme(self.run, work, counter=True)
                break
        self.save("counter_works", new_works)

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
        if cached is not None:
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

    def assess(self, state):
        index = state["round"]
        analysis = self.get(f"analysis:{index}")
        works, evidence = self.inputs(index)
        proposal = self.get("proposal")
        attempts = self.get("counter_attempts", [])
        task = (
            "Independently assess the five qualitative criteria. Always supply all five, each with "
            "evidence IDs and explicit assumptions, including a conditional feasibility assessment. "
            "Use the provided verdict thresholds and treat replication fairly. Distinguish scientific "
            "originality, engineering differentiation and educational merit. Check the original synopsis text "
            "and native-document section summaries before saying a detail is missing. An excerpt that omits a "
            "detail does not establish that the synopsis omits it. Cite synopsis evidence for each material gap. "
            "Assess the proposed validation plan; measured outcomes are not required for proposal approval. "
            "Keep nonblocking refinements separate from revision. Require a concrete effect on a core objective, "
            "validity, or feasibility before rating a criterion as revision or substantial_defect. "
            "For each candidate, review "
            "its counter-search terms and closest evidence. Do not certify novelty. Use null if insufficient. "
            "For each relevant candidate work use prior_art with its work ID, a concrete feature, "
            "its passage IDs and a relationship. Use unresolved if evidence cannot establish a distinction. "
            "Use a short explanation for each field. Return criteria exactly once, using the provided IDs. "
            "Review only provided candidate IDs. In candidate related lists, use work IDs. "
            "If candidates is empty, return an empty candidates list."
        )
        cited = {ref for item in analysis["comparisons"] for ref in item["evidence"]}
        queries = [item["text"] for item in proposal["evidence"]]
        source_records, source_coverage = self.packet("rubric:sources", evidence, queries, 9_000, 14, cited)
        synopsis, synopsis_coverage = self.packet("rubric:synopsis", self.synopsis_context(proposal), queries, 13_500)
        review = self.models.reason(
            self.run,
            "model:rubric:v1",
            Review,
            task,
            {
                "rubric": RUBRIC,
                "proposal": {
                    key: proposal["content"][key]
                    for key in ("title", "summary", "unknowns", "contradictions")
                },
                "claim_evidence": self.compact_claims(proposal["evidence"]),
                "synopsis_text": synopsis,
                "coverage": {"synopsis": synopsis_coverage, "sources": source_coverage},
                "native_section_summaries": [
                    {**item, "summary": item["summary"][:300]} for item in proposal["content"]["sections"]
                ],
                "constraints": self.row["constraints"],
                "comparisons": [
                    {**item, "reason": item["reason"][:300]} for item in analysis["comparisons"]
                ],
                "candidates": {
                    f"{self.run}:R{i}": {key: c[key] for key in ("change", "mechanism", "priority")}
                    for i, c in enumerate(analysis["candidates"], 1)
                },
                "counter_search": [
                    {key: a[key] for key in ("source", "terms", "status", "purpose")} for a in attempts
                ],
                "works": [source_summary(w) for w in works],
                "evidence": source_records,
            },
        )
        self.save("review", review)

    def verify(self, state):
        index = state["round"]
        analysis, review = self.get(f"analysis:{index}"), self.get("review")
        works, evidence = self.inputs(index)
        proposal = self.get("proposal")
        locators = proposal["evidence"]
        context = self.synopsis_context(proposal)
        assertions = checks(analysis, review, [*locators, *context], evidence, works, self.run)
        relevant = {ref for item in [*assertions, *review["judgments"]] for ref in item["evidence"]}
        relevant.update(item["id"] for item in locators if item["access"] == "visual_observation")
        if not context:
            relevant.update(item["id"] for item in locators)
        queries = [item["text"] for item in assertions] + [item["reason"] for item in review["judgments"]]
        context, synopsis_coverage = self.packet("verify:synopsis", context, queries, 13_500, priority=relevant)
        visual_review, unconfirmed = self.review_visuals(locators, relevant)
        proposal_records = self.compact_claims([
            item for item in locators if item["id"] in relevant or item["access"] == "verified_passage"
        ])
        source_records, source_coverage = self.packet("verify:sources", evidence, queries, 11_000, 20, relevant)
        counter_records, counter_coverage = self.packet(
            "verify:counter",
            [e for e in evidence if e["work"] in {work["id"] for work in self.get("counter_works", [])}],
            queries, 4_500, 5, relevant,
        )
        proposal_ids = {item["id"] for item in [*proposal_records, *context]} - unconfirmed
        evidence_ids = proposal_ids | {item["id"] for item in [*source_records, *counter_records]}
        complete_coverage = synopsis_coverage["complete"] and (
            self.row["extension"] in ("txt", "md")
            or {item["locator"] for item in context} == {item["page"] for item in proposal["manifest"]}
        )
        task = (
            "Independently rate all five rubric criteria using the original synopsis and the supplied evidence. "
            "Provisional findings are hypotheses to check against the evidence. Assign your own ratings and citations. "
            "Put confirmed sound criteria in sound, and actual material defects in defects. "
            "Every resolved criterion needs at least one original synopsis ID in synopsis_evidence. "
            "Leave unresolved criteria out of both arrays. Judge proposal readiness. "
            "Completed results, pilot data, exhaustive feature matrices and final tuning or tolerance values "
            "are optional if the proposal explains how it will establish or freeze them as applicable. "
            "Worked examples can demonstrate a teaching tool's explanatory value without a learner trial. "
            "A bounded, attributed replication or integration can meet the contribution criterion without novel results. "
            "Use anchor_type=quotation for a stated defect, or visual for a confirmed visual record ID. "
            "Use anchor_type=omission only for a required detail missing from a completely covered synopsis; "
            "quote the original commitment that requires the missing detail. Give the concrete consequence. "
            "An optional improvement without a material consequence is compatible with a sound assessment. "
            "Check all supplied original synopsis text and native-document sections for counterevidence, "
            "even when they are not cited. If a claim says a detail is absent and the original text specifies it, "
            "mark the claim unsupported. If coverage is incomplete, mark omission claims uncertain. "
            "A planned evaluation does not need completed measurements. Flag claims that exceed access scope. "
            "Metadata cannot establish methodology. Return at most one concise entry per rubric criterion."
        )
        inputs = {
            "evidence": source_records, "counter_evidence": counter_records, "proposal": proposal_records,
            "synopsis_text": context, "visual_review": visual_review, "unconfirmed_proposal_ids": sorted(unconfirmed),
        }
        rubric = self.models.reason(
            self.run, "model:verify:rubric:v3", RubricVerification, task,
            {
                **inputs,
                "rubric": RUBRIC,
                "provisional_judgments": [
                    {key: item[key] for key in ("criterion", "reason", "evidence")}
                    for item in review["judgments"]
                ],
                "coverage": {"synopsis": synopsis_coverage, "sources": source_coverage, "counter": counter_coverage},
                "complete_synopsis_coverage": complete_coverage,
                "native_section_summaries": [
                    {**item, "summary": item["summary"][:300]} for item in proposal["content"]["sections"]
                ],
                "contradictions": proposal["content"]["contradictions"],
            },
        )
        passages = {
            item["id"]: " ".join(item["passage"].split())
            for item in [*locators, *context] if item["id"] in proposal_ids
        }
        for record in visual_review.get("records", []):
            if record["grounding"] == "verified_transcription":
                passages[record["id"]] = record["transcription"]
        visual_ids = {record["id"] for record in visual_review.get("records", [])}
        judgments = final_judgments(
            self.run, list(challenge_judgments(rubric)), passages, evidence_ids, {work["id"] for work in works},
            visuals=visual_ids, complete_coverage=complete_coverage,
        )
        issues = challenged_findings(review, judgments, proposal_ids)
        resolved = []
        defect_issue = None
        if issues:
            audited = set()
            try:
                outcome = self.models.reason(
                    self.run, "model:confirm-defects:v7", DefectCheck,
                    "Resolve the listed criteria independently. Put clearly sound criteria in sound. Put proven material "
                    "defects in defects, with exact synopsis text or an ID from confirmed visual records as anchor. "
                    "Cite original synopsis IDs. For each defect state the actual consequence, a concrete repair, "
                    "the original core commitment, its evidence ID, and which part of it the repair preserves or changes. "
                    "Judge materiality before repair impact. Use breaks_commitment only if the plan cannot meet "
                    "a stated substantive commitment, and overstates_claim only for a claim the synopsis explicitly makes. "
                    "An attributed replication or integration needs no scientific novelty. Adding a metric is optional "
                    "when the planned metrics already support the stated comparison. For optional_improvement, "
                    "cite the existing commitment and explain in core_effect how the submitted plan already meets it. "
                    "Classify repair_impact by the minimum sufficient change. Use narrow_claim for fixing an "
                    "overstated description or novelty claim when the actual deliverable can still be built as proposed. "
                    "Use adjust_existing_design for a protocol or implementation correction that keeps the central mechanism. "
                    "Use replace_central_mechanism when the proposed mechanism cannot meet the objective and the "
                    "repair must substitute a different one, even if the goal survives or the old mechanism remains a baseline. "
                    "Use replace_core_objective when the project must abandon a substantive objective. For either replacement, "
                    "quote the original central commitment exactly from central_evidence, or cite its confirmed visual record. "
                    "Separately record reference_answer_use when the concern is about using target answers or "
                    "ground truth. Classify how the submitted design uses them. Use operational_output only "
                    "when the deployed output rule needs the target answer for the new instance it must process "
                    "and no answer-free rule is already specified. Quote both the answer dependency and the "
                    "intended operational use verbatim, with evidence IDs. Using labels to tune a threshold "
                    "or score a prediction is calibration_or_evaluation. A declared privileged replay or oracle "
                    "without a deployment claim is offline_baseline. Omit this field for other concerns. "
                    "Use anchor_type=omission only for a required detail missing from a completely covered synopsis; "
                    "quote the original commitment that requires it. Leave unresolved criteria "
                    "out of both arrays. Keep each field brief.",
                    {
                        **inputs, "issues": issues, "complete_synopsis_coverage": complete_coverage,
                        "constraints": self.row["constraints"],
                    },
                )
            except Blocked as error:
                if error.status in ("cancelled", "waiting_retry", "needs_input"):
                    raise
                defect_issue = str(error)
                outcome = {"sound": [], "defects": []}
            if corrections := [
                row for row in outcome["defects"]
                if row["repair_impact"] in ("adjust_existing_design", "narrow_claim")
            ]:
                audited = {row["criterion"] for row in corrections}
                try:
                    audit = self.models.reason(
                        self.run, "model:confirm-defects:counterevidence:v2", CounterevidenceAudit,
                        "Audit these proposed revision findings against the entire original synopsis. "
                        "Look specifically for existing commitments that already perform the required function, "
                        "including equivalent measures under different names and controls described elsewhere. "
                        "Distinguish a counterexample to the criticism from a design that merely mentions the topic. "
                        "Honor the submitted evaluation objective and scope. A study need not reproduce a particular "
                        "result from related work or add its exact metrics to compare the planned measures. "
                        "Preserve real methodological defects such as tuning on the data used to report performance. "
                        "Return exactly one finding per listed criterion. Use addressed if all material concerns "
                        "for that criterion are answered by the current plan. Use material_gap if any survives, "
                        "and uncertain if the evidence does not settle the question. Cite synopsis evidence.",
                        {**inputs, "issues": {key: issues[key] for key in audited if key in issues},
                         "draft": corrections, "rubric": RUBRIC},
                    )
                    addressed = {
                        row["criterion"]: row for row in audit["findings"]
                        if row["criterion"] in audited and row["decision"] == "addressed"
                        and row["synopsis_evidence"] and set(row["synopsis_evidence"]) <= proposal_ids
                        and all(other["decision"] == "addressed" for other in audit["findings"]
                                if other["criterion"] == row["criterion"])
                    }
                    outcome = {
                        "sound": [row for row in outcome["sound"] if row["criterion"] not in addressed]
                        + [{key: row[key] for key in ("criterion", "reason", "synopsis_evidence")}
                           for row in addressed.values()],
                        "defects": [row for row in outcome["defects"]
                                    if row["criterion"] not in addressed or row not in corrections],
                    }
                except Blocked as error:
                    if error.status in ("cancelled", "waiting_retry", "needs_input"):
                        raise
                    defect_issue = str(error)
            resolved = final_judgments(
                self.run, list(challenge_judgments(outcome, combine_sound=bool(audited), synopsis_ids=proposal_ids)),
                passages, evidence_ids, {work["id"] for work in works},
                visuals=visual_ids, complete_coverage=complete_coverage,
            )
        final = resolve_judgments(judgments, resolved, issues, require_repair=True)
        self.save("defect_ledger", {"issues": issues, "decisions": final, "issue": defect_issue})
        self.save("visual_grounding", visual_review)
        verification = {"findings": [], "qualified_inferences": [], "judgments": final}
        assertion_issue = None
        comparisons = [item for item in assertions if item["type"] == "comparison"]
        recover_comparison_sources(comparisons, evidence, proposal_records)
        comparison_refs = {ref for item in comparisons for ref in item["evidence"]}
        comparison_sources, _ = self.packet(
            "verify:comparisons", [row for row in evidence if row["id"] in comparison_refs],
            [row["text"] for row in proposal_records], 13_000,
            priority={ref for item in comparisons for ref in item["primary_evidence"]},
        )
        sources_by_id = {row["id"]: row for row in comparison_sources}
        eligible = comparison_inputs(comparisons, proposal_ids, sources_by_id)
        checked = []
        if eligible:
            try:
                checked = self.models.reason(
                    self.run, "model:verify:comparisons:v1", ComparisonVerification,
                    "Independently compare the named synopsis claim with the cited records of the primary work. "
                    "Return one entry per assertion, including unknown "
                    "with an explanation when the relationship cannot be established. Cite only provided source IDs "
                    "for that assertion, including at least one primary record. Describe documented facts, and never "
                    "infer absence from shallow evidence. Check for a specific shared feature even when the "
                    "whole contribution cannot be compared. A documented metric, input, output or procedure "
                    "can be shared while the broader design remains unresolved. For any such feature, provide "
                    "shared_feature with exact synopsis and primary-source quotations and their IDs; name exactly "
                    "what they share. An abstract or README can establish a stated overlap, "
                    "but cannot establish a supported difference in implementation.",
                    {**inputs, "evidence": comparison_sources, "counter_evidence": [], "assertions": eligible},
                )["comparisons"]
            except Blocked as error:
                if error.status in ("cancelled", "waiting_retry", "needs_input"):
                    raise
                assertion_issue = "Comparison check: " + str(error)
        comparison_findings = apply_comparison_checks(
            analysis, comparisons, checked, sources_by_id, passages
        )
        remaining = [item for item in assertions if item["type"] != "comparison"]
        if remaining:
            try:
                verification.update(self.models.reason(
                    self.run, "model:verify:assertions:v2", AssertionVerification,
                    "Check supplied assertions against their cited complete passages and original synopsis. "
                    "Return a short finding for each ID. Check candidates and their prior-art comparisons. "
                    "For a partially supported inference provide only the narrower supported statement and citations "
                    "in qualified_inferences. Never certify novelty or infer absence from incomplete coverage.",
                    {**inputs, "assertions": remaining},
                ))
            except Blocked as error:
                if error.status in ("cancelled", "waiting_retry", "needs_input"):
                    raise
                assertion_issue = " ".join(filter(None, (assertion_issue, str(error))))
        for item in verification["findings"]:
            assertion = next((a for a in assertions if a["id"] == item["assertion"]), None)
            if item["status"] != "supported" or assertion is None:
                continue
            refs = set(assertion["evidence"])
            if unconfirmed.intersection(refs):
                item.update(
                    status="uncertain", reason="Material proposal observations could not be confirmed."
                )
            elif assertion["type"] in ("recommendation", "prior_art") and not refs <= evidence_ids:
                item.update(status="uncertain", reason="The verifier did not receive all cited records.")
        verification["findings"].extend(comparison_findings)
        recommendations, complete = adjudicate(
            self.run,
            analysis,
            review,
            verification,
            self.get("counter_attempts", []),
            works,
            assertions,
            evidence_ids,
        )
        self.save(
            "verified",
            dict(
                analysis=analysis,
                review=review,
                recommendations=recommendations,
                complete=complete,
                assertions=assertions,
                assertion_issue=assertion_issue,
                defect_issue=defect_issue,
                round=index,
            ),
        )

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
        )))[:2]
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
            ]
            return {**frozen, "records": records}, set(eligible) - {record["id"] for record in records}
        records, uncertainties = [], []
        for page in pages:
            page_items = [item for item in reviewable if item["locator"] == page]
            try:
                image = render_original_page(raw, page)
                finding = self.models.reason(
                    self.run, f"model:visual:v2:{page}", VisualCheck,
                    "Confirm only listed observations directly supported by the legible original page. "
                    "For clearly readable cited prose, provide a short verbatim transcription keyed by "
                    "its observation ID. For diagram relationships leave transcription empty. State uncertainty.",
                    page_items, image=image,
                )
            except Blocked as error:
                if error.status in ("cancelled", "waiting_retry", "needs_input"):
                    raise
                uncertainties.append(f"Page {page}: {error}")
                break
            except (RuntimeError, ValueError):
                uncertainties.append(f"Page {page} could not be rendered.")
                continue
            uncertainties.extend(finding["uncertainties"])
            for item in page_items:
                if item["id"] not in finding["confirmed"]:
                    continue
                transcription = ""
                if item["access"] != "visual_observation":
                    transcription = " ".join(finding.get("transcription", {}).get(item["id"], "").split())
                records.append({
                    "id": item["id"], "page": page, "document_sha256": document_hash,
                    "image_sha256": digest(image), "region": "whole_page", "text": item["text"],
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
        if verified and verified.get("assertion_issue"):
            limitations.append("Comparison and inference support check: " + verified["assertion_issue"])
        if verified and verified.get("defect_issue"):
            limitations.append("Disputed rubric findings: " + verified["defect_issue"])
        if any(a["status"] != "success" for a in attempts):
            limitations.append(
                "One or more discovery or counter-search requests failed. See the search log."
            )
        data = {
            "version": 1,
            "id": self.run,
            "demo": bool(self.row["demo"]),
            "title": proposal.get("content", {}).get("title", self.row["filename"]),
            "proposal": proposal.get("content"),
            "proposal_evidence": proposal.get("evidence", []) + self.get("synopsis_context", []),
            "page_manifest": proposal.get("manifest", []),
            "frozen_assessment": self.get("frozen_assessment"),
            "visual_grounding": self.get("visual_grounding", {}),
            "issue": issue,
            "constraints": self.row["constraints"],
            "assessment_status": "complete" if verified and verified["complete"] else "incomplete",
            "works": [report_work(w) for w in works],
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
        "analysis:0": job.get(f"analysis:{index}"),
        "discovery:0": job.all_attempts(index),
        "counter_attempts": job.get("counter_attempts", []),
        "counter_works": job.get("counter_works", []),
        "frozen_evidence": (job.get("report") or job.get("partial") or {}).get("evidence") or job.inputs(index)[1],
    }
    if any(value is None for value in packet.values()):
        raise Blocked("The source evaluation does not have a complete saved evidence packet.")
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
    try:
        lock = portalocker.Lock(store.root / "worker.lock", timeout=0, fail_when_locked=True)
        with lock, sqlite3.connect(store.root / "checkpoints.sqlite", check_same_thread=False) as db:
            saver = SqliteSaver(db)
            while True:
                run = store.claim()
                if run:
                    evaluate(store, saver, run, transport)
                if once:
                    return run
                if not run:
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
            if snapshot != store.settings.snapshot():
                raise Blocked(
                    "This evaluation uses an earlier workflow or configuration revision. Submit a new evaluation.",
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
    except Exception as error:
        LOG.error(
            "Evaluation %s stopped during %s (%s)", run, store.get(run)["stage"], type(error).__name__
        )
        store.finish(
            run, "failed", "A local workflow step failed. Check the worker diagnostic and resume."
        )
