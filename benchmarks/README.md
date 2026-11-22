# Synovate development dataset

The public repository includes the prepared inputs. Regeneration and local scoring require the private evaluator manifest and source material from the original workspace.

The allowlist consists of `inputs/synopsis-01.pdf`, `inputs/synopsis-02.pdf` and `inputs/synopsis-03.pdf`. The matching Markdown files are separate text fixtures. The production API and worker load one submitted file by ID and do not scan this workspace. Do not upload the evaluator directory or root Perplexity responses as synopses.

Regenerate with `python scripts/curate_dataset.py`. The script reads both originals for provenance, derives student material from Part 1 of response 2, and extracts the private key separately. The evaluator manifest records byte hashes, original line ranges, rubric version, provisional claim-level findings and the correction mapping. These cases are development examples, and their judgments are provisional.

## Curation changes

- Normalize escaped Markdown and spacing entities.
- Replace unrelated citation targets by intended source at each affected passage. Use separate sources for multi-paper paragraphs and dataset documentation where appropriate.
- Correct the Huet DOI, NAB paper link and Tiny Anomaly Lab attribution. Treat repository README statements as documentation.
- Convert the diagram specifications into vector flow figures and retain Markdown text variants for nonvisual tests.
- Preserve each proposed method, including threshold selection and dependence on annotated event boundaries.

The benchmark uses no immutable code claims from the dossier. A live repository comparison pins the fetched README to a commit before quoting it. Source identity and discovery recall are separate measurements.

After the live smoke gates and single-synopsis review, submit one allowlisted PDF in each mode. Set `SYNOVATE_RESEARCH_MODE` to `fixed` or `hybrid` in the shell used for both submission and worker startup. Use the same models, rubric and ceilings. Collect results with `python benchmarks/score.py synopsis-01.pdf --fixed FIXED_RUN_ID --hybrid HYBRID_RUN_ID`. The scorer reads stored reports and the private manifest locally.

