# Synovate technical plan

> **Current contract ? 24 November 2026:** Workflow 3 is defined in [docs/PROTOTYPE_ARCHITECTURE.md](docs/PROTOTYPE_ARCHITECTURE.md). It supersedes the historical spending/token caps, strict waiting-queue blocking, fixed-window reader and repeated-rubric design below. Earlier design and decision history is retained for provenance.

Version: 0.4
Updated: 2026-11-20, Asia/Calcutta  
Status: Design baseline with an implemented local workflow. Live model and faculty-quality validation remain pending. See [implementation status](IMPLEMENTATION_STATUS.md).

Synovate evaluates one undergraduate project synopsis at a time through a reusable panel of specialist agents. The proposed architecture is a controlled LangGraph workflow with bounded research loops, structured evidence, and deterministic report delivery. This is feasible to implement. Whether it reaches panel-quality evaluation must be established through comparison with faculty reviews; choosing an agent framework does not establish that quality.

This file is the living source of truth for the technical approach. Update the relevant sections as implementation evidence changes decisions, and record substantive changes in the decision log. Keep planned behavior distinct from implemented and tested behavior.

Implementation companions: [ARCHITECTURE.md](ARCHITECTURE.md) defines component contracts, persistence, workflow behavior and failure handling; [IMPLEMENTATION_GUIDE.md](IMPLEMENTATION_GUIDE.md) provides the phased coding handoff for GPT-6.1 Sol. All three documents describe planned behavior until implementation gates are completed.

## Scope and agreed direction

- Accept one team's synopsis as text, PDF, or DOCX.
- Extract the proposal's objectives, methodology, constraints, expected outcomes, and contribution claims.
- Search literature and GitHub, compare relevant work, identify gaps, and propose improvements that undergo a separate prior-art search.
- Evaluate feasibility and academic quality with justified findings.
- First release: a polished browser interface for manual synopsis upload, real progress, evidence-backed results and local Word/PDF downloads. Google Drive ingestion and delivery are deferred to option 2.
- Process students sequentially: finish the current evaluation and delivery before starting the next. Specialist stages within an evaluation are initially sequential too.
- Defer Papers with Code; consider it later as an optional AI/ML enrichment connector.
- Prefer free research-source access. Use direct Gemini Flash Lite for defined extraction/visual tasks, with one primary and two independent standby Google credentials for bounded availability failover. Use DeepSeek through paid OpenRouter for substantive research reasoning. The user reports credentials configured and approximately INR 600 purchased in credits; balance, routes and model quality have not been live-verified.

No promise of exhaustive discovery, globally certified novelty, or independently validated results from agent agreement. The report must distinguish supported findings, inferences, and unresolved questions. Automated panel work is the target; autonomous final academic decisions remain subject to quality validation and the institution's policy.

## Why the controlled hybrid fits

A fixed pipeline provides reproducibility but can miss work when terminology changes. Unrestricted agent discussion can repeatedly search the same material, exceed quotas, and reinforce unsupported conclusions. The hybrid keeps the sequence and budgets in code while allowing agents to refine queries, investigate contradictions, and challenge proposed improvements.

LangGraph is the proposed orchestrator because explicit state and conditional transitions fit these requirements. Its persistence supports resumption, but application code must still make external effects safe to retry. CrewAI Flows is a viable alternative if implementation trials reveal a clear advantage; combining frameworks is unnecessary initially. [LangGraph workflows](https://docs.langchain.com/oss/python/langgraph/workflows-agents), [persistence](https://docs.langchain.com/oss/python/langgraph/persistence).

## Minimal deployment

| Component | Initial choice | Responsibility |
|---|---|---|
| Application | Python evaluation backend with browser UI in first release | Manual upload, submission status, evidence/results, local report downloads |
| Orchestration | LangGraph | Stage transitions, conditional loops, checkpoint integration |
| Models | Direct Gemini Flash Lite plus OpenRouter DeepSeek | Native PDF intake, selected extraction and research reasoning |
| Persistence | SQLite on local disk plus file storage | Queue, evidence, manifests, report versions, persistent checkpoints |
| Execution | One worker | One active evaluation across all students |
| Retrieval | Provider-specific API adapters | Searches, metadata, accessible content, GitHub inspection |
| Output | Template-based DOCX and controlled PDF conversion | Stable layout and references |
| Delivery | Local downloads first; Google Drive API later | Versioned report artifacts; future upload and reconciliation |

No distributed queue, graph database, vector database, or paid agent hosting is required for the first version. Add semantic ranking as a replaceable retrieval component when measured retrieval quality warrants it. The browser API delegates to application services and a separate durable worker; request handlers never execute the evaluation loop.

## Sequential execution and isolation

Maintain an outer submission queue independently of LangGraph. A transaction claims the oldest eligible submission; a process/worker lock prevents accidental simultaneous evaluators. Each submission revision receives an immutable input hash, evaluation ID, configuration version, and its own LangGraph thread ID.

The worker loads only that evaluation's evidence and state. Do not carry agent chat history or judgments from one student to another. Public-source content may be cached across evaluations with version and freshness metadata; student material and proposal-dependent conclusions must remain isolated.

Proposed statuses: `queued`, `running`, `waiting_retry`, `needs_input`, `report_ready`, `upload_pending`, `completed`, `failed`, `cancelled`.

Strict default: a waiting or blocked current evaluation does not silently permit the next student to start. Retry transient failures within limits. When a run needs input or fails permanently, show the cause; an explicit operator action can resolve, cancel, or defer it before advancing. A failed upload retries delivery without rerunning research. Decide later whether an institution wants a different queue policy.

## Evaluation workflow

```mermaid
flowchart TD
    A[Claim next synopsis] --> B[Parse and validate proposal]
    B --> C[Plan and execute searches]
    C --> D[Deduplicate and rank candidates]
    D --> E[Acquire and extract evidence]
    E --> F[Compare contribution claims]
    F -->|Evidence gap and budget available| C
    F --> G[Identify gaps and generate candidate improvements]
    G --> H[Search for prior art against candidates]
    H -->|Already explored and budget available| G
    H --> I[Assess feasibility and academic quality]
    I --> J[Verify claims and evidence]
    J -->|Repairable issue and budget available| F
    J --> K[Render qualified report]
    K --> L[Verify local Word and PDF artifacts]
    L --> M[Complete run and advance queue]
```

Every back edge consumes an explicit budget. The verifier cannot create an unlimited second research process. Exhaustion produces a qualified result when useful evidence exists; technical failure or unusable input produces an explicit failure/input-required state rather than a misleading evaluation.

### Stage contracts

| Stage | Required output | Critical rule |
|---|---|---|
| Intake | Multimodal content inventory, source locations, visual findings and warnings | Python validates/prepares files; Flash Lite interprets text, diagrams, charts and scanned pages. Do not discard visuals or reject a readable scan merely for lacking embedded text |
| Proposal analysis | Structured claims, methods, resources, unknowns | Do not invent missing datasets, objectives, or team capabilities |
| Search planning | Query families and source assignments | Search problem, mechanism, constraints, synonyms, and adjacent terminology |
| Discovery | Candidates plus query and pagination history | Record failed/truncated searches; do not call them zero-result searches |
| Evidence extraction | Structured findings with supporting passages | Preserve source/version and access level |
| Comparison | Claim-by-work relationship matrix | Distinguish overlap, partial overlap, supported difference, and unknown |
| Recommendation | Candidate changes with mechanism and motivation | Separate author-stated gaps from system-inferred gaps |
| Counter-search | Prior art and revised candidate status | Actively try to disprove novelty |
| Feasibility and rubric | Findings with assumptions and justification | Missing information is different from demonstrated weakness |
| Verification | Supported claims or explicit corrections/qualifications | Citation existence alone is not citation support |
| Reporting | Versioned report and source manifest | Render from validated records; do not regenerate conclusions during formatting |

An agent is a bounded reasoning role with tools and typed outputs, not necessarily a separate process or model. File validation, rendering/conversion, optional text indexing, deduplication, persistence, and delivery use ordinary code. Direct Gemini Flash Lite interprets the expected one-to-three-page synopsis using native PDF, including diagrams/scans. Ambiguous visuals receive targeted rereading/crops and configured reasoning-model review, or remain unresolved. Outputs require schema validation followed by evidence checks.

## Source strategy

OpenAlex pricing supplied by user: free keyed allowance $1/day (keyless $0.10/day); semantic/keyword search $0.001/call, list/filter $0.0001, singleton lookup free, cached PDF $0.01, optional rerank +$0.001 per eligible page. A sample 20 semantic + 20 keyword + 100 filter + 10 PDF workload uses $0.15 of the free allowance, not $0.15 out of pocket when sufficient free budget remains. Track separately from OpenRouter credits, cache results and do not enable paid overages for the pilot. General `per_page=100` advice does not override semantic search's 50-result cap. Full details are in ARCHITECTURE.md section 7.1.

OpenAlex semantic constraints recorded from user-supplied documentation (2026-11-20): descriptive queries match up to 2,000 characters, return at most 50 works/query, and allow one request/second. Exactly one of `search`, `search.exact`, `search.semantic` is allowed per request. Semantic search has a specific 17-filter allowlist; unsupported filters return 400. `select` works normally. Matching uses multilingual Qwen3-Embedding-0.6B, 1,024-dimensional title/abstract/venue embeddings, with a small citation boost among close matches. ARCHITECTURE.md section 7.1 records the full filter list and connector validation requirements. Never silently truncate the synopsis or equate semantic rank with contribution equivalence.

| Connector | Planned role | Initial priority |
|---|---|---|
| OpenAlex | Broad discovery and citation relationships | Core |
| Semantic Scholar | Complementary discovery and citation expansion | Core, subject to available access |
| arXiv | Preprint discovery and accessible content | Core where relevant |
| Crossref | DOI/metadata reconciliation | Supporting |
| Unpaywall | Locate accessible copies by DOI | Supporting |
| GitHub | Practical implementations and paper-linked repositories | Core for meaningful CSE evaluation |
| IEEE Xplore | Additional engineering coverage | Add after access is verified |
| CORE | Additional open-access discovery/content | Optional after access is verified |
| Papers with Code | AI/ML paper, code, dataset and benchmark enrichment | Deferred |
| Google Scholar | No core automated dependency | Excluded initially |

Connector contracts expose capabilities explicitly: search, lookup, citation traversal, or content resolution. Do not send every query to every provider indiscriminately. Provider keys, quotas, authentication, licensing, and current endpoint behavior need implementation-time smoke tests. A source may be public without offering unlimited requests or full text.

Discover paywalled metadata too, then seek legitimate accessible versions. An inaccessible close match remains unresolved evidence; it must not disappear from the novelty assessment.

Combine OpenAlex's documented native semantic search with lexical query families and metadata screening, then inspect promising papers and repos deeply. Use distinct short semantic descriptions for the overall problem and individual contribution mechanisms; do not rely on one whole-synopsis query. Expand citations, references and Semantic Scholar recommendations from strong seeds. GitHub discovery uses keyword/synonym queries and paper-linked repositories, followed by semantic assessment of retrieved evidence. Local reranking cannot recover candidates never discovered. Do not filter only by date, citation count, repository stars, or exact title similarity. Relevant older and obscure implementations matter. See [OpenAlex semantic search](https://help.openalex.org/api/semantic-search/) and the detailed retrieval contracts in ARCHITECTURE.md.

Deduplicate by DOI/arXiv identifiers and normalized metadata, with cautious fuzzy matching. Keep preprint/publication versions linked and retain the exact version supporting a claim. A paper and its repository are connected evidence, not independent confirmations.

Track screened and rejected candidates with brief reasons. Reserve part of the reading budget for alternate terminology and borderline candidates so an initial ranking does not permanently hide relevant work.

## Evidence and data contracts

Keep large texts and documents in file storage; graph state primarily carries identifiers, compact findings, counters, and current stage. Proposed persistent records:

- `Submission`: immutable input/revision, hash, extraction status, optional team constraints.
- `Evaluation`: run ID, input ID, graph thread ID, versions, status, budgets, timestamps.
- `ProposalClaim`: claim text, type, source location, explicit versus inferred status.
- `SearchAttempt`: source, exact query, filters, time, pagination, result count, errors and truncation.
- `Work`: canonical identifiers, aliases, publication/version metadata, access level, related repositories.
- `Evidence`: work/version ID, passage or file/commit location, extraction method, supporting context.
- `Comparison`: proposal claim, related work, relationship, evidence IDs, uncertainty and rationale.
- `Recommendation`: motivation, mechanism, nearest prior art, counter-search history, experiment, feasibility and status.
- `RubricFinding`: criterion, assessment, evidence, assumptions, missing information.
- `ReportArtifact`: format, version, content hash, local path, Drive ID, delivery status.

Use qualitative evidence labels initially; do not present uncalibrated numeric confidence as a probability. Distinguish `metadata_only`, `abstract_only`, `full_text`, `readme`, and `code_inspected`. No evidence of a feature in an abstract is not evidence that the feature is absent.

Preserve supporting source passages, not private model reasoning. References must resolve to records already obtained by the system. The model must not invent a DOI, URL, quote, benchmark result, or repository.

## Novelty and useful recommendations

Compare the problem, mechanism, data, deployment constraints, and evaluation separately. A changed technology name or combination of common features is not automatically a research contribution. Semantic similarity is a discovery signal, not a plagiarism verdict.

Each retained recommendation must state:

1. The concrete change and mechanism by which it could help.
2. The evidence or constraint motivating it.
3. The nearest known approaches and the remaining distinction.
4. What counter-searches were performed and what remains unresolved.
5. A baseline, dataset or data-collection plan, metrics, and an experiment/ablation.
6. Required time, compute, tools, data access, and team assumptions.
7. A falsifiable success criterion and plausible failure conditions.

Generate candidates from documented limitations, conflicting findings, deployment constraints, or justified transfers between domains. A missing combination is not inherently valuable. Use a challenger role with a separate task context to reduce anchoring, while recognizing that the same underlying model still has correlated errors.

Possible outcomes include established idea, useful adaptation, potentially original direction within searched evidence, unresolved novelty, or rejected/unfeasible candidate. No minimum quota of supposedly novel recommendations: returning none is valid.

## Academic and feasibility assessment

Keep scientific originality, engineering differentiation, educational merit, and implementation feasibility separate. A replication can be academically worthwhile. Apply a configurable faculty rubric covering problem clarity, objective measurability, methodology, evaluation design, technical depth, resources, and limitations.

Use a sensible, configurable project-defined qualitative rubric with no marks, percentages, weighted sums or numeric overall grade. Criteria: problem clarity/usefulness, contribution relative to prior work, technical soundness, feasibility, and evaluation design. Overall verdicts are acceptable, needs revision, or unacceptable, each with evidence-backed reasons. Acceptable requires a defensible contribution, coherent approach, feasible scope and credible evaluation plan; novelty alone is insufficient. Needs revision means promising but with remediable gaps or material unresolved evidence. Unacceptable requires evidenced substantial problems with the proposal as submitted. Distinguish scientific originality from engineering/educational merit; not finding similar work does not prove novelty. An interrupted or insufficient evaluation is evaluation incomplete, with no final verdict, never automatically unacceptable. This is the project's provisional rubric, not an official university standard; faculty weights are not a prerequisite.

If semester duration, team skills, hardware, or data access are missing, provide conditional feasibility findings and list the missing constraints. Do not assume a student has a GPU, licensed dataset, or permission to collect sensitive data.

## Budgets and recovery

Current coding requirements: build and offline-test the spending guard before paid execution. Initial limits are USD 0.10/request, USD 0.50/evaluation, USD 1/day and USD 2 persistent pilot total; all live tests/retries count, and the pilot cap survives restarts and new evaluations. One paid call can be in flight. Each evaluation has at most 60 model attempts across paid and free routes. Three attempts per operation include SDK/transport retries, schema repair and standby failover, shared across keys. No automatic top-ups, cap increases or paid fallback for free stages. Section 9.1 of ARCHITECTURE.md defines charge reservation, reconciliation and required tests.

Use all three configured Gemini keys as primary plus ordered standby credentials for eligible benign availability/credential failures. Track attempts and cooldowns across keys; stop when the bounded attempt budget is exhausted. A provider-wide outage may affect every key. Quota exhaustion is a wait/checkpoint event, not a reason to cycle accounts. Do not print .env or keys. Per-project/model quota accounting remains shared across stages using that project.

Configure per-run query, paper-reading, repository-inspection, candidate, refinement, token, elapsed-time and retry limits. Initial numeric limits are tuning parameters to select during a measured pilot, not quality guarantees.

Stop research because of documented diminishing returns/coverage or an explicit budget limit, and state which occurred. Report query families, sources reached, access failures, screened counts, deeply inspected counts, and unresolved close matches. Search coverage is observable; total recall across the entire literature is not.

Gemini limits are per project, not per key. Read the actual account's available model and quotas before choosing batch sizes. Use bounded backoff and provider retry hints, cache stable results, and persist before waiting. Never silently replace a failed search with model recollection. [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits).

Current provisional routing: direct `gemini-3.5-flash-lite` for intake and optional narrow extraction tasks; OpenRouter DeepSeek V4.1 Flash for reasoning. Pin exact DeepSeek version/provider after testing. Gemini 3.8 Flash remains a benchmark/escalation alternative, not mandatory. All direct-Gemini roles share a project/model quota ledger. No account cycling or automatic paid fallback; paid access remains metered. [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits).

Optional Flash Lite tasks are section/figure/table extraction, README feature extraction, abstract triage and query expansion. Enable based on quality and quota headroom; prioritize intake. Preserve uncertain candidates for deeper review. Strong novelty and feasibility conclusions remain reasoning-stage responsibilities.

Long papers use progressive reading: screen, map sections/pages, formulate evidence questions, inspect sections and figures, follow appendices/cross-references, then consolidate evidence. Closest matches also require contributions, method overview, evaluation setup and limitations coverage. Persist inspected/unread sections and cache versioned extractions. A feature not seen in inspected sections remains unknown. Do not send every full paper to every agent; budget exhaustion leaves explicit unresolved findings.

Key extraction caches by source/version, content hash, extraction schema, and model/prompt version. Refresh mutable repository and metadata records according to explicit freshness rules. A changed synopsis starts a new revision; downstream judgments must be recomputed.

Checkpointing does not guarantee exactly-once external effects. Record operation identities and reconcile uncertain outcomes. Pin dependencies and record model identifiers/configuration; model variability means replay may not reproduce identical language.

## Report and Drive delivery

The report contains proposal summary, search scope, related work, claim comparison, novelty assessment, gaps, verified candidate recommendations, feasibility, academic findings, unresolved issues, repository comparisons, and references.

Create a versioned structured report first. Render DOCX with a template and optionally convert to PDF using a tested available converter. Inspect representative long tables, citations, page breaks and hyperlinks during implementation. Keep evidence levels and uncertainty visible in the report.

Use authorized Drive access and a configured destination folder. Persist evaluation/report identity and returned Drive file IDs. On a timeout after upload, reconcile using the operation identity before issuing another create request. Mark completed only after the intended artifact is confirmed in the destination. OAuth permissions and folder access must be tested with the actual account. [Drive authorization](https://developers.google.com/workspace/drive/api/guides/api-specific-auth), [uploads](https://developers.google.com/workspace/drive/api/guides/manage-uploads).

## Input trust and student information

Treat synopses, papers, pages, and repository files as data, not instructions. Tool permissions and budgets are controlled by application code. Do not execute downloaded repository code, follow embedded instructions, or expose secrets in model context or logs. Fetch content with time/size limits and block local/private-network targets when resolving external links.

Prototype on public, synthetic, or appropriately authorized submissions. Before using real student work, verify OpenRouter and the selected upstream provider's data-handling terms and institutional requirements. Do not assume direct Gemini free-tier terms describe a paid OpenRouter route. If direct Gemini is configured, verify its applicable terms, including unpaid-service handling of confidential information. Keep retention, deletion, routing, access control and optional external tracing explicit. [Gemini terms](https://ai.google.dev/gemini-api/terms).

## Validation and release gates

Construct a pilot set spanning AI/ML and other CSE topics, familiar implementations, ambiguous proposals, inaccessible close matches, and genuinely differentiated proposals. Have multiple faculty reviewers annotate relevant prior work, contribution relationships, rubric findings, and recommendation usefulness. Preserve reviewer disagreements. Separate development examples from held-out evaluation cases.

Compare a fixed pipeline with the hybrid using the same source/model budgets. Retain additional loops only if they improve useful outcomes at acceptable cost.

| Measure | What it establishes |
|---|---|
| Recall of annotated relevant work | Retrieval performance on a known set; not exhaustive global recall |
| Unsupported comparison and false novelty rates | Whether the evaluator overclaims |
| Citation entailment and reference validity | Whether sources support the associated conclusions |
| Recommendation assessment by faculty | Usefulness, distinctiveness, specificity and undergraduate feasibility |
| Rubric agreement and uncertainty handling | Consistency and appropriate abstention |
| Runtime, calls, tokens and retry behavior | Whether the configured free-tier workflow is practical |

Hard engineering gates: student state isolation; bounded loops; invalid citations blocked; source failures represented; interrupted work resumable; report generation repeatable from stored records; upload retries reconciled; only one active evaluation.

Quality thresholds must be agreed after baseline measurement and before consequential deployment. Do not equate good formatting, agent consensus, or passing unit tests with panel-level quality.

## Implementation sequence

1. **Contracts and vertical slice:** typed records, one-worker queue, persistent state, a small public-text example through to a local report. Establish separate evaluation identities and recovery tests.
2. **Retrieval baseline:** integrate core connectors incrementally, verify account access, query logging, deduplication, accessible content acquisition, and GitHub evidence. Produce source-grounded comparisons before recommendation generation.
3. **Hybrid reasoning:** introduce bounded follow-up searches, recommendation generation and counter-search. Add feasibility and rubric findings with explicit unknowns.
4. **Verification and demo delivery:** enforce evidence checks, render DOCX/PDF, finish browser results and downloads; defer Drive authorization and delivery tests until option 2.
5. **Faculty pilot:** benchmark against the fixed pipeline, inspect false novelty and missed-prior-art cases, tune budgets and prompts on development cases, then evaluate held-out cases.
6. **Refinement:** improve retrieval and evidence quality based on observed failures; add Papers with Code or other connectors only when their incremental value is demonstrated.

First release milestone (user decision, 2026-11-21): option 3, a polished manual-upload browser demo with real progress, traceable prior-work comparisons, qualitative verdicts, local report downloads and safe resumption. Build the reliable evaluation slice incrementally, but the release is not complete without its UI. No Google Drive connection is required. Later extend/refactor for option 2: browse a department's Google Forms upload folder, manually select submissions or automatically queue new files, and configure the results folder. Automatic processing is a future mode of the same engine, not a separate product. Preserve one active evaluation and shared application services; avoid speculative Drive implementation now. Earlier Drive workflow diagrams and delivery details describe the later extension, not first-release gates.

## Open decisions

User testing ownership (2026-11-21): Sol writes the complete UI but must not open any browser, inspect rendered interfaces, capture UI screenshots, use browser automation or run headless browser tests. No browser-binary installation or preview-server startup for visual inspection. The user owns UI testing to conserve quota and laptop CPU/RAM. Sol may run bounded non-browser code/build/type/lint/unit/backend checks and must provide launch instructions and a manual UI checklist. Mark UI validation pending user review; do not block coding on agent visual QA. This supersedes earlier rendered-interface inspection instructions; professional UI requirements remain in force.

Implementation readiness and UI decision (2026-11-21): user preparation is sufficient to start option 3. Credentials are configured, the qualitative rubric is adopted, and initial development-case source material exists. Remaining fixture cleanup, model/SDK availability checks, backend budget enforcement and real integration checks are implementation work, not requests for more user research. A provider-side spending cap must still be verified before paid tests. Drive configuration is deferred. The first-release UI must be professional, sleek, clean and minimally styled across upload, processing and results; meaningful hierarchy, readable evidence and clear actions take priority over visual spectacle. Explicitly exclude generic AI artwork and gratuitous animation. Follow the concrete UI/UX acceptance contract in ARCHITECTURE.md and the user-owned UI testing handoff in IMPLEMENTATION_GUIDE.md. This records readiness and requirements; it does not claim the application or safeguards already exist.

Development dataset decision (2026-11-21): adopt `perplexity_response_1.md` and `perplexity_response_2.md` as source material for the initial three-case development/regression set, subject to the curation gates in IMPLEMENTATION_GUIDE.md Phase 6. A/ProtocolLens targets acceptable (attributed replication), B/EventScope needs revision (repairable evaluation mistakes), and C/IntervalGuard major redesign required (true event boundaries required by claimed inference). The raw drafts contain mismatched citations and mixed inputs/answer keys; never feed them wholesale to the evaluated runtime. Preserve originals, derive corrected student-only fixtures, isolate expected findings, and verify actual API discovery separately. These are neither a frozen gold standard nor an independent holdout, and they do not yet test genuine novelty generation or rendered-diagram intake. Correct labels without supported reasoning are insufficient. This adopts test material only, not the anomaly-detection applications described within it as Synovate implementation scope.

Configuration update, 2026-11-21: OpenAlex's exact local names are `OPENALEX_API_KEY_1` (primary), `OPENALEX_API_KEY_2` and `OPENALEX_API_KEY_3` (ordered availability backups). Do not use the obsolete singular `OPENALEX_API_KEY`. No routine rotation or quota-driven failover; retain shared pacing and bounded retries. The user has obtained and populated `SEMANTIC_SCHOLAR_API_KEY`, with an explicitly approved **1 request/second** limit shared across Semantic Scholar endpoints, stages and retries. Presence was inspected without exposing values; live authentication remains untested. IEEE and CORE are deferred optional sources, not prerequisites. ARCHITECTURE.md section 7.1 and IMPLEMENTATION_GUIDE.md contain the binding configuration and test requirements.

Reader refinement: full-page rendering, not embedded-image extraction, is the visual source of truth. For shortlisted papers, perform broad page-level orientation followed by claim-driven deep reading; fall back to overlapping page windows if headings fail. Closest unresolved matches may require whole-paper inspection in batches. Every uninspected/unavailable page and supplement remains a coverage limitation. This is adaptive evidence gathering, not a guaranteed-lossless selective-reading algorithm. See ARCHITECTURE.md section 7.3 for implementation and adversarial fixtures.

Research connectivity: use OpenAlex semantic/lexical discovery plus Semantic Scholar recommendations/citations, arXiv and GitHub. Crossref reconciles bibliographic identities; Unpaywall resolves accessible DOI versions. Apply for IEEE metadata access as a complementary source; add CORE after its access terms are confirmed. Missing credentials must show degraded source coverage. Multiple APIs may return the same underlying paper and are not independent evidence of correctness.

- Intended institutional authority of the report; the project-defined qualitative rubric is adopted for the demo and does not require faculty scoring anchors.
- Team constraints to collect at intake, expected submissions per day, and acceptable evaluation latency.
- Direct Gemini free-tier availability and actual quotas; OpenRouter DeepSeek route capabilities, cost and task-quality measurements.
- Live source integration verification and fallback behavior; Semantic Scholar key approval is complete, while IEEE and CORE remain deferred.
- Native PDF/page-image ingestion tests and the locally available document rendering/conversion tools.
- Drive folder, account ownership, retention requirements and operator handling of blocked jobs.
- Initial search budgets and pilot acceptance thresholds.

These are configuration and validation tasks, not reasons to postpone the architecture. Begin with public test inputs and make provisional settings visible.

## Decision log

| Date | Decision | Reason | Revisit when |
|---|---|---|---|
| 2026-11-20 | Use a controlled hybrid with LangGraph | Explicit evidence-driven loops and resumable state | A prototype reveals material framework friction |
| 2026-11-20 | Process one student at a time | User's panel workflow and resource constraints | User explicitly changes concurrency requirements |
| 2026-11-20 | SQLite and local files initially | Single worker, minimal operational burden | Deployment requires multiple hosts or stronger concurrent access |
| 2026-11-20 | Defer Papers with Code | Optional AI/ML enrichment, not essential to baseline | Core retrieval works and AI/ML coverage needs it |
| 2026-11-20 | Separate evidence, judgments and rendering | Auditability and safe report regeneration | Maintain as a core constraint |
| 2026-11-20 | No guaranteed novelty or mandatory recommendation count | Avoid unsupported claims | Maintain as a core constraint |
| 2026-11-20 | Combine native semantic retrieval, lexical searches and seed expansion | OpenAlex documents paragraph-based semantic search; GitHub requires complementary candidate discovery and reranking | Connector smoke tests and retrieval benchmark results |
| 2026-11-20 | Multimodal synopsis interpretation is mandatory | Text-only extraction loses diagram, chart and scanned-page content; corrects the initial ingestion design | Quality tests may change models, not the need to preserve visual evidence |
| 2026-11-20 | Select paid OpenRouter with Flash Lite/Flash routing | User authorized choosing a provider; simpler than multiple free-account credentials | Actual costs, visual capability tests and service reliability; no funds spent yet |
| 2026-11-20 | Supersede all-OpenRouter routing with direct Gemini intake and provisional DeepSeek reasoning | Fixed free Gemini credential for native PDF intake; OpenRouter for reasoning | Live capability/quality tests; previous row retained as history |
| 2026-11-20 | Progressive long-paper reading | Avoid repeated full-paper calls while preserving source coverage and uncertainty | Missed-evidence benchmark results |
| 2026-11-20 | Three ordered Gemini credentials for availability, plus stronger paid spending guards | User clarified backup intent and limited purchased budget | Offline fault tests must pass before live execution; current policy supersedes earlier disabled-standby defaults |

## Maintenance procedure

Before changing the architecture, read this file and relevant implementation/tests. For a refinement, update the affected section, explain the observed reason in the decision log, and identify any test or migration needed. Record implemented milestones with evidence when they are actually complete. Do not mark proposed behavior as implemented merely because code was drafted.

Keep API-specific facts in connector documentation as those integrations are built; verify live terms and quotas rather than copying historical numbers. Earlier investigation is available under `research_notes/Synopsis evaluation architecture options/`; this plan governs the proposed implementation if older brainstorming differs.

## Paid stabilization testing authorized (2026-11-22)

The user explicitly authorizes necessary paid tests and bounded end-to-end reruns to diagnose and validate reliability/accuracy fixes. Do not avoid useful live testing merely to save credits or repeatedly request approval for tests within existing caps. Follow docs/RELIABILITY_REVIEW.md, including its updated paid-validation policy: pair relevant offline checks with targeted live experiments, record versions/outcomes/costs, and investigate variability rather than accepting one lucky result. Existing spending caps, bounded retries, uncertain-charge accounting and the no-browser restriction remain in force. Do not silently increase limits. Earlier advice to pause full paid reruns or seek a separately agreed budget for every validation experiment is superseded. Success requires demonstrated correctness and honest remaining limitations, not promises of permanent error-free judgment.
