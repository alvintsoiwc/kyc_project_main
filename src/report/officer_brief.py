"""Officer brief (v2): the clean, one-page summary a compliance officer actually reads.

Built from the detailed report (src/report/final_report.py), so every sentence still traces
back to a claim, a finding and its cited evidence. The difference from that report is what is
left out and how it is worded:

- the system's internal rationale strings ("Scripted rule (no AI): status ...") are translated
  into plain English built from the finding's status and arithmetic check;
- the audit detail (source-log table, arithmetic formulas, run log with tokens/cost/time) is
  dropped;
- the officer's follow-up actions and the client's document requests are pulled to the front,
  as a numbered checklist.

    brief = build_officer_brief(rep)
    markdown = officer_brief_markdown(brief)
"""

from __future__ import annotations

from typing import Any, Dict, List

from src.report.management import build_management

TOPIC = {"employment": "Employment", "property_sale": "Property sale", "property_purchase": "Property purchase",
         "business_sale": "Business sale", "investment_income": "Investments"}
STATUS_LABEL = {"potential_red_flag": "Conflict with documents", "unresolved": "Not yet confirmed",
                "supported": "Confirmed"}


def _money(v: Any, cur: str = "HKD") -> str:
    try:
        return f"{cur} {float(v):,.0f}"
    except (TypeError, ValueError):
        return "—"


def _short(text: str, width: int = 120) -> str:
    t = " ".join(str(text).split())
    return t if len(t) <= width else t[: width - 1].rstrip() + "…"


def _weak_depends(row: Dict[str, Any]) -> List[str]:
    """Claim ids this claim relies on as its source of funds that are still open/conflicting."""
    return [l["claim_id"] for l in row.get("linked", [])
            if any(r["relation"] == "depends_on" for r in l.get("reasons", []))
            and l.get("status") in ("potential_red_flag", "unresolved")]


def _describe(row: Dict[str, Any]) -> tuple[str, str]:
    """Plain-language (label, detail) for one claim, from its status and arithmetic check."""
    c = row["claim"]
    f = row.get("finding") or {}
    st = f.get("status")
    ac = f.get("arithmetic_check")
    cur = c.get("currency") or "HKD"
    if st == "potential_red_flag":
        if ac and not ac.get("within_tolerance"):
            detail = (f"The client declared {_money(ac.get('expected_value'), cur)} but the documents show "
                      f"{_money(ac.get('observed_value'), cur)} — a {round(ac.get('relative_diff_pct') or 0)}% difference.")
        else:
            detail = "The documents contradict what the client declared."
        return STATUS_LABEL["potential_red_flag"], detail
    if st == "unresolved":
        need = f.get("missing_evidence_explanation")
        return STATUS_LABEL["unresolved"], (need or "There is not enough evidence to confirm this.")
    if st == "supported":
        weak = _weak_depends(row)
        if weak:
            return "Confirmed, but depends on an open item", (
                "Confirmed on its own documents, but it relies on " + ", ".join(weak)
                + ", which still needs attention.")
        return STATUS_LABEL["supported"], "Confirmed by the client's documents."
    return "Not checked", "No verdict was produced for this claim."


def _client_requests(row: Dict[str, Any]) -> List[str]:
    """What to ask the client for, in plain language, from the finding and the case alerts."""
    out: List[str] = []
    c = row["claim"]
    f = row.get("finding") or {}
    ac = f.get("arithmetic_check")
    cur = c.get("currency") or "HKD"
    if f.get("status") == "potential_red_flag" and ac and not ac.get("within_tolerance"):
        out.append(f"Explain why the declared {_money(ac.get('expected_value'), cur)} differs from the "
                   f"{_money(ac.get('observed_value'), cur)} shown in the documents, and provide documents "
                   f"that support it ({c['claim_id']}).")
    if f.get("status") == "unresolved":
        need = f.get("missing_evidence_explanation")
        out.append(f"Provide documents that confirm: {_short(c['asserted_event'], 100)}"
                   + (f" ({need})" if need else f" ({c['claim_id']})."))
    for a in row.get("alerts", []):
        k = a["kind"]
        if k == "unexplained_credit":
            out.append(f"Explain the origin of this credit and who sent it: {a['message']}")
        elif k == "client_not_on_title":
            out.append(f"Provide the land-registry record or sale documents proving ownership ({c['claim_id']}).")
        elif k in ("employer_not_yet_incorporated", "employer_inactive_or_anomalous"):
            out.append(f"Explain the employment record given the registry findings: {a['message']}")
        elif k == "employment_rests_only_on_tier3":
            out.append(f"Provide independent proof of employment (IRD tax assessment or bank payroll credits) "
                       f"for {c['claim_id']}.")
        elif k == "third_party_payer":
            out.append(f"Explain the relationship with the payer and the purpose of the payment: {a['message']}")
    return out


def _rank(row: Dict[str, Any]) -> int:
    st = (row.get("finding") or {}).get("status")
    if st == "potential_red_flag":
        return 0
    if st == "unresolved":
        return 1
    if st == "supported" and _weak_depends(row):
        return 2
    if st is None:
        return 3
    return 4


def build_officer_brief(rep: Dict[str, Any]) -> Dict[str, Any]:
    """Turn the detailed report into a clean, plain-language officer brief.

    `rep` is the dict returned by build_report() in final_report.py.
    """
    mgmt = build_management(rep)  # reuse its tone logic, actions and client requests

    rows = sorted(rep["claims"], key=_rank)
    findings: List[Dict[str, Any]] = []
    confirmed: List[Dict[str, str]] = []
    for r in rows:
        c = r["claim"]
        f = r.get("finding") or {}
        label, detail = _describe(r)
        if f.get("status") == "supported" and not _weak_depends(r):
            confirmed.append({"claim_id": c["claim_id"], "topic": TOPIC.get(c["source_type"], "Claim"),
                              "event": _short(c["asserted_event"], 140)})
        else:
            findings.append({"claim_id": c["claim_id"], "topic": TOPIC.get(c["source_type"], "Claim"),
                             "status": f.get("status"), "label": label, "detail": detail})

    # client requests: dedupe, and keep the most serious claims first
    requests: List[str] = []
    for r in rows:
        for q in _client_requests(r):
            if q not in requests:
                requests.append(q)

    alerts = [{"kind": a["kind"].replace("_", " "), "message": a["message"]}
              for a in rep.get("alerts", [])]

    public = [{"record_id": r["record_id"], "kind": r["kind"], "title": r["title"], "date": r.get("date"),
               "source": r.get("source"), "severity": r.get("severity"), "disposition": r.get("disposition"),
               "subject": r.get("subject")} for r in rep.get("public_records", [])]

    # public records turn into follow-up actions, most serious first
    court_enf = [r for r in rep.get("public_records", []) if r.get("kind") in ("court_case", "bankruptcy", "enforcement_action")]
    media = [r for r in rep.get("public_records", []) if r.get("kind") == "news_article" and r.get("severity") in ("high", "medium")]
    actions = list(mgmt["actions"])
    if court_enf:
        actions.insert(0, "Review the client's court and enforcement records and obtain a written explanation before "
                          "sign-off (" + ", ".join(sorted({r["record_id"] for r in court_enf})) + ").")
    if media:
        actions.insert(1 if court_enf else 0, "Assess the adverse-media coverage about the client and record the outcome "
                          "(" + ", ".join(sorted({r["record_id"] for r in media})) + ").")

    return {
        "case_id": rep["case_id"], "client_name": rep["client_name"], "client_id": rep["client_id"],
        "date": rep["generated"], "system": rep["system"], "model": rep["model"], "simulated": rep["simulated"],
        "tone": mgmt["tone"], "conclusion": mgmt["recommendation"], "reason": mgmt["reason"],
        "sanctions": mgmt["sanctions"], "counts": rep["counts"],
        "findings": findings, "confirmed": confirmed,
        "actions": actions, "client_requests": requests, "alerts": alerts, "public_records": public,
    }


def officer_brief_markdown(b: Dict[str, Any]) -> str:
    """Render the brief as clean, print-friendly Markdown (no emoji, no tables)."""
    L: List[str] = [f"# Source-of-Wealth Screening — {b['client_name']}", ""]
    meta = f"Case {b['case_id']} · screened {b['date']}"
    if b.get("system"):
        meta += f" · System {b['system']}"
    L += [meta, ""]
    if b["simulated"]:
        L += ["_Simulated run: produced without a language model._", ""]

    L += [f"## {b['conclusion']}", "", b["reason"], ""]
    c = b["counts"]
    L += [f"**Verdicts:** {c.get('supported', 0)} confirmed · {c.get('unresolved', 0)} to confirm · "
          f"{c.get('potential_red_flag', 0)} conflict(s)"
          + (f" · {c.get('missing', 0)} not checked" if c.get("missing") else "") + ".", ""]

    if b.get("sanctions"):
        L += ["> Possible sanctions exposure: a finding or alert mentions a sanctions list. Do not accept or move "
              "the related funds until the MLRO has reviewed it.", ""]

    L += ["## What needs attention", ""]
    if b["findings"]:
        for i, f in enumerate(b["findings"], 1):
            L.append(f"{i}. **{f['topic']} — {f['label']}.** {f['detail']}")
        L.append("")
    else:
        L += ["_Nothing needs attention._", ""]
    if b["confirmed"]:
        topics = list(dict.fromkeys(x["topic"] for x in b["confirmed"]))
        L += ["**Also confirmed:** " + "; ".join(topics) + ".", ""]

    if b.get("public_records"):
        L += ["## Public profile", ""]
        for r in b["public_records"]:
            L.append(f"- **{r['kind'].replace('_', ' ')}** ({r.get('severity') or '?'}) · {r.get('source') or 'public record'} "
                     f"· {r.get('date') or 'date unknown'} — {r['title']}"
                     + (f" ({r.get('subject')})" if r.get("subject") else ""))
            if r.get("disposition"):
                L.append(f"  Disposition: {r['disposition']}")
        L.append("")

    L += ["## What to do next", ""]
    if b["actions"]:
        L += [f"{i}. {a}" for i, a in enumerate(b["actions"], 1)]
        L.append("")
    else:
        L += ["_No further action needed._", ""]

    if b["client_requests"]:
        L += ["## Ask the client for", ""]
        L += [f"- {q}" for q in b["client_requests"]]
        L.append("")

    if b["alerts"]:
        L += ["## Case alerts", ""]
        L += [f"- **{a['kind']}:** {a['message']}" for a in b["alerts"]]
        L.append("")

    L += ["---", "", "_Decision support for the compliance officer. The system never approves or rejects onboarding._"]
    return "\n".join(L) + "\n"
