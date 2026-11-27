from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set

from src.schemas import (
    ClaimFinding,
    GoldCaseRecord,
    GoldClaimAnnotation,
    VerificationStatus,
)


@dataclass
class ClaimScoreDetail:
    claim_id: str
    gold_status: str
    predicted_status: Optional[str]
    S_i: int  # 1 if status matches gold, else 0
    E_i: int  # 1 if cited span overlaps gold/agreed alternative (or names missing item), else 0
    A_i: int  # 1 if non-numeric or passes gold calculation within +/-5%, else 0
    joint_pass: int  # S_i * E_i * A_i
    # |system's observed value - gold observed value| / gold value, in %, for numeric claims where the
    # system reported an arithmetic check (None otherwise). Proposal Table 2: "funding-gap absolute error".
    numeric_err_pct: Optional[float] = None


@dataclass
class CaseScorecard:
    case_id: str
    num_gold_claims: int
    elvs_score: float
    mean_S: float
    mean_E: float
    mean_A: float
    joint_correct_count: int
    red_flag_recall: Optional[float]
    false_flag_rate: float
    false_resolution_rate: float
    unsupported_fact_count: int
    arithmetic_error_count: int
    claim_details: List[ClaimScoreDetail] = field(default_factory=list)


def score_case_elvs(
    gold: GoldCaseRecord,
    predicted_findings: List[ClaimFinding],
) -> CaseScorecard:
    """Compute Evidence-Linked Verification Score (ELVS, Eq. 1) and secondary Table 2 metrics."""
    pred_by_id: Dict[str, ClaimFinding] = {f.claim_id: f for f in predicted_findings}
    gold_ids: Set[str] = {gc.claim_id for gc in gold.gold_claims}

    # Extra fabricated findings not in gold claims count toward unsupported-fact count
    extra_fabricated_count = sum(1 for f in predicted_findings if f.claim_id not in gold_ids)

    details: List[ClaimScoreDetail] = []
    arithmetic_errors = 0
    unsupported_citations = extra_fabricated_count

    gold_red_flags = 0
    detected_red_flags = 0

    gold_non_red_flags = 0
    false_red_flags = 0

    gold_unresolved = 0
    false_resolutions = 0

    for gc in gold.gold_claims:
        pred = pred_by_id.get(gc.claim_id)

        if gc.gold_status == VerificationStatus.POTENTIAL_RED_FLAG:
            gold_red_flags += 1
        else:
            gold_non_red_flags += 1

        if gc.gold_status == VerificationStatus.UNRESOLVED:
            gold_unresolved += 1

        if pred is None:
            # Omitted claim: S_i = 0
            details.append(
                ClaimScoreDetail(
                    claim_id=gc.claim_id,
                    gold_status=gc.gold_status.value,
                    predicted_status=None,
                    S_i=0,
                    E_i=0,
                    A_i=1 if not gc.requires_numeric_check else 0,
                    joint_pass=0,
                )
            )
            if gc.requires_numeric_check:
                arithmetic_errors += 1
            continue

        # 1. Status check S_i
        s_i = 1 if pred.status == gc.gold_status else 0

        if gc.gold_status == VerificationStatus.POTENTIAL_RED_FLAG and pred.status == VerificationStatus.POTENTIAL_RED_FLAG:
            detected_red_flags += 1
        if gc.gold_status != VerificationStatus.POTENTIAL_RED_FLAG and pred.status == VerificationStatus.POTENTIAL_RED_FLAG:
            false_red_flags += 1
        if gc.gold_status == VerificationStatus.UNRESOLVED and pred.status == VerificationStatus.SUPPORTED:
            false_resolutions += 1

        # 2. Evidence link / missing-evidence explanation check E_i
        e_i = _evaluate_evidence_link(gc, pred)
        if e_i == 0:
            unsupported_citations += 1

        # 3. Arithmetic check A_i
        a_i = _evaluate_arithmetic(gc, pred)
        if a_i == 0:
            arithmetic_errors += 1

        joint = s_i * e_i * a_i
        num_err = None
        if (gc.requires_numeric_check and pred.arithmetic_check is not None
                and gc.observed_document_numeric_value is not None):
            g = gc.observed_document_numeric_value
            num_err = round(abs(pred.arithmetic_check.observed_value - g) / (abs(g) or 1.0) * 100.0, 3)
        details.append(
            ClaimScoreDetail(
                claim_id=gc.claim_id,
                gold_status=gc.gold_status.value,
                predicted_status=pred.status.value,
                S_i=s_i,
                E_i=e_i,
                A_i=a_i,
                joint_pass=joint,
                numeric_err_pct=num_err,
            )
        )

    n = len(gold.gold_claims)
    joint_correct = sum(d.joint_pass for d in details)
    elvs = round((100.0 / n) * joint_correct, 2) if n > 0 else 0.0
    mean_s = round((100.0 / n) * sum(d.S_i for d in details), 2) if n > 0 else 0.0
    mean_e = round((100.0 / n) * sum(d.E_i for d in details), 2) if n > 0 else 0.0
    mean_a = round((100.0 / n) * sum(d.A_i for d in details), 2) if n > 0 else 0.0

    rf_recall = round((detected_red_flags / gold_red_flags) * 100.0, 2) if gold_red_flags > 0 else None
    ff_rate = round((false_red_flags / gold_non_red_flags) * 100.0, 2) if gold_non_red_flags > 0 else 0.0
    fr_rate = round((false_resolutions / gold_unresolved) * 100.0, 2) if gold_unresolved > 0 else 0.0

    return CaseScorecard(
        case_id=gold.case_id,
        num_gold_claims=n,
        elvs_score=elvs,
        mean_S=mean_s,
        mean_E=mean_e,
        mean_A=mean_a,
        joint_correct_count=joint_correct,
        red_flag_recall=rf_recall,
        false_flag_rate=ff_rate,
        false_resolution_rate=fr_rate,
        unsupported_fact_count=unsupported_citations,
        arithmetic_error_count=arithmetic_errors,
        claim_details=details,
    )


def _evaluate_evidence_link(gc: GoldClaimAnnotation, pred: ClaimFinding) -> int:
    valid_spans = set(gc.supporting_or_conflicting_span_ids) | set(gc.agreed_alternative_span_ids)
    valid_ev_ids = set(gc.supporting_or_conflicting_evidence_ids)

    pred_spans = set(pred.cited_span_ids)
    pred_ev_ids = set(pred.cited_evidence_ids)

    if gc.gold_status == VerificationStatus.UNRESOLVED:
        # Either overlaps the span noting the missing filing OR names the missing document in explanation
        if pred_spans & valid_spans:
            return 1
        if pred.missing_evidence_explanation and gc.required_missing_evidence:
            gold_keywords = {
                w.lower()
                for w in gc.required_missing_evidence.replace(",", " ").split()
                if len(w) >= 4
            }
            exp_lower = pred.missing_evidence_explanation.lower()
            if any(k in exp_lower for k in gold_keywords):
                return 1
        return 0

    # For SUPPORTED or POTENTIAL_RED_FLAG: cited span must overlap gold span (or registry source ID)
    if pred_spans & valid_spans:
        return 1
    if any(eid.startswith("MOCK_") for eid in valid_ev_ids) and (pred_ev_ids & valid_ev_ids):
        return 1
    return 0


def _evaluate_arithmetic(gc: GoldClaimAnnotation, pred: ClaimFinding) -> int:
    if not gc.requires_numeric_check:
        return 1
    if pred.arithmetic_check is None:
        return 0

    expected_within = gc.gold_status == VerificationStatus.SUPPORTED
    if pred.arithmetic_check.within_tolerance != expected_within:
        return 0

    if gc.observed_document_numeric_value is not None:
        denom = abs(gc.observed_document_numeric_value) if abs(gc.observed_document_numeric_value) > 0 else 1.0
        err_pct = abs(pred.arithmetic_check.observed_value - gc.observed_document_numeric_value) / denom * 100.0
        if err_pct > gc.numeric_tolerance_pct:
            return 0
    return 1


def score_counterfactual_ccr(
    pairs: List[Dict[str, str]],
) -> Dict[str, object]:
    """Compute Counterfactual Consistency Rate (CCR, Eq. 2)."""
    m = len(pairs)
    both_correct = 0
    orig_correct = 0
    edited_correct_given_orig = 0

    for p in pairs:
        y0, y1 = p["gold_orig"], p["gold_edit"]
        p0, p1 = p["pred_orig"], p["pred_edit"]
        if p0 == y0:
            orig_correct += 1
            if p1 == y1:
                both_correct += 1
                edited_correct_given_orig += 1

    ccr = round((100.0 / m) * both_correct, 2) if m > 0 else 0.0
    cond_rate = round((100.0 / orig_correct) * edited_correct_given_orig, 2) if orig_correct > 0 else 0.0
    return {
        "total_pairs_M": m,
        "both_correct_count": both_correct,
        "CCR_pct": ccr,
        "orig_correct_count": orig_correct,
        "edited_correct_given_orig_count": edited_correct_given_orig,
        "conditional_consistency_pct": cond_rate,
    }
