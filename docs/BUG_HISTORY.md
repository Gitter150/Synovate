# Synovate bug and incident history

Updated 2026-11-22. This log records the issues encountered during implementation and pilot runs. Each entry identifies what happened, what the records establish, and the fix or mitigation in the current code. Code excerpts show the current implementation unless explicitly labeled as historical. Existing reports were kept as records of their original runs.

[Implementation status](../IMPLEMENTATION_STATUS.md) · [Architecture and operating limits](../ARCHITECTURE.md) · [Connector checks](connectors/verification.md) · [Development fixtures](../benchmarks/README.md)

## 1. OpenRouter refused to start despite available credits

**Scenario.** The initial live readiness check blocked before sending a generation request. There is no affected synopsis report from the blocked preflight. A later capped probe used `router-capability-check.txt`.

**Cause.** Synovate requires an independent OpenRouter API-key limit that is non-resetting and at most USD 2. Account credit and the key limit are separate. The earlier configuration failed the key-limit requirement. The blocked call produced no model bill and the message did not predict a USD 2 charge.

**Fix and verification.** The operator set a compliant key limit. Synovate rechecked the metadata, kept its own request, evaluation, daily and pilot caps, and passed the capped image/structured-output smoke test on `deepseek/deepseek-v4.1-flash-1017` through OpenRouter's pinned `deepinfra/fp8` endpoint. The key check happens before generation. Offline test `test_uncapped_key_does_not_generate` checks that an uncapped key never reaches the generation endpoint. [`Models.check_key`](../src/synovate/models.py#L202) · [Safety tests](../tests/test_safety.py)

```python
if (
    not info
    or info["limit"] is None
    or info["limit_reset"] is not None
    or not 0 < micros(info["limit"]) <= 2_000_000
):
    raise Blocked("OpenRouter needs a dedicated key with a non-resetting cap of USD 2 or less.")
```

## 2. Gemini initially rejected native PDF intake

**Scenario.** The first public `synopsis-01.pdf` pilot (`6c29d3c4`) encountered a provider schema rejection at intake. The file was three pages and 13,199 bytes. After intake recovered, a later failure in that same run was at DeepSeek planning.

**Cause.** The request used a structured-output schema that Gemini's endpoint would not accept as sent. The same whole PDF succeeded after simplifying the schema, which isolated the rejection from document size. Gemini billing tier was also unconfirmed, which was a separate live-call prerequisite.

**Fix and verification.** The Gemini adapter resolves schema references and removes provider-incompatible constraints from its copy of the schema. Synovate still checks the returned data against the original local schema. Each intake uses the whole native PDF, including its visuals. When billing tier is unconfirmed, `countTokens` runs first and the gateway reserves a paid-rate estimate. The native-PDF smoke test read a visual marker, and multiple live cases later completed intake. Free-tier billing was not verified. [`schema_for`](../src/synovate/models.py#L61) · [Gemini token preflight](../src/synovate/models.py#L280) · [Connector checks](connectors/verification.md)

```python
parts.append({
    "inlineData": {
        "mimeType": "application/pdf",
        "data": base64.b64encode(content).decode("ascii"),
    }
})
```

## 3. DeepSeek planning and comparison timed out

**Scenario.** In `synopsis-01.pdf` run `6c29d3c4`, search planning failed three times under the old 22-second deadline. Calls started about 25 seconds apart. The attempt history lacks provider generation IDs, so it cannot tell whether provider queueing, slow generation, or another interruption dominated. In run `f7379cbd`, OpenRouter's generation record for the comparison reported about 1.5 seconds of latency, 6,832 reasoning tokens, and cancellation at roughly 60 seconds. That individual attempt's charge was reconciled to approximately USD 0.002815 in the ledger.

**Cause.** The old deadline and planning prompt made extended calls fail at the application boundary. For the confirmed comparison, generation was already underway and consumed substantial hidden reasoning before the deadline. The later confirmed timing cannot be used to assign the same cause to the earlier planning failures.

**Fix and verification.** OpenRouter completion requests now stream, keepalive frames do not affect the response, and interrupted requests preserve any available generation ID and their cost reservation. The worker pauses on an ambiguous paid timeout rather than immediately sending a duplicate. Planning requests 2,048 tokens with hidden reasoning disabled. The current comparison request allows 16,384 tokens with low reasoning effort and a 150-second initial timeout. Its format retry uses the standard 60-second timeout with reasoning disabled. Case A `b2c64db5` finished comparison in about 57 seconds on the first attempt. The larger allowance has not been shown to improve recommendation accuracy across cases. [Request profile](../src/synovate/models.py#L362) · [HTTP transport](../src/synovate/transport.py#L41) · [Stream parser](../src/synovate/router_stream.py#L7)

```python
generation_timeout=150 if comparison and not repair else None
```

## 4. Invalid JSON, token cutoffs, and overlong fields

**Scenario.** The comparison in `synopsis-01.pdf` run `7b861cc7` returned `json_invalid` twice, including the format retry. Those records predate stop-reason logging, so the original malformed replies cannot be diagnosed further. Later diagnostics directly confirmed four cutoffs in the rubric/verification stages across `7b861cc7` and `f1621bbd`. Three spent all 4,096 output tokens on hidden reasoning. The fourth used 3,705 reasoning tokens. EventScope `06ef4ae7` later logged `string_too_long` at verification and challenge with a normal provider stop.

**Cause.** These are distinct failure modes. A reply cut off at the output ceiling can be incomplete JSON. A reply that stops normally can still violate a schema field length. Early handling collapsed format problems into a generic message and omitted metadata needed to distinguish them. Malformed stream envelopes could also reach code expecting valid event objects.

**Fix and verification.** Synovate separates cutoffs, empty replies, malformed JSON, invalid fields, and interrupted transport. Safe diagnostics retain the failure code, available generation ID, stop reason, and token counts. The single format retry names the failure, asks for compact JSON, and survives worker restart. Rubric review, verification and the defect challenge use 8,192 output tokens with hidden reasoning disabled. The OpenRouter stream parser validates frame shapes and preserves reservations on incomplete streams. Offline tests inject interrupted streams and truncated output. The live `06ef4ae7` run recovered from both overlong replies within the existing retry budget. [`Gateway.run`](../src/synovate/gateway.py) · [`RouterStream`](../src/synovate/router_stream.py#L7) · [Recorded adapter test](../tests/test_live_contract.py)

```python
if metered and metered.finish_reason == "length":
    codes = ["output_limit"]
elif isinstance(result, (str, bytes)) and not result.strip():
    codes = ["empty_response"]
```

## 5. Successful calls left their maximum token reservations in place

**Scenario.** A resumed Case A run (`f7379cbd`) hit the evaluation's token limit before a rubric repair even though the provider had reported lower actual usage for prior calls.

**Cause.** The token ledger totaled maximum reservations from completed calls. While a request is in flight that is conservative and appropriate. After usage is known, retaining the whole maximum can consume the allowance needed by later stages. Token capacity and dollar charges are separate ledger values.

**Fix and verification.** Gemini and OpenRouter normalize reported token usage, and the gateway saves reported totals for successful or failed responses where available. It leaves unknown usage reserved. The run later progressed through the rubric and verification. The recorded adapter test checks settlement; safety tests retain charges on ambiguous timeouts and enforce the same caps across runs. No dollar cap was raised to fix this issue. [`Store.save`](../src/synovate/storage.py#L117) · [`Gateway.record_error`](../src/synovate/gateway.py#L248) · [Reservation limits](../src/synovate/gateway.py#L99)

```sql
UPDATE attempts SET state=?, charge=COALESCE(?,charge),
    tokens=COALESCE(?,tokens) WHERE id=?
```

## 6. A previous Gemini failure delayed the next synopsis

**Scenario.** Case A `c5206f8a` displayed “Waiting to retry” during Interpret Synopsis. The previous run (`3ab2aeab`) ended an optional related-paper read with consecutive failures on the primary and both standby credentials. The new intake inherited the remaining provider pause and its generation waited about 64 seconds. The older journal did not store the exact upstream errors.

**Cause.** The circuit is shared across evaluations for a route. Earlier logic counted any failed attempt, even failures specific to a single malformed request, toward the route pause. A restart or a persisted `Retry-After` could also lose the intended position in the standby order.

**Fix and verification.** The ten-minute circuit now counts availability errors only. Invalid keys get a credential cooldown, while quota responses honor the quota policy and do not cycle keys. The gateway stores sanitized provider error codes and resumes eligible failover in configured order within the same attempt bound. In live Case A `52efbf80`, Gemini's primary generation returned `temporary_service`; standby 1 completed the same PDF intake. Offline tests cover delayed failover, the rolling circuit, and malformed requests followed by successful intake. A genuine shared outage may still delay a later run by design. [`Gateway.reserve`](../src/synovate/gateway.py#L99) · [Retry and standby selection](../src/synovate/gateway.py#L288) · [Safety tests](../tests/test_safety.py)

```python
CIRCUIT_ERRORS = ("temporary_service", "transport_timeout", "transport_failure")
```

## 7. Valid-looking model references stopped or polluted the report

**Scenario.** On resume of `synopsis-01.pdf` run `7b861cc7`, comparison and rubric review finished, but verification stopped with “The reasoning output referenced evidence outside this evaluation.” The stored response contained shortened work IDs, claim fields like `S2: …`, groups such as `S5/S8: …` where a single claim was required, synopsis IDs among source citations, and passage IDs in fields meant to identify related works. In `f7379cbd`, the reviewer also invented a recommendation when the comparison proposed none.

**Cause.** The old check treated recoverable formatting differences and genuine missing or foreign references alike. A schema-valid string is not a proof that its ID exists or refers to the correct kind of record. One bad comparison or recommendation could stop the whole run.

**Fix and verification.** Canonicalize only IDs that resolve in the active evaluation, map an existing passage to its owning work where appropriate, and omit ambiguous comparisons or unproposed recommendations. The outbound schemas list allowed claim, work, passage and assertion IDs. Duplicate or foreign verifier assertions cannot establish support. Unknown visual confirmations are ignored, and uncertain visual support cannot validate a dependent claim. The saved Case A output yielded five recoverable comparisons and three omitted ambiguous comparisons. The resumed run finished with both downloads. Cross-evaluation IDs still fail ownership checks. [`local_id` and `checks`](../src/synovate/assessment.py#L8) · [Outbound schemas](../src/synovate/models.py#L99) · [Application tests](../tests/test_application.py)

```python
qualified = f"{run}:{value}"
return qualified if qualified in allowed else None
```

## 8. A delivered report with no verdict held the queue

**Scenario.** Case A `f7379cbd` finished all nine stages and produced readable Word and PDF files, yet its job was marked failed. The queue stopped even though the verifier had reached a legitimate abstention.

**Cause.** Job success was tied to whether the academic assessment had a verdict. A completed evidence review may reasonably leave `assessment_status` incomplete.

**Fix and verification.** Completed processing requires the verified result and integrity-checked downloadable outputs. The report can still carry a null verdict. The worker releases the queue on completed processing. Retrying delivery can use the existing durable data and does not need to rerun paid analysis. The saved run was finished without another model call. `test_verified_abstention_delivers_downloads_and_releases_queue` checks both formats and the next queue claim. [Delivery and worker completion](../src/synovate/workflow.py#L677) · [Queue transitions](../src/synovate/storage.py)

```python
if job.get("verified") and job.get("report"):
    store.finish(run, "completed")
```

## 9. Case A was penalized for details already in the PDF

**Scenario.** `synopsis-01-f1621bbd.pdf` gave ProtocolLens Needs revision and claimed that the scorers, calibration, datasets and validation details were missing. Page 1 defines two median-based scorers and a calibration-prefix quantile approach. Page 2 names the three NAB files. Page 3 specifies hand-calculated checks, metrics, 20 seeds and an independent rerun.

**Cause.** Gemini read the complete input. The downstream rubric and verifier received selected excerpts that omitted decisive passages. Both treated gaps in the supplied excerpts as gaps in the synopsis. The verdict also conflated a proposal's experimental plan with finished implementation results.

**Fix and verification.** Supply bounded original synopsis text with page/line locators and Gemini's native section summaries to both stages. Distinguish unread or truncated coverage, planned measurements, and missing essential design. The regression uses the real Case A PDF with deliberately sparse mocked intake and checks that all decisive details reach both stages. Later Case A `3ab2aeab` and `52efbf80` both returned Acceptable live, though other runs exposed different verdict defects below. [Synopsis context](../src/synovate/workflow.py#L381) · [Verifier inputs](../src/synovate/workflow.py#L456) · [Original fixture](../benchmarks/inputs/synopsis-01.pdf)

```python
# Both assessment requests include these inputs.
"synopsis_text": context,
"native_section_summaries": [
    {**item, "summary": item["summary"][:300]}
    for item in proposal["content"]["sections"]
],
```

## 10. The final verifier could reject a verdict but could not replace it

**Scenario.** `synopsis-01-b2c64db5.pdf` had “Evaluation incomplete.” The reviewer proposed Needs revision while assigning no criterion a supported revision-level finding. Its contribution and feasibility judgments mixed usable synopsis citations with bare paper IDs. The pipeline discarded both affected judgments even though usable input remained.

**Cause.** The provisional label controlled the final decision. The verifier had a support-checking output shape and no way to author its own criterion-level replacement. An earlier fix correctly required a supported adverse finding before returning Needs revision, which exposed the flawed one-way decision path.

**Fix and verification.** The verifier makes five independent rubric findings. The provisional review gives concerns to check, while its proposed verdict and ratings do not decide the final result. Valid passage citations are retained separately from work IDs. The final verdict is derived from confirmed rubric findings. An abstention names unresolved criteria. On live Case A `3ab2aeab`, the provisional review again suggested Needs revision, the verifier rated all five criteria sound, and both exported reports showed Acceptable. [Rubric evidence and verification](../src/synovate/workflow.py#L456) · [Verdict derivation](../src/synovate/assessment.py#L172)

## 11. Optional refinements and contradictory model labels produced adverse verdicts

**Scenario.** Case A `c5206f8a` treated the absence of learner pilot data, a comparison feature matrix and final tuning values as blockers even though the underlying proposal was evaluable. A later calibration attempt (`66b3c825`) produced a worse contradiction. DeepSeek's five explanations said the criteria were credible or had no demonstrated defect, while its structured fields marked all five as severe. The old workflow returned Major redesign required.

**Cause.** The grader was allowed to turn any improvement into a required revision. The final logic took redundant model severity fields at face value even when the explanation described a hypothetical or expressly disproven problem. Valid JSON did not make the semantic judgment reliable.

**Fix and verification.** Separate a viability judgment from a proposed material defect. An adverse finding needs an original quotation, concrete consequence and repair scope. The quotation is matched against cited original text; the adverse proposal then goes through one independently checked challenge. Worked examples can demonstrate educational usefulness, and planned parameter choices and completed pilot results do not automatically become approval blockers. Tests cover optional refinements, repairable defects, major redesign, missing evidence, and fabricated quotations. Case A `52efbf80` later returned Acceptable with five sound criteria. [`MaterialDefect` and `VerifiedFinding`](../src/synovate/domain.py#L74) · [Grounding and resolution](../src/synovate/assessment.py#L102) · [Defect challenge](../src/synovate/workflow.py#L456)

## 12. Case B was approved despite a grounded evaluation flaw

**Scenario.** EventScope `synopsis-02.pdf` run `9bc10a56` returned Acceptable instead of the provisional benchmark result Needs revision. The provisional reviewer correctly identified that the proposal maximizes ordinary F1 over the evaluation labels, uses that threshold for the recommendation, and calls the resulting score a deployment estimate. The verifier marked the criterion viable while describing the concern as unresolved.

**Cause.** The defect challenge ran only for defects proposed by the verifier. A positive verification response could silently bypass a grounded adverse concern from the provisional review. This was a control-flow bug, separate from disagreement about the substantive design.

**Fix and verification.** Collect grounded adverse concerns from the provisional review as well as traceable defects from verification. Send the combined issues to a single bounded challenge. A genuine unresolved disagreement does not yield automatic approval. A recorded-adapter test injects a contradictory approval and checks that the challenge still runs. Live rerun `4ce649ae` came back Needs revision for biased test-label threshold selection. Both downloads matched. [`challenged_findings`](../src/synovate/assessment.py#L160) · [Recorded adapter test](../tests/test_live_contract.py) · [EventScope fixture](../benchmarks/inputs/synopsis-02.pdf)

```python
issues = challenged_findings(review, judgments, proposal_ids)
# The workflow submits these issues even if verification rated a criterion sound.
verification["judgments"] = resolve_judgments(judgments, resolved, issues)
```

## 13. A follow-up erased valid rubric citations and flattened a partial originality finding

**Scenario.** EventScope `decf2039` correctly returned Needs revision but labeled problem clarity and contribution Uncertain. The first verifier found both sound and cited `T1`, the text of page 1. The later challenge independently agreed in its prose and viability response but returned only related-work excerpts. The originality section also displayed “Unresolved within the examined evidence” even though the verifier marked it partially supported.

**Cause.** The follow-up required synopsis quotations for material defects but did not explicitly require a synopsis citation for sound findings. Its old schema put all evidence IDs in a single list. The model's exact choice of references cannot be recovered beyond the saved response. The application correctly refused to treat external sources alone as thesis evidence, but the old unconditional merge let that weaker response overwrite an earlier valid finding. Originality used a blanket fallback for every outcome short of fully supported, discarding supported subclaims.

**Fix and verification.** The verifier and challenge now request separate synopsis and external passage fields. Keep the earlier, citable positive judgment when the later response agrees and only lacks a synopsis citation. A missing, unresolved, contradictory, or foreign-reference response does not inherit that exception. For partially supported inferences, the verifier may emit a narrower statement. The app, Word and PDF show it only when its underlying citations resolve to the evidence supplied to the verifier. Otherwise the uncertainty label remains.

```python
if criterion not in issues or (
    updated and prior["assessment"] == "sound" and updated.get("agrees_without_synopsis")
):
    item = prior.copy()
```

Read-only replay of the exact `decf2039` responses restored Sound for both criteria and retained the valid adverse findings. Live EventScope `06ef4ae7` showed both criteria Sound, a qualified originality explanation stating that the project integrates established methods, and Needs revision for threshold bias. Both downloads passed content checks. The old report was kept. [`resolve_judgments`](../src/synovate/assessment.py#L138) · [Partial inference handling](../src/synovate/assessment.py#L191) · [App view](../src/synovate/static/views.js#L245) · [Export rendering](../src/synovate/reporting.py#L97)

## 14. Case C's repair scope varied across live runs

**Scenario.** IntervalGuard `synopsis-03.pdf` run `63416b19` returned the expected Major redesign required. Rerun `7d7cbb27` correctly identified that the online method consumes true incident annotations at inference, but classified repair as within the existing design and returned Needs revision. One proposed quotation was also rejected because the model used “that interval’s end” where the original said “its end as anomalous.”

**Finding.** The source of the methodological problem was detected both times. The remaining verdict difference came from the model's assessment of what has to change to repair it. The deterministic mapping followed the returned repair scope. The rejected quotation was a near quote, so rejection was expected. No case-specific verdict rule was added. The benchmark labels are provisional, and these tests cannot establish stable faculty-level agreement. [IntervalGuard fixture](../benchmarks/inputs/synopsis-03.pdf) · [Defect resolution](../src/synovate/assessment.py#L102) · [Pilot results](../IMPLEMENTATION_STATUS.md)

## 15. Retrieval, fixture, and layout issues

| Scenario | Cause or limitation | Fix and verification |
| --- | --- | --- |
| Keyword discovery missed Tiny Anomaly Lab on GitHub; Semantic Scholar keyword search hit a rate limit. Some paper copies were unavailable or OpenAlex free allowance could not be verified. | Bounded first pages can miss known items; providers have independent limits and do not guarantee full-text access. | Seed from cited repositories and known identities, retrieve pinned README evidence, pace Semantic Scholar across retries, record provider and access failures, and try other supported public copies. ACL paper and supplement downloads were verified. Unverified allowance remains a stop for that acquisition path. [Connector checks](connectors/verification.md) · [Reader tests](../tests/test_reader.py) |
| The raw Perplexity dataset had accidental citation targets and mixed student inputs with evaluator material. | Source prose contained escaped Markdown, unrelated link targets, imprecise attributions and the private key alongside the case text. | Derived fixtures correct links and attribution, including Huet, NAB and Tiny Anomaly Lab, and isolate the evaluator key. Original Markdown is preserved. The curation script checks expected source lines before changing links and hash checks cover the derived assets. [Dataset curation](../benchmarks/README.md) · [`curate_dataset.py`](../scripts/curate_dataset.py) |
| The desktop upload view needed a slight scroll at 100% zoom. Decorative polygons also appeared too faint, crowded, repetitive and uneven. | User-reported layout and styling issues. The upload view's desktop spacing left too little room in shorter viewports. | Compact upload spacing for shorter desktop screens and a horizontal drop zone for very short screens. Removed polygons per the user's final design instruction. Stylesheet and JavaScript checks passed. Browser and 100% zoom acceptance remain manual. [Responsive styles](../src/synovate/static/style.css#L227) |
| DOCX conversion could not be tested in an environment without LibreOffice. | DOCX intake uses LibreOffice to preserve document layout and diagrams in the prepared PDF. | The app gives a conversion-specific message and accepts the same document as PDF. Word export uses its own renderer. An offline test checks that missing LibreOffice blocks only DOCX intake. [Reader tests](../tests/test_reader.py) |
| An EventScope evidence disclosure showed literal README Markdown and long links. | The browser presents the stored passage as text, so badges, Markdown tables, and link syntax from the README appear as part of the quotation. | No presentation change was made in the assessment fixes. The source link still opens the commit-pinned README. [Evidence disclosure](../src/synovate/static/views.js#L113) |
| Qwen 3.8 Flash was considered as a backup but could not use the existing model route. | During the catalog review its listed endpoints did not qualify for the app's zero-data-retention setting. That setting is a Synovate privacy default for submitted student work. | No model switch was made. A separate benchmark using public fixtures was discussed. Catalog capabilities and prices were checked, but no alternative was generation-tested or shown to be more accurate on these cases. [Alternative routing review](../IMPLEMENTATION_STATUS.md) · [Pinned provider options](../src/synovate/models.py#L362) |

## Finding the records

- Use the run's full ID under `data/evaluations/<run>/report/v1/` to locate `report.json`, `report.pdf` and `report.docx`. The first eight characters match the suffix in downloaded filenames.
- `data/app.sqlite` holds `evaluations`, `stages`, and `attempts`. Read-only inspection can correlate a stage with a provider route, safe credential label, attempt state, and reservations.
- In `operations`, `model:rubric:v1`, `model:verify:v4` and `model:confirm-defects:v2` contain the validated model responses for the newer runs. `verified` and `report` contain the post-validation decisions. `diagnostic:attempt:<id>` holds sanitized failure metadata where available. Earlier records have fewer fields.
- An attempt shown as uncertain while a request is in flight has a reservation. A completed job can have an incomplete assessment, while a failed job indicates a workflow or delivery interruption. Ledger totals combine settled charges and open or unreported reservations.
- [Implementation status](../IMPLEMENTATION_STATUS.md) lists the offline test runs and live outcomes. The latest documented suite has 51 passing offline tests. No browser checks or new paid calls were made to compile this log.
