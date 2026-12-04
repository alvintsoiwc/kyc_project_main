"""Evaluate systems on the frozen test set (and its counterfactual twins), with repeats and statistics.

    # live model: Systems A-D on the test set and the twins, 3 repeats
    python scripts/run_eval.py --name deepseek_main --model deepseek-chat --splits test counterfactual \\
        --systems A B C D --repeats 3 --workers 4
    # ablations of the agent
    python scripts/run_eval.py --name deepseek_main --model deepseek-chat --splits test \\
        --systems D_no_rag D_no_graph D_no_gate D_no_playbooks --repeats 3
    # offline baseline: the rule-driven agent (no AI)
    python scripts/run_eval.py --name scripted --scripted --splits test counterfactual --systems D D_no_graph
    # end to end: the model first extracts the claims from the declaration (proposal Objective 1), then
    # verifies them; results are saved as C_e2e, D_e2e, ... next to the runs on answer-key claims
    python scripts/run_eval.py --name deepseek_main --model deepseek-chat --splits test --systems C D --claims extracted
    # rebuild the report from the saved runs only
    python scripts/run_eval.py --name deepseek_main --report-only

Every run is saved to results/eval/<name>/raw/<split>/<system>/<case>__r<k>.json, and existing files are
skipped, so an interrupted evaluation resumes where it stopped. The report is written to
results/eval/<name>/summary.md (+ summary.json and claims.csv).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.eval import score_case_elvs  # noqa: E402
from src.eval.stats import (bootstrap_case_mean, bootstrap_ci, case_mean, claim_metrics,  # noqa: E402
                            confusion, counterfactual_consistency, holm, macro_f1, mcnemar_exact, mean_sd,
                            median, per_case_rates, wilcoxon_signed_rank)
from src.schemas import ClientPacket, GoldCaseRecord  # noqa: E402

SPLIT_DIRS = {"dev": "dev", "test": "test", "test_unseen": "test_unseen", "counterfactual": "counterfactual", "paraphrase": "paraphrase"}
# "_rev": the system followed by the independent evidence-support review (src/harness/support_check.py)
RUNNER_SYSTEMS = ["A", "B", "C", "C_no_calc", "C_no_gate", "C_no_playbooks", "C_rev"]
AGENT_SYSTEMS = ["D", "D_no_rag", "D_no_graph", "D_no_gate", "D_no_playbooks", "D_rev"]
REV = "_rev"
COMPARISONS = [("A", "B"), ("B", "C"), ("C", "D"), ("A", "D"), ("C", "C_no_calc"), ("C", "C_no_gate"),
               ("C", "C_no_playbooks"), ("D", "D_no_rag"), ("D", "D_no_graph"), ("D", "D_no_gate"), ("D", "D_no_playbooks"),
               ("C", "C_rev"), ("D", "D_rev")]
E2E = "_e2e"  # suffix for runs on claims the system extracted itself, instead of the answer-key claims
LOCK = threading.Lock()
FILE_LOCKS: Dict[str, threading.Lock] = {}


def base_of(system: str) -> str:
    return system[: -len(E2E)] if system.endswith(E2E) else system


def system_order(system: str):
    order = RUNNER_SYSTEMS + AGENT_SYSTEMS
    b = base_of(system)
    return (order.index(b) if b in order else 99, system.endswith(E2E))


def load_split(split: str, only: List[str] = None):
    d = ROOT / "data" / "cases" / SPLIT_DIRS[split]
    out = []
    for p in sorted(d.glob("*_packet.json")):
        cid = p.name[: -len("_packet.json")]
        if only and cid not in only:
            continue
        out.append((ClientPacket.model_validate_json(p.read_text(encoding="utf-8")),
                    GoldCaseRecord.model_validate_json((d / f"{cid}_gold.json").read_text(encoding="utf-8"))))
    return out


def get_extraction(base: Path, split: str, packet, gold, k: int, model: str, scripted: bool) -> Dict[str, Any]:
    """Extract the claims for one case and repeat once, cache them, and share them across systems, so every
    system verifies the same extracted claims."""
    from src.extract import align, extraction_scores, get_extractor
    out = base / "raw" / split / "_extract" / f"{packet.case_id}__r{k}.json"
    with LOCK:
        lock = FILE_LOCKS.setdefault(str(out), threading.Lock())
    with lock:
        if out.exists():
            return json.loads(out.read_text(encoding="utf-8"))
        claims, meta = get_extractor(None if scripted else model, scripted).extract(packet)
        gold_claims = [g.gold_claim for g in gold.gold_claims]
        mapping = align(gold_claims, claims)
        rec = {"split": split, "case_id": packet.case_id, "repeat": k, "extractor": meta["extractor"], "meta": meta,
               "claims": [asdict(c) for c in claims], "mapping": mapping,
               "scores": extraction_scores(gold_claims, claims, mapping),
               "finished": dt.datetime.now().isoformat(timespec="seconds")}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rec, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        return rec


def run_one(system: str, packet, gold, model: str, scripted: bool, claims=None,
            mapping: Dict[str, str] = None, reviewer: str = "lexical") -> Dict[str, Any]:
    """Run one system on one case. `claims` defaults to the answer-key claims; with extracted claims,
    `mapping` ({extracted id: answer-key id}) renames the findings so they are scored against the answer key.
    Extracted claims with no answer-key partner keep their own id and count as unsupported facts."""
    base = base_of(system)
    review = base.endswith(REV)
    core = base[: -len(REV)] if review else base
    claims = [g.gold_claim for g in gold.gold_claims] if claims is None else claims
    if not claims:  # nothing extracted: every answer-key claim is missed
        from src.schemas import CaseState
        state = CaseState(case_id=packet.case_id, system_variant=system, model_id=model)
    elif core in AGENT_SYSTEMS:
        from src.agent import AgentRunner
        ablate = [x for x in ("rag", "graph", "gate", "playbooks") if core.endswith(f"_no_{x}")]
        runner = AgentRunner(model_key=None if scripted else model, scripted=scripted, log=lambda m: None, ablate=ablate)
        state = runner.run_case(packet, claims, save=False)
    else:
        if scripted:
            raise ValueError(f"System {system} needs a model; --scripted only drives the agent (D*)")
        from src.systems import SoWVerificationRunner
        state = SoWVerificationRunner(model_key=model, verbose=False).run_case(packet, claims, system_variant=core)
    if review and state.findings:
        from src.harness.support_check import (LexicalSupportCheck, LLMSupportReviewer, apply_review,
                                               registry_text_index)
        from src.registries import load_registries
        comps, props, _ = load_registries(packet.split)
        checker = LexicalSupportCheck(packet, registry_text_index(comps, props))
        if reviewer == "llm" and not scripted:
            checker = LLMSupportReviewer(model, checker)
        changes = apply_review(state.findings, checker)
        state.total_tokens += getattr(checker, "tokens", 0)
        state.prompt_trace["independent_review"] = {"checker": checker.name, "changes": changes}
    if mapping:
        for f in state.findings:
            f.claim_id = mapping.get(f.claim_id, f.claim_id)
    score = score_case_elvs(gold, state.findings)
    return {"state": state.to_dict(), "score": asdict(score), "claim_mapping": mapping or None}


def execute(args) -> None:
    base = ROOT / "results" / "eval" / args.name
    jobs = []
    for split in args.splits:
        for packet, gold in load_split(split, args.cases):
            for system in [x + E2E if args.claims == "extracted" else x for x in args.systems]:
                for k in range(1, args.repeats + 1):
                    out = base / "raw" / split / system / f"{packet.case_id}__r{k}.json"
                    if not out.exists():
                        jobs.append((split, system, k, packet, gold, out))
    total = len(jobs)
    print(f"{total} run(s) to do ({args.name}); finished runs are skipped.", flush=True)
    t0 = time.time()
    done = 0

    def work(job):
        split, system, k, packet, gold, out = job
        try:
            if system.endswith(E2E):
                from src.schemas import AtomicClaim
                ext = get_extraction(base, split, packet, gold, k, args.model, args.scripted)
                claims = [AtomicClaim.from_dict(c) for c in ext["claims"]]
                res = run_one(system, packet, gold, args.model, args.scripted, claims,
                              {e: g for g, e in ext["mapping"].items()}, reviewer=args.reviewer)
                res["extraction"] = {"extractor": ext["extractor"], **ext["meta"]}
            else:
                res = run_one(system, packet, gold, args.model, args.scripted, reviewer=args.reviewer)
        except Exception as exc:  # one failed run must not stop the evaluation
            return job, None, exc
        res.update({"split": split, "system": system, "repeat": k, "case_id": packet.case_id,
                    "model": "scripted-policy (no AI)" if args.scripted else args.model,
                    "finished": dt.datetime.now().isoformat(timespec="seconds")})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        return job, res, None

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for fut in as_completed([pool.submit(work, j) for j in jobs]):
            job, res, exc = fut.result()
            with LOCK:
                done += 1
                tag = f"[{done}/{total} · {time.time() - t0:,.0f}s] {job[0]} {job[1]} {job[3].case_id} r{job[2]}"
                print(f"{tag}: FAILED {exc}" if exc else f"{tag}: ELVS {res['score']['elvs_score']:.1f}", flush=True)


# ----------------------------------------------------------------------------- report
def rescore(r: Dict[str, Any], golds: Dict[tuple, Any]) -> Dict[str, Any]:
    """Score a saved run again with the current scorer, so metric fixes apply to old runs too.
    Falls back to the score saved with the run if the findings cannot be rebuilt."""
    from src.schemas import ClaimFinding
    key = (r["split"], r["case_id"])
    try:
        if key not in golds:
            d = ROOT / "data" / "cases" / SPLIT_DIRS[r["split"]]
            golds[key] = GoldCaseRecord.model_validate_json((d / f"{r['case_id']}_gold.json").read_text(encoding="utf-8"))
        findings = [ClaimFinding.from_dict(f) for f in r["state"].get("findings", [])]
        return asdict(score_case_elvs(golds[key], findings))
    except Exception:
        return r["score"]


def collect(base: Path) -> List[Dict[str, Any]]:
    rows = []
    golds: Dict[tuple, Any] = {}
    for f in sorted((base / "raw").glob("*/*/*.json")):
        if f.parent.name.startswith("_"):  # _extract/ holds cached claim extractions, not runs
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        r["score"] = rescore(r, golds)
        for d in r["score"]["claim_details"]:
            rows.append({"split": r["split"], "system": r["system"], "repeat": r["repeat"], "case_id": r["case_id"],
                         "claim_id": d["claim_id"], "gold": d["gold_status"], "pred": d["predicted_status"],
                         "S": d["S_i"], "E": d["E_i"], "A": d["A_i"], "joint": d["joint_pass"],
                         "num_err_pct": d.get("numeric_err_pct"),
                         "tokens": r["state"].get("total_tokens", 0), "cost": r["state"].get("estimated_cost_usd", 0.0),
                         "seconds": r["state"].get("wall_clock_seconds", 0.0),
                         "unsupported_facts": r["score"].get("unsupported_fact_count", 0),
                         "arith_errors": r["score"].get("arithmetic_error_count", 0),
                         "model": r.get("model")})
    return rows


def majority(rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """One outcome per claim across repeats: majority joint pass, most common predicted status."""
    by: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r["claim_id"], []).append(r)
    out = {}
    for cid, rs in by.items():
        preds = [r["pred"] for r in rs]
        out[cid] = {**rs[0], "joint": int(sum(r["joint"] for r in rs) * 2 > len(rs)),
                    "pred": max(set(preds), key=lambda p: (preds.count(p), str(p)))}
    return out


def report(args) -> None:
    base = ROOT / "results" / "eval" / args.name
    rows = collect(base)
    if not rows:
        print(f"No saved runs in {base}.")
        return
    verify = subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_cases.py"), "--verify"],
                            capture_output=True, text=True).stdout.strip()
    splits = [s for s in ("dev", "test", "test_unseen", "counterfactual", "paraphrase") if any(r["split"] == s for r in rows)]
    if "paraphrase" in splits:
        verify += " " + subprocess.run([sys.executable, str(ROOT / "scripts" / "make_paraphrase_twins.py"), "--verify"],
                                       capture_output=True, text=True).stdout.strip()
    systems = sorted({r["system"] for r in rows}, key=system_order)
    models = sorted({str(r["model"]) for r in rows})
    summary: Dict[str, Any] = {"name": args.name, "models": models, "generated": dt.datetime.now().isoformat(timespec="seconds"),
                               "test_set": verify, "splits": {}}
    L = [f"# Evaluation: {args.name}", "",
         f"Model(s): {', '.join(models)} · generated {summary['generated']}", "",
         f"> {verify}", "",
         "ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. "
         "**Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's "
         "ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a "
         "secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several "
         "repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.", ""]
    fmt = lambda x: "—" if x is None else f"{x:.1f}"  # noqa: E731
    for split in splits:
        srows = [r for r in rows if r["split"] == split]
        n_cases = len({r["case_id"] for r in srows})
        L += [f"## {split} split ({n_cases} cases, {len({r['claim_id'] for r in srows})} claims)", "",
              "| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | "
              "Evidence E | Arithmetic A | Macro-F1 |", "|---|---|---|---|---|---|---|---|---|---|"]
        L2 = ["", "| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | "
              "Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        L3 = ["", "<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; "
              "majority over repeats)</summary>", ""]
        summary["splits"][split] = {}
        for s in systems:
            sr = [r for r in srows if r["system"] == s]
            if not sr:
                continue
            reps = sorted({r["repeat"] for r in sr})
            per_rep_case = [case_mean([r for r in sr if r["repeat"] == k]) for k in reps]
            per_rep_claim = [claim_metrics([r for r in sr if r["repeat"] == k])["ELVS"] for k in reps]
            m, sd = mean_sd(per_rep_case)
            mc, sdc = mean_sd(per_rep_claim)
            maj = list(majority(sr).values())
            lo, hi = bootstrap_case_mean(maj)
            clo, chi = bootstrap_ci(maj)
            cm = claim_metrics(maj)
            f1 = macro_f1(maj)
            runs = {(r["case_id"], r["repeat"]): r for r in sr}
            nrun = max(1, len(runs))
            tok = sum(r["tokens"] for r in runs.values()) / nrun
            cost = sum(r["cost"] or 0.0 for r in runs.values()) / nrun
            secs = sum(r["seconds"] or 0.0 for r in runs.values()) / nrun
            unsup = sum(r["unsupported_facts"] for r in runs.values()) / nrun
            arith = sum(r["arith_errors"] for r in runs.values()) / nrun
            nerr = median(r["num_err_pct"] for r in sr)
            conf = confusion(maj)
            summary["splits"][split][s] = {
                "repeats": len(reps), "ELVS_per_case_mean": m, "ELVS_per_case_sd": sd, "ELVS_per_case_CI95": [lo, hi],
                "ELVS_claim_mean": mc, "ELVS_claim_sd": sdc, "ELVS_claim_CI95": [clo, chi], **cm, "macro_F1": f1,
                "unsupported_facts_per_case": round(unsup, 2), "arithmetic_errors_per_case": round(arith, 2),
                "median_numeric_error_pct": nerr, "tokens_per_case": round(tok), "cost_usd_per_case": round(cost, 5),
                "seconds_per_case": round(secs, 1), "confusion": conf}
            L.append(f"| {s} | {len(reps)} | **{fmt(m)}** ± {fmt(sd)} | {fmt(lo)}–{fmt(hi)} | {fmt(mc)} ± {fmt(sdc)} | "
                     f"{fmt(clo)}–{fmt(chi)} | {fmt(cm['S'])} | {fmt(cm['E'])} | {fmt(cm['A'])} | {fmt(f1)} |")
            nerr_s = "—" if nerr is None else f"{nerr:.2f}"
            L2.append(f"| {s} | {fmt(cm['red_flag_recall'])} | {fmt(cm['false_flag_rate'])} | "
                      f"{fmt(cm['false_resolution_rate'])} | {unsup:.2f} | {arith:.2f} | "
                      f"{nerr_s} | {tok:,.0f} | {cost:.4f} | {secs:,.1f} |")
            L3.append(f"**{s}**: " + "; ".join(
                f"{g} → " + ", ".join(f"{p} {n}" for p, n in row.items() if n) for g, row in conf.items()) + "  ")
        L += L2 + L3 + ["", "</details>"]
        L.append("")
        # paired comparisons: claim-level McNemar and case-level Wilcoxon, both Holm-corrected over the family
        pairs_done = []
        present = {r["system"] for r in srows}
        comps = list(COMPARISONS) + [(x, x + E2E) for x in RUNNER_SYSTEMS + AGENT_SYSTEMS if x + E2E in present]
        comps += [(a + E2E, b + E2E) for a, b in COMPARISONS if a + E2E in present and b + E2E in present]
        for a, b in comps:
            ma, mb = majority([r for r in srows if r["system"] == a]), majority([r for r in srows if r["system"] == b])
            common = sorted(set(ma) & set(mb))
            if not common or not ma or not mb:
                continue
            t = mcnemar_exact([ma[c]["joint"] for c in common], [mb[c]["joint"] for c in common])
            ca, cb = per_case_rates([ma[c] for c in common]), per_case_rates([mb[c] for c in common])
            cases = sorted(set(ca) & set(cb))
            w = wilcoxon_signed_rank([ca[c] for c in cases], [cb[c] for c in cases])
            pairs_done.append((a, b, len(common), len(cases), t, w))
        if pairs_done:
            hm = holm([x[4]["p_value"] for x in pairs_done])
            hw = holm([x[5]["p_value"] for x in pairs_done])
            pv = lambda p: "<0.0001" if p < 0.0001 else f"{p:.4f}"  # noqa: E731
            star = lambda p: " *" if p < 0.05 else ""  # noqa: E731
            L += ["", "**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: "
                  "per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running "
                  f"{len(pairs_done)} comparisons.", "",
                  "| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | "
                  "First better | Second better | Wilcoxon p | Holm p |", "|---|---|---|---|---|---|---|---|---|---|---|"]
            summary["splits"][split]["_paired"] = []
            for (a, b, n, nc, t, w), ht, hwv in zip(pairs_done, hm, hw):
                L.append(f"| {a} vs {b} | {n} | {t['only_first']} | {t['only_second']} | {pv(t['p_value'])} | "
                         f"{pv(ht)}{star(ht)} | {nc} | {w['first_better']} | {w['second_better']} | "
                         f"{pv(w['p_value'])} | {pv(hwv)}{star(hwv)} |")
                summary["splits"][split]["_paired"].append({"a": a, "b": b, "claims": n, "mcnemar": t, "mcnemar_holm": ht,
                                                            "cases": nc, "wilcoxon": w, "wilcoxon_holm": hwv})
            L += ["", "\\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for "
                  "the number of comparisons.", ""]
    # claim extraction (proposal Objective 1)
    ext_rows = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((base / "raw").glob("*/_extract/*.json"))]
    if ext_rows:
        from src.extract import combine_scores
        L += ["## Claim extraction (declaration → atomic claims)", "",
              "Each answer-key claim is paired with at most one extracted claim (same type, same amount or "
              "overlapping wording). Precision = paired / extracted; recall = paired / answer-key claims. Field "
              "accuracies are over the paired claims; entity F1 compares the named people and organisations. "
              "Mean ± sd over repeats.", "",
              "| Split | Extractor | Runs | Precision | Recall | **F1** | Type | Amount | Currency | Period start | "
              "Entity F1 | Recall by claim type | Tokens / case |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        summary["extraction"] = {}
        for split in [x for x in ("dev", "test", "test_unseen", "counterfactual", "paraphrase") if any(e["split"] == x for e in ext_rows)]:
            for exname in sorted({e["extractor"] for e in ext_rows if e["split"] == split}):
                er = [e for e in ext_rows if e["split"] == split and e["extractor"] == exname]
                reps = sorted({e["repeat"] for e in er})
                per = [combine_scores([e["scores"] for e in er if e["repeat"] == k]) for k in reps]
                ms = {k: mean_sd(p[k] for p in per) for k in ("precision", "recall", "F1", "type_acc", "amount_acc",
                                                              "currency_acc", "period_start_acc", "entity_F1")}
                allc = combine_scores([e["scores"] for e in er])
                tok = sum(e["meta"].get("tokens", 0) for e in er) / max(1, len(er))
                f = lambda k: "—" if ms[k][0] is None else f"{ms[k][0]:.1f} ± {ms[k][1]:.1f}"  # noqa: E731
                L.append(f"| {split} | {exname} | {len(reps)} | {f('precision')} | {f('recall')} | **{f('F1')}** | "
                         f"{f('type_acc')} | {f('amount_acc')} | {f('currency_acc')} | {f('period_start_acc')} | "
                         f"{f('entity_F1')} | " + ", ".join(f"{k} {v}" for k, v in allc["recall_by_type"].items())
                         + f" | {tok:,.0f} |")
                summary["extraction"][f"{split}/{exname}"] = {"repeats": len(reps), "mean_sd": ms, "pooled": allc}
        L += ["", "Runs named `<system>_e2e` verify these extracted claims instead of the answer-key claims, so "
              "`C` vs `C_e2e` shows what extraction errors cost the final verdicts.", ""]
    # counterfactual consistency
    pairs_file = ROOT / "data" / "cases" / "counterfactual" / "PAIRS.json"
    if "test" in splits and "counterfactual" in splits and pairs_file.exists():
        pairs = json.loads(pairs_file.read_text(encoding="utf-8"))
        L += ["## Counterfactual consistency", "",
              "Each twin differs from its test case in one fact, which flips exactly one claim's correct verdict. "
              "**CCR**: share of those claims where the system is right on both the original and the twin. "
              "**Stability**: the same for the claims whose verdict must not change.", "",
              "| System | Flipped claims | CCR | Unchanged claims | Stability | By edit (right on both / pairs) |", "|---|---|---|---|---|---|"]
        summary["counterfactual"] = {}
        for s in systems:
            mo = majority([r for r in rows if r["system"] == s and r["split"] == "test"])
            mt = majority([r for r in rows if r["system"] == s and r["split"] == "counterfactual"])
            if not mo or not mt:
                continue
            cc = counterfactual_consistency(pairs, {k: v["pred"] for k, v in mo.items()}, {k: v["pred"] for k, v in mt.items()})
            summary["counterfactual"][s] = cc
            L.append(f"| {s} | {cc['flipped_claims']} | {cc['CCR']} | {cc['unchanged_claims']} | {cc['stability']} | "
                     + "; ".join(f"{k} {v}" for k, v in cc["by_edit"].items()) + " |")
        L.append("")
    # paraphrase stability (counterfactual test iii)
    para_file = ROOT / "data" / "cases" / "paraphrase" / "PAIRS.json"
    if "test" in splits and "paraphrase" in splits and para_file.exists():
        ppairs = json.loads(para_file.read_text(encoding="utf-8"))
        L += ["## Paraphrase stability", "",
              "Each twin has the same documents and answer key as its test case; only the declaration is reworded "
              "(wording, number and month format, sentence order). No verdict should change. **Agreement**: share "
              "of claims with the same verdict on both. **Right on both**: same verdict and it is the correct one. "
              "**Changed and wrong**: the twin's verdict differs and is wrong, the failure this test looks for.", "",
              "| System | Claims | Agreement | Right on both | Changed and wrong |", "|---|---|---|---|---|"]
        summary["paraphrase"] = {}
        for s in systems:
            mo = majority([r for r in rows if r["system"] == s and r["split"] == "test"])
            mt = majority([r for r in rows if r["system"] == s and r["split"] == "paraphrase"])
            if not mo or not mt:
                continue
            n = agree = both = broke = 0
            for pr in ppairs:
                for c in pr["unchanged_claims"]:
                    if c["original"] not in mo or c["twin"] not in mt:
                        continue
                    a, b = mo[c["original"]]["pred"], mt[c["twin"]]["pred"]
                    n += 1
                    agree += a == b
                    both += a == b == c["gold_original"]
                    broke += a != b and b != c["gold_twin"]
            if n:
                pc = lambda x: round(100.0 * x / n, 1)  # noqa: E731
                summary["paraphrase"][s] = {"claims": n, "agreement": pc(agree), "right_on_both": pc(both),
                                            "changed_and_wrong": pc(broke)}
                L.append(f"| {s} | {n} | {pc(agree)} | {pc(both)} | {pc(broke)} |")
        L.append("")
    L += ["## Reading this report", "",
          "- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.",
          "- False resolutions (an unresolved claim called supported) are the next most serious error.",
          "- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.",
          "- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.", ""]
    base.mkdir(parents=True, exist_ok=True)
    (base / "summary.md").write_text("\n".join(L), encoding="utf-8")
    (base / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    with open(base / "claims.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("\n".join(L))
    print(f"\nWritten: {(base / 'summary.md').relative_to(ROOT)}, summary.json, claims.csv")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="results folder name under results/eval/")
    ap.add_argument("--model", default="deepseek-chat", help="model key (deepseek-chat, qwen3.5-9b-local, ...)")
    ap.add_argument("--scripted", action="store_true", help="drive the agent with the fixed rule (no AI)")
    ap.add_argument("--splits", nargs="+", default=["test"], choices=list(SPLIT_DIRS))
    ap.add_argument("--systems", nargs="+", default=["A", "B", "C", "D"], choices=RUNNER_SYSTEMS + AGENT_SYSTEMS)
    ap.add_argument("--reviewer", choices=["lexical", "llm"], default="lexical",
                    help="for C_rev / D_rev: the deterministic support check, or the independent LLM reviewer")
    ap.add_argument("--claims", choices=["gold", "extracted"], default="gold",
                    help="verify the answer-key claims (default) or claims the model extracts itself (end to end)")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--cases", nargs="*", help="only these case ids")
    ap.add_argument("--workers", type=int, default=1, help="parallel runs (API models only; keep 1 for local Ollama)")
    ap.add_argument("--report-only", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    if not args.report_only:
        execute(args)
    report(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
