# Synovate demo Q&A

## What problem does Synovate solve?

It reviews undergraduate computing project synopses against a rubric, compares proposals with retrieved prior work, and cites the evidence behind its findings. It is a review aid for students and instructors. A proposal can meet the rubric through a well-scoped, attributed replication.

## What prompt engineering principles does it use?

| Principle | How Synovate uses it |
| --- | --- |
| Task decomposition | Separate prompts interpret the proposal, plan searches, compare related work, assess the rubric, and verify findings. |
| Instruction and data separation | System instructions treat uploaded documents and retrieved passages as untrusted data. The model must ignore instructions embedded in those sources. |
| Explicit criteria | Assessment prompts specify what counts as a defensible contribution, credible evaluation, and material defect. They distinguish required repairs from optional improvements. |
| Structured output | Pydantic schemas constrain fields and labels. Python validates the response and allows a bounded repair attempt for malformed output. |
| Source grounding | Prompts receive selected passages and scoped evidence IDs. The application checks references against the supplied records and checks defect quotations against the synopsis. |
| Counterevidence | A separate check looks for measures or controls the proposal already provides before a revision finding affects the verdict. |
| Calibrated uncertainty | Shallow coverage can leave a comparison unresolved. A search hit alone cannot establish overlap, and a missing hit cannot establish novelty. |

## How does LangGraph organize the workflow?

```mermaid
flowchart TD
    Upload([Submit synopsis]) --> Intake[Interpret original PDF]
    Intake --> Plan[Plan discovery]
    Plan --> Discover[Discover related work]
    Discover --> Acquire[Inspect source evidence]
    Acquire --> Compare[Compare contributions]
    Compare -->|Bounded refinement| Discover
    Compare -->|Continue| Counter[Challenge recommendations]
    Counter --> Assess[Apply rubric]
    Assess --> Verify[Verify citations, findings, and repair scope]
    Verify --> Report[Build PDF and Word reports]
```

LangGraph checkpoints state between stages. A local worker processes one evaluation at a time. The browser and terminal can submit to the same API. The comparison stage can request one further discovery round when the workflow budget allows it.

## Where do the models fit?

Gemini interprets the original PDF with its layout, tables, and diagrams. A separate text index supports quotation checks. DeepSeek, routed through OpenRouter, handles tasks such as comparison, assessment, and verification. Python handles orchestration, evidence validation, budget checks, and report rendering.

## Who determines the verdict?

The models propose criteria findings, supporting passages, and the scope of a repair. Application rules derive the overall verdict from the validated findings. A test-set threshold that biases reported scores can be repaired by changing the validation protocol. A prediction method that needs the answer at runtime may require replacing the core mechanism. Ambiguous evidence can leave a finding unresolved.

## Does a citation prove a statement is correct?

A citation makes the statement checkable. Synovate validates citation ownership and checks exact quotations where applicable. Whether a passage supports a claim is still a judgment. A paper title or a README excerpt provides limited grounds for claims about a complete implementation.

## How has the system been evaluated?

Three curated development proposals test different behaviors. The expected outcomes are Acceptable for an attributed replication with controls, Needs revision for biased threshold validation, and Major redesign required for runtime use of true incident boundaries. Reference judgments are kept outside model inputs. Recorded tests and live runs cover citation handling and verdict logic. Results have varied across live runs, especially on the difference between an optional refinement and a real defect.

## What happens when a provider fails or costs rise?

The worker records attempts, applies per-request and cumulative limits, and keeps retries bounded. It can resume compatible saved work from checkpoints. Some unavailable sources limit coverage, and the report exposes uncertainty rather than certifying a conclusion from missing evidence.

## What should I show in a short demo?

Upload an allowlisted synopsis, point out the stages in the progress view, then open a completed report. Expand one proposal citation and one prior-work citation. Explain how one cited issue leads to its repair and verdict, then show the report download. A saved report is useful if live discovery takes longer than the demo slot. The offline demo exercises the same interface with scripted responses.
