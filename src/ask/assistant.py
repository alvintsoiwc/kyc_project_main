"""Ask: a case assistant for digging into a specific claim (MedScout's "Ask" tab, for KYC onboarding).

One answer ("a turn"):
  1. Build the prompt: role and rules, the case (client, declaration, claims), the chosen run's findings
     and, if a claim is in focus, its full finding (evidence, arithmetic, linked claims, next action).
  2. Ask the model. It either calls tools (the same gateway as the System D agent: document search,
     read document, knowledge graph, registries, consistency checks, policy search) or answers.
  3. Repeat until it answers (bounded rounds and tool calls).
  4. Check every id the answer cites: it must exist in this case AND have been shown to the model
     (in the prompt context or a tool result). Unverified citations are flagged, never hidden.

Offline mode (no model) answers by retrieval only: the passages, registry records and findings that
best match the question, so the tab still works without an API key.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Dict, List, Optional

from src.agent.tools import SPEC_BY_NAME, Observation, ToolGateway, catalog_text
from src.agent.workflow import ProtocolError, extract_json

ASK_TOOLS = ["search_documents", "read_document", "graph_lookup", "graph_path", "trace_funds", "lookup_company",
             "lookup_property", "check_consistency", "calc_wealth_timeline", "search_policy"]
MAX_ROUNDS = 4
MAX_CALLS_PER_ROUND = 3
ID_RE = re.compile(r"\b(DOC\d+_S\d+|DOC\d+_[A-Z0-9_]+|MOCK_(?:COMPANY|LAND)_REGISTRY:[A-Z0-9\-]+|POL-[A-Z0-9\-]+|CHK-\d+)\b")
LABEL = {"supported": "supported", "unresolved": "unresolved", "potential_red_flag": "potential red flag"}

SYSTEM = """You are the case assistant in a Hong Kong source-of-wealth (SoW) onboarding review. A compliance officer
asks you questions about one client case. You help them dig into the evidence; you never approve or reject onboarding.

RULES
1. Look things up with tools before stating a fact that is not already in the CASE CONTEXT below.
2. Cite evidence inline with its id in square brackets, e.g. [DOC2_S2] or [MOCK_COMPANY_REGISTRY:CR-1892041].
   Cite only ids that appear in the CASE CONTEXT or in a tool result. Never invent an id.
3. Numbers must come from the documents, registries or tools. For any comparison of two amounts, call
   check_consistency and quote its check id (e.g. CHK-1) instead of doing the arithmetic yourself.
4. If the evidence does not answer the question, say so plainly and name the document that would.
5. Be concise: a direct answer first, then the supporting evidence, then (if useful) what to check next.
   Use short paragraphs or bullet points. Plain Markdown, no tables.

TOOLS
{catalog}

OUTPUT: exactly one JSON object and nothing else. Either
{{"action":"tool_calls","calls":[{{"tool":"<name>","arguments":{{...}}}}]}}   (at most {max_calls} calls)
or
{{"action":"answer","answer":"<your answer in Markdown with [ID] citations>","cited":["<ids you cited>"]}}

CASE CONTEXT
{context}"""


def _registry_and_policy_ids() -> set:
    from src.registries import all_registry_ids
    return all_registry_ids()


def _fmt_amount(c: Dict[str, Any]) -> str:
    return f" ({c.get('currency') or 'HKD'} {c['amount']:,.0f})" if c.get("amount") is not None else ""


def case_context(packet, claims: List[Dict[str, Any]], report: Optional[Dict[str, Any]], focus: Optional[str]) -> (str, set):
    """Prompt context, plus the set of ids shown in it (which the answer may cite)."""
    shown: set = set()
    L = [f"Client: {packet.client_name_masked} ({packet.client_id}), case {packet.case_id}.",
         f"Declaration: {packet.declaration_narrative}", "",
         "Documents: " + "; ".join(f"{d.evidence_id} = {d.title}" for d in packet.documents), ""]
    shown |= {d.evidence_id for d in packet.documents}
    rows = {r["claim"]["claim_id"]: r for r in (report or {}).get("claims", [])}
    L.append("Claims" + (f" and the verdicts from the reviewed run (System {report['system']}, {report['model']}):" if report else
                         " (no verification run selected, so there are no verdicts yet):"))
    for c in claims:
        r = rows.get(c["claim_id"])
        st = (r or {}).get("finding") or {}
        L.append(f"- {c['claim_id']} [{c['source_type']}] {c['asserted_event']}{_fmt_amount(c)}"
                 + (f" -> {LABEL.get(st.get('status'), 'no verdict')}" if report else ""))
    if report:
        L += ["", f"Run conclusion: {report['decision']['title']}. {report['decision']['reason']}"]
        if report.get("alerts"):
            L.append("Case alerts: " + " | ".join(f"[{a['kind']}] {a['message']}" for a in report["alerts"]))
    if focus and focus in rows:
        r = rows[focus]
        f = r.get("finding") or {}
        L += ["", f"CLAIM IN FOCUS: {focus}", f"Declared: {r['claim']['asserted_event']}{_fmt_amount(r['claim'])}, "
                                                f"period {r['claim'].get('time_period')}",
              f"Verdict: {LABEL.get(f.get('status'), 'no verdict')}. Rationale: {f.get('rationale') or '-'}"]
        for x in r["records"]:
            L.append(f"  evidence [{x['id']}] {x['source']}{(' / ' + x['location']) if x.get('location') else ''}: "
                     f"{' '.join(str(x.get('text', '')).split())[:500]} ({', '.join(x['relationships'])})")
            shown.add(x["id"])
        ac = f.get("arithmetic_check")
        if ac:
            L.append(f"  arithmetic: declared {ac['expected_value']:,.2f} vs evidenced {ac['observed_value']:,.2f}, "
                     f"{ac['relative_diff_pct']}% difference ({'within' if ac['within_tolerance'] else 'outside'} 5%)")
        if f.get("missing_evidence_explanation"):
            L.append(f"  missing evidence: {f['missing_evidence_explanation']}")
        for l in r["linked"]:
            L.append(f"  linked claim {l['claim_id']} ({LABEL.get(l['status'], 'no verdict')}): "
                     + "; ".join(x["text"] for x in l["reasons"]))
        for a in r["alerts"]:
            L.append(f"  alert [{a['kind']}] {a['message']}")
        L.append(f"  next action: {r['next_action']}")
    elif focus:
        c = next((c for c in claims if c["claim_id"] == focus), None)
        if c:
            L += ["", f"CLAIM IN FOCUS: {focus}: {c['asserted_event']}{_fmt_amount(c)} (not yet verified in a run)"]
    return "\n".join(L), shown


class CaseAssistant:
    def __init__(self, model_key: Optional[str] = None, offline: bool = False,
                 log: Callable[[str], None] = lambda m: None) -> None:
        self.offline = offline or not model_key
        self.log = log
        self.client = None
        self.model_id = "offline retrieval (no AI)"
        if not self.offline:
            from src.harness.llm_client import OpenAICompatibleClient
            from src.llm_config import get_model_config
            cfg = get_model_config(model_key)
            self.client = OpenAICompatibleClient(cfg)
            self.model_id = cfg.model_id

    # ------------------------------------------------------------------ public
    def answer(self, gw: ToolGateway, packet, claims: List[Dict[str, Any]], report: Optional[Dict[str, Any]],
               question: str, history: List[Dict[str, str]], focus: Optional[str] = None) -> Dict[str, Any]:
        t0 = time.perf_counter()
        context, shown = case_context(packet, claims, report, focus)
        if self.offline:
            out = self._offline(gw, packet, claims, report, question, focus)
        else:
            out = self._live(gw, context, question, history)
        observed = set(shown)
        for s in out["steps"]:
            observed |= set(s.get("evidence_ids") or [])
            if s.get("check_id"):
                observed.add(s["check_id"])
        out["citations"] = self._check_citations(gw, out["answer"], out.pop("cited", []), observed, report)
        out.update({"model": self.model_id, "mode": "offline" if self.offline else "live",
                    "seconds": round(time.perf_counter() - t0, 1)})
        return out

    # ------------------------------------------------------------------ live (model + tools)
    def _live(self, gw: ToolGateway, context: str, question: str, history: List[Dict[str, str]]) -> Dict[str, Any]:
        system = SYSTEM.format(catalog=catalog_text(ASK_TOOLS), max_calls=MAX_CALLS_PER_ROUND, context=context)
        messages = [{"role": "system", "content": system}]
        for h in history[-8:]:
            if h.get("role") in ("user", "assistant") and h.get("content"):
                messages.append({"role": h["role"], "content": str(h["content"])[:4000]})
        messages.append({"role": "user", "content": question})
        steps: List[Dict[str, Any]] = []
        tokens, repaired = 0, False
        for rnd in range(MAX_ROUNDS + 1):
            if rnd == MAX_ROUNDS:
                messages.append({"role": "user", "content": "Tool budget used up. Answer now with the evidence you have, "
                                                            "as {\"action\":\"answer\",...}."})
            text, m = self.client.chat_messages(messages, num_ctx=16384)
            tokens += m.total_tokens
            try:
                d = extract_json(text)
            except ProtocolError as exc:
                if not repaired:
                    repaired = True
                    messages += [{"role": "assistant", "content": text[:2000]},
                                 {"role": "user", "content": f"Your reply was not valid ({exc}). Reply with exactly one JSON object."}]
                    continue
                return {"answer": re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip() or "(no answer)",
                        "cited": [], "steps": steps, "tokens": tokens, "note": "The model did not follow the JSON format."}
            action = str(d.get("action", "")).lower()
            calls = d.get("calls") or ([{"tool": d["tool"], "arguments": d.get("arguments", {})}] if d.get("tool") else [])
            if action == "answer" or (action != "tool_calls" and d.get("answer")) or rnd == MAX_ROUNDS or not calls:
                ans = d.get("answer") or d.get("rationale") or text
                cited = d.get("cited") or []
                return {"answer": str(ans).strip(), "cited": [str(x) for x in (cited if isinstance(cited, list) else [cited])],
                        "steps": steps, "tokens": tokens}
            results = []
            for c in calls[:MAX_CALLS_PER_ROUND]:
                tool = c.get("tool") if isinstance(c, dict) else None
                if tool not in ASK_TOOLS:
                    results.append(f"[error] unknown tool {tool!r}; allowed: {ASK_TOOLS}")
                    continue
                obs: Observation = gw.run(tool, c.get("arguments") or {}, task_id="ask")
                steps.append({"tool": tool, "arguments": obs.arguments, "summary": obs.summary, "ok": obs.ok,
                              "evidence_ids": obs.evidence_ids, "check_id": obs.check_id})
                results.append(obs.for_model(limit=2200))
            messages += [{"role": "assistant", "content": json.dumps(d, ensure_ascii=False)[:3000]},
                         {"role": "user", "content": "TOOL RESULTS\n" + "\n\n".join(results)}]
        return {"answer": "(no answer)", "cited": [], "steps": steps, "tokens": tokens}

    # ------------------------------------------------------------------ offline (retrieval only)
    def _offline(self, gw: ToolGateway, packet, claims, report, question: str, focus: Optional[str]) -> Dict[str, Any]:
        steps: List[Dict[str, Any]] = []
        rows = {r["claim"]["claim_id"]: r for r in (report or {}).get("claims", [])}
        mentioned = [c["claim_id"] for c in claims if c["claim_id"] in question or c["claim_id"].split("_")[-1] in question.split()]
        focus = focus or (mentioned[0] if mentioned else None)
        fclaim = next((c for c in claims if c["claim_id"] == focus), None)
        query = question + (" " + fclaim["asserted_event"] if fclaim else "")
        L = ["_Offline mode: no language model was used. These are the records that best match your question; "
             "choose DeepSeek or local Qwen for a written answer._", ""]
        if focus and focus in rows:
            r = rows[focus]
            f = r.get("finding") or {}
            L += [f"**{focus}** was assessed as **{LABEL.get(f.get('status'), 'no verdict')}** in the selected run.",
                  "", f"> {f.get('rationale') or 'No rationale returned.'}", ""]
            cited = [x["id"] for x in r["records"] if "Cited in assessment" in x["relationships"]]
            if cited:
                L.append("Evidence behind that verdict: " + ", ".join(f"[{x}]" for x in cited) + ".")
            if r["linked"]:
                L.append("Linked claims: " + "; ".join(f"{l['claim_id']} ({LABEL.get(l['status'], 'no verdict')}): "
                                                       + ", ".join(x["text"] for x in l["reasons"]) for l in r["linked"]) + ".")
            L += [f"Next action: {r['next_action']}", ""]
        obs = gw.run("search_documents", {"query": query, "k": 4}, task_id="ask")
        steps.append({"tool": "search_documents", "arguments": {"query": query[:200]}, "summary": obs.summary, "ok": obs.ok,
                      "evidence_ids": obs.evidence_ids})
        hits = (obs.output or {}).get("hits", []) if obs.ok else []
        if hits:
            L.append("**Most relevant passages:**")
            for h in hits:
                L.append(f"- [{h['span_id']}] {h['document']} ({h['section']}): {' '.join(h['text'].split())[:300]}")
            L.append("")
        g = gw.run("graph_lookup", {"entity": question[:120]}, task_id="ask")
        if g.ok and g.evidence_ids:
            steps.append({"tool": "graph_lookup", "arguments": {"entity": question[:120]}, "summary": g.summary, "ok": True,
                          "evidence_ids": g.evidence_ids})
            L.append(f"**Knowledge graph:** {g.summary}. Records: " + ", ".join(f"[{x}]" for x in g.evidence_ids[:5]) + ".")
            L.append("")
        p = gw.run("search_policy", {"query": query}, task_id="ask")
        if p.ok and p.output.get("results"):
            pol = p.output["results"][0]
            steps.append({"tool": "search_policy", "arguments": {"query": query[:200]}, "summary": p.summary, "ok": True,
                          "evidence_ids": p.evidence_ids})
            L.append(f"**Relevant policy:** [{pol['policy_id']}] {pol['title']}.")
        return {"answer": "\n".join(L).strip(), "cited": [], "steps": steps, "tokens": 0}

    # ------------------------------------------------------------------ citation check
    @staticmethod
    def _check_citations(gw: ToolGateway, answer: str, cited: List[str], observed: set,
                         report: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        ids = list(dict.fromkeys([*ID_RE.findall(answer or ""), *[c for c in cited if ID_RE.fullmatch(c)]]))
        known = _registry_and_policy_ids()
        out = []
        for x in ids:
            exists = x in gw.span_ids or x in gw.doc_ids or x in gw.checks or x in known
            out.append({"id": x, "exists": exists, "observed": x in observed,
                        "verified": exists and x in observed})
        return out
