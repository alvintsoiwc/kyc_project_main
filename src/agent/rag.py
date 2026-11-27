"""Lexical retrieval (RAG) over a case's citable evidence and the policy corpus.

    client documents -> citable passages (the packet's evidence spans) -> BM25 index
    policy corpus    -> one passage per policy excerpt               -> BM25 index
    query -> ranked passages with span / evidence / policy ids -> agent observation -> citation

Retrieval only returns text the case already contains, so every hit carries an id the
Citation & Completion Gate can check. Amounts are normalised ("HKD 1,800,000" and
"1800000" give the same token) so numeric queries match the documents.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_CJK = re.compile(r"[㐀-䶿一-鿿]")
_AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+")
_STOP = {
    "the", "and", "for", "with", "from", "that", "this", "over", "into", "was", "were", "are", "has", "have",
    "hkd", "per", "her", "his", "their", "its", "not", "but", "any", "all", "of", "to", "in", "on", "at", "by",
    "an", "as", "or", "is", "be", "a",
}


def _norm_amount(tok: str) -> str:
    """'1,800,000.00' -> '1800000'; keeps short numbers such as years unchanged."""
    raw = tok.replace(",", "")
    if "." in raw:
        whole, frac = raw.split(".", 1)
        raw = whole if set(frac) <= {"0"} else raw
    return raw


def tokenize(text: str) -> List[str]:
    text = text.lower()
    out: List[str] = []
    for m in _AMOUNT.finditer(text):
        out.append(_norm_amount(m.group(0)))
    text = _AMOUNT.sub(" ", text)
    for word in re.findall(r"\w+", text):
        if _CJK.search(word):
            out.extend(word[i:i + 2] for i in range(max(1, len(word) - 1)))
        elif len(word) > 1 and word not in _STOP:
            out.append(word[:-1] if len(word) > 4 and word.endswith("s") else word)
    return out


@dataclass
class Passage:
    passage_id: str            # span id (citable), or policy id
    kind: str                  # "document" | "policy"
    text: str
    evidence_id: str           # document evidence id or policy id
    title: str = ""
    section: str = ""
    meta: Dict[str, Any] = field(default_factory=dict)


class BM25Index:
    def __init__(self, passages: List[Passage], k1: float = 1.4, b: float = 0.75) -> None:
        self.passages = passages
        self.k1, self.b = k1, b
        self.tokens = [tokenize(f"{p.title} {p.section} {p.text}") for p in passages]
        self.avg = (sum(map(len, self.tokens)) / len(self.tokens)) if self.tokens else 1.0

    def search(self, query: str, k: int = 4, kind: Optional[str] = None) -> List[Dict[str, Any]]:
        terms = set(tokenize(query))
        if not terms:
            return []
        idx = [i for i, p in enumerate(self.passages) if kind in (None, "all", p.kind)]
        n = len(idx) or 1
        df = {t: sum(t in self.tokens[i] for i in idx) for t in terms}
        scored = []
        for i in idx:
            doc = self.tokens[i]
            counts: Dict[str, int] = {}
            for w in doc:
                if w in terms:
                    counts[w] = counts.get(w, 0) + 1
            score = 0.0
            for t, c in counts.items():
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                score += idf * c * (self.k1 + 1) / (c + self.k1 * (1 - self.b + self.b * len(doc) / (self.avg or 1)))
            if score > 0:
                scored.append((score, i, sorted(counts)))
        scored.sort(key=lambda x: -x[0])
        hits = []
        for score, i, matched in scored[:k]:
            p = self.passages[i]
            hits.append({"id": p.passage_id, "kind": p.kind, "evidence_id": p.evidence_id, "title": p.title,
                         "section": p.section, "score": round(score, 3), "matched_terms": matched, "text": p.text})
        return hits


def build_case_index(packet, policies: List[Dict[str, Any]]) -> BM25Index:
    passages: List[Passage] = []
    for doc in packet.documents:
        for s in doc.spans:
            passages.append(Passage(s.span_id, "document", s.text, doc.evidence_id, doc.title,
                                    s.section_label or "", {"doc_type": doc.doc_type.value, "issue_date": doc.issue_date}))
    for pol in policies:
        passages.append(Passage(pol["policy_id"], "policy", pol["text"], pol["policy_id"], pol["title"],
                                pol.get("source_ref", "")))
    return BM25Index(passages)
