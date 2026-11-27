from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.schemas import ClientPacket, GoldCaseRecord, VerificationStatus  # noqa: E402


def sync_and_validate_all() -> None:
    dev_dir = ROOT_DIR / "data" / "cases" / "dev"
    packet_files = sorted(dev_dir.glob("*_packet.json"))

    assert len(packet_files) == 3, f"Expected 3 dev cases, found {len(packet_files)}"

    company_reg = json.loads((ROOT_DIR / "data" / "registries" / "mock_company_registry.json").read_text(encoding="utf-8"))
    land_reg = json.loads((ROOT_DIR / "data" / "registries" / "mock_land_registry.json").read_text(encoding="utf-8"))
    policy_corpus = json.loads((ROOT_DIR / "data" / "policy" / "aml_sow_policy_corpus.json").read_text(encoding="utf-8"))

    print(
        f"[OK] Loaded registries: {len(company_reg['companies'])} companies, "
        f"{len(land_reg['properties'])} properties, {len(policy_corpus['policies'])} policy excerpts."
    )

    total_claims = 0
    status_counts = {s.value: 0 for s in VerificationStatus}

    for packet_path in packet_files:
        raw_data = json.loads(packet_path.read_text(encoding="utf-8"))
        updated = False
        for doc in raw_data.get("documents", []):
            raw_text = doc["raw_text"]
            for span in doc.get("spans", []):
                idx = raw_text.find(span["text"])
                assert idx != -1, f"Span text not found in {doc['evidence_id']}: {span['text']!r}"
                end_idx = idx + len(span["text"])
                if span["start_char"] != idx or span["end_char"] != end_idx:
                    span["start_char"] = idx
                    span["end_char"] = end_idx
                    updated = True
        if updated:
            packet_path.write_text(json.dumps(raw_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        case_id = packet_path.name.replace("_packet.json", "")
        gold_path = dev_dir / f"{case_id}_gold.json"
        assert gold_path.exists(), f"Missing gold file for {case_id}"

        packet = ClientPacket.model_validate_json(packet_path.read_text(encoding="utf-8"))
        gold = GoldCaseRecord.model_validate_json(gold_path.read_text(encoding="utf-8"))

        assert packet.case_id == gold.case_id == case_id

        doc_ids = {d.evidence_id for d in packet.documents}
        span_map = {}
        for doc in packet.documents:
            for span in doc.spans:
                assert span.evidence_id == doc.evidence_id
                extracted = doc.raw_text[span.start_char : span.end_char]
                assert extracted == span.text, (
                    f"Span offset mismatch in {case_id} {span.span_id}:\n"
                    f"  Expected: {span.text!r}\n"
                    f"  Actual:   {extracted!r}"
                )
                span_map[span.span_id] = span

        for gc in gold.gold_claims:
            total_claims += 1
            status_counts[gc.gold_status.value] += 1
            for eid in gc.supporting_or_conflicting_evidence_ids:
                if not eid.startswith("MOCK_"):
                    assert eid in doc_ids, f"Unknown evidence_id {eid} in {gc.claim_id}"
            for sid in gc.supporting_or_conflicting_span_ids:
                assert sid in span_map, f"Unknown span_id {sid} in {gc.claim_id}"

            if gc.requires_numeric_check and gc.observed_document_numeric_value is not None:
                exp = gc.expected_numeric_value
                obs = gc.observed_document_numeric_value
                assert exp is not None and exp > 0
                diff_pct = abs(obs - exp) / abs(exp) * 100.0
                within_tol = diff_pct <= gc.numeric_tolerance_pct
                if gc.gold_status == VerificationStatus.SUPPORTED:
                    assert within_tol, (
                        f"Supported claim {gc.claim_id} exceeds tolerance: {diff_pct:.2f}% > {gc.numeric_tolerance_pct}%"
                    )
                elif gc.gold_status == VerificationStatus.POTENTIAL_RED_FLAG:
                    assert not within_tol, (
                        f"Red-flag numeric claim {gc.claim_id} is within tolerance: {diff_pct:.2f}%"
                    )

        print(
            f"[OK] {case_id} ({packet.scenario_tag}): "
            f"{len(packet.documents)} docs, {len(gold.gold_claims)} gold claims verified."
        )

    print(f"\nSummary across 3 dev cases: {total_claims} total atomic claims -> {status_counts}")


if __name__ == "__main__":
    sync_and_validate_all()
