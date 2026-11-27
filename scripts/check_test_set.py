"""Data-validity checks for the frozen test set. Runs no model and produces no system verdicts.

    python scripts/check_test_set.py                     # the test set
    python scripts/check_test_set.py --split counterfactual   # the twins

Checks that every answer key points at real spans, documents and registry records; that each numeric claim's
status agrees with its own numbers; that the registry lookups find each claim's record; that the knowledge-graph
risk rules fire exactly where the scenario says; and how often the deterministic calculator agrees with the key.
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from src.agent.graph import CaseGraph  # noqa: E402
from src.registries import load_registries  # noqa: E402
from src.schemas import ClientPacket, GoldCaseRecord  # noqa: E402
from src.systems.runner import SoWVerificationRunner as R  # noqa: E402
from src.tools import VerificationToolbox  # noqa: E402

SPLIT = sys.argv[sys.argv.index("--split") + 1] if "--split" in sys.argv else "eval"  # eval | counterfactual
FOLDER = {"eval": "test", "counterfactual": "counterfactual"}[SPLIT]
comps, props, _ = load_registries(SPLIT)
problems, calc_diff, lookups, rules = [], [], Counter(), Counter()
for p in sorted((ROOT / "data/cases" / FOLDER).glob("*_packet.json")):
    cid = p.name[:-12]
    packet = ClientPacket.model_validate_json(p.read_text(encoding="utf-8"))
    gold = GoldCaseRecord.model_validate_json((p.parent / f"{cid}_gold.json").read_text(encoding="utf-8"))
    tb = VerificationToolbox(packet)
    spans = {s.span_id for d in packet.documents for s in d.spans}
    docs = {d.evidence_id for d in packet.documents}
    claims = [g.gold_claim for g in gold.gold_claims]
    for g in gold.gold_claims:
        # 1. answer key refers to real spans / documents / registry records
        for s in g.supporting_or_conflicting_span_ids + g.agreed_alternative_span_ids:
            if s not in spans:
                problems.append(f"{g.claim_id}: span {s} not in packet")
        for e in g.supporting_or_conflicting_evidence_ids:
            if e not in docs and not (e.startswith("MOCK_COMPANY_REGISTRY:") and any(c["cr_number"] == e.split(":")[1] for c in comps)) \
                    and not (e.startswith("MOCK_LAND_REGISTRY:") and any(x["property_id"] == e.split(":")[1] for x in props)):
                problems.append(f"{g.claim_id}: evidence id {e} does not exist")
        # 2. a numeric claim's status agrees with its own numbers
        if g.requires_numeric_check:
            diff = abs(g.observed_document_numeric_value - g.expected_numeric_value) / g.expected_numeric_value * 100
            if (diff <= 5.0) != (g.gold_status.value == "supported"):
                problems.append(f"{g.claim_id}: status {g.gold_status.value} but numbers differ by {diff:.1f}%")
        if g.gold_status.value == "unresolved" and not g.required_missing_evidence:
            problems.append(f"{g.claim_id}: unresolved without required_missing_evidence")
        # 3. registry lookups find the claim's record (and only it)
        c = g.gold_claim
        if c.source_type.value in ("property_sale", "property_purchase"):
            res = tb.lookup_property(address_query=c.asserted_event, expected_owner_or_vendor=packet.client_id)
            want = [e.split(":")[1] for e in g.supporting_or_conflicting_evidence_ids if e.startswith("MOCK_LAND")]
            got = [r["property_id"] for r in res["records"]]
            if want:  # equity claims cite the bank statement, not a registry record
                lookups["property ok" if got == want else "property WRONG"] += 1
            if want and got != want:
                problems.append(f"{g.claim_id}: lookup_property returned {got}, expected {want}")
        if c.source_type.value == "employment" and len(c.persons_entities) > 1:
            res = tb.lookup_company(company_name=c.persons_entities[1])
            lookups["company ok" if len(res["records"]) == 1 else "company WRONG"] += 1
    # 4. deterministic calculator vs answer key (for information: disagreements are system limits, not data bugs)
    _, cons, _ = R._run_deterministic_calculations(R, packet, claims, tb, 0)
    by = {x["claim_id"]: x["result"] for x in cons}
    for g in gold.gold_claims:
        if g.requires_numeric_check:
            r = by.get(g.claim_id)
            if r is None or abs(r["evidence_value"] - g.observed_document_numeric_value) > 0.05 * max(abs(g.observed_document_numeric_value), 1):
                calc_diff.append(f"{g.claim_id} ({g.gold_claim.source_type.value}): key {g.observed_document_numeric_value}, "
                                 f"calculator {r['evidence_value'] if r else None}")
    # 5. graph risk rules fire where the scenario says they should
    graph = CaseGraph.build(packet, comps, props, claims)
    fired = {a["rule_id"] for a in graph.case_alerts()}
    tag = gold.scenario_tag  # the scenario lives in the answer key, not the client packet
    for cond, rule in (("employment=fake_employer", "R1"), ("sale=not_on_title", "R3"), ("equity=gap_deposit", "R5")):
        if cond in tag:
            rules[f"{rule} expected: {'fired' if rule in fired else 'MISSED'}"] += 1
    for rule in fired - {"R1", "R2", "R3", "R5", "R9"}:
        rules[f"{rule} fired (unexpected)"] += 1
    if "R5" in fired and "equity=gap_deposit" not in tag:
        rules["R5 fired without a deposit gap"] += 1

print("DATA PROBLEMS:", len(problems)); print(*problems[:30], sep="\n")
print("LOOKUPS:", dict(lookups))
print("RULES:", dict(rules))
print("CALCULATOR vs KEY disagreements:", len(calc_diff)); print(*calc_diff[:20], sep="\n")
