"""Statistics for the evaluation report (standard library only).

* Claim-level ("micro") metrics: every claim counts once, so cases with more claims weigh more.
* 95% confidence intervals by a case-level (cluster) bootstrap: claims in one case are not independent,
  so whole cases are resampled.
* Paired comparison of two systems on the same claims with the exact McNemar test.
* Counterfactual consistency on twin pairs.
"""

from __future__ import annotations

import math
import random
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

Claim = Dict[str, object]  # {"case_id", "claim_id", "gold", "pred", "S", "E", "A", "joint"}


def rate(num: int, den: int) -> Optional[float]:
    return round(100.0 * num / den, 2) if den else None


def claim_metrics(claims: Sequence[Claim]) -> Dict[str, Optional[float]]:
    n = len(claims)
    rf = [c for c in claims if c["gold"] == "potential_red_flag"]
    nonrf = [c for c in claims if c["gold"] != "potential_red_flag"]
    unres = [c for c in claims if c["gold"] == "unresolved"]
    return {
        "n_claims": n,
        "ELVS": rate(sum(c["joint"] for c in claims), n),
        "S": rate(sum(c["S"] for c in claims), n),
        "E": rate(sum(c["E"] for c in claims), n),
        "A": rate(sum(c["A"] for c in claims), n),
        "red_flag_recall": rate(sum(c["pred"] == "potential_red_flag" for c in rf), len(rf)),
        "false_flag_rate": rate(sum(c["pred"] == "potential_red_flag" for c in nonrf), len(nonrf)),
        "false_resolution_rate": rate(sum(c["pred"] == "supported" for c in unres), len(unres)),
        "no_verdict": rate(sum(c["pred"] is None for c in claims), n),
    }


def bootstrap_ci(claims: Sequence[Claim], key: str = "joint", n_boot: int = 2000, seed: int = 0,
                 filt=None) -> Tuple[Optional[float], Optional[float]]:
    """95% percentile CI of the claim-level rate of `key`, resampling whole cases."""
    by_case: Dict[str, List[Claim]] = {}
    for c in claims:
        if filt is None or filt(c):
            by_case.setdefault(str(c["case_id"]), []).append(c)
    cases = list(by_case.values())
    if len(cases) < 2:
        return None, None
    rng = random.Random(seed)
    stats = []
    for _ in range(n_boot):
        sample = [cases[rng.randrange(len(cases))] for _ in cases]
        num = sum(sum(1 for c in cs if c[key] in (1, True)) for cs in sample)
        den = sum(len(cs) for cs in sample)
        stats.append(100.0 * num / den if den else 0.0)
    stats.sort()
    return round(stats[int(0.025 * n_boot)], 1), round(stats[int(0.975 * n_boot) - 1], 1)


def mcnemar_exact(a: Sequence[int], b: Sequence[int]) -> Dict[str, object]:
    """Exact two-sided McNemar test on paired 0/1 outcomes (same claims, two systems)."""
    assert len(a) == len(b)
    only_a = sum(1 for x, y in zip(a, b) if x and not y)
    only_b = sum(1 for x, y in zip(a, b) if y and not x)
    n = only_a + only_b
    if n == 0:
        return {"only_first": 0, "only_second": 0, "p_value": 1.0}
    k = min(only_a, only_b)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return {"only_first": only_a, "only_second": only_b, "p_value": min(1.0, p)}


def mean_sd(xs: Iterable[float]) -> Tuple[Optional[float], Optional[float]]:
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) if len(xs) > 1 else 0.0
    return round(m, 2), round(sd, 2)


def counterfactual_consistency(pairs: List[Dict[str, object]], pred_orig: Dict[str, Optional[str]],
                               pred_twin: Dict[str, Optional[str]]) -> Dict[str, object]:
    """CCR over the claims whose verdict must flip, plus stability over the claims that must not.

    CCR = share of flipped claims where the system is right on BOTH the original and the twin
    (it noticed the one fact that changed). Stability = share of unchanged claims where the system is
    right on both (it was not thrown by the edit elsewhere in the case).
    """
    flip_both = flip_n = stable_both = stable_n = 0
    by_kind: Dict[str, List[int]] = {}
    for p in pairs:
        for c in p["changed_claims"]:
            if c["original"] not in pred_orig or c["twin"] not in pred_twin:
                continue
            ok = pred_orig[c["original"]] == c["gold_original"] and pred_twin[c["twin"]] == c["gold_twin"]
            flip_n += 1
            flip_both += ok
            by_kind.setdefault(f"{p['flipped']}: {p['from']} -> {p['to']}", []).append(int(ok))
        for c in p["unchanged_claims"]:
            if c["original"] not in pred_orig or c["twin"] not in pred_twin:
                continue
            stable_n += 1
            stable_both += pred_orig[c["original"]] == c["gold_original"] and pred_twin[c["twin"]] == c["gold_twin"]
    return {"flipped_claims": flip_n, "CCR": rate(flip_both, flip_n),
            "unchanged_claims": stable_n, "stability": rate(stable_both, stable_n),
            "by_edit": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(by_kind.items())}}


# ----------------------------------------------------------------------------- per-case (macro) scores
# The proposal (Sec. 4.3, Eq. 1) defines ELVS per case and reports "the equally weighted mean of per-case
# ELVS values, so larger cases do not dominate". That is the primary score; the claim-level rate above is
# reported next to it as a secondary view.

def per_case_rates(claims: Sequence[Claim], key: str = "joint") -> Dict[str, float]:
    by: Dict[str, List[Claim]] = {}
    for c in claims:
        by.setdefault(str(c["case_id"]), []).append(c)
    return {cid: 100.0 * sum(1 for c in cs if c[key] in (1, True)) / len(cs) for cid, cs in by.items() if cs}


def case_mean(claims: Sequence[Claim], key: str = "joint") -> Optional[float]:
    r = per_case_rates(claims, key)
    return round(sum(r.values()) / len(r), 2) if r else None


def bootstrap_case_mean(claims: Sequence[Claim], key: str = "joint", n_boot: int = 2000,
                        seed: int = 0) -> Tuple[Optional[float], Optional[float]]:
    """95% percentile CI of the mean per-case rate, resampling cases."""
    vals = list(per_case_rates(claims, key).values())
    if len(vals) < 2:
        return None, None
    rng = random.Random(seed)
    stats = sorted(sum(vals[rng.randrange(len(vals))] for _ in vals) / len(vals) for _ in range(n_boot))
    return round(stats[int(0.025 * n_boot)], 1), round(stats[int(0.975 * n_boot) - 1], 1)


LABELS = ("supported", "unresolved", "potential_red_flag")


def macro_f1(claims: Sequence[Claim]) -> Optional[float]:
    """Macro-F1 over the three verdict labels (a missing verdict counts as wrong for every label)."""
    if not claims:
        return None
    f1s = []
    for lab in LABELS:
        tp = sum(1 for c in claims if c["gold"] == lab and c["pred"] == lab)
        fp = sum(1 for c in claims if c["gold"] != lab and c["pred"] == lab)
        fn = sum(1 for c in claims if c["gold"] == lab and c["pred"] != lab)
        if tp + fp + fn == 0:
            continue
        f1s.append(2 * tp / (2 * tp + fp + fn))
    return round(100.0 * sum(f1s) / len(f1s), 2) if f1s else None


def confusion(claims: Sequence[Claim]) -> Dict[str, Dict[str, int]]:
    out = {g: {p: 0 for p in LABELS + ("none",)} for g in LABELS}
    for c in claims:
        if c["gold"] in out:
            out[c["gold"]][c["pred"] if c["pred"] in LABELS else "none"] += 1
    return out


def median(xs: Iterable[float]) -> Optional[float]:
    v = sorted(x for x in xs if x is not None)
    if not v:
        return None
    m = len(v) // 2
    return round(v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2, 3)


def wilcoxon_signed_rank(a: Sequence[float], b: Sequence[float]) -> Dict[str, object]:
    """Exact two-sided Wilcoxon signed-rank test on paired per-case scores (zero differences dropped,
    tied absolute differences get average ranks; the exact null distribution is built by dynamic
    programming over the doubled ranks, so it is valid with ties)."""
    d = [x - y for x, y in zip(a, b) if abs(x - y) > 1e-9]
    n = len(d)
    if n == 0:
        return {"n_nonzero": 0, "first_better": 0, "second_better": 0, "p_value": 1.0}
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(abs(d[order[j + 1]]) - abs(d[order[i]])) < 1e-9:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    r2 = [int(round(2 * r)) for r in ranks]  # integers
    w_plus = sum(r for r, x in zip(r2, d) if x > 0)
    total = sum(r2)
    dist = {0: 1}
    for r in r2:
        nxt: Dict[int, int] = {}
        for s, c in dist.items():
            nxt[s] = nxt.get(s, 0) + c
            nxt[s + r] = nxt.get(s + r, 0) + c
        dist = nxt
    lo = min(w_plus, total - w_plus)
    p = 2 * sum(c for s, c in dist.items() if s <= lo) / 2 ** n
    return {"n_nonzero": n, "first_better": sum(1 for x in d if x > 0), "second_better": sum(1 for x in d if x < 0),
            "p_value": min(1.0, p)}


def holm(pvals: Sequence[float]) -> List[float]:
    """Holm-Bonferroni adjusted p-values (controls the family-wise error over all comparisons)."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj
