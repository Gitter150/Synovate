from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator
from pydantic_core import PydanticCustomError

Short = Annotated[str, Field(min_length=1, max_length=600)]
Detail = Annotated[str, Field(min_length=1, max_length=8000)]
FindingExplanation = Annotated[str, Field(min_length=1, max_length=2400)]
Notes = Annotated[list[Detail], Field(max_length=64)]
Ids = Annotated[list[Short], Field(max_length=12)]
Criterion = Literal["problem", "contribution", "technical", "feasibility", "evaluation"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Claim(Record):
    text: Detail
    locator: Annotated[int, Field(ge=1, le=20000)]
    kind: Literal["objective", "method", "constraint", "outcome", "contribution"]
    origin: Literal["explicit", "inferred"]
    passage: str = Field(max_length=8000)



class Visual(Record):
    page: Annotated[int, Field(ge=1, le=3)]
    kind: Literal["diagram", "table", "chart", "equation", "other"]
    description: Detail
    labels: Annotated[list[Short], Field(max_length=256)]
    edges: Annotated[list[Short], Field(max_length=256)]
    uncertainty: Annotated[list[Short], Field(max_length=64)]



class Section(Record):
    name: Short
    locator: Annotated[int, Field(ge=1, le=20000)]
    summary: Detail


class Proposal(Record):
    title: Short
    summary: Detail
    sections: Annotated[list[Section], Field(max_length=64)]
    claims: Annotated[list[Claim], Field(min_length=1, max_length=128)]
    visuals: Annotated[list[Visual], Field(max_length=64)]
    contradictions: Notes
    unknowns: Notes

    @model_validator(mode="after")
    def check_document_locators(self, info: ValidationInfo):
        context = info.context or {}
        if (limit := context.get("locator_limit")) is None:
            return self
        if any(item.locator > limit for item in [*self.claims, *self.sections]) or any(
            context["medium"] != "pdf" or item.page > limit for item in self.visuals
        ):
            raise PydanticCustomError("intake_locator", "An observation points outside the synopsis.")
        return self


class Query(Record):
    source: Literal["semantic", "openalex", "scholar", "arxiv", "github", "crossref"]
    terms: Annotated[str, Field(min_length=3, max_length=2000)]


class DiscoveryQuery(Query):
    terms: Annotated[str, Field(min_length=3, max_length=250)]
    evidence: Short


class Plan(Record):
    queries: Annotated[list[DiscoveryQuery], Field(min_length=1, max_length=12)]


class Comparison(Record):
    claim: Short
    work: Short
    relationship: Literal["overlap", "partial_overlap", "supported_difference", "unknown"]
    reason: Detail
    evidence: Ids
    uncertainty: Notes
    shared_feature: "SharedFeature | None" = Field(description="Quoted evidence from both documents for a shared feature, otherwise null.")
    documented_contrast: "SharedFeature | None" = Field(description="Quoted affirmative descriptions from both documents for a contrast, otherwise null.")

    @model_validator(mode="after")
    def require_comparison_proof(self):
        if self.relationship != "unknown" and not (self.shared_feature or self.documented_contrast):
            raise PydanticCustomError("comparison_proof", "A resolved comparison needs two-sided quoted or visual evidence.")
        return self


class Finding(Record):
    assessment: Literal["sound", "revision", "substantial_defect", "uncertain"]
    reason: Detail
    evidence: Ids
    assumptions: Notes
    observed_anchor: Short | None = None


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


class ReadingRequest(Record):
    claim: Short
    document: Literal["paper", "supplement"] = "paper"
    page: int = Field(ge=1, le=120)
    question: FindingExplanation


class Analysis(Record):
    comparisons: Annotated[list[Comparison], Field(max_length=18)]
    gaps: Notes
    candidates: Annotated[list[Candidate], Field(max_length=3)]
    follow_up: Annotated[list[Query], Field(max_length=3)]
    reading_requests: list[ReadingRequest] = Field(default_factory=list, max_length=4)


class CandidateProposals(Record):
    candidates: list[Candidate] = Field(max_length=2)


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
    reason: Detail
    originality: Detail
    engineering: Detail
    education: Detail
    judgments: "RubricFindings"
    candidates: Annotated[list[CandidateFinding], Field(max_length=3)]
    unresolved: Notes


class RubricFindings(Record):
    problem: Finding
    contribution: Finding
    technical: Finding
    feasibility: Finding
    evaluation: Finding


class Support(Record):
    assertion: Short
    status: Literal["supported", "partially_supported", "unsupported", "uncertain"]
    reason: Detail


class QualifiedInference(Record):
    assertion: Short
    text: Annotated[str, Field(min_length=1, max_length=1600)]
    evidence: Ids


class AssertionVerification(Record):
    findings: Annotated[list[Support], Field(max_length=32)]
    qualified_inferences: Annotated[list[QualifiedInference], Field(max_length=3)]


class SharedFeature(Record):
    feature: Short
    synopsis_quote: str = Field(max_length=4000)
    synopsis_evidence: Short
    source_quote: str = Field(max_length=4000)
    source_evidence: Short


class CheckedComparison(Record):
    assertion: Short
    relationship: Literal["overlap", "partial_overlap", "supported_difference", "unknown"]
    reason: FindingExplanation
    evidence: Ids
    shared_feature: SharedFeature | None = None
    documented_contrast: SharedFeature | None = None


class ComparisonVerification(Record):
    comparisons: Annotated[list[CheckedComparison], Field(max_length=18)]


class ResolvedCriterion(Record):
    criterion: Criterion
    reason: FindingExplanation
    synopsis_evidence: Annotated[list[Short], Field(min_length=1, max_length=5)]


class RubricDefect(Record):
    anchor_type: Literal["quotation", "visual", "omission"]
    anchor: Annotated[str, Field(min_length=1, max_length=2400)]
    consequence: FindingExplanation


class RubricCriterion(Record):
    status: Literal["sound", "defect", "uncertain"]
    reason: FindingExplanation
    synopsis_evidence: Annotated[list[Short], Field(max_length=5)]
    defect: RubricDefect | None = None

    @model_validator(mode="after")
    def validate_outcome(self):
        if (self.status == "defect") != (self.defect is not None):
            raise PydanticCustomError("criterion_outcome", "A defect finding must include its supporting details")
        if self.status != "uncertain" and not self.synopsis_evidence:
            raise PydanticCustomError("criterion_evidence", "A resolved finding must cite the synopsis")
        return self


class RubricVerification(Record):
    problem: RubricCriterion
    contribution: RubricCriterion
    technical: RubricCriterion
    feasibility: RubricCriterion
    evaluation: RubricCriterion


class PanelAssessment(Record):
    """The only full rubric assessment in a new evaluation."""
    originality: Detail
    engineering: Detail
    education: Detail
    judgments: RubricVerification
    contribution_basis: Literal["educational", "engineering", "scientific", "unresolved"]
    material_comparisons: list[Short] = Field(default_factory=list, max_length=32)
    candidates: list[CandidateFinding] = Field(default_factory=list, max_length=3)
    unresolved: Notes


class ReferenceAnswerUse(Record):
    role: Literal["operational_output", "calibration_or_evaluation", "offline_baseline", "unclear"]
    reference_quote: FindingExplanation
    reference_evidence: Annotated[Short, Field(description="Synopsis evidence ID supporting the reference answer description.")]
    use_quote: FindingExplanation
    use_evidence: Annotated[Short, Field(description="Synopsis evidence ID supporting how those answers are used.")]


class ConfirmedDefect(ResolvedCriterion):
    concern_id: Short
    anchor_type: Literal["quotation", "visual", "omission"] | None = None
    anchor: Annotated[str, Field(min_length=1, max_length=2400)] | None = None
    consequence: FindingExplanation
    materiality: Literal["breaks_commitment", "overstates_claim", "optional_improvement"]
    repair: FindingExplanation
    core_commitment: FindingExplanation
    core_effect: FindingExplanation
    repair_impact: Literal[
        "narrow_claim", "adjust_existing_design", "replace_central_mechanism", "replace_core_objective", "unresolved"
    ]
    central_evidence: Annotated[Short, Field(description="Synopsis evidence ID supporting the core commitment.")]
    reference_answer_use: ReferenceAnswerUse | None = None

    @model_validator(mode="after")
    def validate_anchor(self, info: ValidationInfo):
        provisional = (info.context or {}).get("provisional_concerns", ())
        if self.concern_id in provisional and (not self.anchor or not self.anchor_type):
            raise PydanticCustomError(
                "repair_anchor", "A provisional concern requires both anchor and anchor_type"
            )
        return self


class DefectCheck(Record):
    sound: Annotated[list[ResolvedCriterion], Field(max_length=5)]
    defects: Annotated[list[ConfirmedDefect], Field(max_length=5)]


class ConcernDecision(ResolvedCriterion):
    concern_id: Short
    decision: Literal["confirmed", "dismissed", "unresolved"]
    defect: ConfirmedDefect | None = None

    @model_validator(mode="after")
    def check_decision(self):
        if (self.decision == "confirmed") != (self.defect is not None):
            raise PydanticCustomError("concern_decision", "Only a confirmed concern has repair details")
        if self.defect and (self.defect.concern_id != self.concern_id or self.defect.criterion != self.criterion):
            raise PydanticCustomError("concern_decision", "Repair details must identify the same concern")
        return self


class MaterialChallenge(Record):
    findings: list[ConcernDecision] = Field(max_length=10)


class WorkSelection(Record):
    work: Short
    claims: list[Short] = Field(min_length=1, max_length=32)
    reason: FindingExplanation


class ReadingShortlist(Record):
    selected: list[WorkSelection] = Field(max_length=18)


class CounterevidenceFinding(ResolvedCriterion):
    concern_id: Short
    decision: Literal["confirmed", "dismissed", "unresolved"]


class CounterevidenceAudit(Record):
    findings: Annotated[list[CounterevidenceFinding], Field(max_length=10)]


class NoveltyDirection(Record):
    mechanism: FindingExplanation
    experiment: FindingExplanation
    synopsis_evidence: Short
    synopsis_quote: FindingExplanation
    sources: Annotated[list[Short], Field(max_length=3)]


class NoveltyDirections(Record):
    ideas: Annotated[list[NoveltyDirection], Field(max_length=1)]


class Probe(Record):
    label: Short


class VisualCheck(Record):
    confirmed: list[Short] = Field(max_length=128)
    uncertainties: Notes
    transcription: dict[str, str] = Field(default_factory=dict)
