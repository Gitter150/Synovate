# Reliable evaluation and architecture

## Which architecture fits this project?

### Takeaway
Recommend a durable, explicit workflow with a few bounded agent loops: deterministic ingestion, connector execution, deduplication, evidence storage and report rendering; model-directed query refinement, comparison and idea falsification. Start with a linear baseline so the extra agents must earn their cost in evaluations.

### Cited Findings
- Anthropic distinguishes predefined workflows from model-directed agents and recommends the simplest adequate approach, noting autonomy trades latency and cost for flexibility. Treat this as engineering guidance, not a controlled proof that one architecture is universally superior. [Building effective agents](https://www.anthropic.com/research/building-effective-agents)
- ResearchAgent retrieves literature through an academic graph and shared concepts, then iteratively refines proposed problems, methods and experiments using reviewer agents. The authors evaluate generated ideas; this is not evidence of dependable university grading. [ResearchAgent](https://arxiv.org/abs/2404.07738)
- Co-Scientist uses hypothesis generation, critique, refinement and tournament evolution; its reported validation focuses on biomedical applications, including experiments. Do not extrapolate this to guaranteed novelty or free-tier panel replacement. The latest version is titled Accelerating scientific discovery with Co-Scientist. [Co-Scientist](https://arxiv.org/abs/2502.18864)

### Inferences
- Option A, linear retrieval-augmented pipeline: parse -> search -> evidence extraction -> comparison -> suggestions -> report. Cheapest, most reproducible baseline; limited adaptive exploration.
- Option B, autonomous panel: supervisor plus literature, repository, novelty, feasibility, critic and report agents. Flexible but expensive, difficult to debug, prone to repeated searches and agreement without new evidence. Agent count is not an accuracy metric.
- Option C, recommended bounded hybrid: a state machine owns budgets, transitions and persisted outputs; specialist calls handle semantic tasks; search and falsification loops stop under explicit criteria. A critic must produce contrary evidence or an actionable missing-evidence request rather than merely vote.
- Option D, persistent research graph plus hybrid retrieval: reusable entities for papers, methods, datasets, metrics, limitations, repositories and citations; useful as institutional corpus grows, but introduces entity resolution, freshness and provenance maintenance. Begin with relational evidence tables and citation edges; a graph database is not required in v1.
- Multiple roles using the same Gemini model are different prompts, not independent expert witnesses. Independence is improved by separate initial assessments, distinct evidence/query strategies, and blinded counter-search; model diversity is optional and still requires evaluation.

### Gaps
- No retrieved source establishes that this design can replace undergraduate university panels. Validation must be performed on the university's rubric and project distribution.

## How should search and comparison work?

### Takeaway
Optimize retrieval for recall before judging originality. Preserve an auditable evidence record and distinguish an observed difference from a missing statement or inaccessible document.

### Cited Findings
- ALCE evaluates fluency, factual correctness and citation quality separately; its experiments demonstrate that plausible cited text may still lack sufficient supporting citations. Its 2023 model-specific failure rates should not be presented as current Gemini performance. [ALCE](https://aclanthology.org/2023.emnlp-main.398/)
- Lost in the Middle showed positional weaknesses on the models and tasks studied; this motivates testing evidence use rather than assuming that putting all papers into a long context guarantees reliable comparison. It is not a benchmark of current Gemini. [Lost in the Middle](https://arxiv.org/abs/2307.03172)

### Inferences
- Parse the synopsis into problem, users, task, input/output, method, data, deployment constraints, evaluation plan and individually testable contribution claims. Keep missing fields explicitly unknown; do not invent a methodology for a vague proposal.
- Build query families by problem synonyms, alternative method names, older terminology, domain-specific jargon, multilingual terms when relevant, task plus constraint, exact distinctive phrases, and combinations of contribution claims. Search broad baseline approaches as well as the student's chosen technology.
- Search multiple connectors, union results, normalize DOI/arXiv IDs and paper versions, then deduplicate. Keep source provenance even when merging records. Rank with lexical plus semantic signals, but retain diverse candidate buckets so popularity or one shared term does not dominate.
- Expand references and citing papers from strong seeds, survey bibliographies, paper-to-code links, repository topics and relevant authors/projects. Citation expansion is bounded exploration, not a completeness guarantee. Do not exclude older work or low-star repositories automatically.
- Repository evidence levels: description only; README claims; inspected implementation/tests. A README claim does not prove implementation. Link commit SHA and file paths for claims supported by inspected code. Avoid executing arbitrary repositories during basic evaluation.
- Compare claim by claim: problem, mechanism, data, operating conditions, evaluation and outcome. Store relation (same/overlap/different/unclear), exact support span or code reference, document section/page, source access level, and confidence with reason. Cosine similarity is retrieval relevance, not originality or plagiarism probability.
- Missing feature in an abstract or README means 'not established in accessible evidence', not 'absent from this work'. Paywalled or unavailable full text remains a coverage limitation; it should not silently increase a novelty score.
- Track query coverage by contribution and connector, failures/rate limits, candidate/read counts, inaccessible closest works, unresolved contradictions, and search timestamp. Stop on query-family coverage plus low marginal new relevant evidence under a budget. Report budget exhaustion separately from saturation.
- Distinguish global scientific originality, engineering differentiation in a specific context, educational complexity, and replication value. A well-executed contextual adaptation can be a good undergraduate project without a world-first method. Similar work alone is not evidence of plagiarism; authorship/attribution concerns require their own evidence and policy process.

### Gaps
- Global recall has no measurable denominator: unpublished, private, poorly indexed, non-English and inaccessible work exists. Estimate recall against a curated known-relevant benchmark; do not publish an invented percentage of all literature searched.

## How can recommendations be inventive and evaluation credible?

### Takeaway
Generate several concrete hypotheses, actively search for their prior art, reject weak or already-covered candidates, and return a small number of feasible experiments with residual uncertainty. Validate the whole evaluator against independently assessed projects before expanding autonomy.

### Cited Findings
- A study involving more than 100 NLP researchers found LLM-generated ideas judged more novel but somewhat weaker in feasibility and identified diversity and self-evaluation problems. The results concern expert ratings of ideas, not universal proof of novelty or downstream project success. [Can LLMs Generate Novel Research Ideas?](https://arxiv.org/abs/2409.04109)
- ResearchAgent supports concept-based connections and iterative proposal refinement as a research direction. Co-Scientist illustrates generation/critique/evolution with experimental validation; neither eliminates the need to verify suggestions against evidence. [ResearchAgent](https://arxiv.org/abs/2404.07738), [Co-Scientist](https://arxiv.org/abs/2502.18864)

### Inferences
- Gap types: author-stated limitation; cross-paper contradiction; missing validation under a meaningful condition; unmet deployment constraint; transferable mechanism from another domain. Label synthesized gaps as analyst inferences rather than quotations from literature.
- Idea loop: evidence gap -> multiple mechanisms/approaches -> articulate why each could work -> search specifically for existing instances -> revise/reject -> feasibility check -> select diverse candidates -> design experiment. Store searches and closest counterexamples for every recommended novelty claim.
- Favor mechanisms with a plausible causal rationale, e.g. exploiting a stated constraint to change an algorithm or testing a meaningful failure mode. 'Add AI/blockchain/IoT' or mixing fashionable methods is not automatically a contribution. A new combination is useful only when it changes a measurable outcome and survives prior-art comparison.
- Each recommendation should include: exact change, motivating evidence, closest existing work, remaining difference, hypothesis, dataset/access, baseline, metrics, ablation or falsification test, compute/time requirements, risk, undergraduate scope, and status such as established improvement / promising unverified distinction / insufficient evidence. Do not guarantee that even the final selected ideas are globally new.
- Practical example (illustrative, not a verified research gap): instead of 'add explainability to disease detection', formulate 'test whether a specified uncertainty-based abstention rule improves error at a fixed review budget under cross-site shift'; then seek prior work on selective prediction and domain shift before recommending it. This demonstrates how a feature suggestion becomes a testable, falsifiable contribution.
- Academic scoring: rubric-specific anchored ordinal levels per dimension, explicit supporting reasons, and separate evidence sufficiency. Do not let writing fluency dominate technical merit. Feasibility uses student team size, term duration, skills, hardware budget, dataset licensing/access and evaluation resources; unknown inputs yield conditional judgments.
- Build a pilot set of diverse historical synopses (e.g. 30-50 for initial error analysis; not enough to certify broad reliability), independently reviewed by multiple faculty, including ambiguous cases and known near-duplicates. Pool additional references from faculty and system, then adjudicate relevance so the ground truth is not just one panel's initial search.
- Measure retrieval recall against known relevant works; precision of claim-level comparisons; citation entailment and coverage; false novelty and false-overlap rates; calibration/abstention; rubric agreement relative to human inter-rater agreement; suggestion novelty/usefulness/feasibility via blinded expert ratings; cost and time. Use a held-out test set and document temporal cutoffs to avoid newer papers contaminating historical judgments.
- Compare linear baseline, hybrid loop, and panel design using the same source/budget constraints; ablate citation expansion and novelty counter-search. Record meaningful failure cases: inaccessible closest work, inflated README, renamed method, contradictory paper, prompt injection in source, vague synopsis, and missing dataset access.
- Roll out shadow mode first; then automate evidence collection and low-risk feedback. Treat faculty-level replacement as a measured acceptance criterion, with explicit abstention for insufficient evidence or disputed cases, rather than a property inferred from having multiple agents.

### Gaps
- Neither human nor model review can certify unbounded originality. Practical assurance is scoped, auditable search plus calibrated claims and experimental follow-through.
