> Historical connector observations. Workflow 3 uses compatible provider fallback, nonblocking usage accounting and safe public HTTPS PDF acquisition. See [PROTOTYPE_ARCHITECTURE.md](../PROTOTYPE_ARCHITECTURE.md) and the latest [implementation status](../../IMPLEMENTATION_STATUS.md) for current validation. Old cap/smoke requirements below no longer apply.

# Connector verification

2026-11-21, Asia/Calcutta. Checks used public source identities, a synthetic diagram for model generation and sanitized status output.

| Connector | Verified on the live service | Limits and pending checks |
| --- | --- | --- |
| Direct Gemini | `models.get` lists `generateContent` for `gemini-3.5-flash-lite` under the configured credentials. `countTokens` passed and live generation returned the expected structured label from a raster diagram in a native PDF. | The smoke ledger holds a USD 0.001693 paid-rate estimate. Free-project billing status remains unknown. |
| OpenRouter | The configured key passed the non-resetting USD 2 cap policy. Streaming requests to `deepseek/deepseek-v4.1-flash-1017` on `deepinfra/fp8` passed the structured image smoke and completed the analysis stages of a public three-page evaluation after a checkpoint resume. | The public sample produced checked findings and both reports. The evidence did not support a final verdict. |
| ACL Anthology | Downloaded the published PDF and identified and downloaded its linked public supplementary PDF through the application connector. | Supplement inspection is limited to a single PDF and up to three pages. Gemini interpretation is pending. |
| OpenAlex | Direct DOI, keyword, and semantic requests each returned the target affiliation paper. The allowance endpoint verified free balance before the search requests. | Cached PDF requests use separate allowance reservations. Archive retrieval and long PDF readings remain unverified live. |
| Semantic Scholar | Direct arXiv identity returned the target paper. | Keyword discovery returned a rate limit; Recommendations contract is exercised offline. |
| arXiv | The bounded free-text search returned the target work. | Full-text fetch is restricted to an allowlisted arXiv PDF URL. |
| Crossref | DOI lookup resolved the target. | Runtime uses bibliographic search as a complementary retrieval channel. |
| Unpaywall | DOI lookup resolved the target and identified a public access location. | Downloads are limited to fixed supported endpoints. Other available URLs remain unresolved. |
| GitHub | Keyword search returned a bounded first page. All three named READMEs were retrieved at pinned revisions. The Tiny Anomaly Lab license and a selected source excerpt were retrieved by blob ID. | The keyword page did not include Tiny Anomaly Lab. Direct and paper-linked repository seeds complement keyword discovery. Repository inspection is static. |

The check used Huet et al. (DOI `10.1145/3534678.3539339`, arXiv `2206.13167`) for direct lookup and publication discovery, and `tiny anomaly lab` for repository discovery. The pinned GitHub commits were `c28808d7b97a4199643d40ca3163f7c1a99eb793` (Tiny Anomaly Lab), `8d8449858096bbade6a6e70848d05c9cc9b846fe` (Affiliation), and `ea702d75cc2258d9d7dd35ca8e5e2539d71f3140` (NAB).

Primary references used during implementation are [Gemini document understanding](https://ai.google.dev/gemini-api/docs/document-processing), [OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection), [OpenRouter key metadata](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key), [DeepSeek model catalog](https://openrouter.ai/deepseek/deepseek-v4.1-flash-1017), [OpenAlex semantic search](https://help.openalex.org/api/semantic-search/), and [OpenAlex allowance status](https://help.openalex.org/api/authentication/).

