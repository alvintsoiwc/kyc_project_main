"""Build (or verify) the paraphrase twins: each test case with its declaration reworded, facts unchanged.

    python scripts/make_paraphrase_twins.py            # build data/cases/paraphrase/ (refuses to overwrite)
    python scripts/make_paraphrase_twins.py --verify   # check the frozen twins are unchanged
    python scripts/make_paraphrase_twins.py --force    # rebuild

Each twin PARA_xxx has the same documents and answer key as TEST_xxx; only the declaration changes. Twins keep
split "eval", so they see the test registry records. PAIRS.json lists every claim pair (all must keep their
verdict); MANIFEST.json freezes the files with SHA-256 hashes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.datagen.paraphrase import facts, paraphrase  # noqa: E402

SRC = ROOT / "data" / "cases" / "test"
OUT = ROOT / "data" / "cases" / "paraphrase"
MANIFEST = OUT / "MANIFEST.json"
SEED = 7608


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def verify() -> int:
    if not MANIFEST.exists():
        print("No frozen paraphrase twins (data/cases/paraphrase/MANIFEST.json missing).")
        return 1
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    bad = [n for n, h in m["files"].items() if not (OUT / n).exists() or sha(OUT / n) != h]
    if bad:
        print(f"Paraphrase twins CHANGED since frozen: {', '.join(bad[:5])}{' ...' if len(bad) > 5 else ''}")
        return 1
    print(f"Paraphrase twins intact: {len(m['files'])} files match the manifest frozen on {m['frozen']} (seed {m['seed']}).")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    if args.verify:
        return verify()
    if MANIFEST.exists() and not args.force:
        print("Paraphrase twins already frozen; use --verify, or --force to rebuild.")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    pairs, rewritten, untouched = [], 0, 0
    for p in sorted(SRC.glob("TEST_*_packet.json")):
        tid = p.name[: -len("_packet.json")]
        pid = tid.replace("TEST_", "PARA_")
        packet = json.loads(p.read_text(encoding="utf-8"))
        gold = json.loads((SRC / f"{tid}_gold.json").read_text(encoding="utf-8"))
        rng = random.Random(f"{SEED}:{tid}")
        new, used = paraphrase(packet["declaration_narrative"], rng)
        before, after = facts(packet["declaration_narrative"]), facts(new)
        if before != after:  # a paraphrase must keep every amount
            raise SystemExit(f"{tid}: amounts changed {before} -> {after}\n{new}")
        rewritten += len(used)
        untouched += len([s for s in packet["declaration_narrative"].split(". ") if s]) - len(used)
        # same client: the client id stays (registries record owners by client id); only the case id changes
        packet.update({"case_id": pid, "scenario_tag": "generated_paraphrase_twin", "declaration_narrative": new})
        # same answer key, renamed
        gtext = json.dumps(gold, ensure_ascii=False).replace(f"{tid}_C", f"{pid}_C").replace(f'"{tid}"', f'"{pid}"')
        gold = json.loads(gtext)
        gold["scenario_tag"] = "paraphrase_of_" + tid + "|" + str(gold.get("scenario_tag", ""))
        (OUT / f"{pid}_packet.json").write_text(json.dumps(packet, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (OUT / f"{pid}_gold.json").write_text(json.dumps(gold, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        pairs.append({"original": tid, "twin": pid, "flipped": "paraphrase", "from": "original", "to": "reworded",
                      "changed_claims": [],
                      "unchanged_claims": [{"original": g["claim_id"].replace(pid, tid), "twin": g["claim_id"],
                                            "gold_original": g["gold_status"], "gold_twin": g["gold_status"]}
                                           for g in gold["gold_claims"]]})
    (OUT / "PAIRS.json").write_text(json.dumps(pairs, indent=2) + "\n", encoding="utf-8")
    files = sorted(f for f in OUT.glob("*.json") if f.name != "MANIFEST.json")
    MANIFEST.write_text(json.dumps({"frozen": dt.datetime.now().isoformat(timespec="seconds"), "seed": SEED,
                                    "source": "data/cases/test", "pairs": len(pairs),
                                    "claims": sum(len(p["unchanged_claims"]) for p in pairs),
                                    "rule": "Same documents and answer key as the test case; the declaration is "
                                            "reworded (wording, number and month format, sentence order) with every "
                                            "fact kept. Verdicts must not change.",
                                    "files": {f.name: sha(f) for f in files}}, indent=2) + "\n", encoding="utf-8")
    print(f"Paraphrase twins: {len(pairs)} cases, {sum(len(p['unchanged_claims']) for p in pairs)} claims; "
          f"{rewritten} sentences reworded, {untouched} kept as they were. Frozen in {MANIFEST.relative_to(ROOT)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
