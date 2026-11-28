"""Management summary: the conclusion and what to do next (MedScout's management report, for KYC onboarding).

Built only from the final report (src/report/final_report.py), so every point traces back to a claim,
its finding and the cited evidence. It is decision support for the compliance officer, not a decision.
"""

from __future__ import annotations

import re
from textwrap import shorten
from typing import Any, Dict, List

TOPIC = {"employment": "Employment income", "property_sale": "Property sale", "property_purchase": "Property purchase",
         "business_sale": "Business sale", "investment_income": "Investments"}
STATUS = {"potential_red_flag": "Evidence conflicts", "unresolved": "Still open", "supported": "Corroborated", None: "No verdict"}
RECOMMENDATION = {
    "hold": "Do not onboard yet: escalate to the MLRO",
    "query": "Pending: request more documents from the client",
    "clear": "Ready to onboard: source of wealth corroborated",
    "incomplete": "Review incomplete: verify the missing claims",
    "alerts": "Pending: resolve the case alerts before onboarding",
}
SANCTION_RE = re.compile(r"sanction|ofac|sdn|designated|un list", re.I)


def _short(text: str, width: int = 320) -> str:
    return shorten(" ".join(str(text).split()), width=width, placeholder="…")


def _client_request(row: Dict[str, Any]) -> List[str]:
    """What to ask the client for, from the finding itself (gap, missing evidence, alerts)."""
    out: List[str] = []
    f, c = row["finding"] or {}, row["claim"]
    ac = f.get("arithmetic_check")
    cited_docs = [r["source"] for r in row["records"] if r["kind"] == "document" and "Cited in assessment" in r["relationships"]]
    if f.get("status") == "potential_red_flag" and ac and not ac.get("within_tolerance"):
        where = f" in {cited_docs[-1]}" if cited_docs else ""
        out.append(f"Explain and document the difference between the declared {ac['expected_value']:,.0f} and the "
                   f"{ac['observed_value']:,.0f} shown{where} ({c['claim_id']}).")
    if f.get("status") == "unresolved":
        need = f.get("missing_evidence_explanation")
        out.append(f"Provide documents that corroborate {c['claim_id']} ({_short(c['asserted_event'], 90)})"
                   + (f". Currently missing: {_short(need, 260)}" if need else "."))
    for a in row["alerts"]:
        k = a["kind"]
        if k == "unexplained_credit":
            out.append(f"Explain the origin of this credit and provide the remitter's documents: {a['message']}")
        elif k == "client_not_on_title":
            out.append(f"Provide the land-registry record or sale documents proving ownership ({c['claim_id']}).")
        elif k in ("employer_not_yet_incorporated", "employer_inactive_or_anomalous"):
            out.append(f"Explain the employment record given the registry findings ({c['claim_id']}): {a['message']}")
        elif k == "employment_rests_only_on_tier3":
            out.append(f"Provide independent proof of employment: IRD tax assessment or bank payroll credits ({c['claim_id']}).")
        elif k == "third_party_payer":
            out.append(f"Explain the relationship with the payer and the purpose of the payment: {a['message']}")
    return out


def build_management(rep: Dict[str, Any]) -> Dict[str, Any]:
    rows = rep["claims"]
    tone = rep["decision"]["tone"]
    if rep["counts"].get("missing"):
        tone_key = "incomplete"
    elif tone == "query" and not rep["counts"].get("unresolved") and rep["alerts"]:
        tone_key = "alerts"  # every claim supported, but a case alert is open
    else:
        tone_key = tone
    sanctions = any(SANCTION_RE.search(((r["finding"] or {}).get("rationale") or "")) for r in rows) or \
        any(SANCTION_RE.search(a["message"]) for a in rep["alerts"])

    order = {"potential_red_flag": 0, None: 1, "unresolved": 2, "supported": 3}
    ranked = sorted(rows, key=lambda r: (order.get((r["finding"] or {}).get("status"), 1),
                                         not r["alerts"], r["claim"]["claim_id"]))
    points = []
    for r in ranked[:3]:
        f = r["finding"] or {}
        sources = [{"id": x["id"], "name": x["source"]} for x in r["records"] if "Cited in assessment" in x["relationships"]][:3]
        weak = [l["claim_id"] for l in r["linked"] if any(x["relation"] == "depends_on" for x in l["reasons"])
                and l["status"] in ("potential_red_flag", "unresolved")]
        status = STATUS.get(f.get("status"))
        if f.get("status") == "supported" and weak:
            status = "Corroborated, but depends on an open claim"
        points.append({"claim_id": r["claim"]["claim_id"], "topic": TOPIC.get(r["claim"]["source_type"], "Claim"),
                       "status": status, "verdict": f.get("status"), "claim": r["claim"]["asserted_event"],
                       "detail": _short(f.get("rationale") or "No assessment returned."), "sources": sources})

    # what the compliance officer does next (internal), then what to ask the client
    actions: List[str] = []
    red = [r["claim"]["claim_id"] for r in rows if (r["finding"] or {}).get("status") == "potential_red_flag"]
    open_ = [r["claim"]["claim_id"] for r in rows if (r["finding"] or {}).get("status") == "unresolved"]
    if sanctions:
        actions.append("Possible sanctions exposure: do not accept or move the related funds. Refer to the MLRO "
                       "immediately and follow the sanctions-screening procedure.")
    if red:
        actions.append(f"Escalate {', '.join(red)} to the MLRO for enhanced due diligence before the account is opened.")
    requests: List[str] = []
    for r in ranked:
        for q in _client_request(r):
            if q not in requests:
                requests.append(q)
    if requests:
        actions.append("Send the client the document and explanation requests listed below, with a deadline.")
    if open_ and not red:
        actions.append(f"Re-run the verification once the documents for {', '.join(open_)} are received.")
    if red:
        actions.append("If the client's explanation is unsatisfactory or not provided, decline the relationship and "
                       "consider a suspicious transaction report (STR) to the JFIU.")
    if tone_key == "clear":
        actions += ["Proceed with onboarding through the normal approval sign-off; keep the cited evidence on file.",
                    "Set the standard periodic review date for this client's risk rating."]
    if tone_key == "alerts":
        actions.insert(0, "Review each case alert (see the detailed report): get the client's explanation and "
                          "documents for it, and record the outcome before sign-off.")
    if tone_key == "incomplete":
        actions.insert(0, "Some claims have no verdict: check them manually or re-run the verification.")
    for r in rows:
        f = r["finding"] or {}
        if f.get("status") == "supported" and r["next_action"].startswith("Supported on its own documents"):
            actions.append(f"Re-assess {r['claim']['claim_id']} after the claims it depends on are resolved.")

    return {
        "case_id": rep["case_id"], "client_name": rep["client_name"], "client_id": rep["client_id"],
        "date": rep["generated"], "system": rep["system"], "model": rep["model"], "simulated": rep["simulated"],
        "tone": "hold" if tone_key == "incomplete" else "query" if tone_key == "alerts" else tone_key, "recommendation": RECOMMENDATION[tone_key],
        "reason": rep["decision"]["reason"], "sanctions": sanctions,
        "counts": rep["counts"], "points": points, "actions": actions, "client_requests": requests,
    }


def management_markdown(m: Dict[str, Any]) -> str:
    L = [f"# {m['client_name']}: source-of-wealth screening", "",
         f"Onboarding screening · {m['date']} · case {m['case_id']} · System {m['system']} · model {m['model']}"]
    if m["simulated"]:
        L += ["", "_Simulated run: produced without a language model._"]
    L += ["", f"## {m['recommendation']}", "", m["reason"], "", "## Key findings", ""]
    for p in m["points"]:
        L.append(f"- **{p['topic']} · {p['status']} ({p['claim_id']}).** {p['detail']}")
        if p["sources"]:
            L.append("  Sources: " + ", ".join(f"{s['name']} ({s['id']})" for s in p["sources"]) + ".")
    L += ["", "## What to do next", "", *[f"{i}. {a}" for i, a in enumerate(m["actions"], 1)]]
    if m["client_requests"]:
        L += ["", "## Ask the client for", "", *[f"- {q}" for q in m["client_requests"]]]
    L += ["", "_Decision support for the compliance officer. The system never approves or rejects onboarding._"]
    return "\n".join(L) + "\n"
