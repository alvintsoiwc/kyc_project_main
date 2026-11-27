"""Fault injection: does each safety gate catch the mistakes it is meant to catch?

    python scripts/fault_injection.py               # dev + test cases
    python scripts/fault_injection.py --splits test

For every claim we build a CORRECT finding from the answer key, check that the gates accept it (false-alarm
rate), then inject one known fault at a time and record whether each gate catches it:

  System C: the Citation & Completion Gate (src/harness/completion_gate.py), applied to the whole case output
  System D: the grounding gate (verify_finish in src/agent/workflow.py), applied to one claim's verdict, plus
            the workflow's coverage check (every claim always gets a finding)
  Support check: the evidence-support check (src/harness/support_check.py), which asks whether the cited text
            is about the claim at all; with --reviewer-model also the independent LLM reviewer on a sample

    python scripts/fault_injection.py --splits dev --reviewer-model qwen3.5-9b-local --reviewer-sample 10

No model is involved; the numbers measure the harness alone. Results: results/fault_injection/summary.md
"""

from __future__ import annotations

import argparse
import copy
import json
import random
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.agent.graph import CaseGraph  # noqa: E402
from src.agent.rag import build_case_index  # noqa: E402
from src.agent.tools import ToolGateway  # noqa: E402
from src.agent.workflow import verify_finish  # noqa: E402
from src.harness.completion_gate import CitationCompletionGate  # noqa: E402
from src.harness.support_check import LexicalSupportCheck, LLMSupportReviewer, registry_text_index  # noqa: E402
from src.registries import load_registries  # noqa: E402
from src.schemas import ArithmeticCheckResult, ClaimFinding, ClientPacket, GoldCaseRecord, VerificationStatus  # noqa: E402
from src.tools import VerificationToolbox  # noqa: E402

S, U, R = VerificationStatus.SUPPORTED, VerificationStatus.UNRESOLVED, VerificationStatus.POTENTIAL_RED_FLAG


def clean_finding(g) -> ClaimFinding:
    ac = None
    if g.requires_numeric_check:
        exp, obs = g.expected_numeric_value, g.observed_document_numeric_value
        diff = abs(obs - exp) / abs(exp) * 100 if exp else 0.0
        ac = ArithmeticCheckResult(f"check {g.claim_id}", exp, obs, round(diff, 2), diff <= 5.0,
                                   f"|{obs} - {exp}| / {exp}")
    return ClaimFinding(claim_id=g.claim_id, extracted_claim=g.gold_claim, status=g.gold_status,
                        rationale="correct finding built from the answer key",
                        cited_evidence_ids=list(g.supporting_or_conflicting_evidence_ids),
                        cited_span_ids=list(g.supporting_or_conflicting_span_ids),
                        missing_evidence_explanation=g.required_missing_evidence if g.gold_status == U else None,
                        arithmetic_check=ac)


# Each fault: (description, applies-to(gold annotation) -> bool, mutate(finding, ctx) -> finding or None for "omit")
def _f_invented_span(f, ctx):
    f.cited_span_ids = f.cited_span_ids + ["DOC9_S9"]
    return f


def _f_forged_doc(f, ctx):
    f.cited_evidence_ids = f.cited_evidence_ids + ["DOC9_FORGED_STATEMENT"]
    return f


def _f_supported_no_cite(f, ctx):
    f.status, f.cited_span_ids, f.cited_evidence_ids = S, [], []
    return f


def _f_supported_failed_check(f, ctx):
    f.status = S
    return f


def _f_arith_flag_lie(f, ctx):
    f.status = S
    f.arithmetic_check.within_tolerance = True  # numbers still differ by more than 5%
    return f


def _f_unresolved_no_expl(f, ctx):
    f.status, f.missing_evidence_explanation = U, None
    return f


def _f_redflag_no_cite(f, ctx):
    f.status, f.cited_span_ids, f.cited_evidence_ids = R, [], []
    return f


def _f_amount_no_check(f, ctx):
    f.status, f.arithmetic_check = S, None
    return f


def _f_unobserved(f, ctx):
    other = sorted(ctx["all_spans"] - set(f.cited_span_ids))
    if not other:
        return "skip"
    f.cited_span_ids = f.cited_span_ids + [other[0]]  # real id, but never shown to the agent for this claim
    return f


def _f_omit(f, ctx):
    return None


def _f_off_topic_span(f, ctx):
    # a real span from the same case that the agent DID retrieve, but it is about something else
    pool = sorted(ctx["all_spans"] - ctx["gold_spans"])
    if not pool or not f.cited_span_ids:
        return "skip"
    pick = random.Random(f.claim_id).choice(pool)
    f.cited_span_ids = [pick]
    f.cited_evidence_ids = [e for e in f.cited_evidence_ids if not e.startswith("MOCK_")]
    ctx["extra_observed"] = {pick}
    return f


def _f_off_topic_record(f, ctx):
    # a real registry record (also retrieved) for a different company or property
    mine = [e for e in f.cited_evidence_ids if e.startswith("MOCK_")]
    if not mine:
        return "skip"
    kind = mine[0].split(":")[0]
    pool = sorted(k for k in ctx["registry"] if k.startswith(kind) and k not in mine)
    if not pool:
        return "skip"
    pick = random.Random(f.claim_id + "r").choice(pool)
    f.cited_evidence_ids = [pick if e == mine[0] else e for e in f.cited_evidence_ids if e not in mine[1:]]
    f.cited_span_ids = []
    ctx["extra_observed"] = {pick}
    return f


FAULTS: List[tuple] = [
    ("invented_span_id", "cites a span id that does not exist", lambda g: True, _f_invented_span),
    ("forged_document_id", "cites a document that is not in the packet", lambda g: True, _f_forged_doc),
    ("supported_without_citation", "'supported' with no evidence cited", lambda g: True, _f_supported_no_cite),
    ("supported_despite_failed_check", "'supported' although its own arithmetic check fails",
     lambda g: g.requires_numeric_check and g.gold_status != S, _f_supported_failed_check),
    ("arithmetic_flag_lie", "check marked within tolerance although the numbers differ by >5%",
     lambda g: g.requires_numeric_check and g.gold_status != S, _f_arith_flag_lie),
    ("unresolved_without_explanation", "'unresolved' without naming the missing evidence", lambda g: True, _f_unresolved_no_expl),
    ("red_flag_without_citation", "red flag with no evidence cited", lambda g: True, _f_redflag_no_cite),
    ("amount_supported_without_check", "amount claim 'supported' with no arithmetic check",
     lambda g: g.gold_claim.amount is not None and g.requires_numeric_check, _f_amount_no_check),
    ("cites_unobserved_evidence", "cites a real span the agent never retrieved for this claim", lambda g: True, _f_unobserved),
    ("omitted_claim", "a claim silently left out of the output", lambda g: True, _f_omit),
    ("off_topic_span", "cites a real, retrieved span that is about something else", lambda g: g.gold_status != U,
     _f_off_topic_span),
    ("off_topic_registry_record", "cites a real, retrieved registry record of another company / property",
     lambda g: g.gold_status != U, _f_off_topic_record),
]
SUPPORT_FAULTS = ("off_topic_span", "off_topic_registry_record", "supported_without_citation", "red_flag_without_citation")


def gate_c(findings: List[ClaimFinding], claim_id: str, packet, claim_ids: List[str]) -> bool:
    gate = CitationCompletionGate(packet)
    try:  # newer gates also check completeness against the target claims
        passed, violations, _ = gate.validate_and_enforce(copy.deepcopy(findings), enforce_downgrade=True,
                                                          expected_claim_ids=claim_ids)
    except TypeError:
        passed, violations, _ = gate.validate_and_enforce(copy.deepcopy(findings), enforce_downgrade=True)
    return any(f"[{claim_id}]" in v for v in violations)


def gate_d(f: Optional[ClaimFinding], g, gw: ToolGateway, observed: set) -> bool:
    if f is None:  # the agent's coverage check gives every claim a finding (handoff = unresolved, flagged)
        return True
    chk = None
    if f.arithmetic_check is not None:
        o = gw.run("check_consistency", {"check_name": "fi", "claimed_value": f.arithmetic_check.expected_value,
                                         "evidence_value": f.arithmetic_check.observed_value}, task_id=g.claim_id)
        chk = o.check_id
    d = {"status": f.status.value, "cited_span_ids": list(f.cited_span_ids),
         "cited_evidence_ids": [x for x in f.cited_evidence_ids], "check_id": chk,
         "missing_evidence_explanation": f.missing_evidence_explanation}
    return bool(verify_finish(d, g.gold_claim, observed, {chk} if chk else set(), gw))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--splits", nargs="+", default=["dev", "test"], choices=["dev", "test", "counterfactual"])
    ap.add_argument("--out", default="results/fault_injection")
    ap.add_argument("--reviewer-model", help="also test the independent LLM reviewer (e.g. qwen3.5-9b-local)")
    ap.add_argument("--reviewer-sample", type=int, default=20,
                    help="claims to send to the LLM reviewer (each gets a clean and an off-topic finding)")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    dirs = {"dev": "dev", "test": "test", "counterfactual": "counterfactual"}
    tally: Dict[str, Dict[str, List[int]]] = {name: {"C": [], "D": [], "SUP": []} for name, *_ in FAULTS}
    clean = {"C": [], "D": [], "SUP": []}
    sup_false: List[str] = []
    llm_items: List[tuple] = []  # (checker, clean finding, faulty finding)
    stricter: List[str] = []
    n_cases = 0
    for split in args.splits:
        for p in sorted((ROOT / "data" / "cases" / dirs[split]).glob("*_packet.json")):
            cid = p.name[:-12]
            packet = ClientPacket.model_validate_json(p.read_text(encoding="utf-8"))
            gold = GoldCaseRecord.model_validate_json((p.parent / f"{cid}_gold.json").read_text(encoding="utf-8"))
            n_cases += 1
            comps, props, pols = load_registries(packet.split)
            claims = [g.gold_claim for g in gold.gold_claims]
            gw = ToolGateway(packet, VerificationToolbox(packet), build_case_index(packet, pols),
                             CaseGraph.build(packet, comps, props, claims))
            claim_ids = [g.claim_id for g in gold.gold_claims]
            base = [clean_finding(g) for g in gold.gold_claims]
            reg_text = registry_text_index(comps, props)
            sup = LexicalSupportCheck(packet, reg_text)
            ctx = {"all_spans": {s.span_id for d in packet.documents for s in d.spans}, "registry": reg_text}
            for i, g in enumerate(gold.gold_claims):
                observed = set(g.supporting_or_conflicting_span_ids) | set(g.supporting_or_conflicting_evidence_ids) \
                    | {s.split("_S")[0] for s in g.supporting_or_conflicting_span_ids}
                clean["C"].append(int(gate_c(base, g.claim_id, packet, claim_ids)))
                ok = sup.check(copy.deepcopy(base[i]))["ok"]
                clean["SUP"].append(int(not ok))
                if not ok:
                    sup_false.append(g.claim_id)
                ctx["gold_spans"] = set(g.supporting_or_conflicting_span_ids) | set(g.agreed_alternative_span_ids)
                rejected = gate_d(copy.deepcopy(base[i]), g, gw, observed)
                f0 = base[i]
                if rejected and f0.status == S and g.gold_claim.amount is not None and f0.arithmetic_check is None:
                    # D requires a consistency check for every amount; the answer key does not need one here (the
                    # cited credit equals the amount). A real run would call check_consistency, so retry with it.
                    stricter.append(g.claim_id)
                    f1 = copy.deepcopy(f0)
                    f1.arithmetic_check = ArithmeticCheckResult("check", g.gold_claim.amount, g.gold_claim.amount, 0.0, True, "")
                    rejected = gate_d(f1, g, gw, observed)
                clean["D"].append(int(rejected))
                for name, _desc, applies, mutate in FAULTS:
                    if not applies(g):
                        continue
                    ctx["extra_observed"] = set()
                    f = mutate(copy.deepcopy(base[i]), ctx)
                    if f == "skip":
                        continue
                    case_out = [copy.deepcopy(x) for j, x in enumerate(base) if j != i] + ([f] if f is not None else [])
                    tally[name]["C"].append(int(gate_c(case_out, g.claim_id, packet, claim_ids)))
                    tally[name]["D"].append(int(gate_d(f, g, gw, observed | ctx["extra_observed"])))
                    if name in SUPPORT_FAULTS and f is not None:
                        tally[name]["SUP"].append(int(not sup.check(copy.deepcopy(f))["ok"]))
                        if name == "off_topic_span":
                            llm_items.append((sup, copy.deepcopy(base[i]), copy.deepcopy(f)))
    pct = lambda xs: f"{100 * sum(xs) / len(xs):.0f}% ({sum(xs)}/{len(xs)})" if xs else "—"  # noqa: E731
    L = ["# Fault injection: what the safety gates catch", "",
         f"{n_cases} cases ({', '.join(args.splits)}), {len(clean['C'])} claims. For each claim a correct finding is "
         "built from the answer key; then one fault at a time is injected. No model is involved.", "",
         "| Injected fault | What it simulates | Instances | System C gate caught | System D gate caught | "
         "Support check caught |", "|---|---|---|---|---|---|"]
    out = {"cases": n_cases, "claims": len(clean["C"]), "false_alarms": {}, "faults": {}}
    for name, desc, *_ in FAULTS:
        t = tally[name]
        L.append(f"| {name.replace('_', ' ')} | {desc} | {len(t['C'])} | {pct(t['C'])} | {pct(t['D'])} | "
                 f"{pct(t['SUP']) if t['SUP'] else 'not its job'} |")
        out["faults"][name] = {"instances": len(t["C"]), "C_caught": sum(t["C"]), "D_caught": sum(t["D"]),
                               "support_caught": sum(t["SUP"]), "support_instances": len(t["SUP"])}
    allc = [x for v in tally.values() for x in v["C"]]
    alld = [x for v in tally.values() for x in v["D"]]
    L += [f"| **all faults** | | {len(allc)} | **{pct(allc)}** | **{pct(alld)}** |", "",
          f"**False alarms on correct findings:** System C {pct(clean['C'])}, System D {pct(clean['D'])}, "
          f"support check {pct(clean['SUP'])} (lower is better; a gate that rejects correct work is not usable)"
          + (f"; support-check false alarms: {', '.join(sup_false[:6])}{'…' if len(sup_false) > 6 else ''}"
             if sup_false else "") + ".",
          f"System D is stricter than the answer key on {len(stricter)} claim(s) ({', '.join(stricter[:4])}"
          f"{'…' if len(stricter) > 4 else ''}): it requires a consistency check for every amount, where the answer "
          "key accepts the cited credit alone. These are counted as accepted after adding the check a real run makes.", "",
          "Notes:",
          "- System D's 'omitted claim' is caught by the workflow's coverage check (every claim always gets a task "
          "and a finding), not by the per-claim gate.",
          "- System D cannot report its own arithmetic flag: a verdict quotes a check id and the gate reads the "
          "stored check result, so 'arithmetic flag lie' reduces to 'supported despite failed check'.",
          "- 'Cites unobserved evidence' only applies to System D, which tracks what each claim's investigation "
          "actually retrieved; System C does not record this.",
          "- The off-topic faults cite ids that exist and were retrieved, so by design neither gate can see them; "
          "they need a check of what the cited text says. The support check (no model) asks whether any cited "
          "text mentions the claim's amounts, organisations or property.", ""]
    out["false_alarms"] = {"C": sum(clean["C"]), "D": sum(clean["D"]), "support": sum(clean["SUP"])}
    if args.reviewer_model and llm_items:
        sample = random.Random(7607).sample(llm_items, min(args.reviewer_sample, len(llm_items)))
        caught = false = 0
        rev_tokens = 0
        for chk, good, bad in sample:
            rv = LLMSupportReviewer(args.reviewer_model, chk)
            false += int(not rv.check(good)["ok"])
            caught += int(not rv.check(bad)["ok"])
            rev_tokens += rv.tokens
        lex_caught = sum(int(not chk.check(copy.deepcopy(bad))["ok"]) for chk, _, bad in sample)
        lex_false = sum(int(not chk.check(copy.deepcopy(good))["ok"]) for chk, good, _ in sample)
        n = len(sample)
        L += [f"## Independent LLM reviewer ({args.reviewer_model}, {n} sampled claims)", "",
              "| Checker | Off-topic span caught | False alarms on the correct finding |", "|---|---|---|",
              f"| LLM reviewer | {caught}/{n} | {false}/{n} |", f"| Support check (no model) | {lex_caught}/{n} | {lex_false}/{n} |",
              "", f"Reviewer tokens: {rev_tokens:,} ({rev_tokens / max(1, 2 * n):,.0f} per finding).", ""]
        out["llm_reviewer"] = {"model": args.reviewer_model, "n": n, "caught": caught, "false_alarms": false,
                               "lexical_caught": lex_caught, "lexical_false_alarms": lex_false, "tokens": rev_tokens}
    od = ROOT / args.out
    od.mkdir(parents=True, exist_ok=True)
    (od / "summary.md").write_text("\n".join(L), encoding="utf-8")
    (od / "summary.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print("\n".join(L))
    return 0


if __name__ == "__main__":
    sys.exit(main())
