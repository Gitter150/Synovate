# Prototype cleanup validation

Implementation contract: [PROTOTYPE_ARCHITECTURE.md](PROTOTYPE_ARCHITECTURE.md).

## Changes implemented

- Removed internal spending/token admission gates, speculative quota probes, shared outage circuits and provider price pins. Kept observational usage, finite retries, cancellation and file/request resource bounds.
- Fixed queue release/recovery and credential cooldown identity. Preserved failed attempts and uncertain billing rather than resetting them.
- Replaced sparse paper windows and image-object enumeration with all-page multimodal orientation, complete page rendering, explicit coverage and targeted main-paper/supplement rereading. Reuse unchanged evidence across refinement; never combine changed PDF versions.
- Preserved complete synopsis text and material evidence. Removed silent truncation and locator clamping.
- Required two-sided comparison proof, checked quotation ownership, then verified relationship meaning before assessment. Required output shape is supplied both to the API and the model, with local validation and bounded repair.
- Reduced rubric reasoning to one panel plus one challenge of grounded material concerns. Application code derives the verdict. Educational value, engineering integration and scientific originality remain separate.
- Added compatible completed-result reuse and an explicit fresh option. Preserved saved rubric versions in local report rebuilds.

## Offline checks

The complete suite passed **170 tests**. Python lint over `src tests scripts benchmarks`, JavaScript syntax checks and public fixture hash checks passed. A final provider-contract regression also passed after increasing the panel/challenge output allowance: a real response used 6,350 reasoning tokens of an 8,192-token limit, leaving too little room for the rubric JSON. The new allowance is 16,384; this is an individual provider output bound, not a cumulative admission cap.

## Live evidence

All diagnostics used isolated storage and documented public fictional inputs. Expected labels and reviewer notes were excluded from model inputs. Main application evaluations, credentials and usage history were preserved.

- Fresh discovery/acquisition diagnostic `fb5663a413894729be41b3aaee2ddb57` inspected 8/8 NAB pages, 11/11 evaluation-paper pages and 42/42 metric-taxonomy pages. Another unavailable PDF remained explicitly unavailable. This diagnostic exposed timeout and redundant-refinement issues, which were corrected; it is not a passing final benchmark.
- Earlier saved-research diagnostics exposed empty comparison proofs and malformed verifier envelopes. Their matching headline labels were not counted as proof of correct comparison behavior.
- Current-code saved-research trial `679e39bc626c4ec3a98525b8a5133d01` completed **Acceptable**, with **15 verified partial-overlap relationships** and **39 unresolved comparisons**. The semantic checker completed successfully. Committed report/artifact integrity passed.
- Frozen repeat `b61780fd303445d09f17da70eb94b7c3` also completed **Acceptable**, holding the same evidence and 15 verified relationships fixed. Both completed reports passed artifact/evidence integrity checks. Two matching judgments are a narrow consistency check, not a general reliability guarantee.
- Image-only scan diagnostic `07e1db73e08d4ce3abddb19cb4bbbf75` exercised DeepSeek fallback with native credentials omitted only in diagnostic memory. It confirmed nine prose transcriptions and one diagram relation, and identified the conflict between the prose warning deadline and the diagram's ordering. Two observations remained unconfirmed and were retained as such. This tests image interpretation/grounding, without literature search or an academic verdict.

Saved-research trials validate fresh intake, comparison and judgment against preserved research. They do not measure fresh retrieval stability. Optional recommendation research was omitted from the final shortened trial after the user requested a quick finish; production behavior was not changed.

## Practical limits

All-page orientation reduces omission risk but does not prove exhaustive comprehension. Unavailable sources and unresolved material comparisons remain visible; missing evidence cannot establish novelty. Long papers and provider latency can still make evaluations take minutes. Compatible completed-result reuse stabilizes ordinary repeated uploads; it is not an accuracy or fresh-run consistency measurement.

Final live reruns of development cases 02/03 and broader repetition were deferred at the user's request to conserve their remaining weekly limit. Do not claim general academic accuracy or complete fresh-discovery stability from these development checks. Browser/UI acceptance remains with the user.

All assistant-started diagnostic/test processes were confirmed stopped at delivery. No persistent application server or worker was launched.
