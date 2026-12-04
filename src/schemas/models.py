from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

try:
    from pydantic import BaseModel, Field  # type: ignore

    HAS_PYDANTIC = True
except ImportError:
    HAS_PYDANTIC = False


class SourceType(str, Enum):
    EMPLOYMENT = "employment"
    PROPERTY_PURCHASE = "property_purchase"
    PROPERTY_SALE = "property_sale"
    BUSINESS_SALE = "business_sale"
    INVESTMENT_INCOME = "investment_income"


class VerificationStatus(str, Enum):
    SUPPORTED = "supported"
    UNRESOLVED = "unresolved"
    POTENTIAL_RED_FLAG = "potential_red_flag"


class DocumentType(str, Enum):
    NARRATIVE_DECLARATION = "narrative_declaration"
    PAYSLIP = "payslip"
    TAX_ASSESSMENT = "tax_assessment"
    BANK_STATEMENT = "bank_statement"
    EMPLOYMENT_CONTRACT = "employment_contract"
    PROPERTY_ASSIGNMENT = "property_assignment"
    PROVISIONAL_ASP = "provisional_asp"
    MORTGAGE_STATEMENT = "mortgage_statement"
    SHARE_PURCHASE_AGREEMENT = "share_purchase_agreement"
    BROKERAGE_STATEMENT = "brokerage_statement"
    OTHER = "other_document"  # officer uploads that fit no listed type (evidence tier T3 by default)


@dataclass
class EvidenceSpan:
    span_id: str
    evidence_id: str
    start_char: int
    end_char: int
    text: str
    section_label: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EvidenceSpan":
        return cls(
            span_id=str(data["span_id"]),
            evidence_id=str(data["evidence_id"]),
            start_char=int(data["start_char"]),
            end_char=int(data["end_char"]),
            text=str(data["text"]),
            section_label=data.get("section_label"),
        )


@dataclass
class EvidenceDocument:
    evidence_id: str
    doc_type: DocumentType
    title: str
    raw_text: str
    issue_date: Optional[str] = None
    spans: List[EvidenceSpan] = field(default_factory=list)
    structured_fields: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EvidenceDocument":
        return cls(
            evidence_id=str(data["evidence_id"]),
            doc_type=DocumentType(data["doc_type"]),
            title=str(data["title"]),
            issue_date=data.get("issue_date"),
            raw_text=str(data["raw_text"]),
            spans=[EvidenceSpan.from_dict(s) for s in data.get("spans", [])],
            structured_fields=dict(data.get("structured_fields", {})),
        )


@dataclass
class ClientMemoryRecord:
    client_id: str
    prior_verification_date: str
    verified_facts: List[str] = field(default_factory=list)
    prior_employer: Optional[str] = None
    prior_annual_income_hkd: Optional[float] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClientMemoryRecord":
        return cls(
            client_id=str(data["client_id"]),
            prior_verification_date=str(data["prior_verification_date"]),
            verified_facts=list(data.get("verified_facts", [])),
            prior_employer=data.get("prior_employer"),
            prior_annual_income_hkd=float(data["prior_annual_income_hkd"])
            if data.get("prior_annual_income_hkd") is not None
            else None,
        )


@dataclass
class ClientPacket:
    case_id: str
    split: str
    scenario_tag: str
    client_id: str
    client_name_masked: str
    declaration_narrative: str
    documents: List[EvidenceDocument] = field(default_factory=list)
    client_memory: Optional[ClientMemoryRecord] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClientPacket":
        if data["split"] not in ("dev", "eval", "test_unseen", "counterfactual", "demo", "officer"):
            raise ValueError(f"Invalid split: {data['split']}")
        mem = data.get("client_memory")
        return cls(
            case_id=str(data["case_id"]),
            split=str(data["split"]),
            scenario_tag=str(data["scenario_tag"]),
            client_id=str(data["client_id"]),
            client_name_masked=str(data["client_name_masked"]),
            declaration_narrative=str(data["declaration_narrative"]),
            documents=[EvidenceDocument.from_dict(d) for d in data.get("documents", [])],
            client_memory=ClientMemoryRecord.from_dict(mem) if mem else None,
        )

    @classmethod
    def model_validate_json(cls, raw_json: str) -> "ClientPacket":
        return cls.from_dict(json.loads(raw_json))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AtomicClaim:
    claim_id: str
    case_id: str
    source_type: SourceType
    persons_entities: List[str]
    time_period: str
    asserted_event: str
    currency: str = "HKD"
    amount: Optional[float] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AtomicClaim":
        return cls(
            claim_id=str(data["claim_id"]),
            case_id=str(data["case_id"]),
            source_type=SourceType(data["source_type"]),
            persons_entities=list(data["persons_entities"]),
            time_period=str(data["time_period"]),
            currency=str(data.get("currency", "HKD")),
            amount=float(data["amount"]) if data.get("amount") is not None else None,
            asserted_event=str(data["asserted_event"]),
        )


@dataclass
class ArithmeticCheckResult:
    check_name: str
    expected_value: float
    observed_value: float
    relative_diff_pct: float
    within_tolerance: bool
    formula_used: str


@dataclass
class ClaimFinding:
    claim_id: str
    extracted_claim: AtomicClaim
    status: VerificationStatus
    rationale: str
    cited_evidence_ids: List[str] = field(default_factory=list)
    cited_span_ids: List[str] = field(default_factory=list)
    cited_excerpts: List[str] = field(default_factory=list)
    missing_evidence_explanation: Optional[str] = None
    arithmetic_check: Optional[ArithmeticCheckResult] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ClaimFinding":
        """Rebuild a finding saved with asdict() (used to re-score saved runs)."""
        ac = data.get("arithmetic_check")
        return cls(
            claim_id=str(data["claim_id"]),
            extracted_claim=AtomicClaim.from_dict(data["extracted_claim"]),
            status=VerificationStatus(data["status"]),
            rationale=str(data.get("rationale") or ""),
            cited_evidence_ids=list(data.get("cited_evidence_ids") or []),
            cited_span_ids=list(data.get("cited_span_ids") or []),
            cited_excerpts=list(data.get("cited_excerpts") or []),
            missing_evidence_explanation=data.get("missing_evidence_explanation"),
            arithmetic_check=ArithmeticCheckResult(**ac) if ac else None,
        )


@dataclass
class ToolCallLog:
    step_idx: int
    tool_name: str
    arguments: Dict[str, Any]
    output_summary: str
    latency_ms: float


@dataclass
class CaseState:
    case_id: str
    system_variant: str
    model_id: str
    extracted_claims: List[AtomicClaim] = field(default_factory=list)
    open_questions: List[str] = field(default_factory=list)
    tool_logs: List[ToolCallLog] = field(default_factory=list)
    findings: List[ClaimFinding] = field(default_factory=list)
    gate_passed: bool = False
    gate_violations: List[str] = field(default_factory=list)
    draft_memo: Optional[str] = None
    total_tokens: int = 0
    wall_clock_seconds: float = 0.0
    estimated_cost_usd: float = 0.0
    prompt_trace: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GoldClaimAnnotation:
    claim_id: str
    case_id: str
    gold_claim: AtomicClaim
    gold_status: VerificationStatus
    supporting_or_conflicting_evidence_ids: List[str] = field(default_factory=list)
    supporting_or_conflicting_span_ids: List[str] = field(default_factory=list)
    agreed_alternative_span_ids: List[str] = field(default_factory=list)
    required_missing_evidence: Optional[str] = None
    requires_numeric_check: bool = False
    expected_numeric_value: Optional[float] = None
    observed_document_numeric_value: Optional[float] = None
    numeric_tolerance_pct: float = 5.0
    annotator_1_status: Optional[VerificationStatus] = None
    annotator_2_status: Optional[VerificationStatus] = None
    adjudication_notes: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GoldClaimAnnotation":
        a1 = data.get("annotator_1_status")
        a2 = data.get("annotator_2_status")
        return cls(
            claim_id=str(data["claim_id"]),
            case_id=str(data["case_id"]),
            gold_claim=AtomicClaim.from_dict(data["gold_claim"]),
            gold_status=VerificationStatus(data["gold_status"]),
            supporting_or_conflicting_evidence_ids=list(data.get("supporting_or_conflicting_evidence_ids", [])),
            supporting_or_conflicting_span_ids=list(data.get("supporting_or_conflicting_span_ids", [])),
            agreed_alternative_span_ids=list(data.get("agreed_alternative_span_ids", [])),
            required_missing_evidence=data.get("required_missing_evidence"),
            requires_numeric_check=bool(data.get("requires_numeric_check", False)),
            expected_numeric_value=float(data["expected_numeric_value"])
            if data.get("expected_numeric_value") is not None
            else None,
            observed_document_numeric_value=float(data["observed_document_numeric_value"])
            if data.get("observed_document_numeric_value") is not None
            else None,
            numeric_tolerance_pct=float(data.get("numeric_tolerance_pct", 5.0)),
            annotator_1_status=VerificationStatus(a1) if a1 else None,
            annotator_2_status=VerificationStatus(a2) if a2 else None,
            adjudication_notes=data.get("adjudication_notes"),
        )


@dataclass
class GoldCaseRecord:
    case_id: str
    split: str
    scenario_tag: str
    gold_claims: List[GoldClaimAnnotation]
    case_notes: str
    expected_funding_gap_hkd: Optional[float] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "GoldCaseRecord":
        return cls(
            case_id=str(data["case_id"]),
            split=str(data["split"]),
            scenario_tag=str(data["scenario_tag"]),
            gold_claims=[GoldClaimAnnotation.from_dict(c) for c in data.get("gold_claims", [])],
            expected_funding_gap_hkd=float(data["expected_funding_gap_hkd"])
            if data.get("expected_funding_gap_hkd") is not None
            else None,
            case_notes=str(data.get("case_notes", "")),
        )

    @classmethod
    def model_validate_json(cls, raw_json: str) -> "GoldCaseRecord":
        return cls.from_dict(json.loads(raw_json))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
