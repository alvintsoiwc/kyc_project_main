"""Evidence-support check: does the cited evidence actually concern the claim? (proposal: independent reviewer)

The Citation & Completion Gate (System C) and the grounding gate (System D) check that cited ids EXIST and were
retrieved. Neither checks that the cited text is about the claim: a verdict that cites a real bank-statement
line about something else passes both. This module adds that check in two strengths:

* LexicalSupportCheck (deterministic, no model): a cited span or registry record counts as relevant when it
  contains one of the claim's key facts: an amount the claim or its arithmetic check uses, a distinctive part
  of a named organisation, or a distinctive word of the property address. A supported or red-flag verdict
  fails when NONE of its citations is relevant.
* LLMSupportReviewer (proposal Fig. 1, "independent reviewer"): a fresh model call with no tools and no access
  to the agent's reasoning sees the claim, the verdict and the cited texts only, and answers whether the
  citations justify the verdict.

apply_review() turns a failed check into a safe outcome: 'supported' becomes 'unresolved' (the evidence has
to be found again by a person); a red flag is never removed, only annotated, because suppressing a red flag
is the costlier error in AML.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.schemas import ClaimFinding, VerificationStatus

GENERIC = {"limited", "ltd", "company", "holdings", "bank", "hong", "kong", "the", "and", "services", "group",
           "international", "corporation", "asia", "china", "of", "hk", "plc", "inc", "flat", "tower", "block",
           "floor", "road", "street", "court", "garden", "gardens", "estate", "house", "building", "centre", "center",
           "phase", "for", "with", "from", "purchase", "sale", "equity", "down", "payment", "funded", "salary",
           "savings", "mortgage", "employed", "annual", "employment", "income", "bonus", "since", "accumulated",
           "personal", "proceeds", "net", "gross", "consideration", "received", "tax", "year", "years", "over",
           "performance", "discretionary", "career", "head", "senior", "manager", "director", "january", "february",
           "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"}
NUM = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{4,}(?:\.\d+)?")


def _amounts(text: str) -> set:
    out = set()
    for m in NUM.finditer(text or ""):
        v = float(m.group(0).replace(",", ""))
        if v >= 1000 and not (1900 <= v <= 2100):  # skip years
            out.add(round(v))
    return out


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z'\-]+", (text or "").lower()) if len(w) >= 4 and w not in GENERIC}


def claim_facts(finding: ClaimFinding, client: str = "") -> Dict[str, set]:
    c = finding.extracted_claim
    amounts = _amounts(c.asserted_event)
    if c.amount is not None:
        amounts.add(round(c.amount))
    if finding.arithmetic_check is not None:
        amounts |= {round(finding.arithmetic_check.expected_value), round(finding.arithmetic_check.observed_value)}
    names = set()
    for e in c.persons_entities:
        if e and e != client:
            names |= _words(e)
    # distinctive words of the event text that are capitalised in it (estate / building names, employers)
    caps = {w.lower() for w in re.findall(r"\b[A-Z][a-z'\-]{3,}\b", c.asserted_event)} - GENERIC
    return {"amounts": {a for a in amounts if a}, "names": names, "place": caps - names}


def relevant(text: str, facts: Dict[str, set]) -> Tuple[bool, str]:
    amts = _amounts(text) & facts["amounts"]
    if amts:
        return True, f"amount {sorted(amts)[0]:,}"
    words = _words(text)
    hit = words & facts["names"]
    if hit:
        return True, f"name '{sorted(hit)[0]}'"
    hit = words & facts["place"]
    if hit:
        return True, f"word '{sorted(hit)[0]}'"
    return False, ""


class LexicalSupportCheck:
    name = "lexical"

    def __init__(self, packet, registry_text: Optional[Dict[str, str]] = None):
        self.client = packet.client_name_masked
        self.spans = {s.span_id: s.text for d in packet.documents for s in d.spans}
        self.docs = {d.evidence_id: d.raw_text for d in packet.documents}
        self.registry = registry_text or {}

    def cited_texts(self, f: ClaimFinding) -> List[Tuple[str, str]]:
        out = [(sid, self.spans[sid]) for sid in f.cited_span_ids if sid in self.spans]
        for eid in f.cited_evidence_ids:
            if eid in self.registry:
                out.append((eid, self.registry[eid]))
        return out

    def check(self, f: ClaimFinding) -> Dict[str, Any]:
        """{'ok': bool, 'relevant': [...], 'irrelevant': [...], 'reason': str}. Unresolved verdicts are not
        checked (their job is to name what is missing, not to cite support)."""
        if f.status == VerificationStatus.UNRESOLVED:
            return {"ok": True, "relevant": [], "irrelevant": [], "reason": "unresolved: nothing to support"}
        facts = claim_facts(f, self.client)
        rel, irr = [], []
        for cid, text in self.cited_texts(f):
            ok, why = relevant(text, facts)
            (rel if ok else irr).append(f"{cid} ({why})" if ok else cid)
        ok = bool(rel)
        reason = ("cited evidence mentions the claim's facts" if ok else
                  "none of the cited evidence mentions this claim's amounts, organisations or property")
        return {"ok": ok, "relevant": rel, "irrelevant": irr, "reason": reason}


REVIEW_PROMPT = """You are an independent reviewer of a source-of-wealth verification. You have no tools and you
do not see how the verdict was reached. You see one client claim, the verdict given to it, and the exact texts
it cites as evidence. Decide only this: do the cited texts, read literally, justify the verdict?

- "supported" is justified only if the texts confirm the claim's key facts (amounts within 5%, the named
  employer / property / counterparty, the period).
- "potential_red_flag" is justified only if the texts show a conflict with the claim, or an unexplained gap.
- A text about a different payment, person, property or year does not justify anything.

Return JSON only: {"justified": true or false, "problem": "<one sentence, empty if justified>"}"""


class LLMSupportReviewer:
    name = "llm"

    def __init__(self, model_key: Optional[str], lexical: LexicalSupportCheck):
        from src.harness.llm_client import OpenAICompatibleClient
        from src.llm_config import get_model_config
        self.cfg = get_model_config(model_key)
        self.llm = OpenAICompatibleClient(self.cfg)
        self.lexical = lexical
        self.tokens = 0

    def check(self, f: ClaimFinding) -> Dict[str, Any]:
        if f.status == VerificationStatus.UNRESOLVED:
            return {"ok": True, "reason": "unresolved: nothing to support"}
        texts = self.lexical.cited_texts(f)
        if not texts:
            return {"ok": False, "reason": "no citable text"}
        c = f.extracted_claim
        user = json.dumps({"claim": c.asserted_event, "amount": c.amount, "period": c.time_period,
                           "verdict": f.status.value,
                           "arithmetic_check": None if f.arithmetic_check is None else {
                               "claimed": f.arithmetic_check.expected_value,
                               "document_value": f.arithmetic_check.observed_value,
                               "within_5pct": f.arithmetic_check.within_tolerance},
                           "cited_texts": {cid: t[:600] for cid, t in texts}}, ensure_ascii=False)
        try:
            data, m = self.llm.chat_json(REVIEW_PROMPT, user, temperature=0.0)
            self.tokens += m.total_tokens
        except Exception as exc:  # a reviewer failure must not block the case; fall back to the lexical check
            lx = self.lexical.check(f)
            return {**lx, "reason": f"reviewer unavailable ({exc}); lexical: {lx['reason']}"}
        ok = bool(data.get("justified")) if isinstance(data, dict) else False
        return {"ok": ok, "reason": "" if ok else str(data.get("problem", "")) if isinstance(data, dict) else "bad reply"}


def apply_review(findings: Iterable[ClaimFinding], checker) -> List[Dict[str, Any]]:
    """Run the checker on every finding and make failed ones safe. Returns a log of what changed."""
    log = []
    for f in findings:
        r = checker.check(f)
        if r["ok"]:
            continue
        before = f.status.value
        if f.status == VerificationStatus.SUPPORTED:
            f.status = VerificationStatus.UNRESOLVED
            f.missing_evidence_explanation = ("Independent review: " + r["reason"] +
                                              ". Evidence that matches this claim must be located before it can be "
                                              "treated as supported.")
        f.rationale = (f.rationale or "") + f" [Independent review ({checker.name}): {r['reason']}]"
        log.append({"claim_id": f.claim_id, "before": before, "after": f.status.value, "reason": r["reason"]})
    return log


def registry_text_index(companies: List[Dict[str, Any]], properties: List[Dict[str, Any]]) -> Dict[str, str]:
    """Citation id -> text of the registry record, as the agent and the report cite them."""
    out = {}
    for c in companies:
        out[f"MOCK_COMPANY_REGISTRY:{c.get('cr_number')}"] = json.dumps(c, ensure_ascii=False)
    for p in properties:
        out[f"MOCK_LAND_REGISTRY:{p.get('property_id')}"] = json.dumps(p, ensure_ascii=False)
    return out
