from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.eval import score_case_elvs  # noqa: E402
from src.harness.completion_gate import CitationCompletionGate  # noqa: E402
from src.schemas import (  # noqa: E402
    ArithmeticCheckResult,
    ClaimFinding,
    ClientPacket,
    GoldCaseRecord,
)
from src.tools import VerificationToolbox  # noqa: E402


def load_case(case_id: str) -> tuple[ClientPacket, GoldCaseRecord]:
    dev_dir = ROOT_DIR / "data" / "cases" / "dev"
    packet = ClientPacket.model_validate_json((dev_dir / f"{case_id}_packet.json").read_text(encoding="utf-8"))
    gold = GoldCaseRecord.model_validate_json((dev_dir / f"{case_id}_gold.json").read_text(encoding="utf-8"))
    return packet, gold


def demo_tools() -> None:
    print("=" * 78)
    print("PART 1: LIVE DEMO OF THE 6 DETERMINISTIC VERIFICATION TOOLS")
    print("=" * 78)

    # --- Case DEV_01: Realistic 35% Post-Tax Savings Rate + Property Reconciliation ---
    p1, _ = load_case("DEV_01")
    tb1 = VerificationToolbox(p1)
    calc1 = tb1.calc_wealth_timeline(
        annual_gross_salary_hkd=1800000.0,
        annual_tax_payable_hkd=240000.0,
        tenure_years=3.0,
        assumed_savings_rate=0.35,
        claimed_accumulated_savings_hkd=1650000.0,
        documented_bank_savings_hkd=1650000.0,
        property_sale_gross_hkd=7600000.0,
        redeemed_mortgage_hkd=3100000.0,
        property_purchase_price_hkd=14500000.0,
        new_mortgage_principal_hkd=8700000.0,
    )
    print("\n[DEV_01] Tool 4 (`calc_wealth_timeline`) Output:")
    print(json.dumps(calc1, indent=2))

    # --- Case DEV_02: Payslip vs IRD Tax Mismatch + Impossible 98.6% Savings Rate + 6.25M Gap ---
    p2, _ = load_case("DEV_02")
    tb2 = VerificationToolbox(p2)
    cons2 = tb2.check_consistency(
        check_name="Declared 2024/25 Salary vs IRD Notice of Assessment",
        claimed_value=2400000.0,
        evidence_value=960000.0,
    )
    calc2 = tb2.calc_wealth_timeline(
        annual_gross_salary_hkd=960000.0,
        annual_tax_payable_hkd=108200.0,
        tenure_years=5.0,
        assumed_savings_rate=0.50,
        claimed_accumulated_savings_hkd=4200000.0,
        documented_bank_savings_hkd=2150000.0,
        property_purchase_price_hkd=16800000.0,
        new_mortgage_principal_hkd=8400000.0,
    )
    print("\n[DEV_02] Tool 5 (`check_consistency`) on Salary vs IRD Tax Return:")
    print(json.dumps(cons2, indent=2))
    print("\n[DEV_02] Tool 4 (`calc_wealth_timeline`) on Savings Rate & Property Equity Gap:")
    print(json.dumps(calc2, indent=2))

    # --- Case DEV_03: Company Registry Conflict + Benign 1.9% Allowance + Property Title Conflict ---
    p3, _ = load_case("DEV_03")
    tb3 = VerificationToolbox(p3)
    comp3 = tb3.lookup_company(
        company_name="Kowloon Apex Tech Advisory Limited",
        claimed_employment_start_year=2021,
    )
    cons3 = tb3.check_consistency(
        check_name="Victoria Peak Surgical Salary vs IRD Assessment (Medical Allowance Adjustment)",
        claimed_value=1260000.0,
        evidence_value=1236000.0,
    )
    prop3 = tb3.lookup_property(
        property_id="PR-NT-3319",
        expected_owner_or_vendor="CLIENT_HK_003",
    )
    print("\n[DEV_03] Tool 2 (`lookup_company`) on Kowloon Apex Tech:")
    print(json.dumps(comp3, indent=2))
    print("\n[DEV_03] Tool 5 (`check_consistency`) on Benign 1.90% Tax Allowance Difference:")
    print(json.dumps(cons3, indent=2))
    print("\n[DEV_03] Tool 3 (`lookup_property`) on YOHO Town Sale Claim:")
    print(json.dumps(prop3, indent=2))


def demo_gate_and_elvs_scorer() -> None:
    print("\n" + "=" * 78)
    print("PART 2: CITATION GATE & ELVS SCORER DEMO ACROSS DEV_01, DEV_02, DEV_03")
    print("=" * 78)

    for case_id in ["DEV_01", "DEV_02", "DEV_03"]:
        packet, gold = load_case(case_id)
        tb = VerificationToolbox(packet)
        gate = CitationCompletionGate(packet)

        # Simulate System C verified findings using deterministic tools
        simulated_findings: list[ClaimFinding] = []
        for gc in gold.gold_claims:
            arith = None
            if gc.requires_numeric_check and gc.expected_numeric_value and gc.observed_document_numeric_value is not None:
                res = tb.check_consistency(
                    check_name=f"Check {gc.claim_id}",
                    claimed_value=gc.expected_numeric_value,
                    evidence_value=gc.observed_document_numeric_value,
                )
                arith = ArithmeticCheckResult(
                    check_name=res["check_name"],
                    expected_value=res["claimed_value"],
                    observed_value=res["evidence_value"],
                    relative_diff_pct=res["relative_diff_pct"],
                    within_tolerance=res["within_tolerance"],
                    formula_used=res["formula_used"],
                )

            simulated_findings.append(
                ClaimFinding(
                    claim_id=gc.claim_id,
                    extracted_claim=gc.gold_claim,
                    status=gc.gold_status,
                    rationale=gc.adjudication_notes or "Verified via deterministic tools.",
                    cited_evidence_ids=gc.supporting_or_conflicting_evidence_ids,
                    cited_span_ids=gc.supporting_or_conflicting_span_ids,
                    missing_evidence_explanation=gc.required_missing_evidence,
                    arithmetic_check=arith,
                )
            )

        passed, violations, checked_findings = gate.validate_and_enforce(simulated_findings)
        scorecard = score_case_elvs(gold, checked_findings)
        print(
            f"\n[{case_id}] Gate Passed: {passed} (Violations: {len(violations)}) | "
            f"ELVS: {scorecard.elvs_score:.1f}/100.0 "
            f"(S={scorecard.mean_S:.0f}%, E={scorecard.mean_E:.0f}%, A={scorecard.mean_A:.0f}%) | "
            f"Red-Flag Recall: {scorecard.red_flag_recall}% | "
            f"Arithmetic Errors: {scorecard.arithmetic_error_count}"
        )


if __name__ == "__main__":
    demo_tools()
    demo_gate_and_elvs_scorer()
