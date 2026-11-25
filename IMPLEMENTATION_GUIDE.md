# Synovate implementation guide for GPT-6.1 Sol

> **Current contract ? 24 November 2026:** Workflow 3 is defined in [docs/PROTOTYPE_ARCHITECTURE.md](docs/PROTOTYPE_ARCHITECTURE.md). It supersedes the historical spending/token caps, strict waiting-queue blocking, fixed-window reader and repeated-rubric design below. Earlier design and decision history is retained for provenance.

Updated: 2026-11-21  
Status: Coding handoff and acceptance checklist. See [implementation status](IMPLEMENTATION_STATUS.md) for the current implementation and acceptance evidence.

Review version: 0.4. User reports three Google credentials and an OpenRouter key configured locally, with approximately INR 600 of credits purchased. Do not print .env or start paid tests merely because keys exist. Apply ARCHITECTURE.md section 9.1 before live execution. No balance or route has been verified.

## User constraint: no browser or rendered-interface inspection

Explicit user instruction (2026-11-21), superseding earlier visual QA requirements: Sol must NOT open any browser, launch a browser preview, use browser/computer automation, capture UI screenshots, inspect the rendered interface, or run browser-based tests, including headless Playwright/Puppeteer/Selenium. The user will perform all UI testing to conserve quota, CPU and RAM. Do not install browser binaries or start a preview server for visual inspection. Implement the complete UI in code and run appropriate bounded non-browser checks (build, lint, types, unit tests and backend/API tests). Provide launch commands and a concise manual checklist for the user. Mark visual/responsive/interaction acceptance as user testing pending; never claim it passed based on a build. Do not block implementation completion on agent visual QA or repeatedly request permission to open a browser. This does not remove the application's native PDF/multimodal parsing functionality.

## Read before coding

Credential update (2026-11-21): inspected local variable names and populated status only; no credential validity or live access was tested. Load OpenAlex primary from `OPENALEX_API_KEY_1`, with ordered availability standbys `OPENALEX_API_KEY_2` and `OPENALEX_API_KEY_3`. Do not expect `OPENALEX_API_KEY`. `SEMANTIC_SCHOLAR_API_KEY` is populated and the user reports approval with **1 RPS**. Enforce a single shared Semantic Scholar scheduler across endpoints, stages and retries, with at least one second between request starts; honor longer Retry-After/cooldowns. See ARCHITECTURE.md section 7 for failure policy. Gemini's three keys, OpenRouter, GitHub and research contact email are also populated; this is configuration presence, not successful authentication. IEEE and CORE remain optional/deferred; blank or missing values must not block startup.

Before live testing, implement offline tests for exact environment-name loading, blank optional keys, ordered bounded OpenAlex availability failover, no switching on quota exhaustion, and shared Semantic Scholar pacing including retries. Never print secrets in configuration validation or test failures. Readiness update (2026-11-21): the user has supplied credential configuration, adopted a qualitative rubric, selected option 3 and provided the Perplexity development-case source files. No further user research, Drive setup or faculty rubric is required to begin implementation. Sol owns fixture curation, dependency/model-route verification, local setup and safety tests. Populated credentials do not establish live validity, model availability or an enforced spending cap. Verify the independent OpenRouter key spending cap before paid tests; if unavailable, continue offline work and report only the specific blocker to paid execution. Drive setup belongs to the later option 2 release.

Read [TECHNICAL_PLAN.md](TECHNICAL_PLAN.md), then [ARCHITECTURE.md](ARCHITECTURE.md). Inspect the current repository and applicable instructions before making changes. The first describes scope and rationale; the second defines behavior. This file supplies development order and completion criteria.

Implement the application incrementally in the existing workspace. First-release scope is option 3, adopted 2026-11-21: polished manual-upload browser UI, real progress, in-browser evidence/results and local Word/PDF downloads, with no Google Drive dependency. Build it alongside working backend vertical slices; a CLI-only report is not the finished demo. Defer option 2 (Drive gallery/import, manual or automatic queueing, configurable results folder) until later, extending/refactoring the shared services then. Do not replace the project with a generic research chatbot or a crew that merely generates a report from model memory. Do not mix LangGraph and CrewAI, enable parallel evaluation of students, or add Papers with Code without a documented scope change.

Rubric decision: implement configurable qualitative criteria for problem clarity/usefulness, contribution, technical soundness, feasibility and evaluation design. No numeric marks or weighted sums. Overall verdict: acceptable / needs revision / unacceptable, with evidence-backed reasons and the definitions in ARCHITECTURE.md. Novelty alone does not guarantee acceptance. Keep evaluation incomplete separate from verdict; failures, budget exhaustion or unfinished analysis yield no final verdict. Faculty scoring weights are not required for the pilot.

The design is concrete but not a claim that proposed dependency APIs exist verbatim. Check official documentation for the versions selected, lock dependencies, and document necessary refinements. Maintain the design documents when behavior changes; do not mark a phase complete until its acceptance tests pass.

## Development conventions

- Use a `src/` package layout, typed domain objects and dependency injection.
- Keep deterministic domain logic independent of provider SDKs and LangGraph.
- Use strict structured model outputs and validate both schema and evidence ownership.
- Use migrations for persistent schemas; never reset user data to simplify a migration.
- Keep credentials and runtime data out of git; provide `.env.example` with names only.
- `.env.example` and `.gitignore` exist as preparation only. Support the user's three independent Gemini credentials as primary plus two ordered availability standbys. Enable the bounded policy unless explicitly disabled; validate configuration without exposing secrets. Test transient errors and invalid/revoked credentials separately from quota/billing/policy errors. Share one operation attempt budget across all keys and repairs; no quota-driven cycling.
- Make tests offline by default. Live tests require explicit flags and bounded calls.
- Use fake adapters only in explicit test/development fixtures, never as an automatic live fallback.
- Add meaningful tests for recovery, isolation, evidence integrity and budgets; avoid tests that only mirror trivial implementation details.
- Keep implementation status, test commands, remaining issues and migration notes in `IMPLEMENTATION_STATUS.md` once coding starts.

## Phase 0 Environment and contracts

FIRST LIVE-CALL GATE: implement the single paid-request gateway, persistent reservations, attempt caps and all offline fault tests in ARCHITECTURE.md section 9.1. Initially enforce USD 0.50/evaluation, USD 1/day and USD 2/pilot, with USD 0.10/request and at most USD 0.10 total for smoke tests. Preserve uncertain charges across restarts. Existing environment values must not silently raise these ceilings. Configure an independent OpenRouter-side key cap before live operation. Do not modify the user's .env automatically. No live benchmark loops or automatic model comparisons.

Create packaging, locked dependencies, configuration validation, domain schemas/enums/errors, repository interfaces and a minimal CLI. Confirm installed LangGraph/checkpointer and Google SDK compatibility with small targeted checks. Choose a supported Python runtime and document setup on Windows.

Deliverables: `pyproject.toml`, lockfile, config example, `.gitignore`, README setup instructions, strict schema models, initial migration.

Gate: package installs cleanly; `synovate doctor` reports local readiness and missing optional external configuration without needing secrets. Schema tests reject invalid enum values and unsupported fields. No live research claims yet.

## Phase 1 Durable sequential execution

Implement immutable submission revisions, the one-worker lock, persistent queue slot, operation journal, budget ledger, file store and persistent LangGraph state. Add submit/status/queue/worker/cancel/defer/requeue commands.

Use a deterministic fixture graph with fake inputs to test orchestration. Keep the worker graph free of long hidden call batches. Implement replay-safe operations before live adapters.

Gate: two workers cannot run concurrently; blocked A prevents B from starting; explicit deferral advances the queue; restarting after committed stage output but before checkpoint does not duplicate work. Different evaluations cannot access each other's evidence.

## Phase 2 Ingestion and first real vertical slice

Implement multimodal synopsis intake: Python validates/prepares files and source locators; Flash Lite interprets native PDFs or page images, including diagrams, tables and scanned pages. Render DOCX to PDF/images unless the actual route demonstrably supports native Office input. Embedded-text extraction is supplemental, not a replacement for visual interpretation. Maintain a complete page manifest and distinguish observed content from inference.

Implement direct Gemini native PDF intake first using one fixed `GEMINI_API_KEY` and `gemini-3.5-flash-lite`. Then implement OpenRouter reasoning using `OPENROUTER_API_KEY` and a tested DeepSeek V4.1 Flash route (proposed snapshot `deepseek/deepseek-v4.1-flash-1017`). Preserve structured output, usage/cost accounting, timeout handling and bounded repair. Test diagram/scanned-PDF interpretation on Gemini and structured/image evidence on DeepSeek. Do not silently reduce visuals to text. No account cycling; direct-Gemini roles share one project/model quota ledger. Default to checkpoint-and-wait, not automatic paid fallback.

Use free Lite by default for defined bounded intake, section/figure/table facts, README features, abstract triage and query expansion when source checks are possible. DeepSeek handles substantive comparisons, synthesis, recommendations and critical review. Preserve uncertain candidates and escalate targeted ambiguities with original evidence. Check extraction quality on fixtures before broad use. Do not add a paid call where deterministic code or already stored evidence is sufficient. Benchmark alternatives only as an explicit, capped later experiment.

Integrate one discovery source and accessible evidence retrieval, then proposal extraction, basic claim comparison and a local structured report. This narrow slice is not the complete product and must say which sources it used.

Gate: a public sample reaches a source-grounded local report; a diagram-only claim survives intake with page evidence; prose/diagram conflict is surfaced; a readable scan is interpreted; unreadable labels remain unknown. No fabricated references; source errors are distinct from empty results; a model interruption can resume without replaying successful extraction. Provider-dependent execution remains explicitly configured and cost-capped.

## Phase 3 Complementary retrieval and GitHub

Implement separate OpenAlex allowance accounting from the user-supplied pricing recorded in ARCHITECTURE.md section 7.1. Default to free account allowance only, explicit rerank, cached downloads and free singleton lookups. Test semantic $0.001/call and PDF $0.01/call estimates separately from OpenRouter billing; do not automatically buy overages. Generic 100-result page examples do not apply to semantic search's 50-result cap. Report budget exhaustion, including consumption outside this application, without infinite retry.

Implement OpenAlex semantic search against ARCHITECTURE.md section 7.1's exact user-supplied contract: 2,000 characters before encoding, 50 results/query, shared one-request/second pacing, exclusive search parameters, and the 17-filter allowlist. Test predictable 400 errors locally rather than retrying invalid requests. Verify endpoint pricing, retain query provenance, and avoid blanket open-access/year restrictions. Retrieval matches title/abstract/venue meaning, not full-text contribution equivalence.

Add OpenAlex, Semantic Scholar and arXiv incrementally where available. Add Crossref identity resolution, Unpaywall content resolution and GitHub discovery/inspection. Each connector gets documented capability/access information and recorded-response contract tests.

Implement OpenAlex semantic and lexical query families, Semantic Scholar seed recommendations, canonical identifiers, version links, rank fusion, candidate screening, citation expansion, bounded downloads and coverage summaries. Verify the semantic endpoint's access, limits and pricing before claiming live support. GitHub discovery uses synonym queries plus paper-linked repos; semantic reranking only operates on retrieved candidates. Preserve metadata-only close matches. Search and read repositories without executing code.

Gate: fixtures with synonymous terminology, preprint/publication duplicates, unrelated title matches, abstract-only close matches and paper-linked code produce correct provenance and appropriately qualified comparisons. Search caps and provider outages are visible.

Implement the progressive paper-reader in ARCHITECTURE.md section 7.3: map source pages/sections, select bounded reading units, inspect visuals, follow cross-references and cache evidence with a coverage manifest. Test an appendix-only detail, a table-dependent result and an unread section that must prevent an absence claim. Resume at the reading-unit level, not the entire paper. Long papers must not be blindly truncated or repeatedly passed whole to every stage.

## Phase 4 Controlled evaluation and recommendation loops

Before proceeding, implement ARCHITECTURE.md section 7.3's full-page orientation and page-window fallback. Never gate visual analysis on PDF image-object extraction. Test vector-only diagrams, absent headings, unread appendices and failed renders. Permit bounded whole-paper escalation for decisive close matches; keep conclusions unresolved when coverage or budget is insufficient. Selective reading must not become a reason to overstate novelty.

Implement comparison revisions, gap identification, candidate generation, counter-search, feasibility and rubric review. Add deterministic routing and persisted iteration limits. Every recommendation must specify mechanism, prior art, experiment, resources and uncertainty.

Implement report-bound assertion records, deterministic reference/passage checks and bounded semantic verification. Keep same-model agreement distinct from evidence support.

Gate: known prior art downgrades candidate novelty; zero recommendations is accepted; unsupported citations cannot pass; inaccessible evidence does not become an asserted difference; a retry/repair cannot exceed its reserved budget. Include a non-AI CSE example.

## Phase 5 Report artifacts and browser demo

UI quality is an explicit user requirement, reaffirmed 2026-11-21, not optional end-of-project decoration. Follow ARCHITECTURE.md's UI/UX acceptance contract for all three phases. Deliver a professional, sleek, minimal research workspace with intentional typography, spacing and hierarchy. No generic AI artwork, glowing brains, decorative particles, gratuitous animations or simulated agent conversations. The interface must make the evidence and next action easy to understand. Use reusable design tokens/components; leave all rendered-screen and browser interaction testing to the user under the no-browser constraint above. Do not replace the required polished UI with a bare upload form plus raw JSON.

Complete local report rendering/download and the Submit, Progress and Results UI described in ARCHITECTURE.md. Drive credentials/folders and a faculty-supplied rubric are not pending prerequisites for option 3.

Acceptance gates: upload-to-results works against the real shared worker; refresh and duplicate Start do not duplicate evaluation or paid requests; closing the browser leaves work recoverable; cancellation safely settles in-flight calls; queued files execute sequentially; incomplete runs are not labelled unacceptable; citations and supported report downloads resolve; backend caps cannot be raised from the UI; no credentials reach browser responses. Provide the user a manual checklist for desktop and narrow widths, long titles, empty/queued states, provider errors and incomplete results; Sol must not perform these browser checks. Demo fixtures must be explicitly labelled, never substituted silently for live analysis.

Assemble immutable report JSON, then produce DOCX and PDF. Test representative long comparison tables, hyperlinks, bibliography and page breaks visually. Make PDF converter availability explicit.

Record local artifact identity and expose downloads through the application. Defer OAuth setup, folder access validation and remote reconciliation to option 2; future acceptance tests must cover success and ambiguous upload responses.

Gate: requested local formats exist, are readable, and preserve evidence/uncertainty. Failed rendering can resume without rerunning analysis. Confirmed local artifact completion releases the queue slot; Drive delivery is not required.

## Phase 6 Evaluation and hardening

### Adopted development dataset: Perplexity cases (reviewed 2026-11-21)

Use the existing root files `perplexity_response_1.md` (research dossier P1-P6/R1-R3, provenance, limitations) and `perplexity_response_2.md` (Part 1: student inputs CASE-A/B/C; Part 2: private evaluator key E1-E5) as the source material for the initial three-case development/regression dataset. Status: **conditionally suitable; raw files are not clean input fixtures or a frozen gold standard**. Preserve both originals unchanged. This review read both responses and spot-checked decisive public primary sources, not every numerical claim, appendix, repository implementation or API. No paid model calls, repository execution or scholarly API authentication checks were performed for this review.

Expected judgments under the adopted project rubric:

| Case | Target | Decisive reasoning |
|---|---|---|
| A / ProtocolLens | acceptable | Bounded, attributed replication/integration with label-free prediction, separate oracle diagnostics, controls and reference checks. Acceptability does not establish scientific novelty or measured implementation success. |
| B / EventScope | needs_revision | Core comparative workbench is viable; test-label F1 optimization is wrongly presented as deployment validation, with repairable selection/reporting/claim issues. Fix calibration and claims while preserving the central project. |
| C / IntervalGuard | unacceptable; display Major redesign required | Actual evaluation-incident boundaries construct the claimed online predictions. Replace the central inference dependency or change the task; faster hardware, more data or cosmetic reporting cannot fix it. |

Allow evidence-supported disagreement with an explanation; do not hard-code case names, labels, cited titles or required wording into production prompts/router logic. A may warrant narrow readiness revisions under added constraints; the default rubric does not require a completed undergraduate implementation before proposal approval. Keep assessment-incomplete separate from all verdicts. These three closely related cases test methodological analysis and repair severity, not general panel equivalence.

#### Required curation before scoring a live run

1. Extract only response 2 Part 1 into separate student fixtures. Isolate Part 2 and all of response 1 in evaluator-only material. Use an explicit input allowlist; never recursively ingest workspace Markdown. Do not give the evaluated runtime the key, review notes, expected labels or discovery query hints. The development agent may read the key to implement tests; this makes these development examples, not blinded holdout data.
2. Fix accidental citation corruption in derived fixtures, retaining a change log and originals. Do not fix the intentional methodological mistakes in B/C. The raw response 2 repeatedly links Kim's paper to `RishabhPande/Time-series-anomaly-detection`, Tatbul/Huet to a DAMP PDF, NAB to `arxiv:2604.02445`, and Tiny Anomaly Lab to `akshay-birla-03/anomaly-timeseries`. The Huet reference also attaches DOI `10.1145/3799830.3799839`, which is not its verified DOI. Resolve citations by the claim's intended source, not global URL substitution: the same wrong URL is reused for different claims. Remove orphan markers such as `[, §...]` or attach them to explicitly identified evidence. Use the verified mapping below. Otherwise accidental bibliography defects could legitimately change A's verdict.
3. Normalize escaped Markdown and `&#x20;`, preserving intended code/math. Use neutral input filenames without target-verdict metadata. Render the diagram specifications into actual page figures and create readable <=3-page PDF fixtures; visually verify no clipping or tiny type. Word count alone does not verify page count. Keep a text extraction unit-test fixture distinct from the actual multimodal intake test. Do not mark diagram parsing tested merely because ASCII diagrams were read as text.
4. Freeze fixture versions, hashes, source locators/retrieval dates, expected claim-level findings and rubric version in a manifest. Pin repository commits before asserting immutable code evidence. Treat README statements as documentation, not executed code validation. Use `DanielCuevas1208` as repository attribution unless an author identity is independently verified. Do not let P/E numbering silently conflate dossier and answer-key sources.
5. Verify source identities and actual discoverability through implemented connectors in a bounded integration check. Webpage access does not prove OpenAlex/Semantic Scholar/Crossref/Unpaywall API success. Record indexing, direct-ID retrieval and free-text/semantic search success separately; a DOI lookup is not discovery recall. Map duplicate preprint/publisher versions to one work. Respect configured rate limits and existing paid-call gates; no full benchmark run merely because files are present.

Primary-source spot-checks and correction anchors:

- Kim et al.: https://arxiv.org/html/2109.05257v2 — section 3.1 equation 4 explicitly uses ground-truth segments; section 3.2 analyzes random-score inflation. Supports C's central critique. Reapplying this exact completion with unchanged boundaries is idempotent (a deduction, not an executed experiment); do not predict higher already-adjusted F1 from applying it twice.
- Huet et al.: https://arxiv.org/abs/2206.13167 — correct title/authors and publication DOI `10.1145/3534678.3539339`. Affiliation implementation documentation: https://github.com/ahstat/affiliation-metrics-py (README inspected, code not executed).
- Tatbul et al.: https://arxiv.org/abs/1803.03639 — correct range-precision/recall paper; a DAMP link is not its reference.
- NAB paper: https://arxiv.org/abs/1510.03336 ; repository/data descriptions: https://github.com/numenta/NAB and https://github.com/numenta/NAB/blob/master/data/README.md . https://arxiv.org/abs/2604.02445 is instead a Matrix Profile / TSB-AD benchmark report; it must not identify NAB's original publication.
- Tiny Anomaly Lab: https://github.com/DanielCuevas1208/tiny-anomaly-lab — README inspected and supports overlapping educational workbench, chronological features and calibration-derived thresholds. This does not prove equivalence to all proposed conformance tests or executed correctness.

#### Test layers and limits

- Evidence-provided comparison tests: supply verified paper/repository evidence to the comparison stage, not the evaluator answer key. Assess claim support, label-use distinctions, repair severity and appropriate recommendations separately from retrieval.
- End-to-end development runs: provide only one curated synopsis, discover evidence normally, and inspect evidence support plus verdict. Track successful and missing must-find evidence with equivalent versions accepted. Never require a single exact repository if another inspected source supports the same comparison.
- Retrieval challenge: the original synopses already name decisive papers and repositories, so their discovery task is partly reference resolution. Later add separately versioned variants with author/title/ID hints removed while preserving substantive claims; do not silently replace the originals. Audit whether such changes alter the intended judgment.
- Novelty/recommendation coverage: A explicitly disclaims new scientific novelty; B/C mainly test methodological repair. These cases cannot validate genuinely novel proposal acceptance or ingenious recommendations. Add independently researched, unseen topics and contribution cases later. Recommendation examples in the key are illustrative, not exact-match expected answers or proof of novelty.
- Multimodal coverage: these are text drafts with diagram specifications, not scanned PDFs or embedded architecture images. Add controlled rendering/scan/diagram-only variants with known extraction expectations; separate parser failures from research failures.
- Reliability: use offline fault fixtures for API failure, quota/budget exhaustion, cancellation, missing full text and retry recovery; don't spend real credits to induce these conditions. Three correct verdicts alone do not establish reliability. Inspect rationale and evidence, not just label agreement.

Do not implement ProtocolLens/EventScope/IntervalGuard as the Synovate application or run the full NAB detector suite. They are fictional student proposals to evaluate. A limited independent calculation/source audit may validate a decisive benchmark fact, but reproducing every proposed student experiment is not a prerequisite for building Synovate. Faculty review of the labels is desirable for external validation, not a blocker to offline development. Do not present AI-generated expected labels as faculty-approved ground truth.

Create a benchmark runner supporting fixed-pipeline and hybrid modes under equal budgets. Separate development and held-out examples, and preserve faculty disagreements. Measure retrieval, false novelty, citation support, recommendation quality, feasibility, runtime and usage.

Exercise the failure scenarios in ARCHITECTURE.md, including crash recovery, student isolation, prompt injection, source failure, budget exhaustion, unsafe redirects and missing converters. Record observed failure patterns and refine the architecture only where evidence warrants it.

Gate: engineering acceptance suite passes and a reproducible benchmark report exists. If faculty annotations are unavailable, label quality validation pending; never invent judgments or claim panel equivalence.

## Handling missing credentials and decisions

Continue independent coding and offline tests when keys, Drive access or faculty annotations are missing. Clearly distinguish implemented adapters from live-verified integrations. Ask for only the missing configuration needed for the next live test; do not ask the user to paste secrets into chat. Use local environment/credential setup.

Do not choose institutional scoring weights or claim permission to process confidential student work. Implement configurable qualitative evaluation and public/synthetic demonstrations until those inputs exist.

## Required milestone handoff

After each meaningful implementation milestone, record:

1. Implemented behavior and files changed.
2. Commands/tests run and actual results.
3. Live integrations verified versus fixture-only coverage.
4. Remaining limitations, configuration needs and next milestone.
5. Any changes to architecture, schema or dependency choices and their reasons.

Keep the working code and documentation consistent. Do not accumulate a separate contradictory design in chat.

## Suggested coding-session prompt

> Implement Synovate in this workspace following TECHNICAL_PLAN.md, ARCHITECTURE.md and IMPLEMENTATION_GUIDE.md. Inspect the repository first and continue from its actual state. Start with the earliest incomplete phase, build working vertical slices, and run the relevant acceptance tests before moving on. Maintain IMPLEMENTATION_STATUS.md and update the design documents for justified refinements. Preserve one active student evaluation, evidence-backed claims, bounded reasoning loops and replay-safe delivery. Use offline fixtures until required external credentials are configured; never fabricate live results. Continue through independent implementation work and report any genuinely blocking configuration separately.

## Paid stabilization testing authorized (2026-11-22)

The user explicitly authorizes necessary paid tests and bounded end-to-end reruns to diagnose and validate reliability/accuracy fixes. Do not avoid useful live testing merely to save credits or repeatedly request approval for tests within existing caps. Follow docs/RELIABILITY_REVIEW.md, including its updated paid-validation policy: pair relevant offline checks with targeted live experiments, record versions/outcomes/costs, and investigate variability rather than accepting one lucky result. Existing spending caps, bounded retries, uncertain-charge accounting and the no-browser restriction remain in force. Do not silently increase limits. Earlier advice to pause full paid reruns or seek a separately agreed budget for every validation experiment is superseded. Success requires demonstrated correctness and honest remaining limitations, not promises of permanent error-free judgment.
