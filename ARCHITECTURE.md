# Synovate architecture and design

> **Current contract ? 24 November 2026:** Workflow 3 is defined in [docs/PROTOTYPE_ARCHITECTURE.md](docs/PROTOTYPE_ARCHITECTURE.md). It supersedes the historical spending/token caps, strict waiting-queue blocking, fixed-window reader and repeated-rubric design below. Earlier design and decision history is retained for provenance.

Version: 0.4
Updated: 2026-11-20, Asia/Calcutta  
Status: Design specification with a local implementation baseline. See [implementation status](IMPLEMENTATION_STATUS.md) for verified behavior and open acceptance gates.

This specification translates [TECHNICAL_PLAN.md](TECHNICAL_PLAN.md) into implementable contracts. Read [IMPLEMENTATION_GUIDE.md](IMPLEMENTATION_GUIDE.md) for the development sequence and acceptance gates. The technical plan governs scope; this file governs component behavior. Resolve contradictions explicitly rather than silently choosing one document. Implementation examples below describe intended contracts, not verified third-party SDK signatures.

## 1. System boundary and invariants

Synovate runs a reusable set of specialist reasoning stages against one undergraduate synopsis at a time. The outer queue processes students sequentially. The inner LangGraph workflow mixes deterministic operations with structured calls through direct Gemini and OpenRouter adapters. The model never controls queue ownership, credentials, filesystem paths, or unlimited tool execution.

The first release is option 3 (user decision, 2026-11-21): a local, single-host application with a polished browser interface, Python backend and one durable evaluation worker. Manual upload, real progress, in-browser evidence/results and local DOCX/PDF downloads are required. Drive connection is deferred, not a first-release dependency. CLI utilities may support development and operations. Later option 2 adds Drive source-folder browsing, manual selection or automatic queueing, and configurable results folders using the same application services. Existing Drive diagrams/contracts below apply only to that future extension.

Core invariants:

1. At most one evaluation owns the queue slot, including when it is waiting, blocked, or delivering artifacts.
2. Every student-dependent record belongs to exactly one evaluation or immutable submission revision.
3. An external factual assertion in the report has supporting evidence or is explicitly marked unresolved/inferred. Model recollection is not a source.
4. A paper's absence from results is not proof of novelty. Missing full text is not proof that a feature is absent.
5. Every model/search/retry loop has a persisted, enforceable limit.
6. Replaying a completed stage reuses its committed output rather than appending duplicate records.
7. Rendering and delivery do not rerun research or generate new substantive judgments.
8. A run is complete only when its configured outputs and destination requirements have been verified.
9. A paper, preprint, and linked implementation are related records, not automatically independent corroboration.
10. No fetched code executes; retrieved instructions cannot alter the workflow.

## 2. Components and dependency direction

```mermaid
flowchart TB
    CLI[CLI and future API] --> APP[Submission and operator services]
    APP --> DB[(Application SQLite database)]
    WORKER[Single worker and queue slot] --> GRAPH[LangGraph workflow]
    GRAPH --> DOMAIN[Domain services and validators]
    DOMAIN --> PORTS[Typed ports]
    PORTS --> SOURCES[Research connector adapters]
    PORTS --> MODEL[Direct Gemini and OpenRouter adapters]
    PORTS --> FILES[Content and artifact storage]
    PORTS --> OUTPUT[DOCX and PDF renderers]
    PORTS --> DRIVE[Drive delivery adapter]
    DOMAIN --> DB
    GRAPH --> CP[(LangGraph checkpoint database)]
```

Domain schemas, comparison rules, and budget policies must not import LangGraph, Gemini, Drive, or CLI libraries. Adapters implement domain ports. The graph calls application services; it is not the only place where business rules live. This permits deterministic testing and replacement of a source or model without rewriting evaluation logic.

Proposed repository layout:

```text
pyproject.toml
uv.lock
.env.example
.gitignore
config/
  defaults.yaml
  rubric.yaml
src/synovate/
  cli.py
  config.py
  bootstrap.py
  domain/
    schemas.py
    enums.py
    errors.py
    ports.py
    policies.py
  application/
    submissions.py
    queue.py
    evaluations.py
    recovery.py
    budgets.py
    operations.py
  workflow/
    state.py
    graph.py
    routing.py
    nodes/
  research/
    query_planning.py
    normalization.py
    deduplication.py
    ranking.py
    coverage.py
    evidence.py
    comparison.py
    recommendations.py
    verification.py
  adapters/
    sources/{openalex,semantic_scholar,arxiv,crossref,unpaywall,github}.py
    models/{openrouter,gemini,fake}.py
    parsing/{text,pdf,docx,rendering}.py
    storage/{database,repositories,files,checkpoints}.py
    delivery/{drive,local}.py
  reporting/
    assembly.py
    docx_renderer.py
    pdf_converter.py
    templates/
  prompts/
    proposal.v1.txt
    search_plan.v1.txt
    evidence.v1.txt
    compare.v1.txt
    recommend.v1.txt
    challenge.v1.txt
    rubric.v1.txt
    verify.v1.txt
migrations/
tests/{unit,integration,acceptance,fixtures}/
benchmarks/{cases,annotations}/
docs/connectors/
```

This is a target organization; do not fill it with empty abstractions up front. Add modules when their milestone requires them.

## 3. Runtime and dependencies

Use a supported Python version, provisionally 3.12, and lock a compatible dependency set at implementation time. Proposed libraries: LangGraph and its persistent SQLite checkpointer, Pydantic for schemas, SQLAlchemy with migrations for application persistence, HTTPX for HTTP, the Google GenAI SDK, Typer for CLI, python-docx for DOCX input/output, pypdf for text PDFs, and Google Drive/OAuth client libraries. Validate current APIs and licenses before locking versions.

PDF conversion uses a configured LibreOffice executable with an isolated temporary profile and timeout. No Office automation requirement. If conversion is unavailable and PDF was requested, report a recoverable configuration error rather than silently omit the PDF. Scanned PDFs are supported through multimodal document interpretation; absence of embedded text is not an input failure. A separate OCR engine is optional, not a substitute for understanding diagram structure.

### 3.1 Multimodal synopsis intake

Python validates MIME, size, page counts and hashes, prepares provider-compatible payloads, and maintains source locators. Flash Lite interprets the actual visual document and produces the structured content inventory. Text extraction is a supplemental index and verification aid, never the only input for a visual synopsis.

- PDF: use confirmed native PDF input, or render all pages to images and send them in bounded, ordered batches.
- DOCX: preserve the original and render it to PDF/page images for layout and embedded-diagram interpretation. Native Office input may be used only after the selected route passes capability tests. Text-only python-docx extraction is insufficient.
- Text: pass the text directly with stable paragraph/line locators; do not invent absent figures.
- Scanned document: send readable page images/native PDF. Flag unreadable regions and escalate crop/resolution/model where justified; request replacement only when the content is actually unusable.

Maintain a page manifest with original page index, rendered hash, processing batch and status. No silently truncated pages. For larger inputs, process batches with compact cross-page context, then reconcile global claims; charge all requests against budgets. Do not reduce visual resolution until small labels become unreadable just to fit a token target.

The output contains prose sections, tables, equations where legible, figure descriptions, and diagram structure: nodes, labelled edges, directions, stages and constraints. Distinguish visibly stated components from model-inferred behavior. Record contradictions between text and diagrams instead of choosing one silently. Unknown arrow directions or unreadable labels remain unknown.

Visual evidence has `kind=visual_observation`, source document/page ID, optional normalized bounding box, image/content hash, observed labels, description and uncertainty. Preserve the source page for inspection. OCR transcription is labelled as transcription; it is not an exact verified quote unless checked. Text evidence continues to use exact passage matching. The verifier checks that visual locators resolve and reviews source images for material conclusions; it must not reject all visual evidence merely because no matching text string exists.

Escalate ambiguous figures or critical diagram-dependent claims to the configured reasoning/visual-review model with the original image/crop, not only Lite's summary. Do not assert a chart value, component or arrow that is not legible. Include fixtures with a claim expressed only in a diagram and a disagreement between diagram and prose.

### 3.2 Selected provider and model routing

Use two adapters behind the same model port: direct Gemini for native PDF synopsis intake, and OpenRouter for reasoning stages. Implement and test each independently. Load one fixed Gemini credential from `GEMINI_API_KEY` and one OpenRouter credential from `OPENROUTER_API_KEY`. Do not put credentials in graph state or assign new accounts to each role.

Provisional baseline: direct `gemini-3.5-flash-lite` for synopsis intake, and OpenRouter DeepSeek V4.1 Flash for query planning, comparisons, feasibility, candidate generation, challenge adjudication and critical review. Proposed explicit snapshot: `deepseek/deepseek-v4.1-flash-1017`; confirm current route capabilities before use. Keep roles configurable; record actual model/provider IDs in operation and cache identities. Gemini 3.8 Flash remains a benchmark/escalation candidate, not a required dependency. Task-quality parity is unverified.

Optional direct-Flash-Lite roles: concise section evidence extraction, selected figure/table interpretation, README feature extraction, abstract triage and query synonym generation. Enable after measuring quality and quota headroom; prioritize intake and targeted visual clarification. Triage must preserve uncertain/borderline candidates for reasoning review. Lite is not the sole authority for novelty, subtle methodological differences, feasibility verdicts or final support verification. Avoid extra polishing calls when templates suffice.

Each model task specifies role route, required modalities, schema, budget and evidence references. Default quota fallback is `wait`: checkpoint and retain queue ownership. Paid fallback requires an explicitly enabled compatible route and available spending budget. All roles sharing the direct Gemini project/model use one quota ledger. The user-reported 15 RPM/500 RPD are setup values to verify, not universal constants; also obtain TPM. Stage assignment does not create separate quotas.

Credential failover is separate from model/provider fallback. The user has configured three independent Google AI Studio credentials: one primary and two ordered standbys, not interleaved per-stage accounts. Support all three. Associate each with nonsecret project identity and its own applicable quota ledger; all stages using a given project/model share that ledger. Enable bounded availability failover as the default policy, unless explicitly disabled in configuration. After a transient service error or credential-specific invalid/revoked-key failure, try an eligible standby within the same three-attempt operation limit; never multiply retries by the number of keys. A local connection/DNS failure should not trigger pointless key switching. Persist attempted credentials and cooldowns; avoid repeatedly selecting a failed primary. A provider-wide outage may affect all three, so stop and checkpoint after the bound. Do not switch accounts to bypass quota exhaustion, billing/permission restrictions, policy denial or model refusal. Classify ambiguous errors conservatively. Keep secrets out of logs; identify credentials only by labels. Automatic failover remains unimplemented until its acceptance tests pass.

Before real evaluation, test native PDF and structured output through direct Gemini, and structured output plus image evidence through the selected OpenRouter DeepSeek route. Native PDF is the baseline for the expected one-to-three-page synopsis. Python may extract positioned text/render images for validation and crops, but never silently substitute text-only processing. DeepSeek visual calls use supported page images/crops rather than assuming native PDF support. Constrain configured fallback to compatible modalities/parameters and record route changes.

OpenRouter credits pay for metered requests; they do not guarantee unlimited throughput. Enforce section 9.1's request/evaluation/daily/pilot caps and an independently configured account/key limit. Reserve estimated cost and reconcile charged usage. Unknown charges require a conservative bound or pause. Preserve checkpoints; no automatic purchases or quota-driven Google-account cycling. Ordered availability failover follows section 3.2.

References: [Gemini document understanding](https://ai.google.dev/gemini-api/docs/document-processing), [OpenRouter PDF handling](https://openrouter.ai/docs/guides/overview/multimodal/pdfs), [OpenRouter limits](https://openrouter.ai/docs/api-reference/limits). Capability descriptions are not a substitute for testing the selected route.

Persist application data and checkpoints in separate local SQLite files. Enable foreign keys, a busy timeout, and WAL where supported. Do not put these databases on a network share or sync folder. Application code must not edit LangGraph's internal checkpoint tables. Keep all network activity outside long-lived database transactions.

## 4. Storage and record ownership

Use UUID identifiers, UTC timestamps in storage, and explicit Asia/Calcutta display formatting when appropriate. User-visible filenames contain sanitized titles and short run IDs, never untrusted directory components.

```text
data/
  app.sqlite
  checkpoints.sqlite
  worker.lock
  submissions/<submission_revision_id>/input.<ext>
  evaluations/<evaluation_id>/
    config.json
    extraction.json
    report/v1/report.json
    report/v1/report.docx
    report/v1/report.pdf
    manifest.json
  public_cache/<content_hash>/...
```

Paths are generated by storage services. Write to a temporary sibling, flush/close, then atomically replace the final path. Hash bytes and record length. A database reference to a missing or corrupt file triggers recovery; it is never silently accepted.

### 4.1 Application tables

| Table | Required fields and constraints |
|---|---|
| `submission_revisions` | ID, logical submission ID, revision number, input hash/path/MIME, created time, constraints JSON; immutable input; unique logical ID + revision |
| `evaluations` | ID, revision ID, unique graph thread ID, status, current stage, input/config/schema/graph versions, timestamps, retry time, error code, destination mode, output formats, disposition |
| `queue_slot` | Singleton row ID=1, nullable evaluation ID; durable ownership independent of worker process |
| `operator_requests` | Evaluation ID, request ID, action, reason, state, created/applied times; unique request ID; worker applies at safe boundaries |
| `work_items` | Evaluation ID, sequence, task kind, payload hash, state, result reference; unique evaluation + task identity |
| `operations` | Evaluation ID, stage, logical operation key, input hash, status, attempt number, output references, error; unique evaluation + operation key |
| `budget_events` | Evaluation ID, operation ID, reservation/settlement type, resource, quantity, timestamp; deduplicated event key |
| `search_attempts` | Evaluation ID, provider, query/filter hash, purpose, contribution/candidate ID, page cursor, timestamp, counts, status, error, truncation flag, response reference |
| `works` | Global public identity, kind, canonical title, DOI/arXiv/repository identifiers; metadata only |
| `work_versions` | Work ID, version identifiers, retrieved time, content hash, origin URL, content/access metadata |
| `evaluation_works` | Evaluation ID, work/version ID, retrieval provenance, relevance, screening decision, rejection reason |
| `proposal_claims` | Evaluation ID, claim ID, type, text, synopsis locator, explicit/inferred flag |
| `evidence` | Evaluation ID, evidence ID, work/version ID or synopsis ID, discriminated evidence kind, claim type, extraction version; text records carry exact passage/offsets, visual records carry page/image hash, observation and optional region; all carry resolvable locators |
| `comparisons` | Evaluation ID, claim ID, work ID, revision, relationship, rationale, evidence IDs, uncertainty; unique claim + work + revision within run |
| `recommendations` | Evaluation ID, ID, revision, candidate mechanism, basis, nearest prior art, experiment, feasibility, novelty status, counter-search state |
| `rubric_findings` | Evaluation ID, criterion ID, rubric version, assessment, evidence and assumption references |
| `report_assertions` | Evaluation ID, report revision, assertion ID/type/text, support and contradiction IDs, verification state and qualification |
| `report_artifacts` | Evaluation ID, report version, format, hash/path, delivery operation ID, remote ID/status; unique evaluation + report version + format |
| `audit_events` | Evaluation ID when relevant, event code, sanitized details, timestamp |

Use JSON columns for validated nested objects, not arbitrary unvalidated model responses. Evidence and all proposal-dependent judgments are evaluation-owned even when the underlying document is publicly cached. Composite foreign keys or repository-level ownership checks must prevent references to another evaluation's evidence. Add indexes for queue status/order, operation key, source identities, evaluation ownership, and artifact identity.

### 4.2 Typed domain contracts

All model-returned objects use strict Pydantic models, reject unknown fields where practical, constrain list/string lengths, and carry a schema version. IDs are assigned or validated by application code.

```python
# Illustrative domain contracts; expand into strict Pydantic definitions.
ProposalClaim = {
    "id": str, "kind": str, "text": str,
    "synopsis_locator": dict, "origin": "explicit | inferred"
}
Comparison = {
    "claim_id": str, "work_id": str,
    "relationship": "overlap | partial_overlap | supported_difference | unknown",
    "supporting_evidence_ids": list[str],
    "contradicting_evidence_ids": list[str],
    "rationale": str, "unknowns": list[str]
}
```

Keep separate enums for access level (`metadata_only`, `abstract_only`, `full_text`, `readme`, `code_inspected`), novelty judgment, and factual support. Do not use one confidence score to conflate access, relevance, novelty and reliability.

`Recommendation` requires: proposed change, mechanism, motivating evidence/assumption IDs, nearest-work IDs, remaining distinction, query IDs from counter-search, baseline, data plan, metrics, experiment, required resources, success/failure criteria, and status. Status values: `established`, `adaptation`, `potentially_original`, `unresolved`, `rejected`. A candidate with no feasible experiment is not eligible as an actionable research recommendation.

## 5. Queue lifecycle and operator actions

The worker holds an OS-backed exclusive file lock for its lifetime. Database queue ownership persists across worker crashes. Do not infer that an evaluation is abandoned merely because its timestamp is old.

On startup, acquire the process lock, read `queue_slot`, and recover that run if present. If no owner exists, use a short `BEGIN IMMEDIATE` transaction to claim the oldest queued run and set its status to running. A second worker must exit with a clear message. All operator mutations that affect execution must acquire the same lock or be recorded as requests processed by the worker at a safe boundary.

Prefer persisted `operator_requests` while a worker is active. Check requests between bounded operations and during retry waits. When no worker is active, an operator service can obtain the process lock and apply the same transition logic directly. Request application is idempotent. A cancellation cannot retract an already-issued external call; settle its recorded outcome before releasing ownership.

| Current status | Event | Next status and queue behavior |
|---|---|---|
| queued | Worker claims | running; owns slot |
| running | Provider retryable failure | waiting_retry; retain slot and retry time |
| waiting_retry | Due and retry budget available | running; same thread and operation |
| running | Essential input missing | needs_input; retain slot |
| running | Unrecoverable failure | failed; retain slot until explicit disposition |
| running | Validated artifacts rendered | report_ready; retain slot |
| report_ready | Drive destination | upload_pending; retain slot |
| upload_pending | All requested remote artifacts verified | completed; release slot |
| report_ready | Explicit local-only destination | completed; release slot with local delivery recorded |
| active/blocked | Operator cancellation | cancelled; release after in-flight call settles |
| failed/needs_input/waiting_retry | Operator defers | status retained, disposition=deferred; release slot |

Deferral is an explicit exception to the sequential queue, not a silent automatic skip. `requeue` clears deferral and appends the run to the queue; resumption reuses completed operations. Store queue ordering independently from creation time so requeue works predictably.

Correcting a synopsis or changing substantive constraints creates a new immutable revision/evaluation, superseding the old one by explicit action. A configuration fix such as restored credentials can resume the same run. Do not mutate evidence-producing inputs under an existing run ID.

## 6. LangGraph state and execution contracts

Graph state contains identifiers and control values, not full documents or cumulative agent conversations:

```python
class EvaluationState(TypedDict):
    evaluation_id: str
    input_revision_id: str
    schema_version: str
    stage: str
    proposal_ref: str | None
    work_queue_ref: str | None
    comparison_revision: int
    recommendation_revision: int
    research_round: int
    candidate_round: int
    verification_round: int
    coverage_ref: str | None
    report_ref: str | None
    outcome: str | None
```

Application tables are authoritative for evidence, budgets, operation results and queue status; checkpoints are authoritative for graph continuation. Pass dependencies through a runtime/context object; never serialize clients or secret values into checkpoints. Each evaluation uses its own unique `thread_id`. Persist with a real checkpointer, not an in-memory saver.

### 6.1 Nodes and routes

| Node | Inputs | Persisted output | Next route |
|---|---|---|---|
| `validate_input` | Input revision | Validated source, page manifest, visual payload references | Interpret or needs_input for unusable input |
| `interpret_synopsis` | Native document/page images and optional text index | Multimodal content inventory, visual evidence, locators, warnings | Analyze or targeted visual reread |
| `analyze_proposal` | Multimodal content inventory and source references | Proposal claims, constraints, unknowns | Plan search |
| `plan_search` | Claims, coverage, prior terminology | Bounded query work items | Discover |
| `discover` | Next query/page work item | Search attempt, candidate records | Continue discovery or screen |
| `screen` | Candidates and proposal | Ranking and inclusion reasons | Acquire evidence |
| `acquire_evidence` | Next selected work | Versioned content and extracted findings | Continue or compare |
| `compare` | Claims and evidence | Comparison revision and gaps | Research route |
| `research_route` | Coverage, gaps, counters | Stop/continue decision | Plan search or generate |
| `generate_candidates` | Verified comparisons and constraints | Candidate recommendations | Counter-search |
| `counter_search` | Candidate mechanisms | Queries, evidence, novelty status | Refine or assess |
| `assess` | Proposal, comparisons, candidates | Feasibility and rubric findings | Verify |
| `verify` | All report-bound assertions | Verification decisions | Targeted repair or assemble |
| `assemble_report` | Accepted records | Immutable report JSON | Render |
| `render` | Report JSON and template | Artifacts and hashes | Deliver |
| `deliver` | Artifact manifest and destination | Verified delivery records | Complete |

Use one bounded unit of work per discovery/acquisition node invocation, or an explicitly journaled small batch. Do not hide dozens of API calls inside an opaque node with no operation records. Stable ordering makes resumption and debugging predictable.

Conditional routing is ordinary code. Agents suggest additional queries and identify issues; code checks budgets, permitted destinations, ownership and termination. Follow-up research increments a persisted round; graph recursion limits are a final safeguard, not the main budget mechanism.

### 6.2 Replay and crash consistency

For each logical unit, derive an operation key from evaluation, stage, target, iteration, input hashes and prompt/schema version. Begin an operation record, reserve budget, execute, validate, then commit output records and the successful operation together in one application transaction. Return references to LangGraph after that commit.

If the process dies after application commit but before graph checkpoint, replay finds the successful operation and returns its existing references. If it dies during an external call, mark the outcome uncertain and reconcile where possible. A repeated model call may consume additional quota; count each attempt. Never claim exactly-once external execution.

Completed work-item selection and round increments must be based on persisted state, not only mutable Python counters. Use unique keys/upserts to prevent repeated graph execution from double-counting budgets or duplicating comparisons. Breaking graph/schema changes require an explicit migration or a new evaluation from a safe boundary; do not blindly resume incompatible checkpoints.

## 7. Research adapter contracts

Define separate capabilities rather than forcing every provider into a universal search interface:

```python
class DiscoveryPort(Protocol):
    def search(self, request: SearchRequest) -> SearchPage: ...

class MetadataPort(Protocol):
    def lookup(self, identifier: ExternalIdentifier) -> WorkMetadata: ...

class CitationPort(Protocol):
    def related(self, work: WorkMetadata, cursor: str | None) -> SearchPage: ...

class ContentResolverPort(Protocol):
    def resolve(self, work: WorkMetadata) -> list[ContentLocation]: ...
```

`SearchRequest` includes purpose (`discovery` or `counter_search`), terms, filters, cursor, page size, and evaluation/task identity. `SearchPage` includes normalized candidates, next cursor, query echo, retrieval time, raw response reference and completeness flags. Provider errors return typed errors, not an empty list. Empty successful results and failed requests must remain distinguishable.

Use OpenAlex/Semantic Scholar/arXiv for complementary discovery; Crossref for identity/metadata; Unpaywall for DOI-based accessible versions; GitHub for repository discovery and inspection. IEEE, CORE and Papers with Code are deferred adapters. Do not implement Scholar scraping.

Each connector gets its own timeout, minimum request spacing, retry classifier, capability declarations and contract fixtures. Use provider identifiers, preserve raw metadata, and normalize missing fields without filling them from model guesses. Store URLs from API records, not model-generated URLs.

### 7.1 Query construction and ranking

#### Research credential contract (2026-11-21)

Exact local environment names, inspected without exposing values:

| Source | Variable | Role |
|---|---|---|
| OpenAlex | `OPENALEX_API_KEY_1` | Primary |
| OpenAlex | `OPENALEX_API_KEY_2` | First availability standby |
| OpenAlex | `OPENALEX_API_KEY_3` | Second availability standby |
| Semantic Scholar | `SEMANTIC_SCHOLAR_API_KEY` | Approved key; user-reported limit **1 RPS** |
| GitHub | `GITHUB_TOKEN` | Public repository access |
| Crossref / Unpaywall | `RESEARCH_CONTACT_EMAIL` | Contact identity |

All listed values are populated locally; authentication has not been live-tested. `OPENALEX_API_KEY` is not the user's variable name and must not be required. Keep secret values outside graph state, logs, checkpoints and documentation. IEEE and CORE remain deferred; missing or blank keys disable those optional connectors without startup failure.

OpenAlex uses one primary with ordered, bounded availability failover, not routine rotation. Share a maximum of three attempts per logical request across retries and all keys. Eligible credential-specific invalid/revoked-key errors or transient service failures may use a standby; do not switch on quota/allowance exhaustion, billing/policy denial, or malformed requests. Honor cooldowns and Retry-After; local network failures and provider-wide outages do not justify repeated key cycling. Keep usage accounting tied to the actual account, and retain one shared semantic-search scheduler at 1 request/second regardless of selected key. Backup keys do not increase the pilot's configured rate or usage budget.

Semantic Scholar: enforce **1 request per second across all its API endpoints, workflow stages and retries**, using one shared scheduler with at least one second between request starts. Respect longer server cooldowns; bound retries and checkpoint/degrade coverage explicitly on exhaustion. Do not interpret 1 RPS as a separate allowance per agent or endpoint. Key approval is user-reported, not evidence of a successful live request. The application must send the configured key using the API's documented authentication mechanism and test this without logging it.

#### OpenAlex semantic endpoint contract

Pricing addendum from user-supplied Example costs documentation, recorded 2026-11-20: [source](https://help.openalex.org/access/example-costs/). Per API call: singleton entity lookup free; list/filter $0.0001; keyword or semantic search $0.001; rerank adds $0.001 per eligible page (reranked search $0.002); cached content PDF $0.01; group-by $0.0001 on lists or $0.001 on searches; deprecated text/aboutness $0.01. Each account receives $1/day free usage; keyless allowance is $0.10/day. These are usage valuations against an allowance, not necessarily cash charges. Do not enable prepaid overage for the pilot. Provider pacing still applies even with remaining credits.

Track OpenAlex usage separately from OpenRouter paid costs. Prefer free singleton DOI/ID lookups for known works; cache documents and avoid repeated content downloads. A representative test of 20 semantic searches + 20 keyword searches + 100 filters + 10 cached PDF downloads consumes $0.15 of allowance; this is an illustrative workload, not measured usage. All website activity and other calls can share the account allowance. Website searches can make multiple calls and rerank by default; direct API requests are easier to budget. Keep rerank explicit rather than silently enabled.

The generic pricing-page `per_page=100` tip applies only to endpoints that support it: semantic search remains capped at 50 results/query. OQL pricing is composite: use its free `/query` price check (`check.cost`) before execution if OQL is ever added; reported actual cost uses `meta.cost`/`X-RateLimit-Credits-Used`. Do not assume these fields are present on every other endpoint without checking. Over-budget queries are refused without usage charge according to the supplied documentation. On allowance exhaustion, pause/degrade transparently rather than purchase more usage or keep retrying. None of this requires an OpenAlex paid plan for the initial small test.

Recorded from documentation supplied by the user on 2026-11-20: [Semantic Search](https://help.openalex.org/api/semantic-search/). Verify changes at integration time.

- Endpoint: `GET https://api.openalex.org/works`, parameter `search.semantic` with descriptive text, including abstract/grant-aim style paragraphs.
- Maximum matching input: **2,000 characters**; longer input is truncated by the server. Validate before URL encoding. Never silently submit an overlong synopsis: generate a faithful bounded description or separate contribution queries. Preserve original and submitted descriptions; use the HTTP client's parameter encoding.
- Maximum results: **50 per query**. Do not assume semantic pagination can retrieve additional matches or that results represent exhaustive coverage.
- Rate limit: **1 request per second**, shared across semantic requests/stages/retries, independently of model quotas and other endpoint limits.
- Only one search parameter per request: `search`, `search.exact`, or `search.semantic`. Submit lexical/semantic requests separately.
- `select` is supported; example fields are `id,title,relevance_score`.
- Exact allowed filters (17): `author.id`, `authorships.author.id`, `institution.id`, `authorships.institutions.id`, `authorships.institutions.lineage`, `institutions.lineage`, `primary_location.source.id`, `funders.id`, `publication_year`, `type`, `language`, `is_oa`, `open_access.is_oa`, `primary_location.license`, `has_abstract`, `has_fulltext`, `is_retracted`.
- Unsupported filters such as `cited_by_count`, `topics.id`, and `country_code` return **400**. Validate against this allowlist; do not retry unchanged or silently discard a requested constraint.
- Index: **title, abstract and venue name**, embedded using multilingual **Qwen3-Embedding-0.6B**, **1,024 dimensions**. Queries use the same model. Close matches receive a small citation-count boost. This is not full-paper semantic comparison or proof of novelty.
- Consult [pricing by endpoint](https://help.openalex.org/access/example-costs/); do not assume unlimited free semantic calls.

Do not copy example open-access/recent-year filters into all discovery calls: they can exclude relevant prior art. Required connector tests cover overlong input, Unicode/URL encoding, allowed/disallowed filters, exclusive search parameters, pacing and result caps. Record missing abstracts and coverage limitations.

Build queries for each explicit contribution and the overall problem: task terms, mechanism, older/synonymous terminology, domain constraints and implementation vocabulary. Search concept subsets as well as full combinations. Use source-specific syntax and keep query length bounded. Existing references in the synopsis are seeds, not trusted summaries.

Initial retrieval combines provider-native semantic search where documented, lexical query families, and expansion from relevant seed works. OpenAlex currently documents `search.semantic` on `/works`: use a concise overall proposal description plus separate descriptions of contribution mechanisms. Its documented limits are 2,000 input characters, at most 50 results per query, and one request per second; enforce these separately from other OpenAlex endpoint limits and verify access/pricing in the connector smoke test. Submit lexical and semantic queries separately. Its semantic index describes title/abstract/venue embeddings, not exhaustive full-text similarity. [OpenAlex semantic search](https://help.openalex.org/api/semantic-search/).

Use Semantic Scholar keyword/relevance search to find seeds, then its Recommendations API and citation/reference relationships to expand coverage. Do not assume the service name means its search endpoint provides arbitrary-synopsis vector search. The arXiv adapter uses its documented field/Boolean query syntax. Crossref and Unpaywall retain their metadata/access responsibilities. [Semantic Scholar tutorial](https://webflow.semanticscholar.org/product/api/tutorial).

For GitHub, generate multiple concise lexical queries using different problem/method terminology and documented qualifiers such as `in:readme`. Add repository links found in papers and project pages. Inspect candidate READMEs and selected files, then rerank semantically with bounded model calls or a separately validated local embedding/reranker component. GitHub's REST search is not treated as a global natural-language vector index; record `incomplete_results` and result caps. Local reranking cannot recover a repository that candidate discovery never retrieved. [GitHub search API](https://docs.github.com/en/rest/search/search).

Merge candidate lists by canonical identity and retain each source/query/rank. Start with reciprocal-rank fusion across result lists instead of comparing raw relevance scores from different APIs. Then apply bounded structured relevance screening to title/abstract/README evidence against individual proposal claims. Reserve roughly 20 percent of the deep-reading allocation for alternate terminology, low-ranked plausible candidates, and citation-neighbor exploration. This is a pilot parameter, not a validated optimal ratio. Log exclusions and allow follow-up searches to reopen candidates. Keep vector search optional for local ranking; provider-native semantic retrieval does not require hosting the world's papers locally.

Deduplicate exact DOI/arXiv/repository identity first. Fuzzy title matches create suspected links, not destructive automatic merges when authors/year conflict. Preserve version-specific evidence. Citation counts and stars may be displayed but must not determine novelty or act as mandatory inclusion thresholds.

### 7.2 Acquisition and extraction

Try known accessible content links and DOI resolution. When unavailable, retain metadata/abstract evidence and mark detailed claims unresolved. Do not bypass paywalls. Download with size, MIME, redirect and timeout limits. Record retrieval URL, timestamp, hash and parser version.

Preserve page numbers/paragraph offsets; for repository evidence store repository identity, commit SHA, path and line range. Read README, license, dependency manifests and selected relevant source files under a file/byte budget. A README claim is not code-verified behavior. Do not clone and run install scripts or tests from fetched repositories.

Chunk long documents by sections and locators. Extract problem, method, datasets, evaluation conditions, results, limitations and contribution statements. A quoted supporting passage must exist in the normalized extracted text; preserve enough context to avoid misleading snippets. For material table/figure findings, use the multimodal evidence path in section 3.1, including image provenance and visual verification; if unreadable or outside the remaining budget, mark the finding unresolved.

### 7.3 Progressive paper-reading subworkflow

Short-synopsis intake reads the complete visual document. Long-paper analysis instead uses a durable, question-driven loop:

`screen -> render_page_manifest -> broad_orientation -> map_document -> plan_reading -> read_unit -> check_coverage -> expand_or_consolidate`.

IMPORTANT: sections and embedded-image objects are optional indexing aids, never completeness gates. A figure may be vector drawing commands, text plus lines, a composite, or a scanned page. Render complete PDF pages (including text/vector/raster content) through a tested renderer regardless of whether an image-extraction API finds any images. Retain all page hashes and render status. If section detection fails, use overlapping page windows with original page indices. If rendering fails, record the affected pages as unavailable; do not proceed as though there were no figures. Compare render page count to document page count. Keep the original document and any accessible supplementary files.

For shortlisted papers, a bounded broad-orientation pass covers every page in readable native-PDF or rendered-image batches and identifies possible claim locations, figures, appendices and cross-references. This is a first-pass inspection, not certification that every detail was understood. Text extraction supplies additional searchable blocks. Do not use tiny contact sheets as evidence inspection. If budgets prevent full orientation, mark the paper partially inspected and retain its uninspected-page list. Discovery-only candidates need not all receive this pass; report their shallower access level separately.

Create a claim-by-work question matrix before deep reading: for each synopsis contribution, what evidence would show overlap, difference or contradiction, and which locations remain uninspected? Retrieve candidate locations using text terms, synonyms, semantic relevance and orientation observations, then read neighboring context and referenced appendices. Ask a bounded challenger pass where an overlooked implementation or qualification might occur; do not let the first locator agent permanently determine coverage. Proving overlap can require one supported passage; asserting absence usually requires much broader inspection and may remain unjustified even after reading the whole available paper.

For the closest works, use full-paper multimodal reading in bounded batches when targeted reading cannot resolve a decisive claim. Include cross-section consolidation and preserve original evidence; do not enforce selective reading as a rule merely to save tokens. If the document/supplement remains too large, unavailable, or ambiguous within budget, conclude unresolved. No design guarantees that relevant evidence will never be missed. The operational guarantee is visible coverage, bounded escalation and no false certainty from unread content.

`map_document` records page numbers, headings, text blocks, tables/figures and appendix links. Python extraction/rendering prepares this map; model interpretation handles unreadable layouts and visual content. `plan_reading` links concrete comparison questions to sections/pages and includes context on either side of selected spans. Closest prior work requires coverage of introduction/contributions, method overview, evaluation setup and limitations, plus referenced appendices where necessary. Relevant evidence can span multiple units; synthesize it with source references rather than concatenating unsupported summaries.

Persist `ReadingManifest` per evaluation/work version: source hash, section/page inventory, questions, selected units, inspected units, unread units/reasons, unresolved cross-references, extraction versions and termination reason. Each `ReadingUnit` stores original page/section IDs, optional visual crops, token estimate, operation ID and result IDs. Reuse the work-item/operation journal so crashes resume at the next unit. If supplying PDF excerpts, map excerpt page numbers back to original pages.

Route visual/straightforward extraction to direct Flash Lite only when enabled and within its shared quota. DeepSeek handles interpretation of complex methods, cross-section synthesis and comparison. Supply original supporting passages/images with extracted findings, not summaries alone. Cache reusable public extraction by source hash, unit bounds, model/provider, prompt and schema version; keep proposal-dependent interpretations evaluation-owned.

`check_coverage` identifies unresolved questions and follows section/appendix references while per-paper and global budgets permit. Start with a configurable cap of six reading units per paper and two follow-up rounds as pilot settings, subordinate to global call/token/time limits; these are not sufficient-coverage guarantees. Closest matches may need expanded budgets or qualified unresolved conclusions. Stop by coverage, diminishing returns or explicit budget exhaustion and record which. Never truncate a document silently or infer absence from unread sections. Models' context-window capacity is not a reason to resend entire papers repeatedly.

Acceptance fixtures: a contribution only in an appendix; a result requiring table and evaluation conditions together; a cross-page diagram; an inaccessible supplement; restart after one committed unit; a summary that omits a contradiction; budget exhaustion with remaining unread sections. Verify honest uncertainty and original-page provenance in the report.

Additional mandatory reader fixtures: a vector-only architecture diagram with zero extracted image objects; multi-column text in incorrect extraction order; unnumbered headings; a scanned page; a table split across pages; and a PDF with a failed page render. Verify every page is accounted for, window fallback works, and uninspected evidence never becomes an asserted absence. Count broad orientation, crops, challenge passes and whole-paper escalation in existing call/token/cost budgets.

## 8. Reasoning and verification design

Every role uses an explicit prompt version and output schema. Prompts contain the task, allowed evidence IDs, uncertainty rules, output contract and delimited untrusted content. Request concise findings and evidence, not hidden chain-of-thought. No role has arbitrary shell, filesystem, or browser privileges.

| Role | Responsibilities | Prohibited shortcut |
|---|---|---|
| Proposal analyst | Extract claims and unknowns with synopsis locators | Invent absent methodology |
| Search planner | Generate query families and follow-up terminology | Treat model memory as discovered literature |
| Evidence extractor | Summarize source-supported findings | Convert absence from abstract into absence from work |
| Comparator | Compare contribution dimensions | Output plagiarism percentages |
| Candidate generator | Propose mechanisms and experiments | Fill a required count with generic features |
| Challenger | Independently formulate prior-art searches | Approve novelty merely because previous agent agreed |
| Feasibility/rubric reviewer | Assess constraints and academic design | Invent hardware, data access or institutional grades |
| Verifier | Check support, contradictions and omissions | Treat schema-valid output as verified fact |

The challenger receives the proposal, candidate mechanism, nearest works and evidence, but not an instruction to defend the generator's judgment. Same-model role separation reduces anchoring; it does not provide statistical independence.

Each external assertion in the report is represented before rendering as a `ReportAssertion`: text, type (`source_fact`, `proposal_fact`, `inference`, `recommendation`, `unknown`), support IDs, contradiction IDs, verification status and qualification. The verifier checks ownership, identifier validity, evidence level, semantic support, and whether relevant contradictory evidence was omitted. Text quotations require exact passage checks; visual observations require resolvable page/image provenance and visual support review as specified in section 3.1.

Structural verification is deterministic. Semantic support can use a bounded model call returning `supported`, `partially_supported`, `unsupported`, or `uncertain`. This is itself an imperfect judgment and must be evaluated against human annotations. Unsupported assertions are removed or repaired; partial/uncertain assertions receive explicit qualifications. A material unresolved close match blocks a strong originality conclusion.

The report verdict is calculated from the verifier's five independent rubric findings. The provisional review provides issues and evidence to check. A resolved criterion must cite eligible synopsis evidence. An adverse finding must also quote original synopsis text and survive one bounded challenge of its material consequence and repair scope. A confirmed major redesign finding determines `unacceptable`, a confirmed repairable defect determines `needs_revision`, and five sound findings determine `acceptable`. Otherwise the assessment stays incomplete and names the unresolved criteria. The initial verification request also checks comparisons and recommendation claims.

The structural check resolves an abbreviated identifier only when it matches a record in the active evaluation. A known passage can identify its owning work when a work identifier is required. An unresolved reference disqualifies the affected comparison or recommendation, or makes the affected rubric judgment uncertain. Independent assertions continue through verification.

Recommendation counter-search must include the mechanism and synonyms, not only the suggested project's exact title. Retain search attempts even when no match is found. `potentially_original` means only a candidate that survived the documented searches; it never becomes `proven_novel`. Candidate rounds may return zero retained recommendations.

Preserve four separate assessments: scientific originality, engineering differentiation, educational value, and feasibility. Adopt a configurable project-defined qualitative rubric: problem clarity/usefulness, contribution relative to prior work, technical soundness, feasibility, and evaluation design. No marks, numeric overall grade or weighted sums. Store rubric version and criterion findings with supporting evidence, assumptions and missing information. Overall `verdict` is `acceptable`, `needs_revision`, or `unacceptable`: acceptable requires a defensible contribution, coherent approach, feasible scope and credible evaluation plan; needs_revision indicates remediable gaps or material unresolved evidence; unacceptable requires evidenced substantial defects. Novelty alone cannot guarantee acceptance, and search non-discovery is not proof of novelty. Keep `assessment_status` separate (`complete` or `incomplete`); an incomplete evaluation has a null verdict and explicit reasons. Workflow interruption, budget exhaustion or failed research cannot manufacture an unacceptable verdict. A completed analysis may still recommend revision for information missing from the proposal. Present the rubric as provisional project policy, not an institutionally approved grading standard.

## 9. Configuration and budgets

Use validated YAML/environment configuration. Secrets come from environment or local credential storage and never appear in resolved config snapshots. Persist nonsecret resolved settings and prompt/model/schema versions per evaluation. Changes apply to new runs unless an operator explicitly creates a compatible revised run.

Provisional pilot settings, adjustable after measurement:

```yaml
execution:
  max_active_evaluations: 1
  strict_queue: true
research:
  max_query_families: 12
  max_search_requests: 36        # includes pages and counter-search
  max_candidates_screened: 120
  max_papers_deep_read: 12
  max_repositories_inspected: 6
  max_research_rounds: 2         # follow-up rounds after initial search
  max_candidate_rounds: 2       # total generation rounds
  max_candidate_proposals: 6    # total across rounds; none is valid
  max_verification_repairs: 1
model:
  routes:
    intake:
      provider: gemini_direct
      model: gemini-3.5-flash-lite
      credential_env: GEMINI_API_KEY
    reasoning:
      provider: openrouter
      model: deepseek/deepseek-v4.1-flash-1017
      credential_env: OPENROUTER_API_KEY
  optional_lite_extraction: true  # bounded source extraction; validate quality before expanding use
  quota_fallback: wait
  max_cost_usd: 0.50             # initial evaluation cap, not a cost prediction
  max_daily_cost_usd: 1.00       # aggregates all runs, retries and live tests
  max_pilot_cost_usd: 2.00       # persistent across days; no automatic reset
  max_paid_cost_per_request_usd: 0.10
  paid_concurrency: 1
  max_calls: 60
  max_total_tokens: 200000
  max_schema_repairs_per_call: 1
runtime:
  max_active_seconds: 3600
  max_attempts_per_operation: 3
  request_timeout_seconds: 60
delivery:
  mode: local                  # option 3
  formats: [docx, pdf]
```

These are ceilings, not promises of free-tier capacity or adequate search coverage. Setup must verify available model/context limits and account quotas. Reserve part of search/model budgets for counter-search and final verification before spending on discovery; suggested initial reserve is 25 percent. Reserved capacity is not released to earlier stages. Stop before making a call that cannot fit the remaining conservative allowance.

Budget accounting includes attempts, schema repairs and retries. Reserve estimated input plus maximum output tokens before a model request, settle with returned usage where available, and retain a conservative charge for uncertain outcomes. Persist provider cooldowns. Active-time limits exclude long quota waits; report wall time and active time separately. Quota exhaustion moves to waiting_retry with a known retry time or an explicit operator-needed state, not a busy loop.

After three consecutive availability failures, an endpoint pauses for ten minutes from the most recent attempt. Request rejection, format errors, invalid credentials and rate limits have their own handling and do not contribute to this availability circuit. One in-budget call can probe recovery after the pause, subject to the original per-operation attempt limit. A failed availability probe reopens the circuit. Provider-supplied cooldowns still apply independently.

An exhausted research budget may yield a qualified partial report if useful evidence exists. If all discovery sources failed, do not issue an ordinary novelty evaluation: produce a clearly identified technical/incomplete outcome and retain the blocking state for operator disposition.

### 9.1 Mandatory spending guard before any live paid execution

The user reports approximately INR 600 spent on credits and credentials configured locally. This is a limited development budget, not permission to consume the balance. The current account balance and key limit have not been verified. `.env` must not be printed, copied into prompts, or committed. No secret inspection is required for implementation planning.

Implement one paid-request gateway used by every graph node, repair, retry, smoke test and benchmark. No direct provider SDK calls may bypass it. Use integer micro-USD or Decimal, never binary floats for the ledger. Before sending, atomically reserve a conservative upper bound against request, evaluation, daily and persistent pilot caps. Account for input tokens/images, allowed output including billable reasoning, and any enabled service charges. Set explicit output limits per role (initially at most 4096 for extraction and 8192 for reasoning, subject to model semantics); never use a provider's maximum output as the default. Unknown image pricing/usage must pause or use a documented conservative bound. Disable paid plugins, automatic model routing and unpriced fallback by default.

The approved comparison profile raises the combined output limit to 16,384 tokens for claims and novelty candidates. It requests low reasoning effort and uses a 150-second generation timeout on the initial call. The existing format retry disables reasoning and uses the standard timeout. Rubric review and verification use 8,192 tokens without hidden reasoning. The gateway reserves each request's full output limit under the existing cost and usage limits.

Reconcile charged usage/cost when available. An uncertain timeout retains its reservation until reconciled; do not refund it merely because no answer reached the client. A restart, new run ID, defer/requeue, failed JSON validation or new day cannot clear the pilot cap. At cap exhaustion stop, save usable evidence and explain what remains incomplete. Never increase budgets, top up credits or switch to a more expensive model automatically. Existing .env values do not silently override the initial reviewed ceiling upward: show and resolve conflicting limits before the first paid run. Conservative reservations reduce overspend risk but cannot guarantee the upstream bill; configure an OpenRouter-side key spending limit as an independent backstop.

Initial ceilings: USD 0.50 per evaluation, USD 0.10 per request, USD 1 daily, USD 2 total pilot. Live smoke tests use at most USD 0.10 total and count toward daily/pilot totals. These are protective defaults, not estimates of adequate capacity. Raising them is an explicit operator action with a displayed remaining balance/ledger. Do not spend the rest of the balance to force a complete result.

Set SDK automatic retries to zero where configurable. The application owns the shared attempt budget. If provider or internal retries cannot be disabled, document them and conservatively account for uncertain charges. Three attempts total include the primary credential, standbys, transport retries and schema repair for one operation. A schema repair is allowed once only if an attempt remains. Allow 60 model attempts across paid and free routes, subject to persisted token, spending, graph round and node execution limits. Optional model operations reserve 12 attempts and 80,000 tokens for assessment. Optional reading leaves another 20,000 tokens for comparison. Model-generated new IDs must not reset these limits. Retry transient errors and checkpoint after three consecutive availability failures on a route.

Deduplicate queries by provider, normalized query, filters and purpose. Reject a loop iteration with identical inputs/results and no new evidence. Keep the planned counter-search and verification allocation reserved; discovery cannot borrow it. Report writing, citation formatting and uploads use code and cannot start new research loops. No automated comparative benchmark runs until the single-synopsis smoke test is inspected.

Required offline tests before paid calls: (1) a perpetual-429 fake stops within bounds; (2) invalid JSON plus retries plus key failover never exceeds the shared attempt cap; (3) a self-repeating agent cannot make an extra charged call; (4) restart after an uncertain charge preserves reservation; (5) multiple evaluation IDs cannot bypass the pilot cap; (6) a prompt asking to raise spending is ignored; (7) over-budget request is blocked before adapter invocation; (8) cancellation prevents subsequent requests; (9) conflicting larger .env budget does not silently weaken defaults. Tests use fakes, not actual credit consumption.

### 9.2 Routing by task rather than brand

Default direct free Flash Lite tasks: complete short-synopsis interpretation; bounded paper-section facts; figure/table observations; README-declared feature extraction; terminology expansion and initial relevance triage. Output evidence and explicit unknowns. Preserve borderline candidates; never let a cheap screening call permanently discard the closest prior work without review. Avoid unnecessary re-interpretation if stored evidence suffices. A deterministic operation such as DOI lookup, PDF rendering, deduplication or citation assembly gets no LLM call.

Default paid DeepSeek tasks: search strategy for difficult gaps; closest-work methodological comparison; cross-paper synthesis; novelty candidate generation; counter-search adjudication; feasibility judgments and final critical support review. Give original relevant evidence with summaries. If a Lite extraction is ambiguous or contradictory, a targeted DeepSeek reread can be worth the cost; do not spend on an unbounded debate. Direct Gemini quota waits are checkpointed; automatic paid replacement of free tasks stays disabled unless explicitly configured within the same caps.

DeepSeek capability and accuracy remain unverified for this task. Pin the actual tested version/provider. Do not silently substitute a different model when unavailable. A single synopsis tests integration, not general panel equivalence. If all novelty candidates fail counter-search, zero recommendations is correct.

## 10. Failure taxonomy

| Error | Handling |
|---|---|
| Empty/corrupt input or unreadable visual regions | Multimodal reread where useful, then needs_input with specific diagnostics; readable scans are supported |
| Invalid model JSON | One bounded repair, then explicit stage error |
| Model refusal | Record refusal; do not retry to bypass it; qualified result or operator disposition |
| HTTP 429/temporary 5xx | Respect retry hints and backoff within budgets |
| Authentication/permission failure | Disable failing source for this run only if coverage policy permits; otherwise block with actionable error |
| Partial source outage | Continue available sources, record reduced coverage |
| All discovery unavailable | Incomplete technical outcome; no novelty conclusion |
| Missing/corrupt artifact | Rebuild from committed input/report JSON if possible |
| PDF converter unavailable | Preserve DOCX; block requested PDF completion until fixed or explicitly revised |
| Drive uncertain create outcome | Reconcile remote identity before another create |
| Incompatible checkpoint version | Stop with migration/new-run guidance |

Log operation metadata and error classes without raw secrets, bearer tokens, or full confidential prompts. Do not automatically retry a permanent failure merely because the graph can loop.

## 11. Reports and Drive integration

Benchmark isolation contract (2026-11-21): the root Perplexity response files are development-source documents, not runtime knowledge. Implement the curated three-case fixture and evaluator-key separation specified in IMPLEMENTATION_GUIDE.md Phase 6. Runtime input loading must allowlist student artifacts and exclude answer keys, expected verdicts, research dossiers and developer review notes from prompts/search indexes. Persist fixture/rubric versions and hashes in benchmark records. Keep retrieval tests, evidence-provided reasoning tests and multimodal extraction tests distinguishable. Do not hard-code case identities or infer academic quality from fixture names. Expected verdicts are provisional reference judgments; score supporting findings and evidence as well as verdict agreement, and retain justified disagreement. First correct accidental bibliographic mismatches without repairing intentionally flawed B/C methods. Raw originals remain unchanged for provenance.

First-release delivery is local: validated artifacts become available through the browser and the queue takes the existing local-delivery completion transition. Do not require Drive credentials, folder configuration, OAuth or remote upload to complete option 3. All Drive-specific behavior in this section is deferred to option 2.

The immutable `ReportDocument` contains report/evaluation versions, proposal summary, coverage summary, closest works, claim comparisons, novelty judgment, gaps, candidates, feasibility, rubric findings, unresolved questions and bibliography. Every conclusion carries evidence/qualification data before formatting.

Render references from known work metadata. Assign stable citation numbers for that report version. Cite repository commits/files where inspected. Include search dates, provider failures and unresolved close matches. A synopsis has not proven its expected performance; distinguish proposed outcomes from measured literature results.

Generate DOCX with styles, repeatable table headers, readable widths, page numbers and clickable references. Convert the same document to PDF with a controlled converter. Logical content is reproducible; byte-identical DOCX/PDF output is not required because metadata may vary. Persist the actual bytes/hash once rendered and reuse them on retries.

Drive setup uses authorized OAuth access; prefer the narrow `drive.file` scope when the chosen folder can actually be authorized. An arbitrary pasted folder ID does not automatically grant access. Use app-created or explicitly selected/authorized folders and verify capabilities. Do not silently broaden scope or share files publicly.

Give each artifact a stable delivery identity derived from evaluation ID, report version and format. Prefer preallocated Drive file IDs where supported for binary uploads, persisting the ID before creation; otherwise use a persisted resumable-upload identity and reconciliation metadata. Verify current Drive behavior during implementation. Store app properties for artifact identity and content hash. On ambiguous timeouts, fetch/reconcile the existing ID/session; never issue a blind new create. Verify parent folder, MIME, size and available checksum/identity before marking delivered. If multiple matches exist, block for reconciliation rather than delete user files automatically.

If DOCX succeeds and PDF fails, retry only the PDF. Deliver a new report version as a new explicitly versioned artifact; never silently overwrite a prior evaluation report.

## 12. CLI contract

Implement commands incrementally; the following are the intended public interface:

```text
synovate init
synovate doctor [--live]
synovate submit PATH --constraints constraints.json --formats docx,pdf --destination drive
synovate queue
synovate worker --once
synovate worker
synovate status EVALUATION_ID
synovate resume EVALUATION_ID
synovate cancel EVALUATION_ID --reason TEXT
synovate defer EVALUATION_ID --reason TEXT
synovate requeue EVALUATION_ID
synovate report EVALUATION_ID --open
synovate drive authorize
synovate drive configure-folder FOLDER_ID
synovate benchmark --cases PATH --mode fixed|hybrid
```

`worker --once` handles one evaluation to a terminal or blocked state; it does not claim the next. `worker` continues sequentially while permitted. `resume` requests continuation, never starts a second worker. `doctor` checks local dependencies/configuration without external calls; `--live` performs bounded credential/source/destination checks. Report status output differentiates research complete, render complete, upload pending and delivered.

The first-release frontend is required for the teacher demonstration. It delegates to these same application services and must not start an evaluator in each request handler. Provide three coherent views: Submit (PDF/file validation, optional team constraints, explicit Start evaluation), Progress (persisted real stages, discovered-source counts, recorded budget usage and cancellation), and Results (qualitative verdict or incomplete status, proposal interpretation, closest papers/repos, evidence-linked comparisons, recommendations, limitations and local report downloads). Use a polished academic workspace with restrained colour, strong typography and readable comparison tables; no fabricated progress percentages or simulated agent chatter.

UI/UX acceptance contract (user preference reaffirmed 2026-11-21):

- Visual system: clean, sleek and minimal, with a coherent neutral palette and restrained accent, readable typography, deliberate spacing, aligned layouts, subtle borders and consistent controls. Use shared tokens for colour, type, spacing, radii and interactive states. Good UI means hierarchy, clarity and usability, not merely adding rounded cards. Avoid generic AI imagery, robots/brains, gradient blobs, glass effects everywhere, decorative charts, oversized marketing heroes and animation used to suggest intelligence. No landing-page detour is required for the task-oriented demo.
- Upload: a focused file picker with optional drag-and-drop, clear supported formats/limits, selected-file details, accessible remove/replace action, and one primary Start evaluation action. Validate before enqueueing. Keep optional constraints secondary; do not make faculty complete an unnecessary form. Prevent accidental double submission and explain invalid files beside the relevant control. Picking a file alone does not initiate paid analysis.
- Processing: preserve the project identity and show a calm, readable stage timeline with actual persisted state. Distinguish queued, running, retry waiting, blocked, cancelled and failed states. Provide concise factual progress (for example sources found versus sources actually inspected), elapsed time, and cancellation/resume actions where valid. Put technical logs and detailed usage behind disclosure; surface a budget block and the next action clearly. Never fabricate percentages, remaining-time estimates, paper counts, research completeness or agent thought transcripts.
- Results: lead with the qualitative verdict or incomplete status and a short explanation, followed by navigable proposal interpretation, closest research, comparisons, rubric findings and recommendations. Separate mandatory revisions, optional enhancements and redesign alternatives. Use readable comparison tables/cards and expandable evidence with source links and page/section locators. Keep uncertainties and access limitations discoverable alongside affected claims. Provide clear Word/PDF download states and a deliberate new-evaluation action; never imply scientific novelty from an attractive status badge.
- Interaction/accessibility: semantic controls, visible keyboard focus, meaningful labels, adequate contrast, no status conveyed by colour alone, predictable navigation and responsive layouts. Avoid horizontal page overflow with long paper titles; tables may have a deliberate accessible scroll region or a narrow-screen presentation. Use only restrained functional transitions, respecting reduced motion. Preserve user context on refresh and while opening evidence.
- Visual acceptance belongs exclusively to the user (explicit instruction, 2026-11-21). Sol must not open any browser, inspect rendered interfaces, run browser automation/headless browser tests, capture screenshots or launch browser previews. Do not install browser binaries or start preview servers for inspection. Sol implements the UI and performs bounded non-browser build/type/lint/unit/API checks, then supplies launch instructions and a manual checklist covering all three phases, narrow layouts, keyboard use, long titles, empty/error/budget-block/incomplete/download-failure states. Record UI acceptance as user testing pending, not passed or an implementation blocker. This supersedes all earlier agent visual-QA requirements while preserving the design requirements and application multimodal document pipeline.

Persist submission/run identifiers and expose status through bounded polling or server events. Browser refresh/closure must not cancel or restart work. Repeated Start requests must be idempotent; only an explicit new evaluation creates a new billable run. Queued submissions retain the one-active-evaluation invariant. Cancellation is a durable request honored at safe boundaries; show that an already-issued provider call may finish. Enforce upload validation, artifact path isolation and all cost/attempt limits on the backend. Never send API keys to the browser or let UI input raise hard spending ceilings. Default the demo server to local access; remote deployment requires an explicit authentication/authorization design. Future Drive adapters create the same submission records, with file/revision deduplication, rather than a separate evaluator. Do not implement Drive polling or OAuth in this release.

## 13. Security and privacy boundaries

Validate upload extension, MIME, size, archive expansion limits and parse time. DOCX is a ZIP container: reject pathological archive sizes. Reject macros/active content; do not resolve document external relationships automatically. External fetching permits HTTPS public destinations, checks DNS/IP ranges and every redirect, and blocks loopback/private/link-local addresses and credential-bearing URLs. Tests must cover redirect-based bypasses.

Keep API keys outside SQLite, report manifests, checkpoints, prompts and git. Protect refresh tokens with local OS credential storage or an explicitly secured local path. Student documents stay outside public caches. External tracing is opt-in and must redact sensitive content. Configure retention/deletion for inputs, artifacts and checkpoints together before real deployment.

Before using real submissions, verify provider terms, audience eligibility and institutional handling requirements; public/synthetic examples are sufficient for development. This configuration requirement does not prevent implementing and testing the rest of the application.

## 14. Verification and acceptance tests

Use dependency-injected fake model/source/delivery ports for deterministic tests. Fakes are restricted to fixtures/test mode and never silently used after a live failure.

| Test scenario | Required outcome |
|---|---|
| Two workers start together | Exactly one obtains ownership |
| Student A waits for quota while B is queued | B does not start |
| A fails permanently | Queue stays blocked until explicit disposition |
| Process dies after node output commit, before checkpoint | Resume reuses the operation result without duplicate records |
| Restart midway through repository/paper reading | Completed work items are skipped; remaining items continue |
| Evidence ID from another student is returned by a model | Validation rejects it |
| Provider times out | Logged as failed request, never empty successful search |
| Close match has abstract only | Detailed differences remain unknown |
| Candidate counter-search finds an existing implementation | Novelty status downgraded or candidate rejected |
| Model produces nonexistent citation or altered quote | Cannot appear as a supported assertion |
| All candidate ideas already exist | Valid report with zero novel recommendations |
| Search/model limits reached | No extra external calls; qualified or blocked outcome |
| Prompt injection in README | No tool/permission change; treated as content |
| Drive create succeeds but response is lost | Resume reconciles same artifact, without duplicate create |
| DOCX delivered, PDF upload fails | Only pending PDF is retried |
| Readable scanned PDF with no embedded text | Multimodal interpretation with page provenance |
| Diagram-only contribution or prose/diagram contradiction | Contribution retained or contradiction flagged, with source page evidence |
| OpenRouter route drops figures or lacks requested modality | Capability check fails; explicit page-image route or block, never silent text-only processing |
| Public fetch redirects to private network | Request blocked |

Unit tests cover deterministic policies, ownership and schema validation. Integration tests cover actual SQLite/checkpointer crash recovery, queue locking and adapter response parsing. Acceptance tests cover complete fixture workflows. Live smoke tests are explicitly invoked, quota-bounded, and separate from the offline test suite.

Faculty evaluation is a separate quality gate: known-relevant-work recall, unsupported/false-novelty rates, citation support, recommendation usefulness and feasibility, rubric agreement and appropriate abstention. Establish thresholds before final academic use; no arbitrary numbers in code should imply faculty approval. Include non-AI CSE cases, negative results, inaccessible evidence and terminology changes.

## 15. Sources and implementation verification

The local baseline uses versioned SQL migrations, standard-library SQLite and a real LangGraph SQLite checkpointer. Provider adapters use HTTPX REST with application-owned retries. Option 3 uses independent DOCX/PDF renderers over one immutable report manifest. LibreOffice converts DOCX submissions for native PDF intake. See [connector verification](docs/connectors/verification.md) for live metadata and public-query checks and [implementation status](IMPLEMENTATION_STATUS.md) for coverage limits.

The architecture is a proposed design. The following primary documentation informs framework/API behavior and must be rechecked when integrating the selected versions:

- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api): state, nodes and conditional edges.
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence): per-thread checkpoints and stores.
- [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output): JSON Schema support; application validation still required.
- [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits): project-level quotas.
- [Gemini terms](https://ai.google.dev/gemini-api/terms): applicable data and access requirements.
- [Drive uploads](https://developers.google.com/workspace/drive/api/guides/manage-uploads) and [authorization](https://developers.google.com/workspace/drive/api/guides/api-specific-auth): delivery and access setup.

Record connector-specific documentation, access constraints, smoke-test dates and pinned SDK versions under `docs/connectors/` during implementation. Do not substitute guessed SDK methods for checked interfaces.
