# Synovate prior-art corrections — implementation handoff

Follow-up to [the original plan](PRIOR_ART_IMPLEMENTATION_PLAN.md) and [the product contract](../PRODUCT.md). The reader already preserves later successful batches, verification requests are smaller, and two concurrent evaluations completed. Start from the current working tree. Reproduce each issue through its production caller before editing. Keep the changes local to the behavior under test.

## 1. Recover the closest paper before substituting another

**Location:** `research.py`, particularly `normalize`, `fuse`, and `resolve_pdf`.

OpenAlex normalization records alternative public PDFs in `versions`. Fusion initializes a new version list and adds the incoming work's primary record, losing alternates carried by that record. Preserve distinct incoming versions when creating, enriching, and merging clusters. Keep primary ordering stable, preserve version metadata and use the existing URL validation, download checks and bounded resolver.

**Acceptance:** Pass a synthetic OpenAlex response through normalization, fusion, resolution and the paper reader. Make the first URL fail and the second return a readable PDF. Verify the reader tried both, kept the failure reason, and attributed the page evidence to the successful URL and document hash. Include a duplicate discovery record to exercise cluster merging. The current multi-location test calls the resolver before fusion and misses the defect.

## 2. Backfill the claim that lost coverage

**Location:** `Evaluation.acquire` in `workflow.py`.

Use the claim IDs already returned by screening. When a selected paper is unreadable, identify which of its claims still lack a readable relevant paper. Among eligible reserves, prefer one explicitly linked to an outstanding claim. Use shortlist rank and likely PDF availability to order comparable candidates. Update outstanding coverage after each batch. Keep the existing bounded reading target and preserve useful abstract evidence from the unavailable paper. When no claim map exists, retain the existing relevance fallback and record that basis.

**Acceptance:** Give claim A a readable primary and the first-ranked reserve. Give claim B an unreadable primary and a lower-ranked reserve. With one reading slot available, B's reserve must be tried first. Also cover a failed reserve, an exhausted pool and an explicitly empty shortlist. Inspect the final work IDs and claim associations.

## 3. Carry failures and evidence ownership through verification

**Locations:** `Evaluation.compare`, `scoped_verification_inputs`, assessment and report assembly.

- Replace the arbitrary `material_ids[:1]` fallback. Record known affected claim IDs from screening. When attribution is unavailable, retain the interruption at work level and make that uncertainty visible to assessment and reporting. Preserve successful comparisons for other works. Reuse a recovered work's result only after comparison succeeds.
- When building a verification batch, derive relevant work IDs from the owners of included external evidence, explicit work IDs and applicable `related_works`. Include their coverage and qualifications. Check that required proof references resolve to the appropriate synopsis or source record. Surface missing material evidence as unresolved. Preserve the measured reduction in payload size.

**Acceptance:** Fail comparison for one of two papers in a two-claim synopsis with no screening map. Trace the interruption through assessment and report, then recover it in refinement and verify the obsolete limitation clears. Separately, construct a prior-art or recommendation assertion with a real cited passage and no direct `work` field. Its verifier request must include the owning work's coverage and exclude an unrelated paper. Repeat with a missing or mismatched proof ID and confirm it cannot establish overlap.

## 4. Make the reported counts describe the work performed

**Locations:** `compute_funnel`, refinement summary, API progress, report and UI labels in `workflow.py`, `api.py` and `static/views.js`.

- Count unique papers actually presented for screening separately from primary selections, reserves and papers with oriented pages. Distinguish model screening from deterministic fallback. If an older run lacks the necessary evidence, label the count unavailable.
- Count papers with verified relationships from checked results. The live API can fall back to raw analysis before verification, so expose that state as pending. Use the same definitions in progress and exports.
- Calculate refinement gains by comparing claim/work relationships across rounds. Count a newly supported pair or a transition from unknown to supported once. Carry-forward and duplicate rows add zero. If the earlier round lacks semantic verification, report what the records establish and qualify the comparison.
- In `research.py`, use the requested connector limit consistently for response retention and truncation reporting. Semantic Scholar recommendations request 25 but the shared slice retains only 20.

**Acceptance:** Build one fixture with a screened but unselected paper, an unconfirmed comparison, a carried-forward overlap and one newly resolved pair. Reconcile progress and final counts against the stored records. Mock 25 unique Scholar recommendations and verify all 25 survive the connector. Verify ordinary 20-result search behavior separately.

## 5. Prove a figure can decide the comparison

Create a public synthetic digital paper with clean prose and a figure containing the decisive relationship. A caption or prose reference should give the reader a reason to inspect the figure without disclosing the answer. Pair it with a synopsis describing the same mechanism. Keep the expected relationship and figure location in the evaluator fixture.

Exercise the normal path from text-first reading through a targeted page request, original-page rendering, visual confirmation, comparison, semantic verification and report export. Inspect the final claim ID, work ID, page locator, proof and document provenance. Run a negative control with the decisive relation obscured or unconfirmed. The positive case should produce a supported relationship and the control should remain unresolved. A unit test that injects an already-confirmed observation covers only the downstream half.

## Validation and handoff

Run the focused regressions first, followed by the offline suite, Ruff, both frontend syntax checks and fixture validation. Use isolated storage. Exercise worker restart with two active jobs if that acceptance check lacks an existing artifact. Confirm the queue owner resumes, the secondary job can recover explicitly, and each report uses its own evidence.

For live validation, prioritize the figure case. Record the expected and actual evidence path, run IDs, active time, recorded paid usage and any unresolved issue. Keep simulated provider results and live model observations identifiable. The previous concurrent run and 185 passing tests are the baseline. The release decision should turn on whether decisive evidence reaches the report and whether missing evidence stays visible.
