# Synovate prior-art comparison implementation plan

**Status:** Proposed work following the read-only backend audit. Start from the current working tree and check each finding against the implementation before editing. See [PRODUCT.md](../PRODUCT.md) for the evidence and rubric contract.

## Objective and baseline

Compare each material synopsis claim against relevant papers, including evidence in methods sections and figures. Preserve the source, page and qualifications for every supported relationship. Make interrupted comparisons visible to the reviewer. Keep the nine existing workflow stages and distinguish scientific originality, engineering integration and educational merit.

Two saved Synopsis 01 runs provide a baseline. Both oriented pages in **10 papers**. Run `69df584e` took 629 active seconds and recorded $0.0838 in paid usage for 159 oriented pages. Run `3c535321` took 921 seconds and recorded $0.1259 for 175 pages. Their reported 13 and 17 deeply read sources include repositories. The latter run returned 16 verified partial overlaps and 48 unknowns. These are individual measurements from different searches.

## 1. Preserve evidence through failures

- **Paper reading.** In `reader.py`, merge every successful page batch even when an earlier batch failed. Persist the specific reason and original pages for each failed unit. Derive coverage from the same results that supplied the observations. Exercise a three-batch paper with the middle batch blocked and the decisive quotation in the last batch. The report must retain that quotation and identify the unread pages.
- **Per-paper comparisons.** In `workflow.py`, record failed comparisons against their work and affected claims. Carry that status into refinement, assessment and reporting. Reuse a prior comparison only when it completed against equivalent evidence. Exercise two papers addressing the same claim, with the closer paper failing comparison and then succeeding on refinement. An operational interruption on that paper must stay visible until resolved.
- **Visual proof.** Align `COMPARE_TASK` and the gateway repair instructions with the product rule. Each side can provide an owned exact quotation or a confirmed visual observation. Exercise a digital paper whose decisive result appears in a figure. Follow the page request through visual confirmation and the final citation. An unconfirmed figure remains unknown.
- **Counter-search attribution.** Select related-paper seeds from the results belonging to each recommendation. Exercise two candidates where only the second supplies a Scholar seed and check its provenance in the report.

## 2. Reduce repeated verification input

Start with `check_comparisons()`. In run `3c535321`, each of two verification calls received roughly 237,000 characters of external evidence and 104,000 characters of comparisons. Together they cost $0.0282. These calls occur inside the counter stage.

Build each request from the assertions in that batch. Include their comparison rows, complete cited passages, qualifications, relevant work coverage, synopsis context and confirmed visual records. Resolve every reference before sending. Keep missing material evidence explicit. Preserve the panel's ability to reason across papers.

**Acceptance check.** Replay request construction from the saved case offline. Compare request sizes, verify citation ownership and inspect the evidence for a shared feature, a contrast and an unknown. In a bounded provider replay, compare the resulting relationships and reasons with the baseline. Investigate any lost proof before accepting a cost improvement.

## 3. Spend reading time on relevant papers and pages

- Preserve distinct public PDF locations from OpenAlex. Try another eligible location for the same work after an access failure, retaining version identity and failed attempts.
- Keep a claim-linked reserve list from screening. When a shortlisted PDF is unavailable, keep its abstract evidence and promote a reserve that addresses the outstanding claim. Prefer accessibility among similarly relevant candidates. Distinguish partial page coverage from complete reading.
- Route clean digital pages and sparse or scanned pages separately in mixed papers. Preserve original page numbers, surrounding context and targeted visual rereading. Store text digests separately from rendered-image digests.
- Exercise a broken first URL with a working alternate, an unavailable paper with a relevant reserve, and a mixed PDF with decisive information on a sparse page. Verify the evidence and page references through the normal comparison path.

## 4. Measure coverage and validate through the normal workflow

Use a common aggregation routine for API progress and final reports. Count unique papers screened, papers with any oriented pages, partial and complete paper reads, repositories inspected, and papers with verified comparisons. Identify counter-search additions and deduplicate works across rounds. Reconcile each displayed count with the saved manifests.

Measure provider pacing wait and request elapsed time separately. In the 921-second run, acquisition took 302 seconds across both passes, counter took 280, comparison took 165 and discovery took 16. Track which unresolved claim triggered refinement and what new evidence it supplied. Use those measurements when deciding whether to change Gemini spacing or stagger Scholar recommendation calls after quota responses.

**Validation order**

1. Run focused offline regressions for the failure, grounding, routing and counting cases above. Run the existing suite and lint after integration.
2. Replay the same saved evidence to isolate comparison changes. Check a known methods-section overlap and a figure-dependent overlap against independently identified passages or visuals. Keep expected answers outside model inputs.
3. Run a bounded fresh evaluation in isolated storage. Record stage time by pass, paid and uncertain usage, coverage by work, verified relationships and unresolved material claims. Review the actual citations as well as the verdict.
4. Run two evaluations together and exercise worker restart. Verify per-run isolation, correct recovery, shared provider pacing, and consistent queue and report status. Leave interactive UI acceptance to the user.

**Release criterion.** Known overlaps survive reading, verification and export with proof on both sides. Failed or unread sources remain visible. Report time and cost alongside comparable evidence coverage, with saved run IDs so the result can be reproduced.
