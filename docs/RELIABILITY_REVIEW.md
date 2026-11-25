> Historical review. The implemented workflow 3 contract and current limitations are recorded in [PROTOTYPE_ARCHITECTURE.md](PROTOTYPE_ARCHITECTURE.md) and [IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md). Its old cap/queue acceptance requirements are superseded.

# Reliability review and proposed stabilization plan

Reviewed 2026-11-22 against BUG_HISTORY.md, IMPLEMENTATION_STATUS.md, current source and tests. This is a code review and proposed plan, not an implemented fix. No browser, provider generation, credential inspection, production database mutation or worker restart was performed. The existing offline suite passed: 51 tests in 20.67 seconds. Three additional in-memory probes reproduced context omission, paper-observation truncation and repair-scope sensitivity.

## Conclusion

Keep the sequential worker, LangGraph orchestration, durable operation journal, local report delivery, direct Gemini PDF intake and centralized spending gateway. The incidents do not establish that LangGraph or native PDF interpretation is the underlying problem. They do establish insufficient provider-contract calibration at first integration, lossy evidence handoffs, an overburdened probabilistic assessment interface, and test coverage that validates software mechanics much better than judgment quality.

The original design also bears responsibility: calling another model stage an independent verifier does not establish independent accuracy, and the design did not adequately specify how disputed repair scope and multimodal evidence should support a final judgment. Some implemented shortcuts further diverge from the planned adaptive reader. More prompts, retries or larger token ceilings alone cannot resolve these issues.

## Evidence and current risks

### 1. Evidence is acquired, then discarded before judgment

- `intake.synopsis_text_evidence` keeps the first and last 2,250 UTF-8 bytes of a page exceeding 4,500 bytes. Its truncation marker is honest, but decisive middle text can disappear. A local probe confirmed an inserted middle fact is absent downstream. Native Gemini reading the entire PDF does not make all later stages see that information.
- `workflow.compact` takes the first N records and slices each passage by characters. Rubric review receives 14 passages of 350 characters; verification receives 20 of 520. This can sever a qualifier, definition or supporting clause while retaining the evidence identifier. Local citation existence is not proof that the model actually saw the complete supporting passage.
- `reader.work_evidence` forwards only the first three observations from the main paper and two from a supplement. An offline probe with six collected observations forwarded three. Decisive later methods/results can be lost even after successful reading.
- Acquisition deep-reads at most two papers per round. Long-paper reading uses the first four page windows plus the last, not question-driven selection and cross-reference expansion. It records unread pages, but does not implement the full adaptive coverage loop described in the architecture.

These limits protect cost but are not relevance policies. Do not simply remove limits or send every full paper. Replace first-N slicing with explicit evidence selection and coverage checks.

### 2. The verdict remains dependent on unvalidated model interpretation

`assessment.resolve_judgments` maps the model's `repair_scope` directly to revision or substantial_defect. Holding the quotation, consequence and other findings constant while changing only within_design to replace_core changes the result. This reproduces the mechanism behind Case C's reported variability; it is not a Python arithmetic error.

Quote matching establishes that words occur in the source, not that the consequence or severity follows. A separately prompted call on the same model/route is a useful challenge, not statistically independent validation. The verification request also rates five criteria, checks up to 48 assertions, checks recommendations and rewrites qualified originality statements. This combined workload makes omission, conflicting fields and oversized outputs more likely.

The three-case dataset is now development data. The production verifier prompt explicitly includes threshold-selection and inference-label examples closely matching B/C. These can be reasonable general rules, but passing those same cases is no longer independent evidence of generalization. There is no evidence here of intentional label leakage or case-name branching.

### 3. Multimodal grounding has an unresolved representation gap

Unmatched native-PDF claims and visual observations have an empty `passage`. `final_judgments` accepts a material defect only when its quotation matches a textual passage. `review_visuals` can confirm a page observation, but does not supply an alternative grounded evidence type to that quotation gate. It reviews only one relevant page per evaluation. Consequently, a defect supported only by a scan or diagram can remain unresolvable despite successful Gemini interpretation. This is a code-path limitation identified by review, not a live scanned-case result.

Do not loosen this by trusting all generated descriptions. Introduce distinct evidence support for exact text, verified transcription and page-grounded visual relations, including source page/crop, extraction uncertainty and targeted confirmation. A diagram relation needs grounding, not an invented verbatim prose quotation.

### 4. Recommendation adjudication is too conservative in the wrong place

`assessment.adjudicate` downgrades potentially_original whenever counter-search produces any matching result keys (`nearest`), irrespective of a resolved feature-level distinction. Finding relevant prior work is normal and should trigger comparison, not automatically invalidate supported differentiation. Counter-search additionally inspects at most one new repository README; new paper hits are mostly metadata/abstract evidence at this stage.

Keep novelty qualified, but decide whether particular prior art supports overlap, a documented difference or unresolved coverage. Do not equate search hits with equivalent inventions, and do not equate no hits with novelty. Existing examples primarily test repair suggestions, not original recommendation quality.

### 5. Passing tests do not establish semantic reliability

The offline suite is valuable for caps, retries, ownership, queue behavior and artifacts. However, `test_live_contract` uses DemoModels to generate synthetic responses in provider-shaped envelopes. It tests the transport/application contract, not whether the live model reasons correctly. Parameterized severity tests supply repair_scope themselves. They correctly test the mapping, not its semantic derivation.

Preserve these tests. Add a sanitized replay corpus of actual historical successful, malformed and contradictory outputs and their exact input/evidence manifests. Replays can validate fixes cheaply; only a bounded live evaluation can measure model output variability. Three examples and one successful rerun per patch cannot establish stable verdict accuracy.

### 6. Repeated patching makes experimental results hard to compare

Current operation reuse is keyed by evaluation plus a manually versioned name (for example model:rubric:v1); `Gateway.run` returns that cache before inspecting the new payload. `Store.save` preserves the first output. This is valuable for replay-safe spending but does not automatically invalidate output after prompt, schema, evidence or rubric changes. Manual version changes can work, but require discipline not encoded in the cache contract. The version constant is still 1. A resumed run can therefore combine older stage outputs and newer policy unless changes are explicitly tracked.

Provider schema incompatibility, hidden reasoning consuming output limits, timeout policy, usage settlement and circuit classification explain the earlier execution incidents. Their documented fixes are substantive; not every historical incident remains active. The key cap rejection was an intentional safety gate, not model unreliability. Report execution completion and academic abstention are correctly distinct now. Do not discard those improvements during refactoring.

## User authorization for paid validation (2026-11-22)

The user explicitly authorizes paid model/API tests to diagnose failures and verify stabilization fixes, including bounded end-to-end reruns. Accuracy and actual validation take priority over avoiding justified testing costs. Do not pause paid tests merely to conserve credits or request renewed permission for each necessary test within existing limits. Combine offline regression checks with targeted live tests as the issue requires; a fully completed offline stabilization program is not a prerequisite to a useful live diagnostic. For each experiment record the hypothesis/change, input and evidence versions, outcome, failure details and usage/cost. Use repeated bounded trials where needed to investigate variability, rather than declaring reliability from one successful label match. Stop or change the experiment when it yields no new diagnostic information.

This authorization does not raise configured/provider spending caps, permit unbounded retries, erase uncertain charges, or authorize automatic top-ups. If an existing cap blocks further useful work, report that specific limit and the proposed adjustment rather than silently raising it. Do not claim permanent error-free behavior; demonstrate improvements with evidence and disclose unresolved failures. The no-browser restriction remains unchanged.

## Proposed stabilization order

1. **Version and diagnose each experiment, including authorized paid reruns.** Preserve current code/config/prompt/rubric versions and historical reports. Do not delete uncertain charge reservations. Document exact input and evidence packet hashes, provider profile and stage-level outcome for each experiment. Add a prompt/schema/model/policy identity to cache provenance; mismatches require an explicit new revision rather than silently billing or reusing incompatible output.
2. **Repair the evidence contract first.** Preserve the complete short-synopsis representation under the existing input budget. If it cannot fit, use explicit chunk coverage and bounded targeted retrieval rather than omitted middles. Persist stable full passages and use compact selectors pointing to complete claim-specific spans. Record exactly which spans each stage saw. Separate unavailable evidence, uninspected evidence, insufficient evidence and actual proposal omissions. Add typed visual grounding.
3. **Implement the already-planned adaptive reader.** Prioritize closest unresolved comparisons, map page/section candidates using text plus visual orientation as needed, follow referenced figures/appendices, and stop on documented coverage or existing caps. Preserve all extracted observations; choose relevant ones rather than first ones. No budget increase is implied.
4. **Simplify assessment into a defect ledger and one decision policy.** Represent each concern with stable ID, criterion, cited proposal commitment, relevant external fact, concrete consequence, proposed repair and whether the original objective/core mechanism survives that repair. Preserve positive evidence and explicit unresolved conflicts. Challenge disputed/material concerns in one bounded request. Avoid asking every stage to regenerate the entire rubric and report. Generate the overall label only after resolving the ledger; report unresolved repair scope explicitly instead of forcing a confident categorical answer. Human review remains available where evidence cannot settle it.
5. **Use small, task-specific output contracts.** Separate short comparison records, recommendation records and disputed-issue decisions within the same global call/cost ceiling. Select batch sizes by estimated input/output budget, not by increasing ceilings until a large response fits. Distinguish transport timeout, cutoff, schema error, bad references, insufficient evidence and semantic disagreement. Keep one bounded repair and existing timeout/cost reconciliation.
6. **Gate release on layered evaluation.** Maintain offline regression and frozen historical replay suites alongside targeted paid validation; run the relevant checks for each change. Add non-browser adversarial tests for decisive mid-page content, observation order, a diagram-only defect, scans, unavailable full text, contradictory judgments, duplicate/missing IDs, and resume after a prompt revision. Then test frozen evidence separately from retrieval. Use the user-authorized paid testing within existing caps to measure schema reliability and verdict/reason stability on A/B/C plus new unrelated cases; no separate permission is needed for each necessary bounded test. Do not tune on a future holdout. Track cost per usable grounded report, not just successful HTTP requests or matching labels.

For repair scope, require an explicit repair description and a comparison to the proposal's stated central commitments. A within-design repair must explain what remains unchanged; a replace-core finding must name the commitment that must be replaced and why. These are evidence obligations, not a guarantee that an LLM cannot disagree. Establish a stable uncertainty policy and avoid mandatory numeric confidence or invented grade weights.

## Acceptance criteria for the stabilization work

- Existing cap/queue/recovery tests remain passing; no weakened budget guard or automatic paid retries.
- Moving an otherwise identical decisive passage to a later page/observation does not silently remove it from the evidence supplied for its issue.
- A missing fact in a compact packet cannot alone become a finding that the proposal omitted it.
- A confirmed diagram-only fact can support a finding through typed visual evidence; no fabricated quote is needed.
- Known conflicting judgments cannot be silently turned into approval, and a weaker later response cannot erase valid evidence.
- Repair severity is tied to an explicit evidence-backed repair argument; unresolved scope is visible.
- Counter-search hits are evaluated for their actual relationship, not treated as automatic defeat of originality.
- Resume/replay identifies prompt/schema/evidence/policy incompatibility without quietly reusing or reissuing paid operations.
- Semantic quality results are reported separately from engineering-test passes and transport/schema success.

## Scope and limitations

This review recommends a targeted stabilization/refactor, not a framework rewrite or an immediate model switch. A more reliable model may help structured output and reasoning, but it cannot recover evidence the application discarded. A fair model comparison must use the same frozen inputs, rubric and budget after evidence defects are repaired. No design can promise permanent error-free research judgment or exhaustive discovery. The practical target is fewer failures, explicit uncertainty, reproducible diagnosis and contained cost when a dependency or model fails. The user's no-browser rule remains in force; all UI acceptance stays with the user.
