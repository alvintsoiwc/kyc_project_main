"""Run System D (the agentic workflow) on development cases and score it with ELVS.

    python scripts/run_agent.py --scripted                 # offline: scripted policy, no AI (tests the workflow)
    python scripts/run_agent.py --model deepseek-chat      # live agent
    python scripts/run_agent.py --model qwen3.5-9b-local --cases DEV_01
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.agent import AgentRunner  # noqa: E402
from src.eval import score_case_elvs  # noqa: E402
from src.schemas import ClientPacket, GoldCaseRecord  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="deepseek-chat")
    ap.add_argument("--scripted", action="store_true", help="no AI: drive the loop with a fixed heuristic policy")
    ap.add_argument("--cases", nargs="*", default=["DEV_01", "DEV_02", "DEV_03"])
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    runner = AgentRunner(model_key=args.model, scripted=args.scripted, log=lambda m: print("    -> " + m, flush=True))
    scores = []
    for cid in args.cases:
        d = next(x for x in (ROOT / "data" / "cases" / "dev", ROOT / "data" / "cases" / "demo", ROOT / "data" / "cases" / "test")
                 if (x / f"{cid}_packet.json").exists())
        packet = ClientPacket.model_validate_json((d / f"{cid}_packet.json").read_text(encoding="utf-8"))
        gold = GoldCaseRecord.model_validate_json((d / f"{cid}_gold.json").read_text(encoding="utf-8"))
        print(f"\n=== System D · {cid} · {runner.model_id} ===")
        state = runner.run_case(packet, [g.gold_claim for g in gold.gold_claims])
        sc = score_case_elvs(gold, state.findings)
        scores.append(sc.elvs_score)
        for det in sc.claim_details:
            print(f"    {det.claim_id:12} gold={str(det.gold_status):20} pred={str(det.predicted_status):20}"
                  f" S={det.S_i} E={det.E_i} A={det.A_i}")
        print(f"  ELVS {sc.elvs_score:.1f}")
    print(f"\nMean ELVS over {len(scores)} case(s): {sum(scores) / len(scores):.2f}"
          + ("   (scripted policy: tests the workflow, not an AI result)" if args.scripted else ""))


if __name__ == "__main__":
    main()
