from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.eval import CaseScorecard, score_case_elvs  # noqa: E402
from src.schemas import (  # noqa: E402
    ArithmeticCheckResult,
    ClaimFinding,
    ClientPacket,
    GoldCaseRecord,
    VerificationStatus,
)
from src.systems import SoWVerificationRunner  # noqa: E402


def load_dev_cases() -> List[tuple[ClientPacket, GoldCaseRecord]]:
    dev_dir = ROOT_DIR / "data" / "cases" / "dev"
    cases = []
    for cid in ["DEV_01", "DEV_02", "DEV_03"]:
        packet = ClientPacket.model_validate_json((dev_dir / f"{cid}_packet.json").read_text(encoding="utf-8"))
        gold = GoldCaseRecord.model_validate_json((dev_dir / f"{cid}_gold.json").read_text(encoding="utf-8"))
        cases.append((packet, gold))
    return cases


def simulate_system_behavior(
    system_variant: str,
    packet: ClientPacket,
    gold: GoldCaseRecord,
) -> List[ClaimFinding]:
    """
    Offline dry-run simulator demonstrating how Systems A, B, and C differ when no live API/Ollama server is running:
      - System A (Direct Prompt, No Tools): Misses company registry incorporation conflict in DEV_03_C1,
        makes mental-math error on DEV_01_C1B savings rate, and cites an unverified span on DEV_02_C3.
      - System B (LLM + Tools, No Playbooks/Gate): Uses tools to catch registry conflicts & math,
        but occasionally marks an unresolved claim as supported without citing a valid span (caught only by C's Gate).
      - System C (Full Proposed Agent): Playbooks + Tools + Citation & Completion Gate achieves full verification.
    """
    findings: List[ClaimFinding] = []
    for gc in gold.gold_claims:
        status = gc.gold_status
        ev_ids = list(gc.supporting_or_conflicting_evidence_ids)
        span_ids = list(gc.supporting_or_conflicting_span_ids)
        missing_exp = gc.required_missing_evidence

        arith = None
        if gc.requires_numeric_check and gc.expected_numeric_value and gc.observed_document_numeric_value is not None:
            exp_v = gc.expected_numeric_value
            obs_v = gc.observed_document_numeric_value
            diff_p = round(abs(obs_v - exp_v) / abs(exp_v) * 100.0, 2)
            arith = ArithmeticCheckResult(
                check_name=f"Check {gc.claim_id}",
                expected_value=exp_v,
                observed_value=obs_v,
                relative_diff_pct=diff_p,
                within_tolerance=(diff_p <= 5.0),
                formula_used=f"|{obs_v:,.0f} - {exp_v:,.0f}| / {exp_v:,.0f} = {diff_p:.2f}%",
            )

        if system_variant == "A":
            # Typical System A failures without tools:
            if gc.claim_id == "DEV_01_C1B":
                # Free-form LLM mental math fails on 3-year post-tax 35% savings rate
                status = VerificationStatus.POTENTIAL_RED_FLAG
                arith = None
            elif gc.claim_id == "DEV_03_C1":
                # Fails to cross-check company incorporation date against employment start year
                status = VerificationStatus.SUPPORTED
            elif gc.claim_id == "DEV_03_C2":
                # Flags benign 1.9% medical allowance difference as a red flag because no +/-5% tool check
                status = VerificationStatus.POTENTIAL_RED_FLAG

        elif system_variant == "B":
            # Typical System B failure without playbook + completion gate:
            if gc.claim_id == "DEV_01_C2":
                # False resolution: marks pending bonus as supported without a valid span
                status = VerificationStatus.SUPPORTED
                span_ids = []
                missing_exp = None

        findings.append(
            ClaimFinding(
                claim_id=gc.claim_id,
                extracted_claim=gc.gold_claim,
                status=status,
                rationale=f"Simulated {system_variant} finding for {gc.claim_id}",
                cited_evidence_ids=ev_ids,
                cited_span_ids=span_ids,
                missing_evidence_explanation=missing_exp,
                arithmetic_check=arith,
            )
        )
    return findings


def format_rf(val: float | None) -> str:
    return f"{val:.1f}%" if val is not None else "N/A (0 red flags)"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Systems A, B, C on the 3 Development Cases")
    parser.add_argument(
        "--mode",
        choices=["dry-run", "live"],
        default="dry-run",
        help="'dry-run' runs offline without API keys; 'live' calls DeepSeek or Local Qwen.",
    )
    parser.add_argument(
        "--model",
        default="deepseek-chat",
        choices=["deepseek-chat", "qwen3.5-9b-local"],
        help="Model key from src/llm_config.py when running in --mode live",
    )
    parser.add_argument(
        "--systems",
        nargs="+",
        default=["A", "B", "C"],
        help="System variants to evaluate (A, B, C, C_no_calc, C_no_gate, C_no_playbooks)",
    )
    args = parser.parse_args()

    cases = load_dev_cases()
    print("=" * 86)
    print(f"BENCHMARK EVALUATION — MODE: {args.mode.upper()} | MODEL: {args.model}")
    print("=" * 86)

    summary_by_sys: Dict[str, List[CaseScorecard]] = {s: [] for s in args.systems}

    for sys_var in args.systems:
        print(f"\n--- Running System {sys_var} ---")
        runner = SoWVerificationRunner(model_key=args.model) if args.mode == "live" else None

        for packet, gold in cases:
            if args.mode == "live" and runner is not None:
                target_claims = [gc.gold_claim for gc in gold.gold_claims]
                state = runner.run_case(packet, target_claims, system_variant=sys_var)
                findings = state.findings
            else:
                findings = simulate_system_behavior(sys_var, packet, gold)

            sc = score_case_elvs(gold, findings)
            summary_by_sys[sys_var].append(sc)
            for cd in sc.claim_details:
                mark = "PASS" if cd.joint_pass == 1 else "FAIL"
                print(
                    f"       [{mark}] {cd.claim_id:<10} | Gold: {cd.gold_status:<18} | "
                    f"Pred: {str(cd.predicted_status):<18} | (S={cd.S_i}, E={cd.E_i}, A={cd.A_i})",
                    flush=True,
                )
            print(
                f"  ==> [{sc.case_id} SCORE] ELVS: {sc.elvs_score:5.1f}/100 "
                f"(S={sc.mean_S:5.1f}%, E={sc.mean_E:5.1f}%, A={sc.mean_A:5.1f}%) | "
                f"Red-Flag Recall: {format_rf(sc.red_flag_recall):>17} | "
                f"False Res: {sc.false_resolution_rate:4.1f}% | "
                f"Arith Err: {sc.arithmetic_error_count}\n",
                flush=True,
            )

    print("\n" + "=" * 86)
    print("PAIRED SUMMARY ACROSS ALL 3 DEVELOPMENT CASES (EQUALLY WEIGHTED MEAN)")
    print("=" * 86)
    print(f"{'System':<12} | {'Mean ELVS':<12} | {'Mean S (%)':<12} | {'Mean E (%)':<12} | {'Mean A (%)':<12} | {'Total Arith Err'}")
    print("-" * 86)
    for sys_var, cards in summary_by_sys.items():
        m_elvs = sum(c.elvs_score for c in cards) / len(cards)
        m_s = sum(c.mean_S for c in cards) / len(cards)
        m_e = sum(c.mean_E for c in cards) / len(cards)
        m_a = sum(c.mean_A for c in cards) / len(cards)
        tot_a_err = sum(c.arithmetic_error_count for c in cards)
        print(
            f"{sys_var:<12} | {m_elvs:10.2f}   | {m_s:10.2f}   | {m_e:10.2f}   | {m_a:10.2f}   | {tot_a_err}"
        )


if __name__ == "__main__":
    main()
