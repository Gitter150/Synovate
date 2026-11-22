# Scholarly and repository source access

## Which free sources should the system use?

### Takeaway
Recommended default: OpenAlex plus Semantic Scholar and arXiv for discovery, Crossref for DOI and bibliographic reconciliation, Unpaywall for DOI-based OA resolution, and GitHub for practical implementations. IEEE and CORE are useful optional adapters; Google Scholar should not be a core automated dependency. These are architectural recommendations, not a claim that any combination guarantees comprehensive recall.

### Cited Findings
- OpenAlex exposes a linked graph of works, authors, sources, institutions and topics, with search, filters and pagination. Its CURRENT help center differs materially from older docs: basic queries can be keyless, a free verified key provides $1/day API usage, and higher usage is paid. Free-key all-request limit is currently 30 requests/second; keyless 10/second, with lower limits for some complex queries. Cursor paging beyond the first page requires a key. Do not describe it as unlimited free access. [API](https://help.openalex.org/api/), [authentication](https://help.openalex.org/api/authentication/), [pricing](https://help.openalex.org/access/pricing/).
- OpenAlex content downloads can consume the same budget: current CLI page prices PDFs and TEI XML at $0.01 each, versus much cheaper metadata retrieval. Discovery and full-text reading therefore need separate budget planning. [CLI pricing](https://help.openalex.org/access/cli/).
- Semantic Scholar offers Academic Graph, Recommendations and Datasets APIs. Graph data includes papers, citations, authors, venues and SPECTER2 embeddings; recommendations can expand from seed papers. Its official tutorial says a key gives an introductory 1 request/second across endpoints; anonymous callers share capacity. Batch/bulk endpoints reduce request overhead. [Official overview](https://webflow.semanticscholar.org/product/api), [official tutorial](https://webflow.semanticscholar.org/product/api/tutorial).
- arXiv provides free APIs and free reader access, with author-supplied metadata and separate full-text content. Legacy APIs must be limited to one request every three seconds and one connection across all controlled machines. Metadata is CC0; paper redistribution rights vary, and freely readable does not mean permission to rehost. [Terms](https://info.arxiv.org/help/api/tou.html).
- Crossref's public REST API needs no signup and provides deposited bibliographic metadata, identifiers, license information, post-publication updates and some abstracts; field completeness depends on deposits. Use the polite pool by providing contact email. It is not a universal full-text library. [REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/).
- Unpaywall's REST API is free, takes an email parameter, and asks users to stay below 100,000 calls/day. DOI lookup supplies OA status and location information. Its keyword search endpoint was retired September 18, 2026; use OpenAlex search instead. [Current API documentation](https://data.unpaywall.org/products/api).
- IEEE Metadata API searches metadata including abstracts; API key registration is required, and metadata results can extend beyond an institutional subscription. Separate APIs handle OA and chargeable full text. A returned PDF URL must not be mistaken for unlocked access. [APIs](https://developer.ieee.org/docs), [query basics](https://developer.ieee.org/docs/read/Searching_the_IEEE_Xplore_Metadata_API), [accessType fields](https://developer.ieee.org/docs/read/Metadata_API_responses).
- CORE supplies metadata and full-text access from an OA aggregation network. Its service page advertises free access subject to terms, while its FAQ says faster registered organizational access is typically not free and eligibility matters. Treat CORE as an optional adapter until account-specific terms and current v3 quotas are verified. [API service](https://core.ac.uk/services/api), [FAQ](https://core.ac.uk/faq).
- Google Scholar says it cannot provide bulk access and asks automated software to respect robots.txt. Its help page limits visible results per query to 1,000 and explicitly does not guarantee continuous coverage. This does not establish a supported official search API; do not build the autonomous system around Scholar scraping or assume third-party Scholar APIs are free official Google offerings. [Search help](https://scholar.google.com/intl/en/scholar/help.html).
- GitHub REST repository search supports qualifiers including README search. Search has its own quotas: authenticated 30 requests/minute, code search 10/minute and requiring authentication, anonymous 10/minute. Results cap at 1,000 per query; timed-out queries can flag incomplete_results. [Search API](https://docs.github.com/en/rest/search/search).

### Inferences
- Broad metadata discovery must include paywalled works; restricting discovery to OA would cause avoidable false novelty. Read legally available full text where possible and label inaccessible candidates as unresolved comparison evidence.
- Build every adapter behind a shared interface with per-provider queues, cache, retry/backoff, circuit breakers and source-health logs. A provider outage is incomplete coverage, not zero related work.
- Keep GitHub in the first meaningful evaluation version: CSE projects can duplicate popular implementations without closely matching paper vocabulary.

### Gaps
- IEEE's current free quota and access approval terms were not established from the retrieved official pages; do not promise a particular allowance.
- CORE's v3 documentation returned 403 to the research tool; its marketing service page and current API implementation may differ. Avoid hardcoding its older advertised rate without validating the actual account.
- Source documentation was reviewed; no production API keys were requested and no authenticated throughput benchmark was run.

## How can retrieval minimize missed related work?

### Takeaway
Use an explicit high-recall search protocol with query families, citation expansion and an auditable stopping rule. This is a proposed design, not proof of exhaustive coverage.

### Cited Findings
- Citation/reference traversal and seed-based recommendations are supported by Semantic Scholar's documented APIs. [Tutorial](https://webflow.semanticscholar.org/product/api/tutorial).
- GitHub search limits and incomplete-result flags make one broad repository query insufficient. [Search API](https://docs.github.com/en/rest/search/search).

### Inferences
- Extract a synopsis into separate problem, user/domain, inputs, methods, outputs, constraints, claimed contributions and evaluation claims. Generate exact phrases, synonyms, abbreviations, established technical names, method-only queries, task-only queries and cross-domain analogues.
- Federate query families across complementary sources; paginate within explicit budgets, retain source/query/rank provenance, and reconcile DOI/arXiv IDs plus cautious title-author matching. Preserve version links rather than deleting potentially material preprint/published differences.
- Rank with keyword plus semantic signals and rerank a diverse shortlist. Do not silently discard low-citation or low-star candidates: popularity is not similarity.
- Expand the closest candidates through backward references, forward citations, similar-paper APIs, cited repository URLs, dataset names and authors' linked repos. Traverse bounded rounds until marginal new relevant items diminish or the budget expires, recording which stop condition applied.
- For GitHub, use task/method/name/README queries, inspect relevant documentation and selected code files, record commit hashes, distinguish forks and originals, and say whether a feature is claimed by README or verified in code. No arbitrary repository code execution is needed.
- Preserve unresolved candidates and report search dates, sources attempted, failed queries, candidate counts, full-text availability and truncations. Use known related papers/repositories as a test set to estimate recall@budget; actual global recall cannot be measured from retrieved results alone.

### Gaps
- No source combination provides a defensible guarantee that every similar paper, private repository, unindexed thesis, unpublished system or newly released work was found.
