from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Short = Annotated[str, Field(min_length=1, max_length=240)]
Detail = Annotated[str, Field(min_length=1, max_length=1600)]
FindingExplanation = Annotated[str, Field(min_length=1, max_length=480)]
Notes = Annotated[list[Short], Field(max_length=12)]
Ids = Annotated[list[Short], Field(max_length=12)]
Criterion = Literal["problem", "contribution", "technical", "feasibility", "evaluation"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Claim(Record):
    text: Detail
    locator: Annotated[int, Field(ge=1, le=20000)]
    kind: Literal["objective", "method", "constraint", "outcome", "contribution"]
    origin: Literal["explicit", "inferred"]
    passage: str = Field(max_length=800)


class Visual(Record):
    page: Annotated[int, Field(ge=1, le=3)]
    kind: Literal["diagram", "table", "chart", "equation", "other"]
    description: Detail
    labels: Notes
    edges: Notes
    uncertainty: Notes


class Section(Record):
    name: Short
    locator: Annotated[int, Field(ge=1, le=20000)]
    summary: Detail


class Proposal(Record):
    title: Short
    summary: Detail
    sections: Annotated[list[Section], Field(max_length=12)]
    claims: Annotated[list[Claim], Field(min_length=1, max_length=18)]
    visuals: Annotated[list[Visual], Field(max_length=12)]
    contradictions: Notes
    unknowns: Notes


class Query(Record):
    source: Literal["semantic", "openalex", "scholar", "arxiv", "github", "crossref"]
    terms: Annotated[str, Field(min_length=3, max_length=2000)]


class Plan(Record):
    queries: Annotated[list[Query], Field(min_length=1, max_length=12)]


class Comparison(Record):
    claim: Short
    work: Short
    relationship: Literal["overlap", "partial_overlap", "supported_difference", "unknown"]
    reason: Detail
    evidence: Ids
    uncertainty: Notes


class Finding(Record):
    criterion: Criterion
    assessment: Literal["sound", "revision", "substantial_defect", "uncertain"]
    reason: Detail
    evidence: Ids
    assumptions: Notes


class Candidate(Record):
    change: Short
    mechanism: Detail
    motivation: Detail
    evidence: Ids
    queries: Annotated[list[Query], Field(min_length=2, max_length=2)]
    baseline: Short
    data: Short
    metrics: Short
    experiment: Detail
    resources: Detail
    success: Short
    failure: Short
    priority: Literal["required_revision", "optional_enhancement", "redesign"]


class Analysis(Record):
    comparisons: Annotated[list[Comparison], Field(max_length=18)]
    gaps: Notes
    candidates: Annotated[list[Candidate], Field(max_length=3)]
    follow_up: Annotated[list[Query], Field(max_length=3)]


class PriorArtRelation(Record):
    work: Short
    relationship: Literal["overlap", "documented_difference", "unresolved"]
    feature: Short
    evidence: Ids


class CandidateFinding(Record):
    candidate: Short
    status: Literal["established", "adaptation", "potentially_original", "unresolved", "rejected"]
    related: Ids
    distinction: Detail
    prior_art: list[PriorArtRelation] = Field(default_factory=list, max_length=5)


class Review(Record):
    verdict: Literal["acceptable", "needs_revision", "unacceptable"] | None
    reason: Detail
    originality: Detail
    engineering: Detail
    education: Detail
    judgments: Annotated[list[Finding], Field(min_length=5, max_length=5)]
    candidates: Annotated[list[CandidateFinding], Field(max_length=3)]
    unresolved: Notes


class Support(Record):
    assertion: Short
    status: Literal["supported", "partially_supported", "unsupported", "uncertain"]
    reason: Detail


class QualifiedInference(Record):
    assertion: Short
    text: Annotated[str, Field(min_length=1, max_length=640)]
    evidence: Ids


class AssertionVerification(Record):
    findings: Annotated[list[Support], Field(max_length=32)]
    qualified_inferences: Annotated[list[QualifiedInference], Field(max_length=3)]


class SharedFeature(Record):
    feature: Short
    synopsis_quote: FindingExplanation
    synopsis_evidence: Short
    source_quote: FindingExplanation
    source_evidence: Short


class CheckedComparison(Record):
    assertion: Short
    relationship: Literal["overlap", "partial_overlap", "supported_difference", "unknown"]
    reason: FindingExplanation
    evidence: Ids
    shared_feature: SharedFeature | None = None


class ComparisonVerification(Record):
    comparisons: Annotated[list[CheckedComparison], Field(max_length=18)]


class ResolvedCriterion(Record):
    criterion: Criterion
    reason: FindingExplanation
    synopsis_evidence: Annotated[list[Short], Field(min_length=1, max_length=5)]


class ObservedDefect(ResolvedCriterion):
    anchor_type: Literal["quotation", "visual", "omission"]
    anchor: Annotated[str, Field(min_length=1, max_length=360)]
    consequence: FindingExplanation


class RubricVerification(Record):
    sound: Annotated[list[ResolvedCriterion], Field(max_length=5)]
    defects: Annotated[list[ObservedDefect], Field(max_length=5)]


class ReferenceAnswerUse(Record):
    role: Literal["operational_output", "calibration_or_evaluation", "offline_baseline", "unclear"]
    reference_quote: FindingExplanation
    reference_evidence: Short
    use_quote: FindingExplanation
    use_evidence: Short


class ConfirmedDefect(ObservedDefect):
    materiality: Literal["breaks_commitment", "overstates_claim", "optional_improvement"]
    repair: FindingExplanation
    core_commitment: FindingExplanation
    core_effect: FindingExplanation
    repair_impact: Literal[
        "narrow_claim", "adjust_existing_design", "replace_central_mechanism", "replace_core_objective", "unresolved"
    ]
    central_evidence: Short
    reference_answer_use: ReferenceAnswerUse | None = None


class DefectCheck(Record):
    sound: Annotated[list[ResolvedCriterion], Field(max_length=5)]
    defects: Annotated[list[ConfirmedDefect], Field(max_length=5)]


class CounterevidenceFinding(ResolvedCriterion):
    decision: Literal["addressed", "material_gap", "uncertain"]


class CounterevidenceAudit(Record):
    findings: Annotated[list[CounterevidenceFinding], Field(max_length=5)]


class Probe(Record):
    label: Short


class VisualCheck(Record):
    confirmed: list[Short] = Field(max_length=18)
    uncertainties: Notes
    transcription: dict[str, Short] = Field(default_factory=dict)
