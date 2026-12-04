"""Tool gateway for the agent: allowlist, argument checks, execution, observations, provenance.

The model chooses tools and arguments; Python executes them and records every evidence id
an observation returned. Only ids that the agent actually observed in its own task can be
cited (enforced in verifier.py), and every arithmetic result gets a check id (CHK-n) so a
verdict's numbers always come from a tool, never from the model.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set

from src.agent.graph import CaseGraph
from src.agent.rag import BM25Index
from src.systems.playbooks import PLAYBOOKS
from src.schemas import SourceType
from src.tools import VerificationToolbox


@dataclass
class ToolSpec:
    name: str
    description: str
    params: Dict[str, str]           # name -> "type: help" (shown to the model)
    required: List[str] = field(default_factory=list)


SPECS: List[ToolSpec] = [
    ToolSpec("search_documents", "RAG search over the client's documents. Returns ranked citable passages (span ids).",
             {"query": "str: words to look for, e.g. 'net sale proceeds Whampoa' or an amount", "k": "int: results, default 4"},
             ["query"]),
    ToolSpec("read_document", "Full text, spans and extracted fields of one client document.",
             {"evidence_id": "str: a document evidence id from the document index"}, ["evidence_id"]),
    ToolSpec("graph_lookup", "Knowledge graph: an entity (client id, company name/CR no., property name/PR no., account) "
             "with all its relations and where each relation comes from.",
             {"entity": "str"}, ["entity"]),
    ToolSpec("graph_path", "Knowledge graph: shortest chain of registry/transaction relations linking two entities. "
             "'found: false' means no registry or money link exists.",
             {"source": "str", "target": "str", "include_mentions": "bool: also walk document mentions, default false"},
             ["source", "target"]),
    ToolSpec("trace_funds", "Knowledge graph: the client's bank accounts with balances and dated credits/debits, what each "
             "credit is linked to, and unexplained credits.", {}),
    ToolSpec("lookup_company", "Companies Registry record and employment-date compatibility check.",
             {"company_name": "str", "cr_number": "str", "claimed_employment_start_year": "int"}),
    ToolSpec("lookup_property", "Land Registry record and check that the client is or was the registered owner.",
             {"property_id": "str", "address_query": "str", "expected_owner_or_vendor": "str: the client id"}),
    ToolSpec("calc_wealth_timeline", "Deterministic calculator: post-tax savings over tenure, net sale proceeds, "
             "purchase equity and funding gap. Pass only the figures you have.",
             {"annual_gross_salary_hkd": "float", "annual_tax_payable_hkd": "float", "tenure_years": "float",
              "assumed_savings_rate": "float", "claimed_accumulated_savings_hkd": "float",
              "documented_bank_savings_hkd": "float", "property_sale_gross_hkd": "float",
              "redeemed_mortgage_hkd": "float", "property_purchase_price_hkd": "float",
              "new_mortgage_principal_hkd": "float"}),
    ToolSpec("check_consistency", "Compare the claim's stated amount (claimed_value) against the independently verified "
             "evidence figure (evidence_value) (+/-5%). For equity funding claims, evidence_value must be "
             "total_verified_liquid_wealth_hkd from calc_wealth_timeline (NOT the bank CHATS debit or completion equity paid). "
             "Returns a check id (CHK-n) to quote in your verdict.",
             {"check_name": "str", "claimed_value": "float", "evidence_value": "float"},
             ["check_name", "claimed_value", "evidence_value"]),
    ToolSpec("search_policy", "RAG search over the HKMA AML / source-of-wealth policy excerpts.",
             {"query": "str"}, ["query"]),
    ToolSpec("lookup_public_records", "Public-records screening: court cases, bankruptcy, enforcement actions and "
             "news coverage about a client, company or person (adverse media / litigation).",
             {"subject": "str: a client id, company name or CR number to look up", "kind": "str: court_case | bankruptcy | enforcement_action | news_article", "record_id": "str: a PUB:<id> to fetch one record"},
             ["subject"]),
    ToolSpec("read_playbook", "Load the verification playbook (skill) for a claim type.",
             {"source_type": "str: employment | property_sale | property_purchase | business_sale | investment_income"}, ["source_type"]),
]
SPEC_BY_NAME = {s.name: s for s in SPECS}


def catalog_text(names: Optional[List[str]] = None) -> str:
    lines = []
    for s in SPECS:
        if names and s.name not in names:
            continue
        args = ", ".join(f"{k} ({v})" for k, v in s.params.items()) or "no arguments"
        req = f" Required: {', '.join(s.required)}." if s.required else ""
        lines.append(f"- {s.name}: {s.description} Args: {args}.{req}")
    return "\n".join(lines)


@dataclass
class Observation:
    call_id: str
    tool: str
    arguments: Dict[str, Any]
    ok: bool
    output: Any
    summary: str
    evidence_ids: List[str]          # citable ids this observation surfaced
    latency_ms: float
    check_id: Optional[str] = None

    def for_model(self, limit: int = 1800) -> str:
        body = json.dumps(self.output, ensure_ascii=False, default=str)
        if len(body) > limit:
            body = body[:limit] + ' …[truncated; call a narrower tool to see more]'
        head = f"[{self.call_id}] {self.tool}({json.dumps(self.arguments, ensure_ascii=False)})"
        if self.check_id:
            head += f" -> check id {self.check_id}"
        return f"{head}\n{body}"


def _coerce(spec: ToolSpec, args: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in args.items():
        if k not in spec.params:
            raise ValueError(f"unknown argument '{k}' for {spec.name}; allowed: {sorted(spec.params)}")
        kind = spec.params[k].split(":")[0]
        if v is None:
            continue
        try:
            if kind == "float":
                out[k] = float(str(v).replace(",", "").replace("HKD", "").strip())
            elif kind == "int":
                out[k] = int(float(str(v)))
            elif kind == "bool":
                out[k] = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
            else:
                out[k] = str(v)
        except ValueError:
            raise ValueError(f"argument '{k}' for {spec.name} must be {kind}, got {v!r}")
    missing = [r for r in spec.required if r not in out]
    if missing:
        raise ValueError(f"{spec.name} needs {missing}")
    return out


class ToolGateway:
    def __init__(self, packet, toolbox: VerificationToolbox, rag: BM25Index, graph: CaseGraph,
                 log: Callable[[str], None] = lambda m: None) -> None:
        self.packet, self.toolbox, self.rag, self.graph, self.log = packet, toolbox, rag, graph, log
        self.span_ids = {s.span_id for d in packet.documents for s in d.spans}
        self.doc_ids = {d.evidence_id for d in packet.documents}
        self.checks: Dict[str, Dict[str, Any]] = {}
        self.history: List[Observation] = []
        self._cache: Dict[str, Any] = {}
        self._n = 0

    # ------------------------------------------------------------------ execution
    def run(self, tool: str, arguments: Dict[str, Any], task_id: str = "") -> Observation:
        self._n += 1
        call_id = f"T{self._n}"
        t0 = time.perf_counter()
        check_id = None
        try:
            spec = SPEC_BY_NAME.get(tool)
            if spec is None:
                raise ValueError(f"unknown tool '{tool}'. Allowed: {sorted(SPEC_BY_NAME)}")
            if not isinstance(arguments, dict):
                raise ValueError("arguments must be a JSON object")
            args = _coerce(spec, arguments)
            cache_key = None if tool == "check_consistency" else f"{tool}:{json.dumps(args, sort_keys=True)}"
            if cache_key and cache_key in self._cache:
                out, ids, base_summary = self._cache[cache_key]
                ids = list(ids)
                summary = f"{base_summary} (cached)"
            else:
                out, ids, summary = getattr(self, "_t_" + tool)(**args)
                if cache_key:
                    self._cache[cache_key] = (out, list(ids), summary)
            if tool == "check_consistency":
                check_id = f"CHK-{len(self.checks) + 1}"
                self.checks[check_id] = {**out, "task_id": task_id}
                out = {"check_id": check_id, **out}
            ok = True
        except TypeError as exc:
            out, ids, summary, ok = {"error": f"bad arguments: {exc}"}, [], f"error: bad arguments", False
        except Exception as exc:  # structured error the model can react to
            out, ids, summary, ok = {"error": str(exc)}, [], f"error: {exc}", False
        obs = Observation(call_id, tool, arguments if isinstance(arguments, dict) else {}, ok, out, summary,
                          ids, round((time.perf_counter() - t0) * 1000, 2), check_id)
        self.history.append(obs)
        self.log(f"[{task_id} · {call_id}] {tool} {json.dumps(obs.arguments, ensure_ascii=False)[:140]} -> {summary}")
        return obs

    # ------------------------------------------------------------------ tools
    def _t_search_documents(self, query: str, k: int = 4):
        hits = self.rag.search(query, k=max(1, min(int(k), 6)), kind="document")
        ids = [h["id"] for h in hits] + [h["evidence_id"] for h in hits]
        return ({"query": query, "hits": [{"span_id": h["id"], "evidence_id": h["evidence_id"], "document": h["title"],
                                           "section": h["section"], "score": h["score"], "text": h["text"]} for h in hits],
                 **({} if hits else {"note": "no passage matched; try different words or read_document"})},
                ids, f"{len(hits)} passages: {', '.join(h['id'] for h in hits) or 'none'}")

    def _t_read_document(self, evidence_id: str):
        res = self.toolbox.parse_document(evidence_id=evidence_id)
        if not res["matched_count"]:
            raise ValueError(f"no document '{evidence_id}'. Known: {sorted(self.doc_ids)}")
        d = res["documents"][0]
        doc = next(x for x in self.packet.documents if x.evidence_id == d["evidence_id"])
        out = {"evidence_id": d["evidence_id"], "doc_type": d["doc_type"], "title": d["title"], "issue_date": d["issue_date"],
               "spans": [{"span_id": s["span_id"], "section": s["section_label"], "text": s["text"]} for s in d["spans"]],
               "structured_fields": d["structured_fields"],
               "uncited_text": _uncited(doc)}
        return out, [d["evidence_id"]] + [s["span_id"] for s in d["spans"]], f"{d['evidence_id']}: {len(d['spans'])} spans"

    def _t_graph_lookup(self, entity: str):
        res = self.graph.lookup(entity)
        ids = _graph_ids(res, self.span_ids, self.doc_ids)
        n = res.get("nodes", [])
        return res, ids, (f"{n[0]['label']} [{n[0]['id']}]: {n[0]['relations_total']} relations" if n else "no match")

    def _t_graph_path(self, source: str, target: str, include_mentions: bool = False):
        res = self.graph.path(source, target, include_mentions)
        ids = _graph_ids(res, self.span_ids, self.doc_ids)
        return res, ids, (" -> ".join(h["relation"] for h in res["hops"]) if res.get("found") else "NO PATH: " + res.get("reason", ""))

    def _t_trace_funds(self):
        res = self.graph.trace_funds()
        ids = _graph_ids(res, self.span_ids, self.doc_ids)
        unexplained = sum(a["unexplained_credits_hkd"] for a in res["accounts"])
        return res, ids, f"{res['accounts_found']} account(s); unexplained credits HKD {unexplained:,.0f}"

    def _t_lookup_company(self, **kw):
        res = self.toolbox.lookup_company(**kw)
        ids = [r["registry_source_id"] for r in res["records"]]
        conflict = any(r["timeline_conflict"] for r in res["records"])
        return res, ids, f"found={res['found']} {ids} timeline_conflict={conflict}"

    def _t_lookup_property(self, **kw):
        res = self.toolbox.lookup_property(**kw)
        ids = [r["registry_source_id"] for r in res["records"]]
        ok = [r["owner_or_vendor_verified"] for r in res["records"]]
        return res, ids, f"found={res['found']} {ids} owner_verified={ok}"

    def _t_calc_wealth_timeline(self, **kw):
        res = self.toolbox.calc_wealth_timeline(**kw)
        # Drop sections the caller gave no inputs for, so the observation stays short.
        if not kw.get("annual_gross_salary_hkd"):
            res.pop("post_tax_salary_analysis", None)
        if not kw.get("property_sale_gross_hkd"):
            res.pop("property_sale_analysis", None)
        if not kw.get("property_purchase_price_hkd"):
            res.pop("property_purchase_reconciliation", None)
        return res, [], "calculated " + ", ".join(k for k in res if k != "tool")

    def _t_check_consistency(self, check_name: str, claimed_value: float, evidence_value: float):
        res = self.toolbox.check_consistency(check_name, claimed_value, evidence_value)
        return res, [], f"diff {res['relative_diff_pct']}% within_tolerance={res['within_tolerance']}"

    def _t_search_policy(self, query: str):
        hits = self.rag.search(query, k=2, kind="policy")
        return ({"query": query, "results": [{"policy_id": h["id"], "title": h["title"], "text": h["text"]} for h in hits]},
                [h["id"] for h in hits], ", ".join(h["id"] for h in hits) or "none")

    def _t_lookup_public_records(self, subject: str, kind: Optional[str] = None, record_id: Optional[str] = None):
        res = self.toolbox.lookup_public_records(subject=subject, kind=kind, record_id=record_id)
        ids = [r["registry_source_id"] for r in res["records"]]
        kinds = ", ".join(f"{r['kind']} ({r.get('severity', '?')})" for r in res["records"]) or "none"
        return res, ids, f"found={res['found']} {ids} [{kinds}]"

    def _t_read_playbook(self, source_type: str):
        try:
            st = SourceType(source_type.strip().lower())
        except ValueError:
            raise ValueError("source_type must be one of: " + ", ".join(t.value for t in SourceType))
        return {"source_type": st.value, "playbook": PLAYBOOKS.get(st, "")}, [], f"playbook {st.value}"


def _uncited(doc) -> List[str]:
    """Document lines not covered by any span (context only; they have no span id to cite)."""
    covered = " ".join(s.text for s in doc.spans)
    return [l for l in doc.raw_text.splitlines() if l.strip() and l.strip() not in covered][:8]


def _graph_ids(obj: Any, span_ids: Set[str], doc_ids: Set[str]) -> List[str]:
    """Citable ids inside a graph result: spans, documents and registry source ids."""
    found: List[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str) and (x in span_ids or x in doc_ids or x.startswith("MOCK_") or x.startswith("PUB:")):
            found.append(x)

    walk(obj)
    return list(dict.fromkeys(found))
