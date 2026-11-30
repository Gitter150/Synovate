import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from .evidence import evidence_packet
from .planning import normalize_query
from .reader import source_passage

RUBRIC = json.loads(Path(__file__).with_name("rubric.json").read_text(encoding="utf-8"))
REPAIR_SCOPE = {
    "narrow_claim": "within_design",
    "adjust_existing_design": "within_design",
    "replace_central_mechanism": "replace_core",
    "replace_core_objective": "replace_core",
    "unresolved": "unresolved",
}


def local_id(value, allowed, run):
    if value in allowed:
        return value
    qualified = f"{run}:{value}"
    return qualified if qualified in allowed else None


def ground_analysis(result, proposal, works, packet):
    claims = {row["id"] for row in proposal}
    work_ids = {row["id"] for row in works}
    sources = {row["id"]: row for row in packet}
    comparisons = []
    for row in result["comparisons"]:
        if row["claim"] not in claims or row["work"] not in work_ids:
            continue
        refs = list(dict.fromkeys(
            ref for ref in row["evidence"] if ref in sources and sources[ref]["work"] == row["work"]
        ))
        usable = {sources[ref]["access"] for ref in refs if sources[ref]["access"] not in
                  {"metadata_only", "unverified_observation"} and
                  (sources[ref]["access"] != "visual_observation" or sources[ref].get("confirmed"))}
        if (not usable
                or row["relationship"] == "supported_difference"
                and not usable & {"full_text", "code_inspected", "visual_observation"}):
            row = {**row, "relationship": "unknown",
                   "reason": "The selected source passages do not establish this relationship."}
        comparisons.append({**row, "evidence": refs})

    def clean_queries(queries):
        return [
            {**query, "terms": terms} for query in queries
            if (terms := normalize_query(query["terms"], query["source"]))
        ]

    candidates = []
    for row in result["candidates"]:
        refs = set(row["evidence"])
        queries = clean_queries(row["queries"])
        if refs & claims and refs <= claims | sources.keys() and len({q["terms"].casefold() for q in queries}) == 2:
            candidates.append({**row, "queries": queries})
    return {**result, "comparisons": comparisons, "candidates": candidates, "gaps": [],
            "follow_up": clean_queries(result["follow_up"])}


def checks(analysis, review, proposal_evidence, evidence, works, run):
    local = {item["id"] for item in proposal_evidence}
    sources = {item["id"]: item for item in evidence}
    work_map = {item["id"]: item for item in works}
    all_ids = local | set(sources)
    assertions = []
    comparisons = []
    for i, item in enumerate(analysis["comparisons"], 1):
        claim = local_id(item["claim"], local, run)
        if claim is None and ": " in item["claim"]:
            claim = local_id(item["claim"].split(": ", 1)[0], local, run)
        work = local_id(item["work"], work_map, run)
        refs = [local_id(ref, all_ids, run) for ref in item["evidence"]]
        if claim is None or work is None or None in refs:
            continue
        source_refs = [ref for ref in refs if ref in sources]
        primary_refs = [ref for ref in source_refs if local_id(sources[ref]["work"], work_map, run) == work]
        if not primary_refs:
            source_refs = []
        item.update(claim=claim, work=work, evidence=source_refs)
        usable = {sources[ref]["access"] for ref in primary_refs if sources[ref]["access"] not in
                  {"metadata_only", "unverified_observation"} and
                  (sources[ref]["access"] != "visual_observation" or sources[ref].get("confirmed"))}
        if not usable or (
            item["relationship"] == "supported_difference" and not usable & {"full_text", "code_inspected", "visual_observation"}
        ):
            item["relationship"] = "unknown"
            item["reason"] = "Available evidence does not establish the relationship."
            item["uncertainty"] = ["Additional source evidence is needed."]
        item["assertion"] = f"{run}:C{i}"
        assertions.append(
            {
                "id": item["assertion"],
                "text": item["reason"],
                "type": "comparison",
                "claim": claim,
                "work": work,
                "relationship": item["relationship"],
                "primary_evidence": primary_refs,
                "evidence": list(dict.fromkeys([claim, *source_refs])),
            }
        )
        comparisons.append(item)
    analysis["comparisons"] = comparisons
    for item in review["judgments"]:
        item["evidence"] = list(dict.fromkeys(
            key for ref in item["evidence"] if (key := local_id(ref, all_ids, run)) is not None
        ))
    # Gap notes have no evidence references. Ground report findings through the cited rubric and comparisons.
    analysis["gaps"] = []
    candidates = {}
    for i, item in enumerate(analysis["candidates"], 1):
        refs = [local_id(ref, all_ids, run) for ref in item["evidence"]]
        if refs and None not in refs:
            item["evidence"] = refs
            candidates[f"{run}:R{i}"] = item
    candidate_ids = [local_id(item["candidate"], candidates, run) for item in review["candidates"]]
    counts = Counter(candidate_ids)
    candidate_findings = []
    for item, cid in zip(review["candidates"], candidate_ids):
        if cid is None or counts[cid] != 1:
            continue
        related = []
        for ref in item["related"]:
            related_work = local_id(ref, work_map, run)
            if passage := sources.get(local_id(ref, sources, run)):
                related_work = local_id(passage["work"], work_map, run)
            related.append(related_work)
        if None in related:
            continue
        item.update(candidate=cid, related=list(dict.fromkeys(related)))
        candidate_findings.append(item)
        assertions.append(
            {
                "id": item["candidate"],
                "text": " · ".join((candidates[item["candidate"]]["motivation"], item["distinction"])),
                "type": "recommendation",
                "evidence": candidates[item["candidate"]]["evidence"],
                "related_works": item["related"],
            }
        )
        relations = []
        for relation in item.get("prior_art", []):
            work = local_id(relation["work"], work_map, run)
            refs = [local_id(ref, sources, run) for ref in relation["evidence"]]
            if work is None or not refs or any(
                ref is None or sources[ref]["work"] != work
                or sources[ref]["access"] in ("metadata_only", "unverified_observation")
                or (sources[ref]["access"] == "visual_observation" and not sources[ref].get("confirmed"))
                for ref in refs
            ):
                continue
            claim_id = f"{cid}:prior:{len(relations) + 1}"
            relations.append({**relation, "work": work, "evidence": refs, "assertion": claim_id})
            assertions.append({
                "id": claim_id, "type": "prior_art", "text": (
                    f"{relation['relationship']}: {relation['feature']}. "
                    f"Proposed mechanism: {candidates[cid]['mechanism']}"
                ), "evidence": [*refs, *candidates[cid]["evidence"]],
            })
        item["prior_art"] = relations
    review["candidates"] = candidate_findings
    rubric_refs = sorted({ref for item in review["judgments"] for ref in item["evidence"]})
    for field in ("originality", "engineering", "education"):
        if not review.get(field):
            review[field] = "Unresolved within the examined evidence."
            continue
        assertions.append(
            {
                "id": f"{run}:{field}",
                "text": review[field],
                "type": "inference",
                "evidence": rubric_refs,
            }
        )
    return assertions


def validate_finding(run, item, passages, evidence_ids, work_ids, visuals, complete_coverage):
    item = item.copy()
    cited = item.pop("synopsis_evidence", []) + item["evidence"]
    refs = [
        identifier for ref in cited if local_id(ref, work_ids, run) is None
        and (identifier := local_id(ref, evidence_ids, run)) is not None
    ]
    viable, defect = item.pop("viable"), item.pop("defect")
    item["assessment"] = "uncertain"
    if viable is None and not refs:
        return {**item, "evidence": []}
    if not (passages.keys() | visuals).intersection(refs):
        if viable is True and defect is None and all(
            local_id(ref, evidence_ids | work_ids, run) is not None for ref in cited
        ):
            item["agrees_without_synopsis"] = True
        return {**item, "reason": "The finding lacks valid synopsis evidence.", "evidence": [], "assumptions": []}

    item["evidence"] = list(dict.fromkeys(refs))
    if viable is True and defect is None:
        item["assessment"] = "sound"
    elif viable is False and defect is not None:
        quotation = " ".join((defect["quotation"] or "").split())
        matches = [ref for ref, passage in passages.items() if source_passage(quotation, passage)]
        cited_matches = [ref for ref in refs if ref in matches]
        if not cited_matches and len(matches) == 1:
            cited_matches = matches
        visual_ref = local_id(defect.get("visual_evidence"), visuals, run)
        if defect.get("basis") == "omission" and not complete_coverage:
            item["reason"] = "Available synopsis coverage cannot establish an omission."
        elif cited_matches or visual_ref:
            central = local_id(defect.get("central_evidence"), passages.keys() | visuals, run)
            runtime_answer = defect.get("reference_answer_use")
            if runtime_answer and runtime_answer["role"] == "operational_output":
                proof_refs = []
                for role in ("reference", "use"):
                    ref = local_id(runtime_answer[role + "_evidence"], passages.keys(), run)
                    quote = " ".join(runtime_answer[role + "_quote"].split())
                    if source_passage(quote, passages.get(ref, "")):
                        proof_refs.append(ref)
                if len(proof_refs) == 2 and runtime_answer["reference_quote"] != runtime_answer["use_quote"]:
                    # A deployable rule cannot be preserved if it requires the very answer it must produce.
                    item["evidence"] = list(dict.fromkeys([*item["evidence"], *proof_refs]))
                    defect = {**defect, "repair_impact": "replace_central_mechanism",
                              "core_commitment": runtime_answer["use_quote"]}
                    central = proof_refs[-1]
            commitment = " ".join(defect.get("core_commitment", "").split())
            if REPAIR_SCOPE.get(defect.get("repair_impact")) == "replace_core" and (
                central not in visuals and not source_passage(commitment, passages.get(central, ""))
            ):
                central = None
            item["evidence"] = list(dict.fromkeys([
                *item["evidence"], *cited_matches, *(ref for ref in (visual_ref, central) if ref is not None)
            ]))
            anchor = quotation or visual_ref.split(":", 1)[-1]
            evidence_key = sha256(anchor.encode()).hexdigest()[:16]
            item["concern"] = f"{run}:defect:{item['criterion']}:{evidence_key}"
            if (defect.get("materiality") == "optional_improvement" and central is not None
                    and REPAIR_SCOPE.get(defect.get("repair_impact")) != "replace_core"):
                item.update(assessment="sound", reason=defect["core_effect"])
            else:
                item["pending_defect"] = {**defect, "central_evidence": central}
        else:
            item["reason"] = "The proposed defect lacks a traceable quotation or confirmed visual relation."
    return item


def final_judgments(
    run, judgments, proposal_passages, evidence_ids, work_ids, *, visuals=(), complete_coverage=True
):
    grouped = defaultdict(list)
    for item in judgments:
        grouped[item["criterion"]].append(item)
    visual_ids = set(visuals)
    result = []
    for criterion in RUBRIC["criteria"]:
        assertion = f"{run}:rubric:{criterion}"
        rows = [validate_finding(run, row, proposal_passages, evidence_ids, work_ids, visual_ids, complete_coverage)
                for row in grouped[criterion]]
        item = dict(assessment="uncertain", reason="Verification did not return a clear finding for this criterion.",
                    evidence=[], assumptions=[])
        if len(rows) == 1:
            item = rows[0]
        elif rows and all(row.get("defect") for row in grouped[criterion]):
            grounded = [row for row in rows if row.get("pending_defect")]
            if len({row["concern"] for row in grounded}) == len(grounded) and grounded:
                item = {**grounded[0], "additional_defects": grounded[1:]}
            elif all(row["assessment"] == "sound" for row in rows):
                item = rows[0]
        result.append({**item, "criterion": criterion, "assertion": assertion})
    return result


def decide_defect(item, require_repair):
    item = item.copy()
    defect = item.pop("pending_defect", None)
    if not defect:
        return item
    item["consequence"] = defect["consequence"]
    item["basis"] = defect.get("basis")
    fields = ("repair", "core_commitment", "core_effect", "central_evidence")
    central = defect.get("central_evidence")
    documented = all(defect.get(key) for key in fields) and central in item["evidence"]
    survives = defect.get("core_survives")
    derived = "within_design" if survives is True else "replace_core" if survives is False else "unresolved"
    scope = REPAIR_SCOPE.get(defect.get("repair_impact"), defect["repair_scope"])
    if "repair_impact" in defect:
        derived = scope
        item["repair_impact"] = defect["repair_impact"]
    if require_repair and (not documented or derived != scope):
        scope = "unresolved"
    item["repair_argument"] = {key: defect.get(key) for key in fields if defect.get(key)}
    if defect.get("reference_answer_use"):
        item["repair_argument"]["reference_answer_use"] = defect["reference_answer_use"]
    item["repair_argument"]["core_survives"] = (
        scope == "within_design" if scope != "unresolved" and "repair_impact" in defect else survives
    )
    item["assessment"] = {
        "replace_core": "substantial_defect", "within_design": "revision", "unresolved": "uncertain"
    }[scope]
    if scope == "unresolved":
        item["reason"] += " The repair scope still needs review."
        item["unresolved_scope"] = True
    return item


def unanswered_finding(item):
    finding = {key: value for key, value in item.items() if key != "pending_defect"}
    finding.update(assessment="uncertain", reason=item["reason"] + " The challenge did not resolve this finding.")
    if item.get("additional_defects"):
        finding["additional_defects"] = [unanswered_finding(row) for row in item["additional_defects"]]
    return finding


def resolve_judgments(judgments, challenged, issues, *, require_repair=False):
    updates = {item["criterion"]: item for item in challenged}
    result = []
    for prior in judgments:
        criterion = prior["criterion"]
        updated = updates.get(criterion)
        if criterion not in issues or (updated and prior["assessment"] == "sound" and updated.get("agrees_without_synopsis")):
            item = prior.copy()
        elif prior.get("pending_defect") and (
            updated is None or (updated["assessment"] == "uncertain" and not updated.get("pending_defect"))
        ):
            item = unanswered_finding(prior)
        elif updated is None:
            item = dict(criterion=criterion, assertion=prior["assertion"], assessment="uncertain",
                        reason="The evidence challenge did not resolve this criterion.", evidence=[], assumptions=[])
        else:
            primary = updated.copy()
            others = primary.pop("additional_defects", [])
            decisions = [decide_defect(row, require_repair) for row in (primary, *others)]
            severity = {"substantial_defect": 3, "uncertain": 2, "revision": 1, "sound": 0}
            strongest = max(decisions, key=lambda row: (
                severity[row["assessment"]], row.get("basis") == "observed"
            ))
            item = {**strongest, "assertion": prior["assertion"]}
            if others:
                item["additional_defects"] = [row for row in decisions if row is not strongest]
        item.pop("agrees_without_synopsis", None)
        item.pop("pending_defect", None)
        result.append(item)
    return result


def record_unresolved_concerns(final, undismissed, confirmed):
    resolved = set()
    for row in final:
        for finding in (row, *row.get("additional_defects", [])):
            if finding["assessment"] in ("revision", "substantial_defect"):
                resolved.add(finding.get("concern_id"))
    unresolved = {
        key: row for key, row in undismissed.items()
        if key not in resolved and (key in confirmed or ":provisional:" not in key)
    }
    for row in final:
        remaining = [item for item in unresolved.values() if item["criterion"] == row["criterion"]]
        if remaining:
            row["unresolved_material"] = True
            row["evidence"] = list(dict.fromkeys([
                *row["evidence"], *(ref for item in remaining for ref in item["evidence"]),
            ]))
    return list(unresolved)


def inconsistent_provisional_review(review):
    labels = {row["assessment"] for row in review["judgments"]}
    expected = (
        "unacceptable" if "substantial_defect" in labels else
        "needs_revision" if "revision" in labels else
        "acceptable" if labels == {"sound"} else None
    )
    return review.get("verdict") is not None and review["verdict"] != expected


def challenged_findings(review, judgments, proposal_ids):
    issues = {
        item["criterion"]: {"provisional_concern": item["reason"],
                            "provisional_anchor": item.get("observed_anchor"),
                            "provisional_evidence": sorted(proposal_ids.intersection(item["evidence"]))}
        for item in review["judgments"]
        if item["assessment"] in ("revision", "substantial_defect") and proposal_ids.intersection(item["evidence"])
        and (review.get("rubric_contract") != 2 or item.get("observed_anchor"))
    } if not inconsistent_provisional_review(review) else {}
    for item in judgments:
        rows = [item, *item.get("additional_defects", [])]
        defects = [{**row["pending_defect"], "id": row["concern"], "evidence": row["evidence"],
                    "reason": row["reason"]} for row in rows if row.get("pending_defect")]
        if defects:
            issues.setdefault(item["criterion"], {})["proposed_defects"] = defects
    return issues


def concern_records(run, issues):
    records = {}
    for criterion, issue in issues.items():
        for defect in issue.get("proposed_defects", []):
            records[defect["id"]] = {**defect, "criterion": criterion}
        if not issue.get("proposed_defects") and issue.get("provisional_concern"):
            identifier = f"{run}:provisional:{criterion}"
            records[identifier] = {"id": identifier, "criterion": criterion, "reason": issue["provisional_concern"],
                                   "evidence": issue["provisional_evidence"]}
            if anchor := issue.get("provisional_anchor"):
                records[identifier].update(quotation=anchor, basis="observed")
    return records


def apply_concern_decisions(concerns, findings, proposal_ids):
    counts = Counter(row["concern_id"] for row in findings)
    dismissed, confirmed, remaining = {}, {}, concerns.copy()
    for row in findings:
        key = row["concern_id"]
        concern = concerns.get(key)
        refs = row["synopsis_evidence"]
        if (counts[key] != 1 or not concern or concern["criterion"] != row["criterion"]
                or not refs or not set(refs) <= proposal_ids):
            continue
        if row["decision"] == "dismissed":
            remaining.pop(key)
            dismissed.setdefault(row["criterion"], []).append(row)
        elif row["decision"] == "confirmed":
            confirmed[key] = {**concern, "confirmation": row}
    still_disputed = {row["criterion"] for row in remaining.values()}
    sound = [
        {"criterion": key, "reason": " ".join(row["reason"] for row in rows),
         "synopsis_evidence": list(dict.fromkeys(ref for row in rows for ref in row["synopsis_evidence"]))}
        for key, rows in dismissed.items() if key not in still_disputed
    ]
    return remaining, confirmed, sound


def anchor_confirmations(rows, concerns):
    counts = Counter(row.get("concern_id") for row in rows)
    for row in rows:
        key = row.get("concern_id")
        concern = concerns.get(key)
        if counts[key] != 1 or not concern or concern["criterion"] != row["criterion"]:
            continue
        if row.get("materiality") == "optional_improvement":
            continue
        if concern.get("visual_evidence"):
            row = {**row, "anchor_type": "visual", "anchor": concern["visual_evidence"]}
        elif concern.get("quotation"):
            row = {**row, "anchor_type": "omission" if concern["basis"] == "omission" else "quotation",
                   "anchor": concern["quotation"]}
        elif not row.get("anchor_type") or not row.get("anchor"):
            continue
        yield {**row, "synopsis_evidence": list(dict.fromkeys(
            concern["evidence"] + row["synopsis_evidence"]
        ))}


def challenge_judgments(result, *, combine_sound=False, synopsis_ids=()):
    disputed = {row["criterion"] for row in result["defects"]}
    sound = {}
    for row in result["sound"]:
        if row["criterion"] in disputed:
            continue
        if not combine_sound:
            yield {**row, "viable": True, "defect": None, "evidence": [], "assumptions": []}
            continue
        if row["synopsis_evidence"] and set(row["synopsis_evidence"]) <= synopsis_ids:
            entry = sound.setdefault(row["criterion"], {**row, "reason": "", "synopsis_evidence": []})
            entry["reason"] = " ".join(filter(None, (entry["reason"], row["reason"])))
            entry["synopsis_evidence"] = list(dict.fromkeys(entry["synopsis_evidence"] + row["synopsis_evidence"]))
    for row in sound.values():
        yield {**row, "viable": True, "defect": None, "evidence": [], "assumptions": []}
    for row in result["defects"]:
        source = row["anchor_type"]
        anchor = row["anchor"]
        defect = {key: row[key] for key in (
            "consequence", "repair", "core_commitment", "core_effect", "core_survives", "central_evidence",
            "repair_impact", "reference_answer_use", "materiality",
        ) if key in row}
        survives = row.get("core_survives")
        defect.update(
            basis="omission" if source == "omission" else "observed",
            quotation=anchor if source in ("quotation", "omission") else None,
            visual_evidence=anchor if source == "visual" else None,
            repair_scope="within_design" if survives is True else "replace_core" if survives is False else "unresolved",
        )
        yield {
            **{key: row[key] for key in ("criterion", "reason", "synopsis_evidence")},
            "viable": False, "defect": defect, "evidence": [], "assumptions": [],
            **({"concern_id": row["concern_id"]} if row.get("concern_id") else {}),
        }


def rubric_judgments(panel):
    sound, defects = [], []
    for criterion, outcome in panel.items():
        row = {key: outcome[key] for key in ("reason", "synopsis_evidence")}
        row["criterion"] = criterion
        if outcome["status"] == "sound":
            sound.append(row)
        elif outcome["status"] == "defect":
            defects.append({**row, **outcome["defect"]})
        else:
            yield {**row, "viable": None, "defect": None, "evidence": [], "assumptions": []}
    yield from challenge_judgments({"sound": sound, "defects": defects})


def recover_comparison_sources(assertions, evidence, proposal):
    records = defaultdict(list)
    for row in evidence:
        records[row["work"]].append(row)
    claims = {item["id"]: item["text"] for item in proposal}
    for item in assertions:
        if item["primary_evidence"]:
            continue
        candidates = [
            row for row in records[item["work"]]
            if row["access"] in ("readme", "full_text", "code_inspected", "abstract_only")
        ]
        matched, _ = evidence_packet(candidates, [claims.get(item["claim"], "")], 4_000, max_records=1)
        if matched:
            item["primary_evidence"] = [matched[0]["id"]]
            item["evidence"] = [item["claim"], matched[0]["id"]]
            item["recovered_source"] = True


def comparison_inputs(assertions, proposal_ids, source_ids):
    eligible = []
    for item in assertions:
        primary = [ref for ref in item["primary_evidence"] if ref in source_ids]
        if item["claim"] not in proposal_ids or not primary:
            item["coverage_issue"] = "The verifier did not receive grounded synopsis and primary source evidence."
            continue
        eligible.append({
            **{key: item[key] for key in ("id", "claim", "work")},
            "primary_evidence": primary,
            "evidence": [item["claim"], *(ref for ref in item["evidence"] if ref in source_ids)],
            **({"requires_quoted_feature": True} if item.get("recovered_source") else {}),
        })
    return eligible


def apply_comparison_checks(analysis, assertions, checks, sources, synopsis_passages=None, synopsis_visuals=()):
    by_id = {item["id"]: item for item in assertions}
    counts = Counter(row["assertion"] for row in checks)
    findings = {row["assertion"]: row for row in checks if counts[row["assertion"]] == 1}
    support = []
    for item in analysis["comparisons"]:
        identifier = item["assertion"]
        assertion = by_id[identifier]
        row = findings.get(identifier)
        selected = set(row["evidence"]) if row else set()
        primary = selected & set(assertion["primary_evidence"])
        allowed = {ref for ref in assertion["evidence"] if ref in sources}
        access = {sources[ref]["access"] for ref in primary & allowed}
        if not row or not selected <= allowed or not primary or (
            row["relationship"] != "unknown" and not access - {"metadata_only", "unverified_observation"}
        ) or (row["relationship"] == "supported_difference" and not access & {"full_text", "code_inspected", "visual_observation"}):
            support.append(dict(assertion=identifier, status="uncertain", reason=(
                assertion.get("coverage_issue") or "The verifier did not establish a source-backed relationship."
            )))
            continue
        requested_rel = row["relationship"]
        grounded_feature = False
        for field in ("shared_feature", "documented_contrast"):
            proof = row.get(field)
            if not proof:
                continue
            source_ref, synopsis_ref = proof["source_evidence"], proof["synopsis_evidence"]
            synopsis_text = (synopsis_passages or {}).get(synopsis_ref, "")
            source_visual = (sources.get(source_ref, {}).get("access") == "visual_observation"
                             and sources[source_ref].get("confirmed"))
            if (synopsis_ref != assertion["claim"] or source_ref not in primary
                    or sources[source_ref]["access"] in ("metadata_only", "unverified_observation")
                    or not (source_visual or source_passage(proof["source_quote"], sources[source_ref]["passage"]))
                    or not (synopsis_ref in synopsis_visuals or source_passage(proof["synopsis_quote"], synopsis_text))):
                continue
            grounded_feature = True
            if row["relationship"] == "unknown" or assertion.get("recovered_source"):
                label = "Documented shared feature" if field == "shared_feature" else "Documented contrast"
                row = {**row, "relationship": "partial_overlap" if field == "shared_feature" else field,
                       "reason": f"{label}: {proof['feature']}. {row['reason']}"}
            break
        if not grounded_feature and requested_rel != "unknown":
            row = {**row, "relationship": "unknown",
                   "reason": "The recovered source passage has no verified two-sided comparison."}
        item.update(relationship=row["relationship"], reason=row["reason"], evidence=list(dict.fromkeys(row["evidence"])))
        assertion.update(relationship=row["relationship"], text=row["reason"],
                         evidence=[assertion["claim"], *item["evidence"]])
        status = "uncertain" if (not grounded_feature and requested_rel != "unknown") else "supported"
        support.append(dict(assertion=identifier, status=status, reason=row["reason"]))
    return support


def adjudicate(run, analysis, review, verified, attempts, works, assertions, evidence_ids=()):
    allowed = {item["id"] for item in assertions}
    findings = [(item["assertion"], item) for item in verified["findings"] if item["assertion"] in allowed]
    counts = Counter(key for key, _ in findings)
    statuses = {key: item for key, item in findings if counts[key] == 1}
    for assertion in assertions:
        state = statuses.get(
            assertion["id"], {"status": "uncertain", "reason": "No verification finding."}
        )
        assertion["verification"] = state["status"]
        assertion["qualification"] = state["reason"]
        if state["status"] == "unsupported":
            assertion["text"] = "[Removed after verification]"

    for item in analysis["comparisons"]:
        state = statuses.get(item["assertion"], {})
        if state.get("status") != "supported":
            item["relationship"] = "unknown"
            item["reason"] = state.get("reason") or "The evidence review could not establish the proposed relationship."
        elif item["relationship"] == "unknown" and item["evidence"]:
            item["reason"] = state["reason"]
    qualifications = verified.get("qualified_inferences", [])
    counts = Counter(item["assertion"] for item in qualifications)
    qualified = {item["assertion"]: item for item in qualifications if counts[item["assertion"]] == 1}
    for assertion in assertions:
        if assertion["type"] != "inference":
            continue
        field = assertion["id"].rsplit(":", 1)[-1]
        if assertion["verification"] == "supported":
            continue
        candidate = qualified.get(assertion["id"])
        refs = [local_id(ref, evidence_ids, run) for ref in candidate["evidence"]] if candidate else []
        if assertion["verification"] == "partially_supported" and refs and None not in refs:
            assertion.update(text=candidate["text"], evidence=list(dict.fromkeys(refs)), qualified=True)
            review[field] = "Partially supported. " + candidate["text"]
        else:
            assertion.update(text="Unresolved within the examined evidence.", evidence=[])
            review[field] = assertion["text"]
    recommendations = []
    for item in review["candidates"]:
        cid = item["candidate"]
        candidate = analysis["candidates"][int(cid.rsplit("R", 1)[1]) - 1]
        searches = [a for a in attempts if a["purpose"] == f"counter:{cid}"]
        direct = [a for a in searches if a["source"] != "related"]
        hits = {key for a in searches for w in a["works"] for key in w["keys"]}
        nearest = {w["id"] for w in works if hits.intersection(w["keys"])}
        if item["status"] == "rejected" or statuses.get(cid, {}).get("status") != "supported":
            continue
        complete_search = (
            len({" ".join(search["terms"].split()).casefold() for search in direct}) >= 2
            and all(a["status"] == "success" for a in direct)
        )
        relations = [
            relation for relation in item.get("prior_art", [])
            if statuses.get(relation["assertion"], {}).get("status") == "supported"
        ]
        item = {**item, "prior_art": relations}
        overlap = any(relation["relationship"] == "overlap" for relation in relations)
        if overlap:
            if item["status"] != "established":
                item.update(status="adaptation", distinction="Verified prior work overlaps the proposed mechanism.")
        elif not complete_search:
            item.update(status="unresolved", distinction="Counter-search or evidence review was incomplete.")
        elif item["status"] == "potentially_original":
            differences = {relation["work"] for relation in relations if relation["relationship"] == "documented_difference"}
            selected_keys = {key for work in works for key in work["keys"]}
            omitted = any(not selected_keys.intersection(work["keys"]) for a in searches for work in a["works"])
            if omitted:
                item.update(status="unresolved", distinction="Some counter-search results were outside the evidence review.")
            elif not nearest or not nearest <= differences:
                item.update(status="unresolved", distinction="The available comparisons do not establish a distinction.")
        recommendations.append(
            {
                **candidate,
                **item,
                "related": sorted(set(item["related"]) | nearest),
                "searches": [search["id"] for search in searches],
            }
        )
    judgments = verified["judgments"]
    review["judgments"] = judgments
    assessments = {item["assessment"] for item in judgments}
    if "substantial_defect" in assessments:
        verdict, decisive = "unacceptable", "substantial_defect"
    elif "revision" in assessments and not any(
        item.get("unresolved_scope") or item.get("unresolved_material") for item in judgments
    ):
        verdict, decisive = "needs_revision", "revision"
    elif (assessments == {"sound"} and {item["criterion"] for item in judgments} == RUBRIC["criteria"].keys()
          and not any(item.get("unresolved_material") for item in judgments)):
        verdict, decisive = "acceptable", "sound"
    else:
        verdict, decisive = None, "uncertain"
    reasons = [item for item in judgments if item["assessment"] == decisive]
    if verdict == "acceptable":
        reason = "The evidence review found the proposal sound on all five rubric criteria."
    elif verdict:
        reason = " ".join(item["consequence"] for item in reasons[:2])
        if len(reasons) > 2:
            reason += " See the rubric for the other findings."
    else:
        unresolved = {item["criterion"] for item in judgments if
                      item["assessment"] == "uncertain" or item.get("unresolved_material")} | (RUBRIC["criteria"].keys() - {
            item["criterion"] for item in judgments
        })
        criteria = ", ".join(label.lower() for key, label in RUBRIC["criteria"].items() if key in unresolved)
        reason = f"The evidence review could not resolve {criteria}. See the rubric findings for details."
    review.update(verdict=verdict, reason=reason)
    assertions.extend({"id": item["assertion"], "text": item["reason"], "type": "rubric",
                       "evidence": item["evidence"], "verification": "uncertain"
                       if item["assessment"] == "uncertain" else "supported",
                       "qualification": "Independent rubric review."} for item in judgments)
    return recommendations, verdict is not None
