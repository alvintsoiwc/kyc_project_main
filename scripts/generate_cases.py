"""Generate the held-out test set (and verify that it has not changed since it was frozen).

    python scripts/generate_cases.py                 # create data/cases/test (refuses if a frozen set exists)
    python scripts/generate_cases.py --verify        # check every file against the frozen manifest
    python scripts/generate_cases.py --force         # regenerate (only before results are reported!)

Rules for a fair test (also written into the manifest):
  * the test set is generated once, before any system is run on it, and then frozen;
  * prompts, playbooks, code and the knowledge-graph schema are not changed after looking at test results;
  * development happens on data/cases/dev only; test scores are reported separately from dev scores.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import random  # noqa: E402

from src.datagen import GENERATOR_VERSION, CaseBuilder, flippable  # noqa: E402
from src.schemas import ClientPacket, GoldCaseRecord  # noqa: E402

OUT = ROOT / "data" / "cases" / "test"
REG = ROOT / "data" / "registries" / "test"
CF_OUT = ROOT / "data" / "cases" / "counterfactual"
CF_REG = ROOT / "data" / "registries" / "counterfactual"
MANIFEST = OUT / "MANIFEST.json"
RULES = [
    "Generated once, before any system was run on it; frozen by the SHA-256 hashes below.",
    "No prompt, playbook, code or schema change may be made after looking at test results.",
    "Develop on data/cases/dev only; report test scores separately from dev scores.",
]


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def files_for(dirs: tuple) -> list:
    out = []
    for d in dirs:
        out += sorted(p for p in d.glob("*.json") if p.name != "MANIFEST.json")
    return out


def files() -> list:
    return files_for((OUT, REG, CF_OUT, CF_REG))


def verify(split: str = "test") -> int:
    out_dir = OUT if split == "test" else ROOT / "data" / "cases" / split
    reg_dir = REG if split == "test" else ROOT / "data" / "registries" / split
    manifest_path = out_dir / "MANIFEST.json"
    tracked_dirs = (OUT, REG, CF_OUT, CF_REG) if split == "test" else (out_dir, reg_dir)
    if not manifest_path.exists():
        print(f"No frozen set ({manifest_path.relative_to(ROOT)} missing).")
        return 1
    m = json.loads(manifest_path.read_text(encoding="utf-8"))
    bad = []
    for rel, h in m["sha256"].items():
        p = ROOT / rel
        if not p.exists() or sha(p) != h:
            bad.append(rel)
    extra = [str(p.relative_to(ROOT)).replace("\\", "/") for p in files_for(tracked_dirs)
             if str(p.relative_to(ROOT)).replace("\\", "/") not in m["sha256"]]
    if bad or extra:
        print(f"SPLIT '{split}' CHANGED since it was frozen:", *bad, *[f"(new) {x}" for x in extra], sep="\n  ")
        return 1
    label = "Test set" if split == "test" else f"Split '{split}'"
    print(f"{label} intact: {len(m['sha256'])} files match the manifest frozen on {m['frozen_on']} "
          f"(seed {m['seed']}, generator v{m['generator_version']}).")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=40, help="number of cases (default 40)")
    ap.add_argument("--seed", type=int, default=7607, help="random seed (default 7607)")
    ap.add_argument("--split", default="test", help="target split directory name (default 'test'; e.g. 'test_unseen')")
    ap.add_argument("--force", action="store_true", help="overwrite an existing frozen set")
    ap.add_argument("--verify", action="store_true", help="only check the frozen set against its manifest")
    args = ap.parse_args()
    if args.verify:
        return verify(args.split)

    is_default = args.split == "test"
    out_dir = OUT if is_default else ROOT / "data" / "cases" / args.split
    reg_dir = REG if is_default else ROOT / "data" / "registries" / args.split
    manifest_path = out_dir / "MANIFEST.json"
    tracked_dirs = (OUT, REG, CF_OUT, CF_REG) if is_default else (out_dir, reg_dir)

    if manifest_path.exists() and not args.force:
        print(f"A frozen set already exists at {manifest_path.relative_to(ROOT)}. Use --verify to check it, "
              "or --force to regenerate it (only acceptable before any results have been looked at).")
        return 1

    for d in tracked_dirs:
        d.mkdir(parents=True, exist_ok=True)
    for p in files_for(tracked_dirs):
        p.unlink()
    base_ids = {c["cr_number"] for c in json.loads((ROOT / "data/registries/mock_company_registry.json").read_text(encoding="utf-8"))["companies"]}
    base_ids |= {p["property_id"] for p in json.loads((ROOT / "data/registries/mock_land_registry.json").read_text(encoding="utf-8"))["properties"]}
    used = set(base_ids)
    companies, properties, stats = [], [], {"supported": 0, "unresolved": 0, "potential_red_flag": 0}
    variants = {}
    prefix = "TEST" if is_default else "UNSEEN"
    case_split = "eval" if is_default else args.split
    for i in range(1, args.n + 1):
        cid = f"{prefix}_{i:03d}"
        case = CaseBuilder(cid, args.seed, split=case_split).build(used)
        # self-check: every span text is in its document, and the files load with the project's schema
        for d in case["packet"]["documents"]:
            for s in d["spans"]:
                assert d["raw_text"][s["start_char"]:s["end_char"]] == s["text"], (cid, s["span_id"])
        ClientPacket.from_dict(case["packet"])
        GoldCaseRecord.from_dict(case["gold"])
        (out_dir / f"{cid}_packet.json").write_text(json.dumps(case["packet"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (out_dir / f"{cid}_gold.json").write_text(json.dumps(case["gold"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        companies += case["companies"]
        properties += case["properties"]
        variants[cid] = case["variants"]
        for g in case["gold"]["gold_claims"]:
            stats[g["gold_status"]] += 1

    pairs = []
    if is_default:
        # ---- counterfactual twins: same case, one fact flipped -----------------------------------------
        cf_used = set(base_ids)
        cf_companies, cf_properties = [], []
        for i in range(1, args.n + 1):
            cid = f"TEST_{i:03d}"
            options = flippable(variants[cid])
            if not options:
                continue
            key, old, new = random.Random(f"{cid}:{args.seed}:flip").choice(options)
            twin_id = f"CF_{i:03d}"
            tv = dict(variants[cid])
            tv[key] = new
            twin = CaseBuilder(twin_id, args.seed, variants=tv, split="counterfactual", rng_key=cid).build(cf_used)
            orig_gold = json.loads((OUT / f"{cid}_gold.json").read_text(encoding="utf-8"))["gold_claims"]
            changed, same = [], []
            for a, b in zip(orig_gold, twin["gold"]["gold_claims"]):
                row = {"original": a["claim_id"], "twin": b["claim_id"], "gold_original": a["gold_status"], "gold_twin": b["gold_status"]}
                (changed if a["gold_status"] != b["gold_status"] else same).append(row)
            assert len(orig_gold) == len(twin["gold"]["gold_claims"]) and changed, (cid, key)
            twin["gold"]["case_notes"] = (f"Counterfactual twin of {cid}: {key} changed from '{old}' to '{new}'. "
                                          + twin["gold"]["case_notes"])
            ClientPacket.from_dict(twin["packet"])
            GoldCaseRecord.from_dict(twin["gold"])
            (CF_OUT / f"{twin_id}_packet.json").write_text(json.dumps(twin["packet"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            (CF_OUT / f"{twin_id}_gold.json").write_text(json.dumps(twin["gold"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            cf_companies += twin["companies"]
            cf_properties += twin["properties"]
            pairs.append({"original": cid, "twin": twin_id, "flipped": key, "from": old, "to": new,
                          "changed_claims": changed, "unchanged_claims": same})
        (CF_REG / "company_registry.json").write_text(json.dumps({"registry_version": f"cf-{args.seed}", "companies": cf_companies},
                                                                 indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (CF_REG / "land_registry.json").write_text(json.dumps({"registry_version": f"cf-{args.seed}", "properties": cf_properties},
                                                              indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (CF_OUT / "PAIRS.json").write_text(json.dumps(pairs, indent=2) + "\n", encoding="utf-8")

    (reg_dir / "company_registry.json").write_text(json.dumps({"registry_version": f"{args.split}-{args.seed}", "companies": companies},
                                                              indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (reg_dir / "land_registry.json").write_text(json.dumps({"registry_version": f"{args.split}-{args.seed}", "properties": properties},
                                                           indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    manifest = {
        "purpose": f"Held-out '{args.split}' set for the SoW verification systems. Answer keys are known by construction.",
        "split": args.split,
        "rules": RULES, "seed": args.seed, "n_cases": args.n, "generator_version": GENERATOR_VERSION,
        "frozen_on": dt.datetime.now().isoformat(timespec="seconds"),
        "claim_status_counts": stats, "n_claims": sum(stats.values()),
        "variants": variants,
        "counterfactual_pairs": len(pairs),
        "counterfactual_changed_claims": sum(len(p["changed_claims"]) for p in pairs),
        "sha256": {str(p.relative_to(ROOT)).replace("\\", "/"): sha(p) for p in files_for(tracked_dirs)},
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.n} cases ({manifest['n_claims']} claims: {stats}) to {out_dir.relative_to(ROOT)}")
    print(f"Registry records: {len(companies)} companies, {len(properties)} properties in {reg_dir.relative_to(ROOT)}")
    if is_default:
        print(f"Counterfactual twins: {len(pairs)} pairs, {manifest['counterfactual_changed_claims']} claims whose verdict "
              f"must flip, {sum(len(p['unchanged_claims']) for p in pairs)} that must not, in {CF_OUT.relative_to(ROOT)}")
    print(f"Frozen. Verify later with: python scripts/generate_cases.py --verify --split {args.split}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
