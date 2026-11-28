"""Final onboarding report (MedScout-style brief) built deterministically from a run's record.

Every statement in the report maps to a claim, a finding and evidence ids that exist in the client packet
or the mock registries. Nothing here calls a model, and nothing here changes a verdict: the report only
links what the run already established (evidence, arithmetic, case alerts, related claims) and turns it
into next actions for the compliance officer.

    report = build_report(state_dict, packet, companies, properties, graph=graph_dict)
    markdown = render_markdown(report)
"""

from __future__ import annotations

import datetime as _dt
import re
from collections import Counter
from typing import Any, Dict, List, Optional

LABEL = {"supported": "Supported", "unresolved": "Unresolved", "potential_red_flag": "Potential red flag"}
SOURCE_LABEL = {"employment": "Employment income", "property_sale": "Property sale", "property_purchase": "Property purchase",
                "business_sale": "Business sale", "investment_income": "Investment income"}
SECTIONS = [("Employment income and savings", ("employment",)),
            ("Property", ("property_sale", "property_purchase")),
            ("Business and investments", ("business_sale", "investment_income"))]
ALERT_RE = re.compile(r"^\[([a-z_-]+)\]\s*(.*?)(?:\s*\(source: (.*)\))?$", re.S)
WEALTH_SOURCES = ("employment", "property_sale", "business_sale", "investment_income")


# ----------------------------------------------------------------------------- evidence records
class _Evidence:
    def __init__(self, packet, companies: List[Dict], properties: List[Dict], policies: List[Dict]):
        self.spans: Dict[str, Dict[str, Any]] = {}
        self.docs: Dict[str, Dict[str, Any]] = {}
        for d in packet.documents:
            self.docs[d.evidence_id] = {"title": d.title, "doc_type": getattr(d.doc_type, "value", d.doc_type),
                                        "issue_date": d.issue_date, "spans": [s.span_id for s in d.spans]}
            for s in d.spans:
                self.spans[s.span_id] = {"doc": d.evidence_id, "title": d.title, "section": s.section_label, "text": s.text}
        self.companies = {c["cr_number"]: c for c in companies}
        self.properties = {p["property_id"]: p for p in properties}
        self.policies = {p["policy_id"]: p for p in policies}

    def record(self, eid: str) -> Optional[Dict[str, Any]]:
        if eid in self.spans:
            s = self.spans[eid]
            return {"id": eid, "kind": "document", "source": s["title"], "location": s["section"], "text": s["text"],
                    "doc_id": s["doc"]}
        if eid in self.docs:
            d = self.docs[eid]
            return {"id": eid, "kind": "document", "source": d["title"], "location": f"whole document ({d['issue_date']})",
                    "text": "", "doc_id": eid}
        m = re.match(r"MOCK_COMPANY_REGISTRY:(.+)$", eid)
        if m and m.group(1) in self.companies:
            c = self.companies[m.group(1)]
            text = (f"{c['company_name_en']} ({c['cr_number']}): {c['company_status']}, incorporated {c['incorporation_date']}; "
                    f"directors: {', '.join(c.get('directors') or []) or 'none listed'}")
            if c.get("filing_anomalies"):
                text += "; anomalies: " + "; ".join(c["filing_anomalies"])
            return {"id": eid, "kind": "registry", "source": "HK Companies Registry (mock)", "location": c["cr_number"], "text": text}
        m = re.match(r"MOCK_LAND_REGISTRY:(.+)$", eid)
        if m and m.group(1) in self.properties:
            p = self.properties[m.group(1)]
            bits = [f"{p['address']} ({p['property_id']})", f"registered owner {p.get('current_registered_owner')}"]
            if p.get("previous_owner"):
                bits.append(f"previous owner {p['previous_owner']}")
            if p.get("acquisition_price_hkd"):
                bits.append(f"acquired {p.get('acquisition_date')} for HKD {p['acquisition_price_hkd']:,.0f}")
            if p.get("mortgage_principal_hkd"):
                bits.append(f"mortgage HKD {p['mortgage_principal_hkd']:,.0f} ({p.get('mortgage_lender')})")
            if p.get("sale_price_hkd"):
                bits.append(f"sold {p.get('sale_date')} for HKD {p['sale_price_hkd']:,.0f}")
            return {"id": eid, "kind": "registry", "source": "HK Land Registry (mock)", "location": p["property_id"],
                    "text": "; ".join(bits)}
        if eid in self.policies:
            p = self.policies[eid]
            return {"id": eid, "kind": "policy", "source": p["title"], "location": p.get("source_ref", ""), "text": p["text"]}
        return None


def _parse_alert(text: str) -> Dict[str, Any]:
    m = ALERT_RE.match(text.strip())
    if not m:
        return {"kind": "note", "message": text.strip(), "sources": []}
    return {"kind": m.group(1), "message": m.group(2).strip(),
            "sources": [s.strip() for s in (m.group(3) or "").split(",") if s.strip()]}


def _one_line(text: str) -> str:
    return " / ".join(part.strip() for part in str(text).splitlines() if part.strip())


def _money(v: Optional[float], cur: str = "HKD") -> str:
    return "—" if v is None else f"{cur} {v:,.2f}".replace(".00", "")


def _public_records(graph: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Public records (court, enforcement, news) linked into this case's graph via SUBJECT_OF."""
    if not graph:
        return []
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    out = []
    for e in graph.get("edges", []):
        if e.get("rel") != "SUBJECT_OF":
            continue
        pub, subj = nodes.get(e["dst"]), nodes.get(e["src"])
        if not pub or pub.get("type") != "publicrecord":
            continue
        p = pub.get("props", {})
        out.append({
            "record_id": pub["id"].split(":", 1)[-1], "kind": p.get("kind"), "title": pub["label"],
            "date": p.get("date"), "source": p.get("source"), "summary": p.get("summary"),
            "disposition": p.get("disposition"), "severity": p.get("severity"), "url": p.get("url"),
            "subject": subj["label"] if subj else p.get("subject_name"),
            "subject_id": subj["id"] if subj else p.get("subject_id"),
        })
    order = {"court_case": 0, "bankruptcy": 0, "enforcement_action": 1, "news_article": 2}
    return sorted(out, key=lambda r: (order.get(r["kind"], 3), r["date"] or ""))


# ----------------------------------------------------------------------------- linked claims
def _claim_entities(claim_id: str, graph: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """Graph entities (company, property, ...) a claim asserts something about, except the client."""
    if not graph:
        return {}
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    out = {}
    for e in graph.get("edges", []):
        if e.get("src") == f"CLAIM:{claim_id}" and e.get("rel") == "ASSERTS_ABOUT":
            n = nodes.get(e["dst"])
            if n and n["type"] not in ("client", "claim"):
                out[n["id"]] = {"type": n["type"], "label": n["label"]}
    return out


def _depends_on(a: Dict[str, Any], b: Dict[str, Any]) -> Optional[str]:
    """Does claim a rely on claim b as its source of funds? Uses only the claims' own types and wording."""
    if a["claim_id"] == b["claim_id"] or b["source_type"] not in WEALTH_SOURCES:
        return None
    ea, eb = a["asserted_event"].lower(), b["asserted_event"].lower()
    if a["source_type"] == "property_purchase":
        if "saving" in ea and b["source_type"] == "employment" and "saving" in eb:
            return "is funded from the savings declared in"
        if re.search(r"\bsale\b|proceeds", ea) and b["source_type"] in ("property_sale", "business_sale"):
            return "is funded from the sale proceeds declared in"
    if a["source_type"] == "employment" and "saving" in ea and b["source_type"] == "employment" and b.get("amount") \
            and "saving" not in eb and "bonus" not in eb and ("salary" not in ea or "salary" in eb or "income" in eb):
        return "accumulates the income declared in"
    if a["source_type"] == "investment_income" and b["source_type"] == "investment_income":
        acq = re.compile(r"granted|acquired|inherited|bought|director")
        shared = set(re.findall(r"[a-z]{4,}", ea)) & set(re.findall(r"[a-z]{4,}", eb)) - {"shares", "client", "declared", "while"}
        if acq.search(eb) and not acq.search(ea) and shared:
            return "relies on the acquisition history declared in"
    return None


def _linked_claims(claims: List[Dict[str, Any]], findings: Dict[str, Dict[str, Any]],
                   graph: Optional[Dict[str, Any]], client_name: str) -> Dict[str, List[Dict[str, Any]]]:
    ents = {c["claim_id"]: _claim_entities(c["claim_id"], graph) for c in claims}
    names = {c["claim_id"]: {p.strip().lower() for p in c.get("persons_entities", []) if p.strip().lower() != client_name.lower()}
             for c in claims}
    cited = {cid: set(f.get("cited_span_ids") or []) for cid, f in findings.items()}
    links: Dict[str, List[Dict[str, Any]]] = {c["claim_id"]: [] for c in claims}
    for a in claims:
        for b in claims:
            if a["claim_id"] == b["claim_id"]:
                continue
            reasons = []
            if (rel := _depends_on(a, b)):
                reasons.append({"relation": "depends_on", "text": f"{rel} {b['claim_id']}"})
            if (rel := _depends_on(b, a)):
                reasons.append({"relation": "supports", "text": f"{b['claim_id']} {rel} this claim"})
            shared_e = [v["label"] for k, v in ents[a["claim_id"]].items() if k in ents[b["claim_id"]]]
            if not shared_e:
                shared_e = sorted(names[a["claim_id"]] & names[b["claim_id"]])
            if shared_e:
                reasons.append({"relation": "same_entity", "text": "both concern " + ", ".join(shared_e)})
            shared_s = sorted(cited.get(a["claim_id"], set()) & cited.get(b["claim_id"], set()))
            if shared_s:
                reasons.append({"relation": "shared_evidence", "text": "both cite " + ", ".join(shared_s), "ids": shared_s})
            if reasons:
                fb = findings.get(b["claim_id"]) or {}
                links[a["claim_id"]].append({"claim_id": b["claim_id"], "asserted_event": b["asserted_event"],
                                             "status": fb.get("status"), "reasons": reasons})
    return links


# ----------------------------------------------------------------------------- next actions
def _next_action(claim, finding, alerts, linked) -> str:
    st = (finding or {}).get("status")
    ac = (finding or {}).get("arithmetic_check")
    weak_parents = [l for l in linked if any(r["relation"] == "depends_on" for r in l["reasons"])
                    and l["status"] in ("potential_red_flag", "unresolved")]
    if not finding:
        return "No verdict was produced for this claim: verify it manually before onboarding."
    if st == "potential_red_flag":
        parts = ["Escalate to the MLRO before onboarding proceeds."]
        if ac and not ac.get("within_tolerance"):
            parts.append(f"Obtain a documented explanation for the gap between the declared {ac['expected_value']:,.0f} "
                         f"and the evidenced {ac['observed_value']:,.0f} ({ac['relative_diff_pct']}% difference).")
        for a in alerts[:2]:
            parts.append(f"Resolve: {a['message']}")
        return " ".join(parts)
    if st == "unresolved":
        need = finding.get("missing_evidence_explanation")
        return "Request from the client: " + (need if need else "independent documents that corroborate this claim.")
    if weak_parents:
        return ("Supported on its own documents, but it relies on " + ", ".join(l["claim_id"] for l in weak_parents)
                + ", which is not established: re-assess once those are resolved.")
    if alerts:
        return "Supported, but review the linked case alert: " + alerts[0]["message"]
    return "No action needed; keep the cited evidence on file."


# ----------------------------------------------------------------------------- build
def build_report(state: Dict[str, Any], packet, companies: List[Dict], properties: List[Dict],
                 policies: Optional[List[Dict]] = None, graph: Optional[Dict[str, Any]] = None,
                 source: str = "", scoring: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    ev = _Evidence(packet, companies, properties, policies or [])
    findings = {f["claim_id"]: f for f in state.get("findings", [])}
    claims = [f["extracted_claim"] for f in state.get("findings", [])]
    seen = {c["claim_id"] for c in claims}
    claims += [c for c in state.get("extracted_claims", []) if c["claim_id"] not in seen]
    agent = (state.get("prompt_trace") or {}).get("agent") or {}
    tasks = {t["claim_id"]: t for t in agent.get("tasks", [])}
    alerts = [_parse_alert(q) for q in state.get("open_questions", [])]
    links = _linked_claims(claims, findings, graph, packet.client_name_masked)

    used_ids: Dict[str, List[str]] = {}
    claim_rows = []
    alert_owner = [set() for _ in alerts]
    for c in claims:
        cid = c["claim_id"]
        f = findings.get(cid)
        cited = list(dict.fromkeys((f or {}).get("cited_span_ids", []) + (f or {}).get("cited_evidence_ids", [])))
        cited_docs_with_span = {ev.spans[s]["doc"] for s in cited if s in ev.spans}
        cited = [x for x in cited if not (x in ev.docs and x in cited_docs_with_span)]
        entity_ids = set(_claim_entities(cid, graph))
        consulted = []  # registry records the agent looked up for this claim's own entities
        for step in tasks.get(cid, {}).get("steps", []):
            for call in step.get("calls", []) or []:
                for x in call.get("evidence_ids") or []:
                    if x not in cited and x not in consulted and x.startswith("MOCK_") and x.split(":")[-1] in entity_ids:
                        consulted.append(x)
        mine = []
        for i, a in enumerate(alerts):
            srcs = set(a["sources"])
            if cid in a["message"] or srcs & set(cited) or any(s.split(":")[-1] in entity_ids for s in srcs):
                mine.append(a)
                alert_owner[i].add(cid)
        records = []
        for x in cited:
            r = ev.record(x) or {"id": x, "kind": "unknown", "source": "Not found in the client packet or registries",
                                 "location": "", "text": "", "missing": True}
            records.append({**r, "relationships": ["Cited in assessment"]})
            used_ids.setdefault(x, []).append(cid)
        for x in consulted[:8]:
            r = ev.record(x)
            if r:
                records.append({**r, "relationships": ["Consulted by the agent (not cited)"]})
        t = tasks.get(cid, {})
        downgraded = bool(t.get("downgraded")) or any(cid in v for v in state.get("gate_violations", []))
        claim_rows.append({
            "claim": c, "finding": f, "records": records, "alerts": mine, "linked": links[cid],
            "downgraded": downgraded, "task": {k: t.get(k) for k in ("stop_reason", "tool_calls", "revisions")} if t else None,
            "next_action": _next_action(c, f, mine, links[cid]),
        })
    for i, a in enumerate(alerts):
        a["claims"] = sorted(alert_owner[i])
        for s in a["sources"]:
            used_ids.setdefault(s, [])

    counts = Counter((r["finding"] or {}).get("status", "none") for r in claim_rows)
    missing = sum(1 for r in claim_rows if not r["finding"])
    if scoring and scoring.get("num_gold_claims", 0) > len(findings):
        missing = max(missing, scoring["num_gold_claims"] - len(findings))
    n_rf, n_u = counts.get("potential_red_flag", 0), counts.get("unresolved", 0)
    if missing:
        decision = {"tone": "hold", "title": "Incomplete review",
                    "reason": f"No verdict for {missing} claim(s); the file cannot be assessed until every claim is checked."}
    elif n_rf:
        ids = [r["claim"]["claim_id"] for r in claim_rows if (r["finding"] or {}).get("status") == "potential_red_flag"]
        decision = {"tone": "hold", "title": "Escalate for enhanced due diligence",
                    "reason": f"{n_rf} potential red flag{'s' if n_rf > 1 else ''} ({', '.join(ids)}). The declared source of "
                              "wealth is contradicted by the evidence and must be reviewed by the MLRO before onboarding."}
    elif n_u:
        decision = {"tone": "query", "title": "Request more evidence",
                    "reason": f"{n_u} claim{'s' if n_u > 1 else ''} could not be corroborated with the documents provided."}
    elif alerts:  # every claim supported, but a case alert (e.g. unexplained credit, registry, sanctions) is still open
        kinds = sorted({a["kind"].replace("_", " ").replace("-", " ") for a in alerts})
        decision = {"tone": "query", "title": "Review the case alerts before onboarding",
                    "reason": f"Every claim is supported, but {len(alerts)} case alert{'s are' if len(alerts) > 1 else ' is'} "
                              f"still open ({', '.join(kinds)}). Resolve or explain {'them' if len(alerts) > 1 else 'it'} first."}
    else:
        decision = {"tone": "clear", "title": "Source of wealth corroborated",
                    "reason": "Every declared claim is supported by cited evidence and passed the arithmetic checks."}

    questions: List[Dict[str, Any]] = []
    order = {"potential_red_flag": 0, "unresolved": 1, "supported": 2, None: 0}
    for r in sorted(claim_rows, key=lambda r: order.get((r["finding"] or {}).get("status"), 0)):
        st = (r["finding"] or {}).get("status")
        if st != "supported" or not r["next_action"].startswith("No action"):
            questions.append({"claim_ids": [r["claim"]["claim_id"]], "text": r["next_action"], "status": st})
    for a in alerts:
        if not a["claims"]:
            questions.append({"claim_ids": [], "text": f"Review case alert ({a['kind'].replace('_', ' ')}): {a['message']}",
                              "status": None})

    source_log = []
    for x, by in used_ids.items():
        r = ev.record(x) or {"id": x, "kind": "unknown", "source": "Not found in the client packet or registries",
                             "location": "", "text": ""}
        source_log.append({**r, "cited_by": sorted(set(by)),
                           "in_alerts": [a["kind"] for a in alerts if x in a["sources"]]})
    source_log.sort(key=lambda r: ({"document": 0, "registry": 1, "policy": 2}.get(r["kind"], 3), r["id"]))

    simulated = source in ("simulated", "scripted_agent")
    return {
        "case_id": state["case_id"], "client_name": packet.client_name_masked, "client_id": packet.client_id,
        "scenario": packet.scenario_tag, "system": state.get("system_variant"), "model": state.get("model_id"),
        "source": source, "simulated": simulated, "generated": _dt.date.today().isoformat(),
        "declaration": packet.declaration_narrative, "decision": decision,
        "counts": {k: counts.get(k, 0) for k in LABEL} | {"missing": missing},
        "documents": len(packet.documents), "claims": claim_rows, "alerts": alerts, "questions": questions,
        "public_records": _public_records(graph),
        "source_log": source_log,
        "gate": {"passed": state.get("gate_passed"), "violations": state.get("gate_violations", []),
                 "kind": "grounding gate" if agent else "citation gate"},
        "run": {"tokens": state.get("total_tokens", 0), "cost_usd": state.get("estimated_cost_usd", 0.0),
                "wall_s": state.get("wall_clock_seconds", 0.0), "tool_calls": len(state.get("tool_logs", [])),
                "model_calls": len(agent.get("llm_calls", [])) if agent else None,
                "workflow": agent.get("workflow"), "policy": agent.get("policy")},
    }


# ----------------------------------------------------------------------------- markdown
def render_markdown(rep: Dict[str, Any]) -> str:
    L: List[str] = []
    L += [f"# Source-of-Wealth Onboarding Report: {rep['client_name']}", "",
          f"Case `{rep['case_id']}` · client `{rep['client_id']}` · System {rep['system']} · model `{rep['model']}` · "
          f"generated {rep['generated']}", "",
          "> Preliminary, evidence-linked verification aid for a human compliance officer. It does not approve or reject "
          "onboarding. Verdicts describe what the cited evidence does and does not establish."]
    if rep["simulated"]:
        L += ["> **SIMULATED RUN:** these findings were produced without a language model (scripted simulation or "
              "rule-driven agent). Use a live run for real model behaviour."]
    L += ["", f"## Conclusion: {rep['decision']['title']}", "", rep["decision"]["reason"], "",
          "## Snapshot", "", "| Verdict | Claims |", "|---|---|"]
    L += [f"| {LABEL[k]} | {rep['counts'][k]} |" for k in LABEL]
    if rep["counts"]["missing"]:
        L.append(f"| No verdict | {rep['counts']['missing']} |")
    L += ["", f"{len(rep['claims'])} claims checked against {rep['documents']} client documents and the mock HK registries; "
              f"{len(rep['source_log'])} evidence items cited; {len(rep['alerts'])} case alerts; "
              f"{len(rep['questions'])} actions for the compliance officer.", "",
          "## Client declaration", "", f"> {rep['declaration']}", ""]

    n = 0
    for heading, types in SECTIONS:
        rows = [r for r in rep["claims"] if r["claim"]["source_type"] in types]
        if not rows:
            continue
        n += 1
        L += [f"## {n}. {heading}", ""]
        for r in rows:
            c, f = r["claim"], r["finding"] or {}
            L += [f"### {c['claim_id']} · {SOURCE_LABEL.get(c['source_type'], c['source_type'])} · "
                  f"{LABEL.get(f.get('status'), 'No verdict')}", ""]
            amt = f" · {_money(c.get('amount'), c.get('currency') or 'HKD')}" if c.get("amount") is not None else ""
            L += [f"**Client declared:** “{c['asserted_event']}”  ", f"_{c.get('time_period', '')}{amt}_", ""]
            L += [f"**Assessment:** {f.get('rationale') or 'No assessment returned.'}"
                  + (" _(failed the gate check: downgraded or revised)_" if r["downgraded"] else ""), ""]
            cited = [x for x in r["records"] if "Cited in assessment" in x["relationships"]]
            if cited:
                L += ["**Evidence:**"]
                for x in cited:
                    loc = f", {x['location']}" if x.get("location") else ""
                    txt = f": “{_one_line(x['text'])}”" if x.get("text") else ""
                    L.append(f"- [{x['id']}] {x['source']}{loc}{txt}" + (" _(not found: invalid citation)_" if x.get("missing") else ""))
                L.append("")
            consulted = [x for x in r["records"] if "Cited in assessment" not in x["relationships"] and x["kind"] == "registry"]
            if consulted:
                L += ["**Also consulted (not cited):**",
                      *[f"- [{x['id']}] {x['source']}: {_one_line(x['text'])}" for x in consulted], ""]
            if f.get("missing_evidence_explanation"):
                L += [f"**Missing evidence:** {f['missing_evidence_explanation']}", ""]
            ac = f.get("arithmetic_check")
            if ac:
                L += [f"**Arithmetic check:** {ac['check_name']}: declared {ac['expected_value']:,.2f} vs evidenced "
                      f"{ac['observed_value']:,.2f} ({ac['relative_diff_pct']}% difference, "
                      f"{'within' if ac['within_tolerance'] else 'outside'} ±5% tolerance). Formula: `{ac['formula_used']}`", ""]
            if r["linked"]:
                L += ["**Linked claims:**"]
                L += [f"- {l['claim_id']} ({LABEL.get(l['status'], 'no verdict')}): " + "; ".join(x["text"] for x in l["reasons"])
                      for l in r["linked"]]
                L.append("")
            if r["alerts"]:
                L += ["**Case alerts on this claim:**", *[f"- [{a['kind'].replace('_', ' ')}] {a['message']}" for a in r["alerts"]], ""]
            L += [f"**Next action:** {r['next_action']}", ""]

    n += 1
    L += [f"## {n}. Public profile", "",
          "_Court, enforcement and media records about the client and linked parties, from public sources (mock). "
          "They raise questions for the reviewer; they never change a verdict._", ""]
    if rep["public_records"]:
        for rec in rep["public_records"]:
            head = f"**{rec['kind'].replace('_', ' ')}** · {rec.get('source', 'public record')} · {rec.get('date') or 'date unknown'}"
            if rec.get("severity"):
                head += f" · severity {rec['severity']}"
            if rec.get("subject"):
                head += f" — subject: {rec['subject']}"
            L.append(f"- {head}")
            L.append(f"  {rec['title']}")
            if rec.get("disposition"):
                L.append(f"  Disposition: {rec['disposition']}")
            if rec.get("summary"):
                L.append(f"  {rec['summary']}")
    else:
        L.append("_No public records found._")
    L.append("")
    n += 1
    L += [f"## {n}. Case-level alerts", "",
          "_From the knowledge graph and cross-claim checks. Alerts never change a verdict; they point the reviewer at "
          "what to check._", ""]
    if rep["alerts"]:
        for a in rep["alerts"]:
            on = f" (claims: {', '.join(a['claims'])})" if a["claims"] else ""
            src = f" — source: {', '.join(a['sources'])}" if a["sources"] else ""
            L.append(f"- **{a['kind'].replace('_', ' ')}**{on}: {a['message']}{src}")
    else:
        L.append("_No case-level alerts._")
    L.append("")
    n += 1
    L += [f"## {n}. Actions for the compliance officer", ""]
    if rep["questions"]:
        for i, q in enumerate(rep["questions"], 1):
            ref = f"({', '.join(q['claim_ids'])}) " if q["claim_ids"] else ""
            L.append(f"{i}. {ref}{q['text']}")
    else:
        L.append("_None._")
    L += ["", "## Source log", "", "| ID | Type | Source | Location | Cited by |", "|---|---|---|---|---|"]
    for x in rep["source_log"]:
        L.append(f"| {x['id']} | {x['kind']} | {x['source'].replace('|', '/')} | {x.get('location', '')} | "
                 f"{', '.join(x['cited_by']) or ('alert: ' + ', '.join(x['in_alerts']) if x['in_alerts'] else '—')} |")
    g, run = rep["gate"], rep["run"]
    L += ["", "## Run log", "",
          f"- {g['kind'].capitalize()}: " + ("passed" if g["passed"] else f"{len(g['violations'])} problem(s) caught")
          + (": " + "; ".join(g["violations"]) if g["violations"] else ""),
          f"- Tool calls: {run['tool_calls']}" + (f" · model calls: {run['model_calls']}" if run["model_calls"] is not None else "")
          + f" · tokens: {run['tokens']:,} · estimated cost: ${run['cost_usd']:.4f} · wall time: {run['wall_s']} s"]
    if run.get("workflow"):
        L.append(f"- Workflow: {' → '.join(run['workflow'])} ({run['policy']})")
    return "\n".join(L) + "\n"
