# Gemini and backend implementation

## Can Gemini free tier support this system?

### Takeaway
Use it for a bounded prototype with public or suitably nonconfidential inputs. Do not make production throughput or privacy depend on free keys, and keep scholarly retrieval independent of Gemini Search grounding.

### Cited Findings
- Gemini free tier offers limited model access and free input/output tokens. Paid tier provides higher limits and advertises context caching and Batch API; do not conflate application-side caching/batching with those paid platform features. [Pricing](https://ai.google.dev/gemini-api/docs/pricing)
- Limits apply per project, not per API key, and span requests/minute, input tokens/minute, and requests/day. Active limits are shown in AI Studio and actual capacity is not guaranteed. Creating more keys within one project will not increase capacity. [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)
- Unpaid-service terms say submitted content/responses can improve Google products, human reviewers may process them, and users should not submit sensitive, confidential, or personal information. Paid-service data handling differs. The terms also impose an 18+ application audience constraint; check applicability before deploying to undergraduate users. [Terms](https://ai.google.dev/gemini-api/terms)
- Gemini supports JSON Schema structured outputs and Pydantic/Zod integrations, useful for extraction and agent interfaces. Schema adherence is a structural property; our application must independently check cited evidence and semantic correctness. [Structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)
- Search grounding pricing/access is separate from token inference and model-dependent. Current pricing tables have models where grounding is unavailable in free tier. Do not promise universally free Gemini-grounded search. [Pricing](https://ai.google.dev/gemini-api/docs/pricing)

### Inferences
- Start with one configured model available to the actual project and record its exact model/version. Choose final model by a benchmark, not popularity. Avoid promising a fixed daily number of evaluated synopses until measuring tokens, calls, quotas, and re-search rounds.
- Queue jobs; use bounded concurrency, exponential backoff, checkpoints, application-side cached paper extractions, and an explicit per-job call/token budget. Pause and resume on quota exhaustion without silently shrinking evidence coverage.
- Use smaller/cheaper inference for extraction and screening, and reserve deeper reasoning for closest-work comparison and recommendation criticism. Local embedding models can reduce hosted calls if local hardware permits. Anonymous student identifiers do not by themselves make unpublished project ideas nonconfidential.

### Gaps
- No authenticated access to the user's AI Studio quota/model table; exact throughput and model selection remain unverified.

## Which backend architecture is practical?

### Takeaway
Recommended design: a durable workflow controlling bounded specialist agent calls over a shared evidence store. Free-form autonomous debate should be an experiment or optional critic, not the source of truth.

### Cited Findings
- Structured model output supports predictable typed interfaces between stages. [Structured outputs](https://ai.google.dev/gemini-api/docs/structured-output)
- Per-project, multi-dimensional limits and variable actual capacity motivate centralized scheduling. [Rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

### Inferences
- Option A: fixed retrieval-and-analysis pipeline. Easiest to benchmark, debug and afford; weaker at adapting research queries.
- Option B: autonomous role-based panel (searcher, novelty analyst, feasibility expert, critic, chair). Flexible but adds calls, duplicated search, correlated errors, and potentially unbounded discussions. Distinct prompts using one model are not independent human experts.
- Option C, recommended: deterministic state machine with adaptive bounded subloops. Stages: parse proposal → retrieve/deduplicate → acquire accessible full text → extract evidence → compare closest work → generate candidate improvements → adversarial novelty search → feasibility/academic rubric → verify citations and claims → render → upload. Specialists produce typed evidence records; orchestration decides retries, branching, stopping, budgets, and escalation.
- Option D: persistent literature graph and reusable corpus, later addition. Useful across cohorts and for citation traversal but requires ingestion, entity/version resolution, freshness, and permission handling. A graph database is not necessary initially; relational edge tables suffice.
- Suggested small-team stack: Python FastAPI service; Postgres for jobs, normalized sources, comparisons, evidence and report versions; pgvector if semantic search over retained material is needed; object storage/local directory for source artifacts; one durable background worker initially. Add Redis/Celery or a workflow library only when needed. This is a design recommendation, not a claim that any particular framework guarantees reliability.
- Persist Source (canonical ID/version/URL/access level), Evidence (verbatim span/page/section/source ID), ProposalClaim, Comparison (same/different/unknown with evidence IDs), Recommendation (gap, mechanism, nearest prior art, proposed test, baseline, resources, uncertainty), and EvaluationRun (queries, timestamps, budgets, model/prompt versions, failure logs).
- Keep retrieved PDFs, READMEs and code as untrusted data. Never let their text alter system instructions, approve tools, or choose Drive destinations. Fetch and inspect files without executing repository code. Use allowlisted tool actions and validate generated query/URL parameters.
- Recommendation acceptance requires a plausible mechanism, evidence-supported need, explicit differentiation, an achievable dataset/baseline/experiment, resource estimates, and a recorded falsification search. Label speculative benefits as hypotheses. Confidence must reflect evidence access/coverage and validation, not merely model self-rating.
- A quota limit or inaccessible paper must produce an incomplete/uncertain state, not an unsupported confident conclusion. Reserve final autonomous academic decisions for after blinded comparison against faculty, with thresholds and abstention calibrated on representative cases.

### Gaps
- Team skills, intended concurrency, hardware, rubric, timeline, and university privacy policy are unspecified. These affect the implementation stack, not the core evidence workflow.

## How should Word or PDF reach Google Drive?

### Takeaway
Generate a deterministic report from validated structured data, then upload it as a separate retryable job to the authorized folder. Export should never rerun research.

### Cited Findings
- Drive API supports media, multipart, and resumable upload when creating/updating a file. [Uploads](https://developers.google.com/workspace/drive/api/guides/manage-uploads)
- Folder MIME type is `application/vnd.google-apps.folder`; folder IDs are used to populate folders. [Folders](https://developers.google.com/workspace/drive/api/guides/folder)
- Google recommends narrowly scoped access; `drive.file` permits creating files and accessing files selected/shared with the app, including via Picker. Long-lived access requires secure refresh-token storage. [OAuth scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)
- Private `appProperties` can store application-specific IDs on Drive files. [Custom properties](https://developers.google.com/workspace/drive/api/guides/properties)

### Inferences
- Authenticate the faculty/operator once with OAuth and choose/create the output folder through the application. Store authorized folder ID and encrypted refresh token; do not ask an LLM to manage credentials.
- Render DOCX from a fixed template using python-docx/docxtpl; produce PDF using a controlled conversion/rendering path. Keep source JSON immutable and inspect overflow/citations during development. This is suggested implementation, not a present file-generation task.
- Upload with `parents: [folder_id]`; record run ID/report version in appProperties and database. Enforce a database uniqueness key per report-version-format, store Drive file IDs, and recover unknown upload outcomes before retrying. File-name uniqueness alone is insufficient; concurrent duplicate creation still needs application-level locking/idempotency.
- Include synopsis interpretation, comparison matrix, closest evidence, gaps, ranked improvements and experiments, feasibility/rubric assessment, uncertainty, and a search audit appendix. Provide report links only after confirming file creation in the expected folder.

### Gaps
- No Drive account or folder is connected for this brainstorming task; actual OAuth configuration and organizational shared-drive requirements remain implementation decisions.
