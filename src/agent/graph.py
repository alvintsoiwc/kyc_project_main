"""Case knowledge graph, built to the approved schema in data/kg_schema.json.

The schema (not this file, and not the cases) decides what the graph may contain:
  * entity types and relation types: `CaseGraph.edge` refuses any relation, or any source/target type,
    the schema does not allow (principle P6); refused edges are kept in `rejected` for schema review;
  * source tiers: every document gets the tier of its type (T1 official, T2 regulated third party,
    T3 client or employer); EMPLOYED_BY edges record which tiers support them;
  * risk rules: `case_alerts` runs exactly the rules listed in the schema (R1..R9), each implemented by
    a method `_rule_<id>`. A rule in the code but not in the schema never runs.

Instances are filled in deterministically (no model) from the mock registries, the client documents and
the target claims, with general patterns (CR/PR numbers, registry names, "Vendor:"/"Purchaser:" lines,
"Ordering Customer:"/"Ordering Institution:" fields, signed amounts on statement lines). Every edge keeps
the evidence id it came from. Claims add Claim nodes and ASSERTS_ABOUT edges only: they say what to check
and are never evidence (P3).

The agent queries the graph with `graph_lookup`, `graph_path` and `trace_funds`; `case_alerts` feeds the
reconcile step.
"""
from __future__ import annotations

import json
import re
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "data" / "kg_schema.json"
SDN_PATH = ROOT / "data" / "external" / "ofac_sdn_compact.json"

CR_RE = re.compile(r"\bCR-\d{5,8}\b")
PR_RE = re.compile(r"\bPR-[A-Z]{2,4}-\d{3,6}\b")
HKD_RE = re.compile(r"([+-])?\s*HKD\s*([\d,]+(?:\.\d+)?)")
DATE_RE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
GENERIC_ADDR = {"flat", "tower", "block", "hong", "kong", "kowloon", "road", "street", "new", "territories",
                "floor", "house", "court", "building", "centre", "center", "phase", "estate", "island"}
GENERIC_NAME = {"limited", "ltd", "company", "holdings", "group", "the", "and", "of", "hong", "kong", "hk", "bank",
                "(hk)", "international", "management", "asset", "associates", "advisory", "tech", "services"}
ORG_RE = re.compile(r"\b(limited|ltd|llc|inc|corp|corporation|plc|pjsc|jsc|gmbh|holdco|holdings|trust|solicitors|partners|"
                    r"finance|credit|bank|hsbc|securities)\b", re.I)
FI_RE = re.compile(r"\b(bank|hsbc|banking|securities|finance|credit|sberbank|swift)\b", re.I)
USD_HKD = 7.8  # HKD is pegged to the USD in a 7.75-7.85 band; used only to size alert thresholds

# schema type names -> node type codes used in the graph
TYPE_CODE = {"Client": "client", "Person": "person", "Company": "company", "FinancialInstitution": "institution",
             "Property": "property", "Security": "security", "Account": "account", "Transaction": "transaction",
             "Document": "document", "Claim": "claim", "PublicRecord": "publicrecord"}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9']{4,}", text.lower())


# ----------------------------------------------------------------------------- schema
@lru_cache(maxsize=1)
def load_schema() -> Dict[str, Any]:
    s = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    rel: Dict[str, Tuple[Set[str], Set[str]]] = {}
    for r in s["relations"]:
        def codes(spec: str) -> Set[str]:
            return {TYPE_CODE[t.split("(")[0].strip()] for t in spec.split("|") if t.split("(")[0].strip() in TYPE_CODE} \
                if spec.strip() != "any entity" else set(TYPE_CODE.values())
        rel[r["name"]] = (codes(r["from"]), codes(r["to"]))
    tiers: Dict[str, str] = {}  # document type -> tier, read from the tier examples (e.g. "bank_statement")
    for tier, spec in s["source_tiers"].items():
        for ex in spec.get("examples", []):
            for dt in re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", ex) + ([ex] if re.fullmatch(r"[a-z_]+", ex) else []):
                tiers.setdefault(dt, tier)
    return {"raw": s, "relations": rel, "tiers": tiers, "rules": [r for r in s["risk_rules"]]}


# ----------------------------------------------------------------------------- sanctions screening (rule R8)
LEGAL_FORMS = {"PJSC", "JSC", "OJSC", "CJSC", "PAO", "OAO", "ZAO", "AO", "OOO", "LLC", "LTD", "LIMITED", "INC", "CORP",
               "CORPORATION", "CO", "COMPANY", "PLC", "GMBH", "AG", "SA", "BV", "NV", "PUBLIC", "JOINT", "STOCK",
               "LIABILITY", "THE", "OF"}


def _name_key(name: str) -> Tuple[str, ...]:
    toks = [t for t in re.sub(r"[^A-Z0-9 ]", " ", name.upper()).split() if t not in LEGAL_FORMS]
    return tuple(sorted(toks))


@lru_cache(maxsize=1)
def _sdn_index() -> Dict[Tuple[str, ...], List[Dict[str, Any]]]:
    if not SDN_PATH.exists():
        return {}
    data = json.loads(SDN_PATH.read_text(encoding="utf-8"))
    idx: Dict[Tuple[str, ...], List[Dict[str, Any]]] = {}
    for e in data["entries"]:
        for i, n in enumerate([e["name"], *e.get("aka", [])]):
            k = _name_key(n)
            if len(k) >= 2:  # one-word keys match far too much
                idx.setdefault(k, []).append({"uid": e["uid"], "name": e["name"], "programs": e["programs"],
                                              "matched_on": "primary name" if i == 0 else f"alias '{n}'"})
    return idx


def screen_name(name: str) -> List[Dict[str, Any]]:
    """Exact match on the name with legal forms removed and word order ignored (low false-positive)."""
    hits, seen = [], set()
    for h in _sdn_index().get(_name_key(name), []):  # one hit per OFAC entry (aliases share the uid)
        if h["uid"] not in seen:
            seen.add(h["uid"])
            hits.append(h)
    primary = [h for h in hits if h["matched_on"] == "primary name"]
    return primary or hits  # a primary-name match outranks other entries that only share an alias


# ----------------------------------------------------------------------------- graph
class CaseGraph:
    def __init__(self) -> None:
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: List[Dict[str, Any]] = []
        self._edge_keys: Set[Tuple[str, str, str]] = set()
        self.rejected: List[Dict[str, Any]] = []
        self.client_id = ""
        self.schema = load_schema()

    # ------------------------------------------------------------------ building blocks
    def node(self, nid: str, ntype: str, label: str, **props: Any) -> str:
        n = self.nodes.get(nid)
        if n is None:
            self.nodes[nid] = {"id": nid, "type": ntype, "label": label, "props": dict(props)}
        else:
            for k, v in props.items():
                if v not in (None, "", []) and k not in n["props"]:
                    n["props"][k] = v
        return nid

    def edge(self, src: str, rel: str, dst: str, prov: Iterable[str] = (), **props: Any) -> bool:
        """Add an edge if the schema allows it (P6); every edge keeps its provenance (P2)."""
        allowed = self.schema["relations"].get(rel)
        st, dt = self.nodes.get(src, {}).get("type"), self.nodes.get(dst, {}).get("type")
        prov = [p for p in prov if p]
        if allowed is None or st not in allowed[0] or dt not in allowed[1]:
            self.rejected.append({"src": src, "rel": rel, "dst": dst, "src_type": st, "dst_type": dt,
                                  "reason": "relation not in schema" if allowed is None else "source/target type not allowed"})
            return False
        if not prov:
            self.rejected.append({"src": src, "rel": rel, "dst": dst, "reason": "no provenance"})
            return False
        key = (src, rel, dst)
        if key in self._edge_keys:
            for e in self.edges:
                if (e["src"], e["rel"], e["dst"]) == key:
                    e["provenance"] = sorted(set(e["provenance"]) | set(prov))
                    for k, v in props.items():
                        if v is None:
                            continue
                        if isinstance(v, list):
                            e["props"][k] = sorted(set(e["props"].get(k, [])) | set(v))
                        else:
                            e["props"].setdefault(k, v)
            return True
        self._edge_keys.add(key)
        self.edges.append({"src": src, "rel": rel, "dst": dst, "provenance": sorted(set(prov)),
                           "props": {k: v for k, v in props.items() if v is not None}})
        return True

    def tier_of(self, doc_type: str) -> str:
        return self.schema["tiers"].get(doc_type, "T3_client_or_employer")

    # ------------------------------------------------------------------ build
    @classmethod
    def build(cls, packet, companies: List[Dict[str, Any]], properties: List[Dict[str, Any]],
              claims: Optional[List[Any]] = None, public_records: Optional[List[Dict[str, Any]]] = None) -> "CaseGraph":
        g = cls()
        g.client_id = packet.client_id
        client_aliases = {packet.client_id.lower(), packet.client_name_masked.lower()}
        g.node(packet.client_id, "client", packet.client_name_masked, client_id=packet.client_id)

        def party(name: str) -> str:
            """Map a free-text party name to the client, a registry company, or a person/company/institution node."""
            note = re.search(r"\((.*?)\)", name)
            base = re.sub(r"\s*\(.*?\)\s*", " ", name).strip(" ;,.")
            if base.lower() in client_aliases or name.lower() in client_aliases:
                return packet.client_id
            comp = g._match_company(base)
            if comp:
                return comp
            if re.match(r"^CLIENT_[A-Z0-9_]+$", base):  # another client of the bank: kept out of this case's graph
                return g.node(f"PERSON:{base}", "person", base, other_client=True)
            juris = None
            if note and re.search(r"incorporated in (.+)", note.group(1), re.I):
                juris = re.search(r"incorporated in (?:the )?(.+)", note.group(1), re.I).group(1).strip()
            if FI_RE.search(base):
                return g.node(f"FI:{base}", "institution", base, note=note.group(1) if note else None)
            if ORG_RE.search(base):
                key = f"COMPANY:{base}"
                g._company_aliases.setdefault(base.lower(), key)
                return g.node(key, "company", base, in_registry=False, jurisdiction=juris or "unknown",
                              note=note.group(1) if note else None)
            return g.node(f"PERSON:{base}", "person", base, note=note.group(1) if note else None)

        # Company registry (T1)
        g._company_aliases: Dict[str, str] = {}
        for c in companies:
            cid = c["cr_number"]
            g.node(cid, "company", c["company_name_en"], name_zh=c.get("company_name_zh"),
                   incorporation_date=c.get("incorporation_date"), status=c.get("company_status"),
                   dissolution_date=c.get("dissolution_date"), business=c.get("business_nature"),
                   filing_anomalies=c.get("filing_anomalies") or [], in_registry=True, jurisdiction="HK")
            for alias in {c["company_name_en"], c["company_name_en"].replace("Limited", "Ltd"), c.get("company_name_zh") or ""}:
                if alias:
                    g._company_aliases[alias.lower()] = cid
        for c in companies:
            for d in c.get("directors") or []:
                g.edge(party(d) if d.lower() in client_aliases else g.node(f"PERSON:{d}", "person", d),
                       "DIRECTOR_OF", c["cr_number"], [f"MOCK_COMPANY_REGISTRY:{c['cr_number']}"])

        # Land registry (T1)
        g._property_tokens: Dict[str, Set[str]] = {}
        addr_by_pid = {p["property_id"]: p["address"] for p in properties}
        for doc in packet.documents:  # addresses that appear only in documents
            for pid in PR_RE.findall(doc.raw_text):
                line = next((l for l in doc.raw_text.splitlines() if pid in l), "")
                addr_by_pid.setdefault(pid, re.sub(r"^\w[\w ]*:\s*", "", line.split("(")[0]).strip())
        # Properties this case is about: named by PR number or full address in its documents or claims. Estate
        # names are resolved among these first (a registry holds many flats in the same estate).
        case_text = "\n".join([d.raw_text for d in packet.documents] + [c.asserted_event for c in (claims or [])]).lower()
        g._case_pids = {pid for pid, a in addr_by_pid.items()
                        if pid.lower() in case_text or a.lower().split(", hong kong")[0] in case_text}
        g._index_property_tokens(addr_by_pid)
        for p in properties:
            pid, prov = p["property_id"], [f"MOCK_LAND_REGISTRY:{p['property_id']}"]
            g.node(pid, "property", p["address"], lot=p.get("lot_number"), acquisition_date=p.get("acquisition_date"),
                   acquisition_price_hkd=p.get("acquisition_price_hkd"), sale_date=p.get("sale_date"),
                   sale_price_hkd=p.get("sale_price_hkd"), encumbrances=p.get("encumbrances") or [], in_registry=True)
            if p.get("current_registered_owner"):
                g.edge(party(p["current_registered_owner"]), "OWNER_OF", pid, prov, since=p.get("acquisition_date"))
            if p.get("previous_owner"):
                g.edge(party(p["previous_owner"]), "PREVIOUS_OWNER_OF", pid, prov,
                       until=p.get("sale_date") or p.get("acquisition_date"))
            if p.get("mortgage_lender"):
                g.edge(pid, "MORTGAGED_TO", g._institution(p["mortgage_lender"]), prov, amount_hkd=p.get("mortgage_principal_hkd"))

        # Documents
        for doc in packet.documents:
            dtype = doc.doc_type.value
            did = g.node(doc.evidence_id, "document", doc.title, doc_type=dtype, issue_date=doc.issue_date,
                         tier=g.tier_of(dtype))
            g._extract_document(doc, did, party, client_aliases)

        if claims:
            g.add_claims(claims)
        g._add_public_records(public_records or [])
        g._screen_sanctions()
        g._prune()
        g._classify_credits()
        return g

    def _institution(self, name: str) -> str:
        base = re.sub(r"\s*\(.*?\)\s*$", "", name).strip() if not re.search(r"\(HK\)", name) else name.strip()
        return self.node(f"FI:{base}", "institution", base)

    def _prune(self) -> None:
        """Keep only what connects to this case (the registries also hold other clients' records)."""
        seeds = [n for n, v in self.nodes.items() if v["type"] in ("client", "document", "claim")]
        adj: Dict[str, Set[str]] = {}
        for e in self.edges:
            adj.setdefault(e["src"], set()).add(e["dst"])
            adj.setdefault(e["dst"], set()).add(e["src"])
        keep, dq = set(seeds), deque(seeds)
        while dq:
            cur = dq.popleft()
            for nxt in adj.get(cur, ()):
                if nxt in keep or self.nodes[nxt]["props"].get("other_client"):
                    continue
                keep.add(nxt)
                if self.nodes[nxt]["type"] not in ("person", "institution"):  # one hop into people and banks
                    dq.append(nxt)
        self.nodes = {k: v for k, v in self.nodes.items() if k in keep}
        self.edges = [e for e in self.edges if e["src"] in keep and e["dst"] in keep]
        self._edge_keys = {(e["src"], e["rel"], e["dst"]) for e in self.edges}

    def _index_property_tokens(self, addr_by_pid: Dict[str, str]) -> None:
        """Distinctive address words per property: unique among this case's properties (or the whole registry)."""
        scope = {pid: a for pid, a in addr_by_pid.items() if pid in getattr(self, "_case_pids", set())} or addr_by_pid
        counts: Dict[str, int] = {}
        toks = {pid: set(_words(a)) - GENERIC_ADDR for pid, a in scope.items()}
        for t in toks.values():
            for w in t:
                counts[w] = counts.get(w, 0) + 1
        self._property_tokens = {pid: {w for w in t if counts[w] == 1 and not w.isdigit()} for pid, t in toks.items()}
        self._property_addr = addr_by_pid

    def match_properties(self, text: str) -> List[str]:
        found = set(PR_RE.findall(text))
        low = text.lower()
        exact = {pid for pid, a in self._property_addr.items() if a.lower().split(", hong kong")[0] in low}
        if exact:  # a full address identifies the flat exactly
            return sorted(found | exact)
        words = set(_words(text))
        for pid, toks in self._property_tokens.items():
            if toks & words:
                found.add(pid)
        return sorted(found)

    def _match_company(self, text: str) -> Optional[str]:
        low = text.lower()
        for alias, cid in self._company_aliases.items():
            if alias in low or (len(low) > 8 and low in alias):
                return cid
        # distinctive leading words ("Victoria Peak Surgical Associates Ltd" -> registry "... Limited")
        words = [w for w in re.findall(r"[a-z]+", low) if w not in GENERIC_NAME]
        for alias, cid in self._company_aliases.items():
            aw = [w for w in re.findall(r"[a-z]+", alias) if w not in GENERIC_NAME]
            if len(aw) >= 2 and len(words) >= 2 and aw[:2] == words[:2]:
                return cid
        return None

    def match_companies(self, text: str) -> List[str]:
        found = set(c for c in CR_RE.findall(text))
        for alias, cid in self._company_aliases.items():
            if alias in text.lower():
                found.add(cid)
        return sorted(found)

    def _span_for(self, doc, needle: str) -> Optional[str]:
        for s in doc.spans:
            if needle and needle in s.text:
                return s.span_id
        return None

    def _extract_document(self, doc, did: str, party, client_aliases: Set[str]) -> None:
        text = doc.raw_text
        dtype = doc.doc_type.value
        tier = self.tier_of(dtype)
        # unregistered CR / PR numbers become nodes flagged as not in the registry (R4)
        for line in text.splitlines():
            for cr in CR_RE.findall(line):
                if cr not in self.nodes:
                    name = line.split("(" + cr)[0].split(":")[-1].strip() or cr
                    self.node(cr, "company", name.title() if name.isupper() else name, in_registry=False, jurisdiction="HK")
                    self._company_aliases[name.lower()] = cr
            for pr in PR_RE.findall(line):
                if pr not in self.nodes:
                    self.node(pr, "property", self._property_addr.get(pr, pr), in_registry=False)

        # MENTIONS (navigation only, span-level provenance)
        for s in doc.spans:
            ents: Set[str] = set(self.match_companies(s.text)) | set(self.match_properties(s.text))
            if any(a in s.text.lower() for a in client_aliases):
                ents.add(self.client_id)
            for e in ents:
                if e in self.nodes:
                    self.edge(did, "MENTIONS", e, [s.span_id])
        head_ents = set(self.match_companies(text[:200])) | set(self.match_properties(text))
        doc_props = sorted(p for p in head_ents if self.nodes.get(p, {}).get("type") == "property")
        doc_comps = sorted(c for c in head_ents if self.nodes.get(c, {}).get("type") == "company")
        for e in head_ents:
            if e in self.nodes:
                self.edge(did, "MENTIONS", e, [doc.evidence_id])

        # Employment evidence (T1 IRD notice, T3 payslip / contract / letter)
        if dtype in ("tax_assessment", "payslip", "employment_contract"):
            for comp in set(self.match_companies(text)) & {n for n in self.nodes if self.nodes[n]["type"] == "company"}:
                needle = next((l for l in text.splitlines() if comp in l or self.nodes[comp]["label"].lower() in l.lower()), "")
                prov = [self._span_for(doc, needle.strip()) or doc.evidence_id]
                amounts = [_num(m.group(2)) for m in HKD_RE.finditer(text)]
                self.edge(self.client_id, "EMPLOYED_BY", comp, prov, evidence_tiers=[tier],
                          documents=[doc.evidence_id], amounts_hkd=amounts[:6] or None)

        # Sales: property conveyancing and share purchase agreements (Vendor / Purchaser lines)
        sale_targets = doc_props if dtype in ("property_assignment", "provisional_asp") else \
            doc_comps if dtype == "share_purchase_agreement" else []
        consideration = re.search(r"Consideration[^:]*:\s*(USD|HKD)\s*([\d,]+(?:\.\d+)?)", text)
        completion = re.search(r"Completion Date:\s*([^\n]+)", text)
        for line in text.splitlines():
            prov = [self._span_for(doc, line.strip()) or doc.evidence_id]
            for role, rel in (("Vendor", "SOLD"), ("Purchaser", "BOUGHT")):
                m = re.search(rf"\b{role}\s*:\s*([^|\n]+)", line)
                if m and sale_targets:
                    who = party(m.group(1).strip())
                    for t in sale_targets:
                        self.edge(who, rel, t, prov, document=doc.evidence_id,
                                  price=_num(consideration.group(2)) if consideration else None,
                                  currency=consideration.group(1) if consideration else None,
                                  date=completion.group(1).strip() if completion else None)
                    held = re.search(r"holder of ([\d,]+) .*?shares(?:.*?(\d+(?:\.\d+)?)%)?", line, re.I)
                    if held and role == "Vendor" and dtype == "share_purchase_agreement":
                        for t in sale_targets:
                            self.edge(who, "SHAREHOLDER_OF", t, prov, shares=_num(held.group(1)),
                                      percent=float(held.group(2)) if held.group(2) else None,
                                      to=completion.group(1).strip() if completion else None)
            m = re.search(r"(Mortgage|Legal Charge)(.*?):\s*HKD\s*([\d,\.]+)", line, re.I)
            if m and doc_props:
                raw = m.group(2)
                inner = raw[raw.find("(") + 1: raw.rfind(")")] if "(" in raw and ")" in raw else ""
                lender = inner if re.search(r"bank|hsbc|limited|ltd|finance", inner, re.I) else \
                    re.sub(r"^(\s|redemption|facility|drawdown|to\b|in favour of)+", "", raw, flags=re.I).strip()
                if lender:
                    rel = "MORTGAGE_REDEEMED_TO" if re.search(r"redemption|redeem", line, re.I) else "MORTGAGED_TO"
                    for p in doc_props:
                        self.edge(p, rel, self._institution(lender), prov, amount_hkd=_num(m.group(3)))

        if dtype == "bank_statement":
            self._extract_bank_statement(doc, party)
        if dtype == "brokerage_statement":
            self._extract_brokerage_statement(doc, party)

    def _extract_bank_statement(self, doc, party) -> None:
        text = doc.raw_text
        m = re.search(r"Account Holder:\s*([^|\n]+)\|\s*Account No\.?:\s*([^\n]+)", text)
        holder = party(m.group(1).strip()) if m else self.client_id
        acct_no = (m.group(2).strip() if m else doc.evidence_id)
        bank = re.split(r"\s+[—–-]\s+", text.splitlines()[0])[0].strip()[:60]
        aid = self.node(f"ACCOUNT:{acct_no}", "account", f"{bank} {acct_no}".strip(), institution=bank)
        self.edge(holder, "HOLDS", aid, [doc.evidence_id])
        n = 0
        for line in text.splitlines():
            dm, am = DATE_RE.search(line), HKD_RE.search(line)
            if not (dm and am):
                continue
            date = f"{dm.group(3)}-{dm.group(2)}-{dm.group(1)}"
            desc = line[dm.end():am.start()].strip(" :—-–")
            prov = [self._span_for(doc, line.strip()) or doc.evidence_id]
            amount = _num(am.group(2))
            if re.search(r"balance", desc, re.I):
                key = "opening_balance" if re.search(r"opening", desc, re.I) else "closing_balance"
                self.nodes[aid]["props"].setdefault("balances", []).append(
                    {"date": date, "kind": key, "description": desc, "amount_hkd": amount, "span": prov[0]})
                continue
            n += 1
            direction = "debit" if am.group(1) == "-" or re.search(r"\bdebit\b", desc, re.I) else "credit"
            tid = self.node(f"TXN:{doc.evidence_id}:{n}", "transaction",
                            f"{date} {'+' if direction == 'credit' else '-'}HKD {amount:,.0f}",
                            date=date, direction=direction, amount_hkd=amount, description=desc)
            self.edge(aid, "CREDITED" if direction == "credit" else "DEBITED", tid, prov)
            # payment chain: ordering customer (PAID_BY) and ordering institution (ROUTED_VIA)
            payer = re.search(r"Ordering Customer:\s*([^;]+)", desc)
            via = re.search(r"Ordering Institution:\s*([^;]+)", desc)
            if payer:
                self.edge(tid, "PAID_BY", party(payer.group(1).strip()), prov)
            if via:
                swift = re.search(r"\(([A-Z0-9]{8,11})\)", via.group(1))
                fi = self._institution(re.sub(r"\s*\([A-Z0-9]{8,11}\)", "", via.group(1)).strip())
                if swift:
                    self.nodes[fi]["props"].setdefault("swift_bic", swift.group(1))
                self.edge(tid, "ROUTED_VIA", fi, prov, role="ordering")
            # what the money is: proceeds of a sale / salary from an employer (credits), or what it paid for (debits)
            linked = set(self.match_properties(desc)) | set(self.match_companies(desc))
            if not linked and not payer:
                comp = self._match_company(re.split(r"\s+[—–-]\s+", desc)[-1])
                if comp:
                    linked.add(comp)
            for e in linked:
                if direction == "credit":
                    self.edge(tid, "PROCEEDS_OF", e, prov)
                    if self.nodes[e]["type"] == "company" and re.search(r"payroll|salary", desc, re.I):
                        self.edge(tid, "PAID_BY", e, prov)
                else:
                    self.edge(tid, "FUNDED", e, prov)
        for line in text.splitlines():  # statement notes (e.g. "No property sale proceeds ... recorded")
            if line.lower().startswith("note"):
                self.nodes[aid]["props"].setdefault("notes", []).append(
                    {"text": line.strip(), "span": self._span_for(doc, line.strip()) or doc.evidence_id})

    def _extract_brokerage_statement(self, doc, party) -> None:
        text = doc.raw_text
        m = re.search(r"Account Holder:\s*([^|\n]+)", text)
        holder = party(m.group(1).strip()) if m else self.client_id
        for line in text.splitlines():
            h = re.search(r"Holding:\s*([^(]+)\(([^)]*)\)\s*[—–-]\s*([\d,]+)\s+([a-z ]*shares)", line, re.I)
            if not h:
                continue
            issuer, ident = h.group(1).strip(), h.group(2)
            ticker = re.search(r"(?:NASDAQ|NYSE|HKEX|SEHK)\s*:\s*([A-Z0-9.]+)", ident)
            cik = re.search(r"CIK\s*(\d+)", ident)
            sid = self.node(f"SEC:{ticker.group(1) if ticker else issuer}", "security", f"{issuer} shares",
                            issuer=issuer, ticker=ticker.group(1) if ticker else None, sec_cik=cik.group(1) if cik else None)
            self.edge(holder, "HOLDS", sid, [self._span_for(doc, line.strip()) or doc.evidence_id],
                      quantity=_num(h.group(3)), as_of=doc.issue_date)

    def add_claims(self, claims: List[Any]) -> None:
        """Claim nodes and ASSERTS_ABOUT edges (T0: what to check, never evidence)."""
        labels = {n["label"].lower(): nid for nid, n in self.nodes.items()
                  if n["type"] in ("company", "person", "institution", "security")}
        for c in claims:
            cid = self.node(f"CLAIM:{c.claim_id}", "claim", c.claim_id, text=c.asserted_event,
                            source_type=c.source_type.value, amount=c.amount, currency=getattr(c, "currency", "HKD"),
                            period=c.time_period)
            targets = set(self.match_properties(c.asserted_event))
            for ent in c.persons_entities:
                low = ent.lower()
                comp = self._match_company(ent)
                if comp:
                    targets.add(comp)
                elif low in (self.nodes[self.client_id]["label"].lower(), self.client_id.lower()):
                    targets.add(self.client_id)
                elif low in labels:
                    targets.add(labels[low])
                else:
                    sec = next((nid for nid, n in self.nodes.items() if n["type"] == "security"
                                and (n["props"].get("issuer") or "").lower() == low), None)
                    if sec:
                        targets.add(sec)
            for t in targets:
                self.edge(cid, "ASSERTS_ABOUT", t, [c.claim_id])

    def _add_public_records(self, records: List[Dict[str, Any]]) -> None:
        """Public-record nodes and SUBJECT_OF edges (external screening). Records whose subject is not
        in this case's graph are skipped; _prune() drops any that end up disconnected from the case."""
        for rec in records:
            subject = self._resolve_public_subject(rec)
            if subject is None:
                continue
            rid = rec.get("record_id") or rec.get("id")
            if not rid:
                continue
            pub = self.node(f"PUB:{rid}", "publicrecord", rec.get("title", rid),
                            kind=rec.get("kind"), date=rec.get("date"), source=rec.get("source"),
                            summary=rec.get("summary"), disposition=rec.get("disposition"),
                            severity=rec.get("severity"), url=rec.get("url"),
                            subject_name=rec.get("subject_name"), subject_type=rec.get("subject_type"))
            self.edge(subject, "SUBJECT_OF", pub, [f"PUB:{rid}"],
                      kind=rec.get("kind"), severity=rec.get("severity"))

    def _resolve_public_subject(self, rec: Dict[str, Any]) -> Optional[str]:
        sid = rec.get("subject_id") or ""
        name = rec.get("subject_name") or ""
        if sid and sid in self.nodes:
            return sid
        low = name.lower()
        if low:
            for nid, n in self.nodes.items():
                if n["label"].lower() == low:
                    return nid
        comp = self._match_company(sid) or self._match_company(name)
        if comp and comp in self.nodes:
            return comp
        return None

    def _screen_sanctions(self) -> None:
        for nid, n in self.nodes.items():
            if n["type"] in ("person", "company", "institution", "client"):
                hits = screen_name(n["label"])
                if hits:
                    n["props"]["sanctions_hits"] = hits[:3]

    # ------------------------------------------------------------------ helpers for the rules
    def _asserted(self) -> Set[str]:
        return {e["dst"] for e in self.edges if e["rel"] == "ASSERTS_ABOUT" and e["dst"] != self.client_id}

    def _threshold_hkd(self) -> float:
        amounts = []
        for n in self.nodes.values():
            if n["type"] == "claim" and n["props"].get("amount"):
                cur = (n["props"].get("currency") or "HKD").upper()
                amounts.append(n["props"]["amount"] * (USD_HKD if cur == "USD" else 1.0 if cur == "HKD" else 0))
        return max(100_000.0, 0.1 * max(amounts, default=0))

    def _classify_credits(self) -> None:
        """Rule R5's test, stored on each credit so trace_funds can show it."""
        asserted, thr = self._asserted(), self._threshold_hkd()
        for e in self.edges:
            if e["rel"] != "CREDITED":
                continue
            t = self.nodes[e["dst"]]
            links = {x["dst"] for x in self.edges if x["src"] == e["dst"] and x["rel"] in ("PROCEEDS_OF", "PAID_BY")}
            explained = bool(links & asserted) if asserted else bool(links)
            t["props"]["unexplained"] = (not explained) and t["props"]["amount_hkd"] >= thr

    # ------------------------------------------------------------------ queries
    def find(self, query: str) -> List[str]:
        q = query.strip().lower()
        if not q:
            return []
        exact = [nid for nid, n in self.nodes.items() if nid.lower() == q or n["label"].lower() == q
                 or nid.lower().split(":", 1)[-1] == q]
        if exact:
            return exact
        hits = set(self.match_companies(query)) | set(self.match_properties(query))
        comp = self._match_company(query)
        if comp and comp in self.nodes:
            hits.add(comp)
        hits |= {nid for nid, n in self.nodes.items() if q in n["label"].lower() or q in nid.lower()}
        hits &= set(self.nodes)
        order = {"client": 0, "company": 1, "property": 2, "security": 3, "account": 4, "institution": 5, "person": 6,
                 "document": 7, "transaction": 8, "claim": 9}
        return sorted(hits, key=lambda n: (order.get(self.nodes[n]["type"], 10), n))[:5]

    def _brief(self, nid: str) -> str:
        n = self.nodes[nid]
        return f"{n['label']} [{nid}]" if n["label"] != nid else nid

    def lookup(self, entity: str, max_edges: int = 25) -> Dict[str, Any]:
        ids = self.find(entity)
        if not ids:
            return {"found": False, "query": entity, "hint": "No node matched. Try a CR/PR number, company name, "
                    "property name, the client id, or a document evidence id."}
        out = []
        for nid in ids[:2]:
            n = self.nodes[nid]
            rels = []
            for e in self.edges:
                if e["src"] == nid or e["dst"] == nid:
                    other = e["dst"] if e["src"] == nid else e["src"]
                    rels.append({"direction": "out" if e["src"] == nid else "in", "relation": e["rel"],
                                 "other": self._brief(other), "other_type": self.nodes[other]["type"],
                                 "provenance": e["provenance"], **({"props": e["props"]} if e["props"] else {})})
            rels.sort(key=lambda r: (r["relation"] == "MENTIONS", r["relation"]))
            out.append({"id": nid, "type": n["type"], "label": n["label"], "props": n["props"],
                        "relations": rels[:max_edges], "relations_total": len(rels)})
        return {"found": True, "query": entity, "nodes": out,
                "other_matches": [self._brief(i) for i in ids[2:]]}

    def path(self, source: str, target: str, include_mentions: bool = False, max_depth: int = 5) -> Dict[str, Any]:
        a, b = self.find(source), self.find(target)
        if not a or not b:
            return {"found": False, "reason": f"no node matched '{source if not a else target}'"}
        start, goal = a[0], set(b[:1])
        adj: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
        for e in self.edges:
            if e["rel"] == "MENTIONS" and not include_mentions:
                continue
            if e["rel"] == "ASSERTS_ABOUT":
                continue  # P3: a claim asserting a link is not evidence of the link
            adj.setdefault(e["src"], []).append((e["dst"], e))
            adj.setdefault(e["dst"], []).append((e["src"], e))
        prev: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        seen, dq = {start}, deque([(start, 0)])
        while dq:
            cur, d = dq.popleft()
            if cur in goal:
                hops = []
                while cur != start:
                    p, e = prev[cur]
                    hops.append({"from": self._brief(e["src"]), "relation": e["rel"], "to": self._brief(e["dst"]),
                                 "provenance": e["provenance"]})
                    cur = p
                return {"found": True, "source": self._brief(start), "target": self._brief(next(iter(goal))),
                        "hops": list(reversed(hops)), "mentions_included": include_mentions}
            if d >= max_depth:
                continue
            for nxt, e in adj.get(cur, []):
                if nxt not in seen:
                    seen.add(nxt)
                    prev[nxt] = (cur, e)
                    dq.append((nxt, d + 1))
        tgt = next(iter(goal))
        record = [{"relation": e["rel"], "from": self._brief(e["src"]), "to": self._brief(e["dst"]), "provenance": e["provenance"]}
                  for e in self.edges if tgt in (e["src"], e["dst"]) and any(p.startswith("MOCK_") for p in e["provenance"])]
        return {"found": False, "source": self._brief(start), "target": self._brief(tgt),
                "target_registry_relations": record[:8],
                "reason": f"no connection within {max_depth} hops"
                          + ("" if include_mentions else " (document mentions excluded; registry and transaction links only)")}

    def trace_funds(self) -> Dict[str, Any]:
        accounts = []
        for e in self.edges:
            if e["rel"] != "HOLDS" or self.nodes[e["dst"]]["type"] != "account":
                continue
            aid = e["dst"]
            acct = self.nodes[aid]
            txns = []
            for t in self.edges:
                if t["src"] == aid and t["rel"] in ("CREDITED", "DEBITED"):
                    tn = self.nodes[t["dst"]]
                    links = [{"relation": x["rel"], "to": self._brief(x["dst"])} for x in self.edges
                             if x["src"] == t["dst"] and x["rel"] in ("PROCEEDS_OF", "PAID_BY", "ROUTED_VIA", "FUNDED")]
                    txns.append({"txn_id": t["dst"], **{k: tn["props"].get(k) for k in ("date", "direction", "amount_hkd", "description")},
                                 "linked_to": links, "unexplained": bool(tn["props"].get("unexplained")),
                                 "provenance": t["provenance"]})
            txns.sort(key=lambda x: x["date"] or "")
            credits = sum(t["amount_hkd"] for t in txns if t["direction"] == "credit")
            unexplained = sum(t["amount_hkd"] for t in txns if t["unexplained"])
            accounts.append({"account": self._brief(aid), "holder": self._brief(e["src"]), "provenance": e["provenance"],
                             "balances": acct["props"].get("balances", []), "notes": acct["props"].get("notes", []),
                             "transactions": txns, "total_credits_hkd": credits, "unexplained_credits_hkd": unexplained,
                             "unexplained_threshold_hkd": self._threshold_hkd()})
        return {"accounts": accounts, "accounts_found": len(accounts)}

    # ------------------------------------------------------------------ risk rules (only those in the schema run)
    def case_alerts(self) -> List[Dict[str, Any]]:
        """Case-level risk signals for the reconcile step. Each alert names its schema rule and keeps provenance."""
        alerts: List[Dict[str, Any]] = []
        for rule in self.schema["rules"]:
            fn = getattr(self, f"_rule_{rule['id']}", None)
            if fn is None:
                continue
            for a in fn():
                alerts.append({"kind": rule["name"], "rule_id": rule["id"], "severity": rule["severity"],
                               "rationale": rule["aml_rationale"], **a})
        return alerts

    def _claims_about(self, nid: str, source_types: Optional[Set[str]] = None) -> List[str]:
        out = []
        for e in self.edges:
            if e["rel"] == "ASSERTS_ABOUT" and e["dst"] == nid:
                c = self.nodes[e["src"]]
                if source_types is None or c["props"].get("source_type") in source_types:
                    out.append(e["src"])
        return out

    def _rule_R1(self) -> List[Dict[str, Any]]:  # employer_not_yet_incorporated
        out = []
        for nid, n in self.nodes.items():
            inc = n["props"].get("incorporation_date") if n["type"] == "company" else None
            if not inc:
                continue
            for cl in self._claims_about(nid, {"employment"}):
                m = re.match(r"(\d{4})(?:-(\d{2}))?", str(self.nodes[cl]["props"].get("period") or ""))
                if m and f"{m.group(1)}-{m.group(2) or '01'}" < inc[:7]:
                    out.append({"provenance": [f"MOCK_COMPANY_REGISTRY:{nid}", cl[6:]],
                                "message": f"{cl[6:]} claims employment from {m.group(0)}, but {self._brief(nid)} was "
                                           f"incorporated on {inc}."})
        return out

    def _rule_R2(self) -> List[Dict[str, Any]]:  # employer_inactive_or_anomalous
        out = []
        for e in self.edges:
            if e["rel"] == "EMPLOYED_BY" and e["src"] == self.client_id:
                c = self.nodes[e["dst"]]["props"]
                status = (c.get("status") or "")
                if c.get("filing_anomalies") or re.search(r"dissolved|struck|deregistered|liquidat", status, re.I):
                    out.append({"provenance": [f"MOCK_COMPANY_REGISTRY:{e['dst']}"] + e["provenance"],
                                "message": f"Employer {self._brief(e['dst'])}: status {status or 'unknown'}"
                                           + ("; " + "; ".join(c.get("filing_anomalies")) if c.get("filing_anomalies") else "")})
        return out

    def _rule_R3(self) -> List[Dict[str, Any]]:  # client_not_on_title
        out = []
        for nid, n in self.nodes.items():
            if n["type"] != "property" or not n["props"].get("in_registry"):
                continue
            for cl in self._claims_about(nid, {"property_sale", "property_purchase"}):
                on_title = any(x["dst"] == nid and x["src"] == self.client_id and x["rel"] in ("OWNER_OF", "PREVIOUS_OWNER_OF")
                               for x in self.edges)
                if not on_title:
                    out.append({"provenance": [f"MOCK_LAND_REGISTRY:{nid}"],
                                "message": f"{cl[6:]} concerns {self._brief(nid)}, but the client never appears on its "
                                           "land-registry chain of title."})
        return out

    def _rule_R4(self) -> List[Dict[str, Any]]:  # entity_not_in_registry (Hong Kong entities only)
        return [{"provenance": [nid], "message": f"{n['type'].title()} {self._brief(nid)} appears in the documents but has "
                                                  "no Hong Kong registry record."}
                for nid, n in self.nodes.items()
                if n["type"] in ("company", "property") and n["props"].get("in_registry") is False
                and (n["type"] == "property" or n["props"].get("jurisdiction") == "HK")]

    def _rule_R5(self) -> List[Dict[str, Any]]:  # unexplained_credit (structural, no keywords)
        out = []
        thr = self._threshold_hkd()
        for acc in self.trace_funds()["accounts"]:
            for t in acc["transactions"]:
                if t["unexplained"]:
                    out.append({"provenance": t["provenance"],
                                "message": f"Credit of HKD {t['amount_hkd']:,.0f} on {t['date']} ({t['description']}) is not "
                                           f"linked to any declared source of wealth (threshold HKD {thr:,.0f})."})
        return out

    def _rule_R6(self) -> List[Dict[str, Any]]:  # third_party_payer
        out, asserted, thr = [], self._asserted(), self._threshold_hkd()
        for e in self.edges:
            if e["rel"] == "PAID_BY" and self.nodes[e["src"]]["props"].get("direction") == "credit":
                amt = self.nodes[e["src"]]["props"].get("amount_hkd") or 0
                if e["dst"] != self.client_id and e["dst"] not in asserted and amt >= thr:
                    out.append({"provenance": e["provenance"],
                                "message": f"HKD {amt:,.0f} was paid by {self._brief(e['dst'])}, who is not connected to any "
                                           "declared source of wealth."})
        return out

    def _rule_R7(self) -> List[Dict[str, Any]]:  # related_party_counterparty
        out = []
        employers = {e["dst"] for e in self.edges if e["rel"] == "EMPLOYED_BY" and e["src"] == self.client_id}
        directors = {e["src"]: e for e in self.edges if e["rel"] == "DIRECTOR_OF" and e["dst"] in employers}
        client_assets = {e["dst"] for e in self.edges if e["src"] == self.client_id and e["rel"] in ("SOLD", "BOUGHT", "HOLDS")}
        client_txns = {e["dst"] for e in self.edges if e["rel"] in ("CREDITED", "DEBITED")}
        for e in self.edges:
            if e["src"] in directors and e["rel"] in ("SOLD", "BOUGHT") and e["dst"] in client_assets:
                out.append({"provenance": e["provenance"] + directors[e["src"]]["provenance"],
                            "message": f"{self._brief(e['src'])}, a director of the client's employer, {e['rel'].lower()} "
                                       f"{self._brief(e['dst'])} in a transaction with the client."})
            if e["rel"] == "PAID_BY" and e["dst"] in directors and e["src"] in client_txns:
                out.append({"provenance": e["provenance"] + directors[e["dst"]]["provenance"],
                            "message": f"{self._brief(e['dst'])}, a director of the client's employer, paid the client."})
        return out

    def _rule_R8(self) -> List[Dict[str, Any]]:  # sanctions_nexus
        out = []
        for nid, n in self.nodes.items():
            for h in n["props"].get("sanctions_hits", []):
                via = [e for e in self.edges if e["dst"] == nid and e["rel"] in ("PAID_BY", "ROUTED_VIA", "ASSERTS_ABOUT",
                                                                                   "SOLD", "BOUGHT")]
                prov = sorted({p for e in via for p in e["provenance"]}) + [f"OFAC_SDN:{h['uid']}"]
                out.append({"provenance": prov,
                            "message": f"{self._brief(nid)} matches the OFAC SDN entry '{h['name']}' (uid {h['uid']}, "
                                       f"programs {h['programs']}; matched on {h.get('matched_on', 'name')})"
                                       + (f"; it appears in the payment chain or claims via {', '.join(sorted({e['rel'] for e in via}))}"
                                          if via else "") + "."})
        return out

    def _rule_R9(self) -> List[Dict[str, Any]]:  # employment_rests_only_on_tier3
        out = []
        for e in self.edges:
            if e["rel"] == "EMPLOYED_BY" and e["src"] == self.client_id:
                tiers = set(e["props"].get("evidence_tiers") or [])
                payroll = any(x["rel"] == "PAID_BY" and x["dst"] == e["dst"] for x in self.edges)
                if tiers and tiers <= {"T3_client_or_employer"} and not payroll:
                    out.append({"provenance": e["provenance"],
                                "message": f"Employment at {self._brief(e['dst'])} is supported only by documents the client "
                                           "or employer produced (no IRD assessment or payroll credits)."})
        return out

    def _rule_R10(self) -> List[Dict[str, Any]]:  # court_or_enforcement_record
        out = []
        for e in self.edges:
            if e["rel"] != "SUBJECT_OF":
                continue
            rec = self.nodes[e["dst"]]["props"]
            if rec.get("kind") not in ("court_case", "bankruptcy", "enforcement_action"):
                continue
            out.append({"provenance": e["provenance"],
                        "message": f"{self._brief(e['src'])} is the subject of a {rec['kind'].replace('_', ' ')}: "
                                   f"{self._brief(e['dst'])} (source: {rec.get('source', 'public record')}, "
                                   f"{rec.get('date', 'date unknown')})" + (f" — {rec.get('disposition')}"
                                                                            if rec.get("disposition") else "") + "."})
        return out

    def _rule_R11(self) -> List[Dict[str, Any]]:  # adverse_media
        out = []
        for e in self.edges:
            if e["rel"] != "SUBJECT_OF":
                continue
            rec = self.nodes[e["dst"]]["props"]
            if rec.get("kind") != "news_article" or rec.get("severity") not in ("high", "medium"):
                continue
            out.append({"provenance": e["provenance"],
                        "message": f"{self._brief(e['src'])} is the subject of negative news coverage: "
                                   f"{self._brief(e['dst'])} (source: {rec.get('source', 'press')}, "
                                   f"{rec.get('date', 'date unknown')})."})
        return out

    def stats(self) -> Dict[str, Any]:
        types: Dict[str, int] = {}
        for n in self.nodes.values():
            types[n["type"]] = types.get(n["type"], 0) + 1
        return {"nodes": len(self.nodes), "edges": len(self.edges), "node_types": types,
                "rejected_by_schema": len(self.rejected), "schema_version": self.schema["raw"]["schema_version"]}

    def to_dict(self) -> Dict[str, Any]:
        return {"nodes": list(self.nodes.values()), "edges": self.edges, "stats": self.stats(), "client_id": self.client_id,
                "rejected": self.rejected[:50]}
