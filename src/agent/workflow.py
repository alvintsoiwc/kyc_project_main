"""System D: agentic SoW verification workflow (RAG + knowledge graph + bounded ReAct loop).

    intake -> index (RAG + knowledge graph) -> plan -> investigate (one bounded loop per claim)
           -> verify (inside each loop: grounding gate, one revision, else downgrade)
           -> reconcile (case-level graph alerts) -> brief

Which decisions are the model's and which are Python's:
  model : the research plan, which tool to call with which arguments and in what order,
          when to stop, the verdict, which evidence to cite and the rationale
  python: indexing and the graph, the tool allowlist and argument checks, budgets, every
          number (calculator / check_consistency), provenance of evidence ids, the
          grounding gate, coverage of every claim, case-level alerts, the memo

Unlike Systems B and C (which run a fixed tool sequence before a single model call), the
model here decides what to look up, reads the observation, and decides again.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from src.agent.graph import CaseGraph
from src.agent.rag import build_case_index
from src.agent.tools import SPEC_BY_NAME, Observation, ToolGateway, catalog_text
from src.harness.llm_client import LLMCallMetrics, OpenAICompatibleClient
from src.llm_config import ModelEndpointConfig, get_model_config
from src.schemas import (ArithmeticCheckResult, AtomicClaim, CaseState, ClaimFinding, ClientPacket, ToolCallLog,
                         VerificationStatus)
from src.systems.playbooks import PLAYBOOKS
from src.tools import VerificationToolbox

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
STATUSES = ("supported", "unresolved", "potential_red_flag")


ABLATION_TOOLS = {"rag": ("search_documents", "search_policy"), "graph": ("graph_lookup", "graph_path", "trace_funds"),
                  "playbooks": ("read_playbook",)}


@dataclass
class Limits:
    max_steps: int = 6              # model decisions per claim
    max_tool_calls: int = 10        # tool executions per claim
    max_calls_per_step: int = 3
    max_format_repairs: int = 1
    max_revisions: int = 1          # bounded re-try after the grounding gate rejects a verdict
    history_chars: int = 12000      # older observations are compressed beyond this


SYSTEM_PROMPT = """You are a source-of-wealth (SoW) verification agent for Hong Kong bank client onboarding.
You verify ONE claim at a time: call tools to gather evidence, read what they return, then give a verdict.
You never approve or reject a client; a compliance officer decides.

VERDICTS
- supported: a cited document span or registry record confirms the claim, and any amount agrees within +/-5% (via check_consistency).
- unresolved: the evidence needed is missing, incomplete, or still pending (for example, a bonus whose IRD filing/amendment is outstanding and not yet credited on the bank statement). Name the exact missing document(s) in missing_evidence_explanation.
- potential_red_flag: an authoritative document or registry record ACTIVELY CONFLICTS with the claim, e.g. a reported salary or verified savings/wealth figure differs by more than 5%, the company did not exist at that time, the client is not on the land-registry title, or purchase equity is bridged by an unexplained third-party deposit.

RULES
1. Cite only span ids, document evidence ids and registry ids (MOCK_...) that a tool returned in THIS task.
2. Numbers come from tools, not from you. If the claim states an amount and an authoritative document or calc_wealth_timeline provides a corresponding verified figure, call check_consistency(claimed_value=<claim amount>, evidence_value=<verified figure>) and put its check id in "check_id". Do NOT pass evidence_value=0 when a document or bonus filing is simply missing or pending (that is unresolved, not a 100% mismatch). Always pass claimed_value = the claim's stated amount and evidence_value = the independent verified figure (for equity funding claims, use total_verified_liquid_wealth_hkd from calc_wealth_timeline, NOT the CHATS debit or completion equity paid). A claim with an amount can only be supported with a passing check.
3. Prefer independent sources: IRD tax assessment and bank records over payslips; registries over letters written by the employer.
4. If the claim asks whether corroborating documents exist (or asserts a bonus/income whose filing is pending with no receipt in the packet), it is unresolved.
5. At most {max_calls} tool calls per step. Do not repeat a call you already made.
6. Scope your verdict strictly to THIS claim's specific assertion. You are given 'other_claims_in_case' for context: do NOT flag this claim for a conflict that belongs to a different claim (e.g., do not flag a property purchase price/mortgage claim for an equity funding gap when equity funding is a separate claim, and do not flag an employer-existence claim for a salary-amount discrepancy).

TOOLS
{catalog}

OUTPUT: exactly one JSON object and nothing else. Either
{{"action":"tool_calls","thought":"<why these calls>","calls":[{{"tool":"<name>","arguments":{{...}}}}]}}
or
{{"action":"finish","thought":"<reasoning>","status":"supported|unresolved|potential_red_flag","cited_span_ids":["..."],"cited_evidence_ids":["..."],"check_id":"CHK-n or null","missing_evidence_explanation":"<text or null>","rationale":"<2-3 sentences for the compliance officer>"}}"""

PLAN_PROMPT = """You plan a source-of-wealth verification. For each claim, choose the playbook (employment, property_sale
or property_purchase), the first 1-3 checks to run, and what conflict to watch for. Return one JSON object:
{"plan":[{"claim_id":"...","playbook":"...","first_steps":["..."],"watch_for":"..."}]}"""


# ----------------------------------------------------------------------------- protocol
class ProtocolError(ValueError):
    pass


def extract_json(text: str) -> Dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end < start:
        raise ProtocolError("no JSON object in the reply")
    try:
        obj = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"invalid JSON: {exc}")
    if not isinstance(obj, dict):
        raise ProtocolError("reply must be a JSON object")
    return obj


def parse_decision(text: str, max_calls: int) -> Dict[str, Any]:
    d = extract_json(text)
    action = str(d.get("action", "")).strip().lower()
    if action not in ("tool_calls", "finish"):
        # tolerate a bare verdict or a bare call list
        if "status" in d:
            action = "finish"
        elif "calls" in d or "tool" in d:
            action = "tool_calls"
        else:
            raise ProtocolError("'action' must be 'tool_calls' or 'finish'")
    d["action"] = action
    if action == "tool_calls":
        calls = d.get("calls")
        if calls is None and "tool" in d:
            calls = [{"tool": d["tool"], "arguments": d.get("arguments", {})}]
        if not isinstance(calls, list) or not calls:
            raise ProtocolError("'calls' must be a non-empty list of {tool, arguments}")
        clean = []
        for c in calls[:max_calls]:
            if not isinstance(c, dict) or c.get("tool") not in SPEC_BY_NAME:
                raise ProtocolError(f"unknown tool in {c!r}; allowed: {sorted(SPEC_BY_NAME)}")
            clean.append({"tool": c["tool"], "arguments": c.get("arguments") or {}})
        d["calls"] = clean
    else:
        st = str(d.get("status", "")).strip().lower()
        if st not in STATUSES:
            raise ProtocolError(f"'status' must be one of {STATUSES}")
        d["status"] = st
        for k in ("cited_span_ids", "cited_evidence_ids"):
            v = d.get(k) or []
            d[k] = [str(x) for x in (v if isinstance(v, list) else [v])]
        chk = d.get("check_id")
        d["check_id"] = str(chk).strip() if chk not in (None, "", "null", "None") else None
    return d


# ----------------------------------------------------------------------------- verifier (grounding gate)
def verify_finish(d: Dict[str, Any], claim: AtomicClaim, observed: set, task_checks: set,
                  gw: ToolGateway) -> List[str]:
    p: List[str] = []
    cited = d["cited_span_ids"] + d["cited_evidence_ids"]
    for x in cited:
        if x not in gw.span_ids and x not in gw.doc_ids and not x.startswith("MOCK_"):
            p.append(f"'{x}' is not a span, document or registry id in this case")
        elif x not in observed:
            p.append(f"'{x}' was not returned by any tool in this task; look it up before citing it")
    misplaced = [x for x in d["cited_evidence_ids"] if x in gw.span_ids]
    d["cited_span_ids"] += [x for x in misplaced if x not in d["cited_span_ids"]]
    chk = d.get("check_id")
    if chk and chk not in task_checks:
        p.append(f"check id '{chk}' does not exist in this task; call check_consistency first")
    st = d["status"]
    if st == "supported":
        if not cited:
            p.append("a supported verdict needs at least one cited span or registry record")
        if claim.amount is not None and not chk:
            p.append(f"the claim states HKD {claim.amount:,.0f}; call check_consistency and quote its check id")
        if chk in task_checks and not gw.checks[chk]["within_tolerance"]:
            p.append(f"{chk} is outside the 5% tolerance, so the claim cannot be supported")
    elif st == "unresolved":
        if not (d.get("missing_evidence_explanation") or "").strip() or len(str(d.get("missing_evidence_explanation"))) < 5:
            p.append("an unresolved verdict must name the missing document(s) in missing_evidence_explanation")
    elif st == "potential_red_flag":
        if not cited:
            p.append("a red flag must cite the conflicting span or registry record")
        ev_l = claim.asserted_event.lower()
        is_equity_claim = claim.source_type.value == "property_purchase" and ("equity" in ev_l or "down payment" in ev_l)
        if is_equity_claim and claim.amount is not None:
            if not chk:
                p.append(
                    f"equity funding red flag requires calling check_consistency(claimed_value={claim.amount}, "
                    "evidence_value=<total_verified_liquid_wealth_hkd from calc_wealth_timeline>) and quoting its check_id"
                )
            elif chk in task_checks and gw.checks[chk]["within_tolerance"]:
                p.append(
                    f"{chk} passed within 5% tolerance; for an equity funding gap red flag, pass "
                    "evidence_value=total_verified_liquid_wealth_hkd from calc_wealth_timeline (NOT the CHATS debit or completion equity paid)"
                )
    if chk in task_checks and claim.amount is not None:
        rec = gw.checks[chk]
        denom = max(abs(claim.amount), 1.0)
        if abs(rec["claimed_value"] - claim.amount) / denom > 0.05 and abs(rec["evidence_value"] - claim.amount) / denom <= 0.05:
            p.append(
                f"{chk} swapped claimed_value and evidence_value; re-run check_consistency with "
                f"claimed_value={claim.amount} and evidence_value={rec['claimed_value']}"
            )
    return p


# ----------------------------------------------------------------------------- policies
class LLMPolicy:
    """The real agent: a chat model deciding each step."""
    scripted = False

    def __init__(self, config: ModelEndpointConfig) -> None:
        self.config = config
        self.client = OpenAICompatibleClient(config)

    def __call__(self, messages: List[Dict[str, str]], purpose: str, ctx: Dict[str, Any]) -> Tuple[str, LLMCallMetrics]:
        return self.client.chat_messages(messages, num_ctx=16384)


class ScriptedPolicy:
    """No AI. A fixed heuristic that drives the same loop, so the workflow can be tested offline.

    It sees only the claim text and the tool observations (never the answer key). Its verdicts
    are a naive baseline, not a result of the agent.
    """
    scripted = True

    def __call__(self, messages, purpose: str, ctx: Dict[str, Any]) -> Tuple[str, LLMCallMetrics]:
        if purpose == "plan":
            plan = [{"claim_id": c.claim_id, "playbook": c.source_type.value,
                     "first_steps": ["search_documents", "registry lookup"], "watch_for": "amount mismatch"}
                    for c in ctx["claims"]]
            return json.dumps({"plan": plan}), LLMCallMetrics()
        claim: AtomicClaim = ctx["claim"]
        obs: List[Observation] = ctx["observations"]
        step = ctx["step"]
        client = ctx["client_id"]
        if ctx.get("revision_problems"):
            return json.dumps(self._finish(claim, obs, force_unresolved=True)), LLMCallMetrics()
        if step == 0:
            calls = [{"tool": "search_documents", "arguments": {"query": claim.asserted_event}}]
            if claim.source_type.value == "employment":
                ent = next((e for e in claim.persons_entities if e != ctx["client_name"]), None)
                if ent:
                    yr = claim.time_period[:4]
                    calls.append({"tool": "lookup_company", "arguments": {"company_name": ent, **(
                        {"claimed_employment_start_year": int(yr)} if yr.isdigit() else {})}})
            else:
                calls.append({"tool": "lookup_property", "arguments": {"address_query": claim.asserted_event,
                                                                       "expected_owner_or_vendor": client}})
            calls.append({"tool": "trace_funds", "arguments": {}})
            return json.dumps({"action": "tool_calls", "thought": "scripted: search + registry + funds", "calls": calls}), LLMCallMetrics()
        if step == 1 and claim.amount is not None and "corroborat" not in claim.asserted_event.lower():
            val = _closest_amount(claim.amount, obs)
            if val is not None:
                return json.dumps({"action": "tool_calls", "thought": "scripted: compare closest amount",
                                   "calls": [{"tool": "check_consistency", "arguments": {
                                       "check_name": f"{claim.claim_id} claimed vs document", "claimed_value": claim.amount,
                                       "evidence_value": val}}]}), LLMCallMetrics()
        return json.dumps(self._finish(claim, obs)), LLMCallMetrics()

    @staticmethod
    def _finish(claim: AtomicClaim, obs: List[Observation], force_unresolved: bool = False) -> Dict[str, Any]:
        spans = [h["span_id"] for o in obs if o.tool == "search_documents" and o.ok for h in o.output["hits"][:2]]
        reg = [i for o in obs if o.tool in ("lookup_company", "lookup_property") for i in o.evidence_ids]
        conflict = any(r.get("timeline_conflict") or r.get("owner_or_vendor_verified") is False
                       for o in obs if o.tool in ("lookup_company", "lookup_property") and o.ok for r in o.output["records"])
        chk = next((o for o in reversed(obs) if o.check_id), None)
        if force_unresolved or "corroborat" in claim.asserted_event.lower() or not (spans or reg):
            status = "unresolved"
        elif conflict or (chk and not chk.output["within_tolerance"]):
            status = "potential_red_flag"
        elif chk or claim.amount is None:
            status = "supported"
        else:
            status = "unresolved"
        return {"action": "finish", "thought": "scripted rule", "status": status, "cited_span_ids": spans,
                "cited_evidence_ids": reg if conflict else [], "check_id": chk.check_id if chk else None,
                "missing_evidence_explanation": "Independent corroborating documents for this claim were not found "
                                                "in the packet." if status == "unresolved" else None,
                "rationale": f"Scripted rule (no AI): status '{status}' from search hits, registry flags and the closest amount."}


def _closest_amount(target: float, obs: List[Observation]) -> Optional[float]:
    vals = []
    for o in obs:
        if o.tool == "search_documents" and o.ok:
            for h in o.output["hits"][:3]:
                vals += [float(m.replace(",", "")) for m in re.findall(r"HKD\s*([\d,]+(?:\.\d+)?)", h["text"])]
    vals = [v for v in vals if v > 0]
    return min(vals, key=lambda v: abs(v - target) / max(target, 1)) if vals else None


# ----------------------------------------------------------------------------- the workflow
@dataclass
class TaskTrace:
    claim_id: str
    steps: List[Dict[str, Any]] = field(default_factory=list)
    stop_reason: str = ""
    revisions: int = 0
    format_repairs: int = 0
    verify_problems: List[str] = field(default_factory=list)
    downgraded: bool = False
    tool_calls: int = 0


class AgentRunner:
    def __init__(self, model_key: Optional[str] = None, scripted: bool = False,
                 log: Callable[[str], None] = print, should_stop: Callable[[], bool] = lambda: False,
                 limits: Optional[Limits] = None, ablate: Iterable[str] = (),
                 review: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
                 log_wait_seconds: Callable[[], float] = lambda: 0.0, claims_origin: str = "saved",
                 review_extra: bool = False) -> None:
        # Ablations switch one component off entirely (for measuring what it contributes):
        #   rag -> no search_documents / search_policy   graph -> no graph tools, no graph alerts
        #   gate -> no grounding gate                    playbooks -> no playbook text, no read_playbook
        self.ablate = set(ablate)
        unknown = self.ablate - set(ABLATION_TOOLS) - {"gate"}
        if unknown:
            raise ValueError(f"unknown ablation(s) {sorted(unknown)}; choose from rag, graph, gate, playbooks")
        self.variant = "D" + "".join(f"_no_{a}" for a in sorted(self.ablate))
        self.allowed_tools = [n for n in SPEC_BY_NAME if not any(n in ABLATION_TOOLS.get(a, ()) for a in self.ablate)]
        self.scripted = scripted
        self.config = None if scripted else get_model_config(model_key)
        self.policy = ScriptedPolicy() if scripted else LLMPolicy(self.config)
        self.model_id = "scripted-policy (no AI)" if scripted else self.config.model_id
        self.log, self.should_stop = log, should_stop
        self.review = review
        self.log_wait_seconds = log_wait_seconds
        self.claims_origin = claims_origin
        self.review_extra = review_extra
        self.L = limits or Limits()
        reg = ROOT_DIR / "data"
        self.companies = json.loads((reg / "registries/mock_company_registry.json").read_text(encoding="utf-8"))["companies"]
        self.properties = json.loads((reg / "registries/mock_land_registry.json").read_text(encoding="utf-8"))["properties"]
        self.policies = json.loads((reg / "policy/aml_sow_policy_corpus.json").read_text(encoding="utf-8"))["policies"]

    # ------------------------------------------------------------------ model call with accounting
    def _call(self, messages, purpose, ctx, state: CaseState, trace_calls: List[Dict[str, Any]]) -> str:
        text, m = self.policy(messages, purpose, ctx)
        state.total_tokens += m.total_tokens
        state.estimated_cost_usd += m.estimated_cost_usd
        trace_calls.append({"purpose": purpose, "claim_id": ctx.get("claim").claim_id if ctx.get("claim") else None,
                            "tokens": m.total_tokens, "latency_s": m.latency_seconds})
        return text

    # ------------------------------------------------------------------ run
    def run_case(self, packet: ClientPacket, claims: List[AtomicClaim], save: bool = True) -> CaseState:
        t_start = time.perf_counter()
        review_seconds = 0.0
        state = CaseState(case_id=packet.case_id, system_variant=self.variant, model_id=self.model_id, extracted_claims=claims)
        llm_calls: List[Dict[str, Any]] = []
        self.log(f"[Intake] {packet.case_id}: {len(packet.documents)} documents, {len(claims)} claims")
        claim_selection = {c.claim_id for c in claims}
        if self.review:
            source = "Extracted from declaration" if self.claims_origin == "extracted" else ("Saved client statement" if packet.split == "officer" else "Supplied sample statement")
            for claim in claims:
                if self.should_stop():
                    raise InterruptedError("Stopped during statement review")
                self.log(f"[Statement {claim.claim_id}] {source}: {claim.asserted_event}")
            review_start = time.perf_counter()
            proceed = self.review("claims", {"case_id": packet.case_id, "split": packet.split, "origin": self.claims_origin,
                "claims": [{"claim_id": c.claim_id, "source_type": c.source_type.value,
                            "asserted_event": c.asserted_event, "period": c.time_period,
                            "amount": c.amount} for c in claims]})
            review_seconds += time.perf_counter() - review_start
            if not proceed:
                raise InterruptedError("Stopped during statement review")
            if isinstance(proceed, dict):
                claim_selection = set(proceed.get("approved_ids", []))

        # index: RAG + knowledge graph
        from src.registries import load_registries
        companies, properties, policies = load_registries(packet.split)  # test cases bring their own records
        rag = build_case_index(packet, policies)
        selected_claims = [c for c in claims if c.claim_id in claim_selection]
        graph = CaseGraph.build(packet, companies, properties, selected_claims)
        gs = graph.stats()
        self.log(f"[Index] RAG: {len(rag.passages)} passages · Knowledge graph: {gs['nodes']} nodes, {gs['edges']} edges")
        gw = ToolGateway(packet, VerificationToolbox(packet), rag, graph, log=self.log)

        doc_index = [{"evidence_id": d.evidence_id, "doc_type": d.doc_type.value, "title": d.title,
                      "issue_date": d.issue_date} for d in packet.documents]
        system = SYSTEM_PROMPT.format(max_calls=self.L.max_calls_per_step, catalog=catalog_text(self.allowed_tools))

        # plan (model) + coverage (python)
        plan = self._plan(packet, selected_claims, doc_index, graph, state, llm_calls)
        plan_selection = {c.claim_id for c in selected_claims}
        if self.review:
            review_start = time.perf_counter()
            proceed = self.review("plan", {"case_id": packet.case_id,
                "claims": [{"claim_id": c.claim_id, "asserted_event": c.asserted_event} for c in selected_claims],
                "plan": plan})
            review_seconds += time.perf_counter() - review_start
            if not proceed:
                raise InterruptedError("Stopped during plan review")
            if isinstance(proceed, dict):
                plan_selection = set(proceed.get("approved_ids", []))

        # investigate each claim
        tasks: List[TaskTrace] = []
        for claim in claims:
            if self.should_stop():
                self.log("Stopped by user; remaining claims left unresolved.")
                for c in claims[len(tasks):]:
                    state.findings.append(self._handoff_finding(c, "run stopped by user"))
                    tasks.append(TaskTrace(c.claim_id, stop_reason="run stopped by user"))
                break
            if claim.claim_id not in claim_selection or claim.claim_id not in plan_selection:
                reason = "statement not selected for approval" if claim.claim_id not in claim_selection else "verification plan not selected for approval"
                self.log(f"[Skipped {claim.claim_id}] {reason}; not assessed")
                finding = self._handoff_finding(claim, reason)
                finding.rationale = f"Not assessed: {reason}."
                tt = TaskTrace(claim.claim_id, stop_reason=reason, verify_problems=[reason], downgraded=True)
            else:
                finding, tt = self._investigate(packet, claim, plan.get(claim.claim_id, {}), doc_index, system, gw, state, llm_calls, all_claims=claims)
            state.findings.append(finding)
            tasks.append(tt)
            if self.review:
                self.log(f"[Evidence progress] {len(tasks)}/{len(claims)} statements processed")

        # gate summary + reconcile
        state.gate_violations = [f"[{t.claim_id}] {p}" for t in tasks for p in t.verify_problems]
        state.gate_passed = not any(t.downgraded for t in tasks) and len(state.findings) == len(claims)
        alerts = [] if "graph" in self.ablate else graph.case_alerts()
        state.open_questions = self._reconcile(alerts, state.findings)
        for q in state.open_questions:
            self.log(f"[Reconcile] {q}")
        if self.review and self.review_extra:
            review_start = time.perf_counter()
            proceed = self.review("findings", {"case_id": packet.case_id,
                "claims": [{"claim_id": f.claim_id, "asserted_event": f.extracted_claim.asserted_event,
                            "status": f.status.value, "rationale": f.rationale,
                            "citations": f.cited_span_ids + f.cited_evidence_ids} for f in state.findings]})
            review_seconds += time.perf_counter() - review_start
            if not proceed:
                raise InterruptedError("Stopped during findings review")
            if isinstance(proceed, dict) and proceed.get("not_approved_ids"):
                ids = ", ".join(proceed["not_approved_ids"])
                state.open_questions.append(f"[human_review_pending] Findings not approved by reviewer: {ids}. Review these findings before relying on the report.")
        if self.review:
            self.log("[Report progress] 1/3 findings reconciled")

        state.tool_logs = [ToolCallLog(step_idx=i + 1, tool_name=o.tool, arguments=o.arguments,
                                       output_summary=f"[{o.call_id}] {o.summary}", latency_ms=o.latency_ms)
                           for i, o in enumerate(gw.history)]
        state.prompt_trace = {
            "agent": {
                "workflow": ["intake", "index", "plan", "investigate", "verify", "reconcile", "brief"],
                "policy": "scripted (no AI)" if self.scripted else self.model_id,
                "limits": vars(self.L), "plan": plan, "graph": gs, "alerts": alerts,
                "tasks": [vars(t) for t in tasks], "llm_calls": llm_calls,
                "rag_passages": len(rag.passages),
            },
            "system_prompt": system,
        }
        if self.review:
            self.log("[Report progress] 2/3 evidence trace assembled")
        state.estimated_cost_usd = round(state.estimated_cost_usd, 6)
        state.draft_memo = self._memo(packet, state, alerts, tasks)
        if self.review:
            self.log("[Report progress] 3/3 draft report prepared")
        state.wall_clock_seconds = round(max(0.0, time.perf_counter() - t_start - review_seconds - self.log_wait_seconds()), 3)
        self.log(f"[Brief] {sum(f.status.value == 'supported' for f in state.findings)} supported, "
                 f"{sum(f.status.value == 'unresolved' for f in state.findings)} unresolved, "
                 f"{sum(f.status.value == 'potential_red_flag' for f in state.findings)} red flags · "
                 f"{len(gw.history)} tool calls · {state.total_tokens} tokens · {state.wall_clock_seconds}s")
        if save and not self.scripted:  # logs/runs holds real model output only
            self._save(state, graph)
        return state

    # ------------------------------------------------------------------ plan
    def _plan(self, packet, claims, doc_index, graph, state, llm_calls) -> Dict[str, Dict[str, Any]]:
        payload = {"client_id": packet.client_id, "client_name": packet.client_name_masked,
                   "declaration": packet.declaration_narrative, "documents": doc_index,
                   "claims": [{"claim_id": c.claim_id, "source_type": c.source_type.value, "asserted_event": c.asserted_event,
                               "amount_hkd": c.amount, "period": c.time_period} for c in claims],
                   "knowledge_graph": graph.stats()}
        messages = [{"role": "system", "content": PLAN_PROMPT},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
        self.log("[Plan] asking the model for a verification plan…" if not self.scripted else "[Plan] scripted plan")
        plan: Dict[str, Dict[str, Any]] = {}
        try:
            text = self._call(messages, "plan", {"claims": claims}, state, llm_calls)
            for item in extract_json(text).get("plan", []):
                if isinstance(item, dict) and item.get("claim_id") in {c.claim_id for c in claims}:
                    plan[item["claim_id"]] = item
        except Exception as exc:  # the plan is advisory; investigation still runs
            self.log(f"WARNING: plan step failed ({exc}); using default playbooks")
        for plan_index, c in enumerate(claims, 1):  # coverage: every claim gets a task and a valid playbook
            p = plan.setdefault(c.claim_id, {"claim_id": c.claim_id, "added_by": "coverage check"})
            if p.get("playbook") not in {st.value for st in PLAYBOOKS}:
                p["playbook"] = c.source_type.value
            if self.review:
                self.log(f"[Planning progress] {plan_index}/{len(claims)} plan entries checked")
        self.log(f"[Plan] {len(plan)} tasks: " + ", ".join(f"{k}→{v['playbook']}" for k, v in plan.items()))
        return plan

    # ------------------------------------------------------------------ investigate one claim (bounded ReAct loop)
    def _investigate(self, packet, claim: AtomicClaim, plan_item, doc_index, system, gw: ToolGateway,
                     state: CaseState, llm_calls, all_claims: Optional[List[AtomicClaim]] = None) -> Tuple[ClaimFinding, TaskTrace]:
        L, tt = self.L, TaskTrace(claim.claim_id)
        from src.schemas import SourceType
        playbook = "" if "playbooks" in self.ablate else PLAYBOOKS.get(SourceType(plan_item["playbook"]), "")
        other_claims = [
            {"claim_id": c.claim_id, "source_type": c.source_type.value, "asserted_event": c.asserted_event}
            for c in (all_claims or []) if c.claim_id != claim.claim_id
        ]
        brief = {"client_id": packet.client_id, "client_name": packet.client_name_masked,
                 "claim": {"claim_id": claim.claim_id, "source_type": claim.source_type.value,
                           "asserted_event": claim.asserted_event, "amount_hkd": claim.amount,
                           "period": claim.time_period, "entities": claim.persons_entities},
                 "other_claims_in_case": other_claims,
                 "documents": doc_index,
                 "plan": {k: v for k, v in plan_item.items() if k in ("first_steps", "watch_for")}}
        brief_text = ("TASK: verify this claim.\n" + json.dumps(brief, ensure_ascii=False) +
                      (f"\n\nACTIVE PLAYBOOK ({plan_item['playbook']}):\n{playbook}" if playbook else ""))
        history: List[Dict[str, str]] = []
        observed: set = set()
        task_checks: set = set()
        obs_all: List[Observation] = []
        seen_calls: set = set()
        revision_problems: List[str] = []
        self.log(f"[Investigate {claim.claim_id}] {claim.asserted_event[:90]}")

        for step in range(L.max_steps):
            if self.should_stop():
                tt.stop_reason = "stopped by user"
                return self._handoff_finding(claim, tt.stop_reason), tt
            last = step == L.max_steps - 1
            tail = (f"WORKING_STATE: step {step + 1}/{L.max_steps}, tool calls used {tt.tool_calls}/{L.max_tool_calls}."
                    + (" This is the LAST step: return action 'finish' now." if last or tt.tool_calls >= L.max_tool_calls else "")
                    + " Reply with one JSON object.")
            messages = ([{"role": "system", "content": system}, {"role": "user", "content": brief_text}]
                        + self._compress(history) + [{"role": "user", "content": tail}])
            ctx = {"claim": claim, "observations": obs_all, "step": step, "client_id": packet.client_id,
                   "client_name": packet.client_name_masked, "revision_problems": revision_problems}
            try:
                text = self._call(messages, "investigate", ctx, state, llm_calls)
            except Exception as exc:
                tt.stop_reason = f"model call failed: {exc}"
                self.log(f"ERROR [{claim.claim_id}] {tt.stop_reason}")
                return self._handoff_finding(claim, tt.stop_reason), tt
            try:
                d = parse_decision(text, L.max_calls_per_step)
            except ProtocolError as exc:
                tt.steps.append({"step": step + 1, "action": "format_error", "error": str(exc), "raw": text[:600]})
                if tt.format_repairs < L.max_format_repairs:
                    tt.format_repairs += 1
                    self.log(f"WARNING [{claim.claim_id}] unreadable reply ({exc}); asking the model to repair it")
                    history += [{"role": "assistant", "content": text[:1500]},
                                {"role": "user", "content": f"FORMAT_ERROR: {exc}. Reply with exactly one JSON object as specified."}]
                    continue
                tt.stop_reason = f"malformed reply after repair: {exc}"
                self.log(f"WARNING [{claim.claim_id}] {tt.stop_reason}")
                return self._handoff_finding(claim, tt.stop_reason), tt
            history.append({"role": "assistant", "content": json.dumps(d, ensure_ascii=False)})

            if d["action"] == "tool_calls" and not last:
                budget = L.max_tool_calls - tt.tool_calls
                if budget <= 0:
                    history.append({"role": "user", "content": "TOOL_BUDGET_EXHAUSTED: finish with the evidence you have."})
                    tt.steps.append({"step": step + 1, "action": "budget_exhausted", "thought": d.get("thought", "")})
                    continue
                rec = {"step": step + 1, "action": "tool_calls", "thought": str(d.get("thought", ""))[:400], "calls": []}
                parts = []
                for c in d["calls"][:budget]:
                    key = json.dumps(c, sort_keys=True)
                    if key in seen_calls:
                        parts.append(f"DUPLICATE: {c['tool']} with the same arguments was already run; use the earlier result.")
                        rec["calls"].append({"tool": c["tool"], "arguments": c["arguments"], "duplicate": True})
                        continue
                    seen_calls.add(key)
                    if c["tool"] not in self.allowed_tools:  # switched off by an ablation
                        parts.append(f"TOOL_UNAVAILABLE: {c['tool']} is not available in this configuration. "
                                     f"Available: {', '.join(self.allowed_tools)}.")
                        rec["calls"].append({"tool": c["tool"], "arguments": c["arguments"], "unavailable": True})
                        continue
                    o = gw.run(c["tool"], c["arguments"], task_id=claim.claim_id)
                    tt.tool_calls += 1
                    obs_all.append(o)
                    observed.update(o.evidence_ids)
                    if o.check_id:
                        task_checks.add(o.check_id)
                    parts.append(o.for_model())
                    rec["calls"].append({"call_id": o.call_id, "tool": o.tool, "arguments": o.arguments, "ok": o.ok,
                                         "summary": o.summary, "evidence_ids": o.evidence_ids, "check_id": o.check_id})
                tt.steps.append(rec)
                history.append({"role": "user", "content": "OBSERVATIONS:\n" + "\n\n".join(parts)})
                continue

            if d["action"] == "tool_calls":  # last step but still calling tools: force a verdict
                history.append({"role": "user", "content": "No more tool calls are allowed. Return action 'finish' now."})
                d = self._force_finish(messages, history, claim, ctx, state, llm_calls)
                if d is None:
                    tt.stop_reason = "step budget exhausted without a verdict"
                    return self._handoff_finding(claim, tt.stop_reason), tt

            # finish -> grounding gate
            problems = [] if "gate" in self.ablate else verify_finish(d, claim, observed, task_checks, gw)
            tt.steps.append({"step": step + 1, "action": "finish", "thought": str(d.get("thought", ""))[:400],
                             "status": d["status"], "cited": d["cited_span_ids"] + d["cited_evidence_ids"],
                             "check_id": d.get("check_id"), "gate_problems": problems})
            if problems and tt.revisions < L.max_revisions and not last:
                tt.revisions += 1
                revision_problems[:] = problems
                self.log(f"[Gate {claim.claim_id}] rejected '{d['status']}': {'; '.join(problems)} — asking for one revision")
                history.append({"role": "user", "content": "VERIFICATION_FAILED:\n- " + "\n- ".join(problems)
                                + "\nRevise: call tools if you need to, then finish again."})
                continue
            tt.verify_problems = problems
            tt.stop_reason = "finished" if not problems else "finished; gate downgraded the verdict"
            finding = self._make_finding(claim, d, problems, gw, tt)
            self.log(f"[Verdict {claim.claim_id}] {finding.status.value}"
                     + (f" (gate: {'; '.join(problems)})" if problems else " · gate passed"))
            return finding, tt

        tt.stop_reason = "step budget exhausted"
        return self._handoff_finding(claim, tt.stop_reason), tt

    def _force_finish(self, messages, history, claim, ctx, state, llm_calls) -> Optional[Dict[str, Any]]:
        msgs = messages[:2] + self._compress(history)
        try:
            d = parse_decision(self._call(msgs, "investigate", {**ctx, "step": 99}, state, llm_calls), self.L.max_calls_per_step)
            return d if d["action"] == "finish" else None
        except Exception:
            return None

    def _compress(self, history: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """Context budget: keep recent observations whole, shorten older ones (ids stay visible)."""
        total = sum(len(m["content"]) for m in history)
        if total <= self.L.history_chars:
            return history
        out = []
        for i, m in enumerate(history):
            if total > self.L.history_chars and m["content"].startswith("OBSERVATIONS:") and i < len(history) - 2:
                short = "OBSERVATIONS (shortened):\n" + "\n".join(
                    l[:300] for l in m["content"].splitlines() if l.startswith("[T"))
                total -= len(m["content"]) - len(short)
                out.append({"role": m["role"], "content": short})
            else:
                out.append(m)
        return out

    # ------------------------------------------------------------------ outcomes
    def _make_finding(self, claim, d, problems, gw: ToolGateway, tt: TaskTrace) -> ClaimFinding:
        status = d["status"]
        spans = [s for s in dict.fromkeys(d["cited_span_ids"]) if s in gw.span_ids]
        evs = [e for e in dict.fromkeys(d["cited_evidence_ids"]) if e in gw.doc_ids or e.startswith("MOCK_")]
        arith = None
        chk = gw.checks.get(d.get("check_id") or "")
        if chk and chk["task_id"] == claim.claim_id:
            arith = ArithmeticCheckResult(check_name=chk["check_name"], expected_value=float(chk["claimed_value"]),
                                          observed_value=float(chk["evidence_value"]),
                                          relative_diff_pct=float(chk["relative_diff_pct"]),
                                          within_tolerance=bool(chk["within_tolerance"]), formula_used=chk["formula_used"])
        missing = d.get("missing_evidence_explanation") or None
        rationale = str(d.get("rationale") or d.get("thought") or "")
        if problems and status == "supported":
            tt.downgraded = True
            status = "unresolved"
            missing = "Downgraded by the grounding gate: " + "; ".join(problems)
            rationale = f"[gate downgrade from 'supported'] {rationale}"
        elif problems:
            rationale = f"[gate warning: {'; '.join(problems)}] {rationale}"
        return ClaimFinding(claim_id=claim.claim_id, extracted_claim=claim, status=VerificationStatus(status),
                            rationale=rationale, cited_evidence_ids=evs, cited_span_ids=spans,
                            cited_excerpts=[next(s.text for doc in gw.packet.documents for s in doc.spans if s.span_id == sid)
                                            for sid in spans],
                            missing_evidence_explanation=missing, arithmetic_check=arith)

    @staticmethod
    def _handoff_finding(claim: AtomicClaim, reason: str) -> ClaimFinding:
        return ClaimFinding(claim_id=claim.claim_id, extracted_claim=claim, status=VerificationStatus.UNRESOLVED,
                            rationale=f"Agent stopped before a verdict: {reason}.",
                            missing_evidence_explanation="Not assessed by the agent; verify this claim manually.")

    # ------------------------------------------------------------------ reconcile
    @staticmethod
    def _reconcile(alerts: List[Dict[str, Any]], findings: List[ClaimFinding]) -> List[str]:
        """Case-level checks across claims. Adds reviewer questions; never changes a verdict."""
        qs = [f"[{a['kind']}] {a['message']} (source: {', '.join(a['provenance'])})" for a in alerts]
        by_type: Dict[str, List[ClaimFinding]] = {}
        for f in findings:
            by_type.setdefault(f.extracted_claim.source_type.value, []).append(f)
        if any(a["kind"] == "unexplained_credit" for a in alerts):
            for f in by_type.get("property_purchase", []):
                if f.status == VerificationStatus.SUPPORTED:
                    qs.append(f"[cross-check] {f.claim_id} is marked supported, but the account shows an unexplained credit "
                              "before the purchase. Confirm the equity really came from the declared sources.")
        for a in alerts:
            if a["kind"] == "client_not_on_title":
                cid = a["message"].split(" ", 1)[0]
                f = next((x for x in findings if x.claim_id == cid), None)
                if f and f.status != VerificationStatus.POTENTIAL_RED_FLAG:
                    qs.append(f"[cross-check] {cid} is '{f.status.value}', but the land registry never lists the client as owner.")
            if a["kind"] in ("employer_not_yet_incorporated", "employer_inactive_or_anomalous"):
                for f in by_type.get("employment", []):
                    if f.status == VerificationStatus.SUPPORTED and any(p.split(":")[-1] in json.dumps(f.extracted_claim.__dict__, default=str)
                                                                         for p in a["provenance"][:1]):
                        qs.append(f"[cross-check] {f.claim_id} is supported, but its employer has registry issues.")
        return qs

    # ------------------------------------------------------------------ brief + save
    def _memo(self, packet, state: CaseState, alerts, tasks: List[TaskTrace]) -> str:
        from src.systems.runner import SoWVerificationRunner
        base = SoWVerificationRunner._render_onboarding_memo(packet, state)
        base = base.replace(f"**Citation & Completion Gate Passed**: `{state.gate_passed}`",
                            f"**Grounding gate**: `{'all verdicts grounded' if state.gate_passed else 'some verdicts downgraded or incomplete'}`")
        extra = ["", "## Agent workflow",
                 f"- **Policy**: `{state.prompt_trace['agent']['policy']}` · tool calls: {len(state.tool_logs)} · "
                 f"tokens: {state.total_tokens} · gate revisions: {sum(t.revisions for t in tasks)}"]
        for t in tasks:
            extra.append(f"- `{t.claim_id}`: {len(t.steps)} steps, {t.tool_calls} tool calls — {t.stop_reason}")
        extra += ["", "## Case-level alerts (knowledge graph)"]
        extra += [f"- {q}" for q in state.open_questions] or ["- None"]
        return base + "\n" + "\n".join(extra)

    def _save(self, state: CaseState, graph: CaseGraph) -> None:
        safe = state.model_id.replace(":", "_").replace("/", "_").replace(" ", "_").replace("(", "").replace(")", "")
        out = ROOT_DIR / "logs" / "runs" / safe / f"System_{state.system_variant}"
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{state.case_id}_full_trace.json").write_text(
            json.dumps(state.to_dict(), indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        (out / f"{state.case_id}_onboarding_memo.md").write_text((state.draft_memo or "") + "\n", encoding="utf-8")
        (out / f"{state.case_id}_graph.json").write_text(json.dumps(graph.to_dict(), indent=1, ensure_ascii=False) + "\n",
                                                          encoding="utf-8")
        self.log(f"[Saved Trace] {(out / (state.case_id + '_full_trace.json')).relative_to(ROOT_DIR)}")
