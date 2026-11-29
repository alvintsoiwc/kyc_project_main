"""Claim extraction (proposal Objective 1, pipeline step 2): declaration text -> atomic SoW claims.

Two extractors share one output format (a list of AtomicClaim):

* LLMClaimExtractor  - the model reads the client's declaration and returns typed JSON claims, following a
                       fixed annotation guideline and one worked example from the DEV split.
* RuleClaimExtractor - a no-AI baseline built from keyword and regex rules. It exists so the extraction
                       metrics and the end-to-end pipeline can be tested offline, and as a floor to beat.

Claims are the client's assertions, so the extractor reads the declaration only, not the documents.

Scoring (proposal Table 2, "claim extraction"):
* align() pairs each answer-key claim with at most one extracted claim (one-to-one, greedy on a similarity
  score from claim type, amount and wording);
* extraction_scores() gives claim-level precision / recall / F1 and, on the matched pairs, the accuracy of
  each normalised field (type, amount, currency, period start) and an entity-level F1.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.schemas import AtomicClaim, SourceType

# ----------------------------------------------------------------------------- guideline
GUIDELINE = """You extract source-of-wealth (SoW) claims from a bank client's own declaration, for a Hong Kong
onboarding review. You do NOT verify anything; you only record what the client asserts.

Split the declaration into ATOMIC claims: one claim per assertion that a reviewer would check against a
separate record. Use these claim types (source_type):
- employment:
  (a) the job itself: role, employer and since when (amount null);
  (b) each stated income figure for a period, e.g. annual salary or income for a tax year (amount = that figure);
  (c) each bonus or one-off payment from the employer (amount = the payment);
  (d) accumulated savings from salary (amount = the savings figure; persons = the client only).
  If the client states a job together with its pay for a fixed period, (a) and (b) may be one claim.
- property_purchase:
  (a) the purchase: which property, the price (amount = price), and the mortgage lender and amount, if any;
  (b) the equity / down payment and what funded it (amount = the equity figure), when the client states it.
- property_sale:
  (a) the sale: which property and the gross price (amount = price);
  (b) the net proceeds, if stated separately (amount = net proceeds).
- business_sale: the sale of a business or shareholding (amount = consideration received).
- investment_income: dividends, interest or other investment income (amount = the income).

Field rules:
- persons_entities: the client's masked id first, then the organisations or people named in that claim
  (employer, lender, buyer, company sold). Use names exactly as written.
- time_period: "YYYY-MM", "YYYY-MM to YYYY-MM" or "YYYY-MM-DD". A Hong Kong tax year 2024/25 is
  "2024-04 to 2025-03". For "since <month year>" give "<start> to <latest month the declaration implies>",
  or just the start if nothing later is implied.
- currency: as written (HKD by default). amount: a plain number (e.g. 1176000), null if no figure is asserted.
- asserted_event: one short sentence restating the claim in the client's terms, with its figures.
- Do not merge two figures into one claim, do not invent claims, do not judge whether claims are true.

Return JSON only: {"claims": [{"source_type": ..., "persons_entities": [...], "time_period": ...,
"currency": ..., "amount": ..., "asserted_event": ...}, ...]}"""

# One worked example, taken from the DEV split (never from the test set).
EXAMPLE_CLIENT = "LUI_T_H"
EXAMPLE_DECLARATION = (
    "I have served as Operations Director at Pacific Quantum Logistics Limited since January 2020. For the "
    "2024/25 tax year (April 2024 to March 2025), my annual employment income was HKD 2,400,000 (HKD 200,000 "
    "per month). Over my five years at Pacific Quantum Logistics Limited, I accumulated HKD 4,200,000 in personal "
    "salary savings. In August 2025, I purchased Flat A, 26/F, Taikoo Shing, Quarry Bay for HKD 16,800,000, "
    "funded by an HKD 8,400,000 mortgage from Standard Chartered Bank (HK) Limited and HKD 8,400,000 from my "
    "personal salary savings.")
EXAMPLE_OUTPUT = """{"claims": [
 {"source_type": "employment", "persons_entities": ["LUI_T_H", "Pacific Quantum Logistics Limited"], "time_period": "2020-01 to 2025-03", "currency": "HKD", "amount": null, "asserted_event": "Employed as Operations Director at Pacific Quantum Logistics Limited since January 2020"},
 {"source_type": "employment", "persons_entities": ["LUI_T_H", "Pacific Quantum Logistics Limited"], "time_period": "2024-04 to 2025-03", "currency": "HKD", "amount": 2400000, "asserted_event": "Annual employment income of HKD 2,400,000 for the 2024/25 tax year"},
 {"source_type": "employment", "persons_entities": ["LUI_T_H"], "time_period": "2020-01 to 2025-07", "currency": "HKD", "amount": 4200000, "asserted_event": "Accumulated HKD 4,200,000 in personal salary savings over five years"},
 {"source_type": "property_purchase", "persons_entities": ["LUI_T_H", "Standard Chartered Bank (HK) Limited"], "time_period": "2025-08", "currency": "HKD", "amount": 16800000, "asserted_event": "Purchase of Flat A, 26/F, Taikoo Shing for HKD 16,800,000 with an HKD 8,400,000 mortgage from Standard Chartered Bank"},
 {"source_type": "property_purchase", "persons_entities": ["LUI_T_H"], "time_period": "2025-08", "currency": "HKD", "amount": 8400000, "asserted_event": "Equity down payment of HKD 8,400,000 for Taikoo Shing funded from personal salary savings"}
]}"""


def _to_claims(raw: Sequence[Dict[str, Any]], case_id: str, client: str) -> List[AtomicClaim]:
    out: List[AtomicClaim] = []
    for item in raw:
        try:
            st = SourceType(str(item.get("source_type", "")).strip().lower())
        except ValueError:
            continue  # a type outside the schema cannot be verified; drop it
        ents = [str(e) for e in (item.get("persons_entities") or []) if str(e).strip()]
        if client and client not in ents:
            ents.insert(0, client)
        amt = item.get("amount")
        try:
            amt = float(str(amt).replace(",", "")) if amt not in (None, "", "null") else None
        except ValueError:
            amt = None
        out.append(AtomicClaim(claim_id=f"{case_id}_X{len(out) + 1}", case_id=case_id, source_type=st,
                               persons_entities=ents, time_period=str(item.get("time_period") or ""),
                               currency=str(item.get("currency") or "HKD").upper(), amount=amt,
                               asserted_event=str(item.get("asserted_event") or "").strip()))
    return out


class LLMClaimExtractor:
    name = "llm"

    def __init__(self, model_key: Optional[str] = None):
        from src.harness.llm_client import OpenAICompatibleClient
        from src.llm_config import get_model_config
        self.config = get_model_config(model_key)
        self.llm = OpenAICompatibleClient(self.config)
        self.name = f"llm:{self.config.model_id}"

    def extract(self, packet) -> Tuple[List[AtomicClaim], Dict[str, Any]]:
        t0 = time.time()
        user = (f"Worked example\nClient id: {EXAMPLE_CLIENT}\nDeclaration: {EXAMPLE_DECLARATION}\nOutput: "
                f"{EXAMPLE_OUTPUT}\n\nNow this client\nClient id: {packet.client_name_masked}\n"
                f"Declaration: {packet.declaration_narrative}\nOutput:")
        data, m = self.llm.chat_json(GUIDELINE, user, temperature=0.0)
        raw = data.get("claims", []) if isinstance(data, dict) else []
        claims = _to_claims(raw if isinstance(raw, list) else [], packet.case_id, packet.client_name_masked)
        return claims, {"extractor": self.name, "tokens": m.total_tokens, "cost_usd": m.estimated_cost_usd,
                        "seconds": round(time.time() - t0, 2)}


# ----------------------------------------------------------------------------- rule baseline
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
MONEY = re.compile(r"\b(HKD|USD|HK\$|US\$)\s?([\d,]+(?:\.\d+)?)\s*(million|m\b)?", re.I)
MONTH_YEAR = re.compile(r"\b(" + "|".join(MONTHS) + r")\s+(\d{4})\b", re.I)
TAX_YEAR = re.compile(r"\b(20\d\d)/(\d\d)\b")
ORG = re.compile(r"((?:[A-Z][\w&'.\-]*|\(HK\)|\(Hong Kong\))(?:\s+(?:[A-Z][\w&'.\-]*|\(HK\)|\(Hong Kong\)|of|and|&))*"
                 r"\s+(?:Limited|Ltd\.?|Bank|Holdings|Inc\.?|Corporation|plc|PLC|LLC))")


def _money(text: str) -> List[Tuple[str, float, int]]:
    out = []
    for m in MONEY.finditer(text):
        cur = {"HK$": "HKD", "US$": "USD"}.get(m.group(1).upper(), m.group(1).upper())
        val = float(m.group(2).replace(",", ""))
        if m.group(3):
            val *= 1_000_000
        out.append((cur, val, m.start()))
    return out


def _period(text: str) -> str:
    t = TAX_YEAR.search(text)
    if t and re.search(r"income|salary|tax year|earn", text, re.I):
        y = int(t.group(1))
        return f"{y}-04 to {y + 1}-03"
    m = MONTH_YEAR.search(text)
    return f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}" if m else ""


class RuleClaimExtractor:
    """Keyword/regex baseline. Deliberately simple: no model, no access to documents or answers."""
    name = "rules (no AI)"

    def extract(self, packet, progress: Optional[Callable[[int, int], None]] = None) -> Tuple[List[AtomicClaim], Dict[str, Any]]:
        client = packet.client_name_masked
        text = re.sub(r"\s+", " ", packet.declaration_narrative)
        sentences = [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z])|;\s*", text) if s.strip()]
        raw: List[Dict[str, Any]] = []

        def add(st, ents, period, amt, cur, event):
            raw.append({"source_type": st, "persons_entities": ents, "time_period": period, "currency": cur,
                        "amount": amt, "asserted_event": event.strip().rstrip(".;")})

        if progress:
            progress(0, len(sentences))
        for sentence_index, s in enumerate(sentences, 1):
            low = s.lower()
            money = _money(s)
            orgs = list(dict.fromkeys(o.strip() for o in ORG.findall(s)))
            period = _period(s)
            first = money[0] if money else None
            if re.search(r"\b(bought|purchased|acquired)\b", low):
                price = next((mm for mm in money if re.search(r"for\s+(?:HKD|USD|HK\$|US\$)\s?$",
                                                              s[:mm[2]] + "", re.I) or
                              s[max(0, mm[2] - 4):mm[2]].lower().strip() == "for"), first)
                if price:
                    add("property_purchase", [client] + orgs, period, price[1], price[0], s)
                    rest = [mm for mm in money if mm is not price and not re.search(
                        r"mortgage|loan", s[mm[2]:mm[2] + 25], re.I)]
                    if rest:
                        add("property_purchase", [client], period, rest[-1][1], rest[-1][0],
                            f"Equity of {rest[-1][0]} {rest[-1][1]:,.0f} for the purchase: {s}")
            elif re.search(r"\bsold\b", low) and re.search(r"flat|property|residence|apartment|house", low):
                if first:
                    add("property_sale", [client] + orgs, period, first[1], first[0], s)
                net = next((mm for mm in money if "net" in s[max(0, mm[2] - 30):mm[2]].lower()), None)
                if net and net is not first:
                    add("property_sale", [client], period, net[1], net[0], f"Net proceeds: {s}")
            elif re.search(r"\bsold\b", low) and re.search(r"stake|shares|business|company", low):
                if first:
                    add("business_sale", [client] + orgs, period, first[1], first[0], s)
            elif re.search(r"dividend|interest income|investment income", low):
                if first:
                    add("investment_income", [client] + orgs, period, first[1], first[0], s)
            elif "bonus" in low:
                if first:
                    add("employment", [client] + orgs, period, first[1], first[0], s)
            elif re.search(r"\bsav(ed|ings)\b|accumulated", low):
                if first:
                    add("employment", [client], period, first[1], first[0], s)
            else:
                role = re.search(r"\b(worked|work|served|employed|working)\b", low)
                if role:
                    add("employment", [client] + orgs, period, None, "HKD", s.split(";")[0])
                if money and re.search(r"income|salary|earn", low):
                    add("employment", [client] + orgs, _period(s) or period, first[1], first[0], s)
            if progress:
                progress(sentence_index, len(sentences))
        return _to_claims(raw, packet.case_id, client), {"extractor": self.name, "tokens": 0, "cost_usd": 0.0,
                                                        "seconds": 0.0}


def get_extractor(model_key: Optional[str], scripted: bool):
    return RuleClaimExtractor() if scripted or not model_key else LLMClaimExtractor(model_key)


# ----------------------------------------------------------------------------- alignment and scores
STOP = {"the", "and", "for", "from", "with", "of", "in", "at", "since", "my", "a", "an", "to", "as", "on", "by",
        "hkd", "usd", "was", "were", "have", "has", "been", "i", "this", "that", "over", "after", "per"}
LEGAL = re.compile(r"\b(limited|ltd|company|co|holdings|inc|corporation|plc|llc|the)\b|[().,&']")


def _tokens(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower().replace(",", "")) if len(w) > 2 and w not in STOP}


def _amount_eq(a: Optional[float], b: Optional[float], tol: float = 0.01) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(abs(b), 1.0)


def _similarity(g: AtomicClaim, e: AtomicClaim) -> Tuple[float, float, float]:
    typ = 1.0 if g.source_type == e.source_type else 0.0
    if g.amount is not None and e.amount is not None:
        amt = 1.0 if _amount_eq(e.amount, g.amount) else 0.0
    else:
        amt = 0.5 if g.amount is None and e.amount is None else 0.0
    tg, te = _tokens(g.asserted_event), _tokens(e.asserted_event)
    jac = len(tg & te) / len(tg | te) if tg | te else 0.0
    return 0.35 * typ + 0.4 * amt + 0.25 * jac, amt, jac


def align(gold: Sequence[AtomicClaim], extracted: Sequence[AtomicClaim]) -> Dict[str, str]:
    """One-to-one pairing {gold claim_id: extracted claim_id}, greedy on similarity. A pair needs a combined
    score of at least 0.5 and either the same amount or clearly overlapping wording."""
    cands = []
    for g in gold:
        for e in extracted:
            score, amt, jac = _similarity(g, e)
            if score >= 0.5 and (amt == 1.0 or jac >= 0.3):
                cands.append((score, g.claim_id, e.claim_id))
    out: Dict[str, str] = {}
    used = set()
    for score, gid, eid in sorted(cands, reverse=True):
        if gid not in out and eid not in used:
            out[gid] = eid
            used.add(eid)
    return out


def _norm_ent(e: str) -> str:
    return re.sub(r"\s+", " ", LEGAL.sub(" ", e.lower())).strip()


def _start(period: str) -> str:
    m = re.match(r"\s*(\d{4})-(\d{2})", period or "")
    return f"{m.group(1)}-{m.group(2)}" if m else ""


def extraction_scores(gold: Sequence[AtomicClaim], extracted: Sequence[AtomicClaim],
                      mapping: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Counts for one case; sum them over cases with combine_scores()."""
    mapping = align(gold, extracted) if mapping is None else mapping
    ext = {e.claim_id: e for e in extracted}
    c = {"gold": len(gold), "extracted": len(extracted), "matched": len(mapping),
         "type_ok": 0, "amount_ok": 0, "currency_ok": 0, "start_ok": 0, "ent_tp": 0, "ent_fp": 0, "ent_fn": 0,
         "by_type": {}}
    for g in gold:
        bt = c["by_type"].setdefault(g.source_type.value, {"gold": 0, "matched": 0})
        bt["gold"] += 1
        eid = mapping.get(g.claim_id)
        if not eid:
            continue
        bt["matched"] += 1
        e = ext[eid]
        c["type_ok"] += g.source_type == e.source_type
        c["amount_ok"] += _amount_eq(e.amount, g.amount)
        c["currency_ok"] += (g.currency or "HKD").upper() == (e.currency or "HKD").upper()
        c["start_ok"] += bool(_start(g.time_period)) and _start(g.time_period) == _start(e.time_period)
        ge = {_norm_ent(x) for x in g.persons_entities if _norm_ent(x)}
        ee = {_norm_ent(x) for x in e.persons_entities if _norm_ent(x)}
        c["ent_tp"] += len(ge & ee)
        c["ent_fp"] += len(ee - ge)
        c["ent_fn"] += len(ge - ee)
    return c


def combine_scores(per_case: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    keys = ["gold", "extracted", "matched", "type_ok", "amount_ok", "currency_ok", "start_ok",
            "ent_tp", "ent_fp", "ent_fn"]
    t = {k: sum(c[k] for c in per_case) for k in keys}
    pct = lambda a, b: round(100.0 * a / b, 1) if b else None  # noqa: E731
    p, r = pct(t["matched"], t["extracted"]), pct(t["matched"], t["gold"])
    ep = t["ent_tp"] / (t["ent_tp"] + t["ent_fp"]) if t["ent_tp"] + t["ent_fp"] else 0.0
    er = t["ent_tp"] / (t["ent_tp"] + t["ent_fn"]) if t["ent_tp"] + t["ent_fn"] else 0.0
    by_type: Dict[str, Dict[str, int]] = {}
    for c in per_case:
        for k, v in c["by_type"].items():
            b = by_type.setdefault(k, {"gold": 0, "matched": 0})
            b["gold"] += v["gold"]
            b["matched"] += v["matched"]
    return {**t, "precision": p, "recall": r,
            "F1": round(2 * p * r / (p + r), 1) if p and r else 0.0,
            "type_acc": pct(t["type_ok"], t["matched"]), "amount_acc": pct(t["amount_ok"], t["matched"]),
            "currency_acc": pct(t["currency_ok"], t["matched"]), "period_start_acc": pct(t["start_ok"], t["matched"]),
            "entity_F1": round(200 * ep * er / (ep + er), 1) if ep + er else 0.0,
            "recall_by_type": {k: pct(v["matched"], v["gold"]) for k, v in sorted(by_type.items())}}
