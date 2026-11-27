"""Retrieval comparison (proposal Sec. 4.2): lexical vs embedding retrieval of the evidence for each claim.

For every answer-key claim that has gold evidence spans, the query is the claim text and the candidates are
all evidence spans of that case. Each method ranks the candidates; we score

    top-1 accuracy  the first hit is a gold span
    MRR             1 / rank of the first gold span
    recall@3        a gold span is in the top 3

Methods
    tfidf   TF-IDF cosine (scikit-learn), with the project's tokenizer (amounts normalised)
    bm25    the BM25 index the agent uses (src/agent/rag.py)
    embed   Sentence-BERT embeddings (all-MiniLM-L6-v2), cosine similarity
    hybrid  reciprocal-rank fusion of bm25 and embed

Distractors (so the task is not trivially easy, as the proposal says): for each gold span we add copies that
look almost the same but are wrong, i.e. the amount changed by 8-25%, the year shifted, or the employer /
lender replaced by another case's company. They are never gold.

    python scripts/retrieval_benchmark.py                       # dev + test, with and without distractors
    python scripts/retrieval_benchmark.py --splits test --no-embed   # without the embedding model

No language model is involved and nothing is tuned on these results; the output goes to results/retrieval/.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path
from typing import Dict, List, Sequence

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.agent.rag import BM25Index, Passage, tokenize  # noqa: E402
from src.eval.stats import holm, wilcoxon_signed_rank  # noqa: E402
from src.schemas import ClientPacket, GoldCaseRecord  # noqa: E402

AMOUNT = re.compile(r"(?<![\w/])(\d{1,3}(?:,\d{3})+(?:\.\d+)?)")
YEAR = re.compile(r"\b(20[0-3]\d)\b")
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def load(split: str):
    d = ROOT / "data" / "cases" / split
    for p in sorted(d.glob("*_packet.json")):
        cid = p.name[: -len("_packet.json")]
        yield (ClientPacket.model_validate_json(p.read_text(encoding="utf-8")),
               GoldCaseRecord.model_validate_json((d / f"{cid}_gold.json").read_text(encoding="utf-8")))


def all_companies(cases) -> List[str]:
    names = set()
    for packet, gold in cases:
        for g in gold.gold_claims:
            for e in g.gold_claim.persons_entities[1:]:
                if re.search(r"Limited|Ltd|Bank", e):
                    names.add(e)
    return sorted(names)


def distractors(span_text: str, entities: Sequence[str], others: Sequence[str], rng: random.Random) -> List[str]:
    out = []
    if AMOUNT.search(span_text):  # similar amount
        def bump(m):
            v = float(m.group(1).replace(",", "")) * (1 + rng.choice([-1, 1]) * rng.uniform(0.08, 0.25))
            return f"{v:,.2f}" if "." in m.group(1) else f"{round(v, -3):,.0f}"
        out.append(AMOUNT.sub(bump, span_text))
    if YEAR.search(span_text):  # other year
        shift = rng.choice([-2, -1, 1])
        out.append(YEAR.sub(lambda m: str(int(m.group(1)) + shift), span_text))
    for e in entities:  # other employer / lender
        if e in span_text and others:
            out.append(span_text.replace(e, rng.choice([o for o in others if o != e] or others)))
            break
    return [t for t in out if t != span_text]


class Ranker:
    def __init__(self, use_embed: bool):
        self.model = None
        if use_embed:
            from sentence_transformers import SentenceTransformer
            self.model = SentenceTransformer(EMBED_MODEL)

    def rank(self, method: str, query: str, passages: List[Passage]) -> List[str]:
        texts = [f"{p.title} {p.section} {p.text}" for p in passages]
        ids = [p.passage_id for p in passages]
        if method == "bm25":
            hits = BM25Index(passages).search(query, k=len(passages))
            ranked = [h["id"] for h in hits]
            return ranked + [i for i in ids if i not in ranked]  # unmatched passages go last
        if method == "tfidf":
            from sklearn.feature_extraction.text import TfidfVectorizer
            vec = TfidfVectorizer(tokenizer=tokenize, lowercase=False, token_pattern=None)
            m = vec.fit_transform(texts + [query])
            sims = (m[:-1] @ m[-1].T).toarray().ravel()
            return [ids[i] for i in sorted(range(len(ids)), key=lambda i: -sims[i])]
        if method == "embed":
            e = self.model.encode(texts + [query], normalize_embeddings=True, show_progress_bar=False)
            sims = e[:-1] @ e[-1]
            return [ids[i] for i in sorted(range(len(ids)), key=lambda i: -float(sims[i]))]
        if method == "hybrid":
            score: Dict[str, float] = {}
            for sub in ("bm25", "embed"):
                for r, pid in enumerate(self.rank(sub, query, passages)):
                    score[pid] = score.get(pid, 0.0) + 1.0 / (60 + r + 1)
            return sorted(ids, key=lambda i: -score[i])
        raise ValueError(method)


def evaluate(split: str, methods: List[str], ranker: Ranker, n_distract: bool, seed: int = 7607) -> Dict:
    cases = list(load(split))
    others = all_companies(cases)
    rng = random.Random(seed)
    rows = []
    for packet, gold in cases:
        base = [Passage(s.span_id, "document", s.text, d.evidence_id, d.title, s.section_label or "")
                for d in packet.documents for s in d.spans]
        by_id = {p.passage_id: p for p in base}
        for g in gold.gold_claims:
            rel = set(g.supporting_or_conflicting_span_ids) | set(g.agreed_alternative_span_ids)
            rel &= set(by_id)
            if not rel:
                continue  # claims whose evidence is missing have nothing to retrieve
            pool = list(base)
            if n_distract:
                for sid in sorted(rel):
                    src = by_id[sid]
                    for k, t in enumerate(distractors(src.text, g.gold_claim.persons_entities[1:], others, rng)):
                        pool.append(Passage(f"DIST_{sid}_{k}", "document", t, src.evidence_id, src.title, src.section))
            row = {"case_id": packet.case_id, "claim_id": g.claim_id, "pool": len(pool)}
            for m in methods:
                ranked = ranker.rank(m, g.gold_claim.asserted_event, pool)
                first = next((i for i, pid in enumerate(ranked) if pid in rel), None)
                row[m] = {"top1": int(first == 0), "rr": 1.0 / (first + 1) if first is not None else 0.0,
                          "r3": int(first is not None and first < 3),
                          "top1_is_distractor": int(ranked[0].startswith("DIST_"))}
            rows.append(row)
    return {"split": split, "distractors": n_distract, "rows": rows}


def per_case(rows, m, key):
    by: Dict[str, List[float]] = {}
    for r in rows:
        by.setdefault(r["case_id"], []).append(r[m][key])
    return {c: sum(v) / len(v) for c, v in by.items()}


def boot(rows, m, key, n=2000, seed=0):
    vals = list(per_case(rows, m, key).values())
    rng = random.Random(seed)
    s = sorted(sum(vals[rng.randrange(len(vals))] for _ in vals) / len(vals) for _ in range(n))
    return round(100 * s[int(0.025 * n)], 1), round(100 * s[int(0.975 * n) - 1], 1)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--splits", nargs="+", default=["dev", "test"])
    ap.add_argument("--no-embed", action="store_true", help="skip the embedding model (lexical methods only)")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    methods = ["tfidf", "bm25"] + ([] if args.no_embed else ["embed", "hybrid"])
    ranker = Ranker(not args.no_embed)
    L = ["# Retrieval comparison: finding the evidence for each claim", "",
         "Query = the claim; candidates = every evidence span in the case (plus look-alike distractors in the "
         "second table of each split). Top-1 = the first hit is gold evidence; MRR = mean of 1/rank of the "
         "first gold span; R@3 = gold span in the top 3; 'Distractor first' = the top hit was a planted "
         "look-alike. Rates are per-case means (%), 95% CI by case bootstrap. "
         f"Embedding model: `{EMBED_MODEL}`.", ""]
    out = {"methods": methods, "results": []}
    for split in args.splits:
        for dis in (False, True):
            res = evaluate(split, methods, ranker, dis)
            rows = res["rows"]
            if not rows:
                continue
            pool = sum(r["pool"] for r in rows) / len(rows)
            L += [f"## {split} · {'with distractors' if dis else 'no distractors'} "
                  f"({len({r['case_id'] for r in rows})} cases, {len(rows)} claims, {pool:.1f} candidates / claim)", "",
                  "| Method | Top-1 | 95% CI | MRR | 95% CI | R@3 | Distractor first |", "|---|---|---|---|---|---|---|"]
            summ = {}
            for m in methods:
                t1 = per_case(rows, m, "top1")
                rr = per_case(rows, m, "rr")
                r3 = per_case(rows, m, "r3")
                dfirst = per_case(rows, m, "top1_is_distractor")
                mean = lambda d: 100 * sum(d.values()) / len(d)  # noqa: E731
                lo1, hi1 = boot(rows, m, "top1")
                lor, hir = boot(rows, m, "rr")
                summ[m] = {"top1": round(mean(t1), 1), "top1_CI": [lo1, hi1], "MRR": round(mean(rr), 1),
                           "MRR_CI": [lor, hir], "R@3": round(mean(r3), 1), "distractor_first": round(mean(dfirst), 1)}
                L.append(f"| {m} | {mean(t1):.1f} | {lo1}–{hi1} | {mean(rr):.1f} | {lor}–{hir} | {mean(r3):.1f} | "
                         f"{mean(dfirst):.1f} |" if dis else
                         f"| {m} | {mean(t1):.1f} | {lo1}–{hi1} | {mean(rr):.1f} | {lor}–{hir} | {mean(r3):.1f} | — |")
            pairs = [(a, b) for i, a in enumerate(methods) for b in methods[i + 1:]]
            tests = []
            for a, b in pairs:
                ca, cb = per_case(rows, a, "rr"), per_case(rows, b, "rr")
                ks = sorted(ca)
                tests.append((a, b, wilcoxon_signed_rank([ca[k] for k in ks], [cb[k] for k in ks])))
            if tests and len({r["case_id"] for r in rows}) > 5:
                adj = holm([t["p_value"] for *_, t in tests])
                L += ["", "Paired per-case MRR (exact Wilcoxon signed-rank, Holm-corrected):", "",
                      "| Comparison | Cases first better | Cases second better | p | Holm p |", "|---|---|---|---|---|"]
                for (a, b, t), h in zip(tests, adj):
                    pv = "<0.0001" if t["p_value"] < 0.0001 else f"{t['p_value']:.4f}"
                    hv = "<0.0001" if h < 0.0001 else f"{h:.4f}"
                    L.append(f"| {a} vs {b} | {t['first_better']} | {t['second_better']} | {pv} | {hv}"
                             f"{' *' if h < 0.05 else ''} |")
            L.append("")
            out["results"].append({"split": split, "distractors": dis, "summary": summ, "claims": rows,
                                   "paired_MRR": [{"a": a, "b": b, **t} for a, b, t in tests]})
    L += ["Dev cases were used while building the system; report the test split. Distractors are planted "
          "copies with one fact changed (amount ±8–25%, year shifted, or another company's name).", ""]
    d = ROOT / "results" / "retrieval"
    d.mkdir(parents=True, exist_ok=True)
    (d / "summary.md").write_text("\n".join(L), encoding="utf-8")
    (d / "summary.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    print("\n".join(L))
    print(f"\nWritten: {(d / 'summary.md').relative_to(ROOT)}, summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
