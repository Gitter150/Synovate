# Synovate prototype architecture — workflow 3

Updated 24 November 2026. This is the current implementation contract. It supersedes conflicting controls and reading/assessment descriptions in the historical design documents. The original plans and incident records remain for provenance. Validation outcomes are in IMPLEMENTATION_STATUS.md; implementation is not a guarantee of academic accuracy.

## Product boundary

One local FastAPI application, one OS-locked worker, SQLite application records and LangGraph checkpoints. Manual synopsis upload, evidence-backed review, real progress and local Word/PDF downloads. Keep the existing forest-green interface. Browser acceptance belongs to the user. No Drive ingestion, vector database, distributed services or autonomous repository execution.

Student proposals are inputs. Never implement their proposed projects or send evaluator keys to a production model. Credentials remain in local environment configuration and never enter request records, reports or the frontend.

## Execution

The nine visible stages remain `intake → plan → discover → acquire → compare → counter → assess → verify → report`. Comparison can request one additional discovery/acquisition/comparison round. External operations commit successfully before graph continuation and reuse successful responses on replay. The checkpointer stores continuation; application records store evidence and external effects.

Only executing work owns `queue_slot`. `waiting_retry`, `needs_input`, failure, cancellation and completion release ownership. Eligible timed retries compete with queued work. Resume queues continuation, rather than depending on old ownership. An unknown retry time requires operator action and never blocks unrelated work. Deferral remains optional.

No internal dollar ceiling, cumulative estimated-token gate, assessment token reserve, hardcoded Gemini daily quota or cross-operation circuit breaker. Usage is recorded, including billable malformed responses and uncertain requests. Provider quotas/billing remain effective. Resource bounds protect file parsing and individual requests; finite candidate lists and refinement rounds terminate research. A maximum of three external attempts is shared by each logical operation, including its document fallback. An explicit operator Resume creates another bounded retry cycle without deleting prior usage; worker restarts do not reset attempts. Failed source snapshots retain their previous revision when recovered. At most one format repair occurs within that allowance. A paid timeout records uncertainty and is not blindly retried inside the same call.

Workflow version 3 and rubric version 2 define compatibility. Old report downloads remain valid. Old incompatible analysis checkpoints require a new evaluation. Request bindings fingerprint prompts, schema, policy and exact evidence; source-file checksums are diagnostic provenance, not a comment-sensitive execution gate. Structured task/record snapshots and image hashes support replay. Actual provider/model information is retained when returned by the provider.

## Model routes

- Normal document reading: direct configured Gemini with native PDF, temperature zero.
- Document fallback: configured OpenRouter DeepSeek using complete rendered page images plus available page text. Image order and original page mapping are explicit. Both routes share the logical operation's three-attempt allowance. After a fallback succeeds, later document units reuse that working route for the evaluation; a new evaluation or explicit Resume can probe direct Gemini again.
- Reasoning: configured OpenRouter model, preferred provider order with compatible provider fallback enabled. Structured outputs, ZDR routing and local schema/evidence validation remain. No application price ceiling or mandatory key-cap verification.
- Optional smoke tests diagnose capabilities; successful smoke records are not prerequisites for normal execution or fallback.

Fallback is selected by typed availability/quota/credential errors or exhausted native format repair. The alternate route receives the original document and the same local validators. Cancellation, refusal and oversized payloads never trigger fallback. Direct Gemini uses a 45-second request profile; routed requests use 300 seconds to accommodate their bounded structured outputs. Comparison extracts quoted relationships without hidden reasoning; the rubric and material challenge retain low reasoning. Provider Retry-After is respected. Credential-specific cooldowns do not invent a long shared outage. Duplicate credential values are deduplicated.

## Synopsis evidence

Read the complete one-to-three-page visual synopsis. Keep the original file, prepared PDF, page hashes, full text index and all extracted material claims/diagram relationships. Do not clamp locators to plausible pages or truncate quotations, labels, edges or claims. Out-of-range locators require bounded correction. Schema bounds are broad output contracts; overflow is a visible validation failure, not silent loss.

Evidence distinguishes exact text, verified transcription, confirmed visual relation and unconfirmed observation. Exact text is matched against the original index. A scanned quotation needs confirmation on its original page. Diagram evidence uses a confirmed page relation, not an invented prose quote. Unconfirmed observations can guide research but cannot establish a defect or comparison. Full-page confirmation can use one additional set of readable overlapping crops. Paper orientation and visual confirmation are batched; confirmed facts survive an unavailable optional detail pass. The same helper serves synopses and papers.

## Discovery and acquisition

Use complementary source-specific public queries, citation identifiers and repository links. Failed requests and valid empty results remain distinct. Normalize canonical work identity while retaining versions and query provenance. Source APIs enforce their quotas; no speculative allowance endpoint blocks otherwise valid source requests.

Rank retrieved candidates and screen up to four closest papers and two repositories against explicit synopsis claims in one call. Deterministic relevance selection is a disclosed fallback if screening is unavailable. Cited background work is not automatically the closest prior art. Retain shallower candidates and exclusion/selection context. Respect an explicit empty shortlist; do not reinstate excluded works in comparison.

Inspect selected repository READMEs and relevant pinned file excerpts without executing downloaded code. Do not label dependency manifests as inspected implementation. Refinement reuses unchanged paper readings, pinned repository snapshots and comparisons with unchanged evidence/coverage; new or changed sources receive new inspection. Counter-search retains per-candidate provenance, inspects shortlisted new paper evidence and repository READMEs, and never equates hits with novelty defeat.

PDF acquisition accepts HTTPS PDF links supplied by source records. Bounded redirects recheck destinations and drop authorization. Private/local destinations, excessive response sizes and invalid PDF payloads are rejected. Unavailable copies remain explicit limitations; access is never bypassed.

## Paper reading

Every page of a genuinely shortlisted paper receives a readable native-PDF orientation batch, including vector diagrams and scans. Papers up to eight pages use one complete batch; larger papers use overlapping six-page units. Visual confirmations share the same multi-page batch, with targeted detail rereading for unresolved observations. Rendering uses whole pages; embedded-image enumeration is never a coverage gate. The manifest records page count, rendered hashes, inspected/unavailable pages, source hash, questions, unresolved references and termination reason.

Orientation extracts relevant methods, contributions, evaluation conditions, limitations and qualifications. It identifies original pages needing deeper reading, resolving figure/algorithm/appendix references when visible. The comparator can request up to two original-page locations for specific unresolved claims. One targeted rereading pass includes neighboring context, then comparison is rerun with the added evidence. Orientation hints alone do not trigger paid deep rereading. Accessible ACL supplements receive the same all-page orientation rather than only their first three pages. Page orientation does not certify full comprehension.

Text, transcription and visual observations share the grounding contract. A failed text extraction does not discard a readable scanned observation: original-page confirmation can establish its transcription. Unconfirmed observations remain recorded and cannot become facts.

The closest works are compared in complete evidence batches. Each batch retains original passages and includes the complete short synopsis plus actual per-work page coverage. Batch boundaries never silently drop a late record. Missing contribution/method comparisons are represented as unresolved rows. A non-unknown relationship requires a two-sided proof object, rather than optional fields that can silently be omitted. Quotations must belong to their cited claim and source. Code validates that proof; one batched semantic support pass checks the relationships before the rubric, rather than repeating a full model comparison per paper. Targeted rereads cannot mix passages from a changed PDF version into the saved version.

Every compared work is checked before rubric assessment. Whole-work equivalence, a shared feature and a documented contrast are distinct. An abstract can establish an affirmative documented feature; it cannot establish implementation absence. No absence or novelty claim follows from unread sections. All-page orientation and targeted rereading reduce omission risk but cannot promise exhaustive understanding or literature recall.

## Assessment and recommendations

Generate zero to two grounded candidate changes after checked comparisons, then counter-search their mechanisms using distinct queries. Unavailable candidate generation limits recommendations, not the academic verdict. No mandatory recommendation count.

One `PanelAssessment` supplies all five rubric criteria and separates educational contribution, engineering integration and scientific originality. It receives the complete synopsis, confirmed visuals, checked comparisons, original source evidence, actual coverage and constraints. Planned experiments do not require completed results at proposal approval.

Adverse findings need a traceable commitment and concrete material consequence. One `MaterialChallenge` checks each grounded concern against original synopsis and external evidence, then dismisses it, confirms a minimum sufficient repair, or leaves it unresolved. Optional explanation, speculative weakness and extra experiments do not alone require revision. Confirmed repair details preserve stable concern IDs and anchors. Unsupported new concerns cannot be introduced by the challenge. Historical concern-transformation helpers remain only for compatibility and replay tests.

Application code derives the verdict once: a confirmed central-mechanism/objective replacement gives major redesign required; a confirmed repairable defect gives needs revision if no potentially more serious concern is unresolved; five sound criteria give acceptable. Otherwise the assessment is incomplete and names the unresolved criteria. A claimed scientific contribution cannot be approved while its material prior-art comparisons remain unresolved. An attributed educational replication can be academically acceptable while scientific originality remains unresolved.

Assertion checking qualifies or removes unsupported narrative and candidate statements. The output schema is supplied both through the routed API and explicitly in model instructions, then validated locally. Comparison-only checks request no inference rewrites and never construct an empty enum. Provider failures that block material scientific comparisons are reported as operational interruptions. Usage, workflow execution status, assessment completeness and scientific originality are separate concepts.

## Reuse, reports and validation

The website reuses a compatible completed assessment for identical input, constraints and semantic configuration. An explicit fresh-evaluation option creates a new run. Request aliases preserve idempotency when an upload reuses an existing result. CLI submission remains fresh; frozen reassessment creates an explicit new evaluation from saved evidence. Reuse does not count as a stability experiment.

Render immutable report JSON to DOCX/PDF without further model reasoning. Integrity checks cover stored input and downloadable artifacts. Rebuilds use the saved report and saved rubric version, without re-running research or relabeling historical judgments. Research coverage, unresolved relationships and execution limitations remain visible.

The validation runner uses new isolated storage, never clears/cancels application evaluations, and keeps expected labels outside production requests. It reports execution success, assessment completeness, verdict agreement, reasons, comparisons and recorded/reserved usage separately. `--frozen --repeats N` measures judgment variability on the same saved evidence after an initial full run. Full repeated runs additionally measure intake/retrieval variability.

Run offline fault/regression tests before interpreting live results. Include queue recovery, shared fallback attempts, billed malformed responses, invalid locators, late evidence, scanned/vector documents, unresolved scientific comparisons, evidence ownership and artifact rebuilds. Live validation uses only allowlisted synthetic/public fixtures unless separately authorized. Correct labels on three development cases do not establish general faculty-level accuracy.

`replay_research.py` is an isolated diagnostic for hash-matched public development fixtures: it imports only saved search/source records and runs fresh intake, comparison and judgment in fixed research mode. It never imports a previous verdict, rubric judgment or evaluator key. Its reports disclose the saved-research provenance; this does not validate fresh discovery.
