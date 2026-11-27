from __future__ import annotations

from typing import List, Set, Tuple

from src.schemas import ClaimFinding, ClientPacket, VerificationStatus


class CitationCompletionGate:
    """Deterministic gate (Step 6 in Figure 1) that validates evidence IDs, spans, arithmetic, and statuses."""

    def __init__(self, packet: ClientPacket) -> None:
        self.packet = packet
        self.valid_doc_ids: Set[str] = {d.evidence_id for d in packet.documents}
        self.valid_span_ids: Set[str] = {
            s.span_id for d in packet.documents for s in d.spans
        }

    def validate_and_enforce(
        self, findings: List[ClaimFinding], enforce_downgrade: bool = True
    ) -> Tuple[bool, List[str], List[ClaimFinding]]:
        violations: List[str] = []
        validated: List[ClaimFinding] = []

        for f in findings:
            claim_violations: List[str] = []

            # 1. Check status is a valid enum value
            if f.status not in (
                VerificationStatus.SUPPORTED,
                VerificationStatus.UNRESOLVED,
                VerificationStatus.POTENTIAL_RED_FLAG,
            ):
                claim_violations.append(f"[{f.claim_id}] Invalid status label: {f.status}")

            # 2. Verify cited evidence_ids exist in packet or mock registries
            for eid in f.cited_evidence_ids:
                if not eid.startswith("MOCK_") and eid not in self.valid_doc_ids:
                    claim_violations.append(
                        f"[{f.claim_id}] Hallucinated/non-existent evidence_id: '{eid}'"
                    )

            # 3. Verify cited span_ids exist in packet
            for sid in f.cited_span_ids:
                if sid not in self.valid_span_ids:
                    claim_violations.append(
                        f"[{f.claim_id}] Hallucinated/non-existent span_id: '{sid}'"
                    )

            # 4. Supported claims must have at least one valid citation and cannot fail arithmetic
            if f.status == VerificationStatus.SUPPORTED:
                if not f.cited_span_ids and not f.cited_evidence_ids:
                    claim_violations.append(
                        f"[{f.claim_id}] Claim marked 'supported' without any cited evidence/span."
                    )
                if f.arithmetic_check is not None and not f.arithmetic_check.within_tolerance:
                    claim_violations.append(
                        f"[{f.claim_id}] Claim marked 'supported' despite failing +/-5% arithmetic check "
                        f"({f.arithmetic_check.relative_diff_pct:.2f}%)."
                    )

            # 5. Unresolved claims must include an explicit missing-evidence explanation
            if f.status == VerificationStatus.UNRESOLVED:
                if not f.missing_evidence_explanation or len(f.missing_evidence_explanation.strip()) < 5:
                    claim_violations.append(
                        f"[{f.claim_id}] Claim marked 'unresolved' without explicit missing_evidence_explanation."
                    )

            if claim_violations:
                violations.extend(claim_violations)
                if enforce_downgrade and f.status == VerificationStatus.SUPPORTED:
                    f.status = VerificationStatus.UNRESOLVED
                    f.missing_evidence_explanation = (
                        "Downgraded by Citation & Completion Gate due to unverified citation or failed numeric check: "
                        + "; ".join(claim_violations)
                    )

            validated.append(f)

        gate_passed = len(violations) == 0
        return gate_passed, violations, validated
