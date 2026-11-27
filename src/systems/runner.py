from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.harness.completion_gate import CitationCompletionGate
from src.harness.llm_client import OpenAICompatibleClient
from src.llm_config import ModelEndpointConfig, get_model_config
from src.schemas import (
    ArithmeticCheckResult,
    AtomicClaim,
    CaseState,
    ClaimFinding,
    ClientPacket,
    ToolCallLog,
    VerificationStatus,
)
from src.systems.playbooks import PLAYBOOKS
from src.tools import VerificationToolbox

ROOT_DIR = Path(__file__).resolve().parent.parent.parent

# Benchmark post-tax savings rate used when a case does not document one. POL-HKMA-SOW-02 gives a plausible
# range of 40-55% of post-tax income; the lower bound is the conservative choice for corroborating savings.
POLICY_SAVINGS_RATE = 0.40


def _years_in_period(period: str) -> Optional[float]:
    """'2020-01 to 2025-07' -> 5.5 years; None if the period has no start and end."""
    found = re.findall(r"(\d{4})(?:-(\d{2}))?", period or "")
    if len(found) < 2:
        return None
    (y1, m1), (y2, m2) = found[0], found[-1]
    years = (int(y2) + (int(m2 or 12) - 1) / 12) - (int(y1) + (int(m1 or 1) - 1) / 12)
    return round(years, 2) if years > 0 else None


class SoWVerificationRunner:
    """Runs Systems A, B, C and Ablations (C_no_calc, C_no_gate, C_no_playbooks) on identical case packets."""

    def __init__(
        self,
        model_key: Optional[str] = None,
        model_config: Optional[ModelEndpointConfig] = None,
        verbose: bool = True,
    ) -> None:
        self.config = model_config or get_model_config(model_key)
        self.llm = OpenAICompatibleClient(self.config)
        self.verbose = verbose

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"    -> {msg}", flush=True)

    def run_case(
        self,
        packet: ClientPacket,
        target_claims: List[AtomicClaim],
        system_variant: str = "C",
    ) -> CaseState:
        """
        Execute a verification run on a client packet for the given atomic claims.
        Supported system_variant values:
          - 'A': Single-prompt LLM, no tools (receives same document text & registry records as plain text)
          - 'B': LLM + verification tools (no skill playbooks, no completion gate)
          - 'C': B + skill-guided planner playbooks + deterministic citation/completion gate
          - 'C_no_calc': Ablation 1 — System C without the deterministic calculator (`calc_wealth_timeline` / `check_consistency`)
          - 'C_no_gate': Ablation 2 — System C without the citation/completion gate
          - 'C_no_playbooks': Ablation 3 — System C without domain playbooks (tools + gate only)
        """
        if system_variant not in ("A", "B", "C", "C_no_calc", "C_no_gate", "C_no_playbooks"):
            raise ValueError(f"Unsupported system_variant: {system_variant}")

        t_start = time.perf_counter()
        self._log(
            f"[Start Case {packet.case_id}] Scenario: '{packet.scenario_tag}' | "
            f"{len(packet.documents)} docs, {len(target_claims)} claims to verify"
        )
        state = CaseState(
            case_id=packet.case_id,
            system_variant=system_variant,
            model_id=self.config.model_id,
            extracted_claims=target_claims,
        )

        toolbox = VerificationToolbox(packet)

        if system_variant == "A":
            self._log(
                f"[System A] Building plain-text packet + registries context (No tools allowed)..."
            )
            self._log(
                f"[LLM Call] Sending prompt to '{self.config.model_id}' ({self.config.provider_name})... waiting for response..."
            )
            findings, metrics, p_trace = self._run_system_a(packet, target_claims, toolbox)
            self._log(
                f"[LLM Done] Received {len(findings)} findings in {metrics.latency_seconds:.1f}s "
                f"(Tokens: {metrics.total_tokens}, Est. Cost: ${metrics.estimated_cost_usd:.5f})"
            )
            state.findings = findings
            state.total_tokens += metrics.total_tokens
            state.estimated_cost_usd += metrics.estimated_cost_usd
            state.gate_passed = True
            state.prompt_trace = p_trace
        else:
            use_playbooks = system_variant in ("C", "C_no_calc", "C_no_gate")
            use_calculator = system_variant in ("B", "C", "C_no_gate", "C_no_playbooks")
            use_gate = system_variant in ("C", "C_no_calc", "C_no_playbooks")

            self._log(
                f"[System {system_variant} Config] Tools=ON | Calculator={'ON' if use_calculator else 'OFF'} | "
                f"Playbooks={'ON' if use_playbooks else 'OFF'} | CitationGate={'ON' if use_gate else 'OFF'}"
            )
            findings, tool_logs, tot_tok, tot_cost, p_trace = self._run_tool_assisted(
                packet=packet,
                target_claims=target_claims,
                toolbox=toolbox,
                use_playbooks=use_playbooks,
                use_calculator=use_calculator,
            )
            state.tool_logs = tool_logs
            state.total_tokens += tot_tok
            state.estimated_cost_usd += tot_cost
            state.prompt_trace = p_trace

            if use_gate:
                self._log("[Step 6: Citation & Completion Gate] Checking all evidence IDs, span IDs, and +/-5% math...")
                gate = CitationCompletionGate(packet)
                passed, violations, gated_findings = gate.validate_and_enforce(
                    findings, enforce_downgrade=True
                )
                state.gate_passed = passed
                state.gate_violations = violations
                state.findings = gated_findings
                if passed:
                    self._log("[Gate Result] PASSED (0 violations — all cited spans & numeric checks verified)")
                else:
                    self._log(f"[Gate Result] BLOCKED/DOWNGRADED ({len(violations)} violation(s) caught): {violations}")
            else:
                state.gate_passed = True
                state.findings = findings

        state.draft_memo = self._render_onboarding_memo(packet, state)
        state.wall_clock_seconds = round(time.perf_counter() - t_start, 3)
        self._save_run_trace(state)
        return state

    def _save_run_trace(self, state: CaseState) -> None:
        safe_model = state.model_id.replace(":", "_").replace("/", "_")
        out_dir = ROOT_DIR / "logs" / "runs" / safe_model / f"System_{state.system_variant}"
        out_dir.mkdir(parents=True, exist_ok=True)

        trace_path = out_dir / f"{state.case_id}_full_trace.json"
        memo_path = out_dir / f"{state.case_id}_onboarding_memo.md"

        trace_path.write_text(json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if state.draft_memo:
            memo_path.write_text(state.draft_memo + "\n", encoding="utf-8")
        self._log(f"[Saved Trace] {trace_path.relative_to(ROOT_DIR)}")

    # ------------------------------------------------------------------
    # System A: Single-Prompt LLM, No Tools (Identical Information Access)
    # ------------------------------------------------------------------
    def _run_system_a(
        self,
        packet: ClientPacket,
        target_claims: List[AtomicClaim],
        toolbox: VerificationToolbox,
    ) -> tuple[List[ClaimFinding], Any]:
        plain_context = self._build_plain_text_context(packet, toolbox)
        claims_json = [
            {
                "claim_id": c.claim_id,
                "source_type": c.source_type.value,
                "persons_entities": c.persons_entities,
                "time_period": c.time_period,
                "currency": c.currency,
                "amount": c.amount,
                "asserted_event": c.asserted_event,
            }
            for c in target_claims
        ]

        sys_prompt = (
            "You are a Hong Kong AML/CFT Source-of-Wealth (SoW) verification assistant (System A: Direct Synthesis). "
            "Evaluate each claim against the provided documents and registry records.\n"
            "Status Rules:\n"
            "- 'supported': cited span matches the claim AND any numeric check agrees within +/-5.0% tolerance.\n"
            "- 'unresolved': required documentary evidence is missing or insufficient.\n"
            "- 'potential_red_flag': cited evidence conflicts with the claim OR numbers/savings rate fail to reconcile beyond +/-5.0% tolerance.\n"
            "Return ONLY valid JSON matching the schema:\n"
            "{\n"
            '  "findings": [\n'
            "    {\n"
            '      "claim_id": "string",\n'
            '      "status": "supported | unresolved | potential_red_flag",\n'
            '      "cited_evidence_ids": ["DOC... or MOCK_..."],\n'
            '      "cited_span_ids": ["DOC1_S1"],\n'
            '      "missing_evidence_explanation": "string or null",\n'
            '      "expected_value": 0.0,\n'
            '      "observed_value": 0.0,\n'
            '      "within_tolerance": true,\n'
            '      "rationale": "string"\n'
            "    }\n"
            "  ]\n"
            "}"
        )

        user_prompt = (
            f"CASE PACKET & REGISTRIES:\n{plain_context}\n\n"
            f"CLAIMS TO VERIFY:\n{json.dumps(claims_json, indent=2)}"
        )

        resp_json, metrics = self.llm.chat_json(sys_prompt, user_prompt)
        findings = self._parse_llm_findings(resp_json, target_claims)
        p_trace = {
            "system_prompt": sys_prompt,
            "user_prompt": user_prompt,
            "raw_llm_response_json": resp_json,
        }
        return findings, metrics, p_trace

    # ------------------------------------------------------------------
    # Systems B & C (+ Ablations): Tool-Assisted Verification
    # ------------------------------------------------------------------
    def _run_tool_assisted(
        self,
        packet: ClientPacket,
        target_claims: List[AtomicClaim],
        toolbox: VerificationToolbox,
        use_playbooks: bool,
        use_calculator: bool,
    ) -> tuple[List[ClaimFinding], List[ToolCallLog], int, float]:
        tool_logs: List[ToolCallLog] = []
        step_idx = 0

        # Execute bounded verification tool plan across packet & registries
        t0 = time.perf_counter()
        doc_res = toolbox.parse_document()
        step_idx += 1
        self._log(f"[Tool {step_idx}: parse_document] Indexed {doc_res['matched_count']} documents & text spans")
        tool_logs.append(
            ToolCallLog(
                step_idx=step_idx,
                tool_name="parse_document",
                arguments={"case_id": packet.case_id},
                output_summary=f"Parsed {doc_res['matched_count']} client documents and spans.",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            )
        )

        # Lookup companies & properties mentioned in claims (deduplicated per company/year)
        company_outputs = []
        seen_company_queries = set()
        property_outputs = []
        calc_outputs = []
        consistency_outputs = []

        for c in target_claims:
            if c.source_type.value == "employment":
                for ent in c.persons_entities:
                    if ent != packet.client_name_masked:
                        start_yr = None
                        yr_match = c.time_period[:4]
                        if yr_match.isdigit():
                            start_yr = int(yr_match)
                        q_key = (ent.lower(), start_yr)
                        if q_key in seen_company_queries:
                            continue
                        seen_company_queries.add(q_key)
                        t0 = time.perf_counter()
                        c_res = toolbox.lookup_company(
                            company_name=ent, claimed_employment_start_year=start_yr
                        )
                        step_idx += 1
                        conflict_flag = (
                            c_res["records"][0]["timeline_conflict"] if c_res["records"] else False
                        )
                        self._log(
                            f"[Tool {step_idx}: lookup_company] '{ent}' -> Found={c_res['found']}, "
                            f"TimelineConflict={conflict_flag}"
                        )
                        tool_logs.append(
                            ToolCallLog(
                                step_idx=step_idx,
                                tool_name="lookup_company",
                                arguments={"company_name": ent, "claimed_employment_start_year": start_yr},
                                output_summary=f"Found={c_res['found']} for '{ent}'",
                                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                            )
                        )
                        company_outputs.append({"claim_id": c.claim_id, "result": c_res})

            if c.source_type.value in ("property_purchase", "property_sale"):
                t0 = time.perf_counter()
                p_res = toolbox.lookup_property(
                    address_query=c.asserted_event,
                    expected_owner_or_vendor=packet.client_id,
                )
                step_idx += 1
                owner_ok = (
                    p_res["records"][0]["owner_or_vendor_verified"] if p_res["records"] else False
                )
                self._log(
                    f"[Tool {step_idx}: lookup_property] Claim {c.claim_id} -> "
                    f"Found={p_res['found']}, OwnerVerified={owner_ok}"
                )
                tool_logs.append(
                    ToolCallLog(
                        step_idx=step_idx,
                        tool_name="lookup_property",
                        arguments={"address_query": c.asserted_event, "expected_owner": packet.client_id},
                        output_summary=f"Found={p_res['found']} property records",
                        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                    )
                )
                property_outputs.append({"claim_id": c.claim_id, "result": p_res})

        if use_calculator:
            calc_outputs, consistency_outputs, extra_logs = self._run_deterministic_calculations(
                packet, target_claims, toolbox, start_step=step_idx
            )
            tool_logs.extend(extra_logs)
            for elog in extra_logs:
                self._log(f"[Tool {elog.step_idx}: {elog.tool_name}] {elog.output_summary}")

        playbook_section = ""
        if use_playbooks:
            active_types = {c.source_type for c in target_claims}
            self._log(f"[Step 3: Planner] Loaded domain playbooks for: {[st.value for st in active_types]}")
            playbook_section = "\n\nSKILL PLAYBOOKS:\n" + "\n\n".join(
                PLAYBOOKS[st] for st in active_types if st in PLAYBOOKS
            )

        tool_bundle = {
            "parsed_documents": doc_res["documents"],
            "company_registry_lookups": company_outputs,
            "land_registry_lookups": property_outputs,
            "deterministic_calculator_outputs": calc_outputs if use_calculator else "DISABLED_IN_ABLATION",
            "consistency_checks": consistency_outputs if use_calculator else "DISABLED_IN_ABLATION",
        }

        claims_json = [
            {
                "claim_id": c.claim_id,
                "source_type": c.source_type.value,
                "persons_entities": c.persons_entities,
                "time_period": c.time_period,
                "currency": c.currency,
                "amount": c.amount,
                "asserted_event": c.asserted_event,
            }
            for c in target_claims
        ]

        sys_prompt = (
            "You are an evidence-linked Hong Kong AML/CFT Source-of-Wealth (SoW) Verification Agent.\n"
            "Use the provided tool outputs to classify each claim as 'supported', 'unresolved', or 'potential_red_flag'.\n"
            "Rules:\n"
            "1. 'supported': A cited span matches the claim AND any numeric check agrees within +/-5.0% tolerance.\n"
            "2. 'unresolved': Required documentary evidence is missing or insufficient. You MUST populate 'missing_evidence_explanation'.\n"
            "3. 'potential_red_flag': Cited evidence or registry record conflicts with the claim OR numeric/savings-rate check fails beyond +/-5.0% tolerance.\n"
            "4. Never invent evidence_ids or span_ids. Cite exact span_ids (e.g., 'DOC1_S2') and registry IDs (e.g., 'MOCK_COMPANY_REGISTRY:CR-3109452').\n"
            f"{playbook_section}\n\n"
            "Return ONLY valid JSON matching:\n"
            "{\n"
            '  "findings": [\n'
            "    {\n"
            '      "claim_id": "string",\n'
            '      "status": "supported | unresolved | potential_red_flag",\n'
            '      "cited_evidence_ids": ["string"],\n'
            '      "cited_span_ids": ["string"],\n'
            '      "missing_evidence_explanation": "string or null",\n'
            '      "expected_value": 0.0,\n'
            '      "observed_value": 0.0,\n'
            '      "within_tolerance": true,\n'
            '      "rationale": "string"\n'
            "    }\n"
            "  ]\n"
            "}"
        )

        user_prompt = (
            f"CLIENT DECLARATION:\n{packet.declaration_narrative}\n\n"
            f"VERIFICATION TOOL OUTPUTS:\n{json.dumps(tool_bundle, indent=2)}\n\n"
            f"CLAIMS TO VERIFY:\n{json.dumps(claims_json, indent=2)}"
        )

        self._log(
            f"[LLM Call] Sending tool outputs & {len(target_claims)} claims to '{self.config.model_id}'... waiting for response..."
        )
        resp_json, metrics = self.llm.chat_json(sys_prompt, user_prompt)
        self._log(
            f"[LLM Done] Received response in {metrics.latency_seconds:.1f}s "
            f"(Tokens: {metrics.total_tokens}, Est. Cost: ${metrics.estimated_cost_usd:.5f})"
        )
        findings = self._parse_llm_findings(
            resp_json, target_claims, consistency_By_claim={c["claim_id"]: c["result"] for c in consistency_outputs}
        )
        p_trace = {
            "system_prompt": sys_prompt,
            "user_prompt": user_prompt,
            "intermediate_tool_bundle": tool_bundle,
            "raw_llm_response_json": resp_json,
        }
        return findings, tool_logs, metrics.total_tokens, metrics.estimated_cost_usd, p_trace

    def _run_deterministic_calculations(
        self,
        packet: ClientPacket,
        target_claims: List[AtomicClaim],
        toolbox: VerificationToolbox,
        start_step: int,
    ) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[ToolCallLog]]:
        calc_outputs: List[Dict[str, Any]] = []
        consistency_outputs: List[Dict[str, Any]] = []
        logs: List[ToolCallLog] = []
        step = start_step

        # Extract structured fields from packet documents
        fields: Dict[str, Any] = {}
        for d in packet.documents:
            fields.update(d.structured_fields)

        gross_sal = float(
            fields.get("ird_assessable_income_hkd")
            or fields.get("base_salary_hkd")
            or fields.get("ytd_gross_2024_25_hkd")
            or 0.0
        )
        tax_pay = fields.get("tax_payable_hkd")
        # Tenure comes from the documents or, failing that, from the savings / employment claim's own period.
        # The savings rate is one policy benchmark for every case (POL-HKMA-SOW-02: 40-55% of post-tax income);
        # nothing here depends on which case is being run.
        savings_claim = next((c for c in target_claims if c.source_type.value == "employment"
                              and "saving" in c.asserted_event.lower()), None)
        employment_claims = [c for c in target_claims if c.source_type.value == "employment"]
        period_claim = savings_claim or (employment_claims[0] if employment_claims else None)
        tenure = float(fields.get("tenure_years") or _years_in_period(period_claim.time_period if period_claim else "") or 1.0)
        sav_rate = float(fields.get("declared_savings_rate") or POLICY_SAVINGS_RATE)
        bank_sav = fields.get("opening_salary_savings_hkd")
        sale_gross = float(fields.get("gross_sale_price_hkd", 0.0))
        redeemed_mtg = float(fields.get("redeemed_mortgage_hkd", 0.0))
        purch_price = float(fields.get("purchase_price_hkd", 0.0))
        new_mtg = float(fields.get("mortgage_principal_hkd", 0.0))

        t0 = time.perf_counter()
        tl_res = toolbox.calc_wealth_timeline(
            annual_gross_salary_hkd=gross_sal,
            annual_tax_payable_hkd=float(tax_pay) if tax_pay is not None else None,
            tenure_years=tenure,
            assumed_savings_rate=sav_rate,
            claimed_accumulated_savings_hkd=savings_claim.amount if savings_claim else None,
            documented_bank_savings_hkd=float(bank_sav) if bank_sav is not None else None,
            property_sale_gross_hkd=sale_gross,
            redeemed_mortgage_hkd=redeemed_mtg,
            property_purchase_price_hkd=purch_price,
            new_mortgage_principal_hkd=new_mtg,
        )
        step += 1
        logs.append(
            ToolCallLog(
                step_idx=step,
                tool_name="calc_wealth_timeline",
                arguments={"annual_gross_salary_hkd": gross_sal, "purchase_price_hkd": purch_price},
                output_summary=f"Funding gap={tl_res['property_purchase_reconciliation']['unexplained_funding_gap_hkd']}",
                latency_ms=round((time.perf_counter() - t0) * 1000, 2),
            )
        )
        calc_outputs.append(tl_res)

        for c in target_claims:
            if c.amount is None:
                continue
            obs_val = self._infer_observed_amount(c, fields, tl_res, [d.structured_fields for d in packet.documents])
            if obs_val is not None:
                t0 = time.perf_counter()
                chk = toolbox.check_consistency(
                    check_name=f"Consistency check for {c.claim_id}",
                    claimed_value=c.amount,
                    evidence_value=obs_val,
                )
                step += 1
                logs.append(
                    ToolCallLog(
                        step_idx=step,
                        tool_name="check_consistency",
                        arguments={"claim_id": c.claim_id, "claimed": c.amount, "evidence": obs_val},
                        output_summary=f"diff={chk['relative_diff_pct']}% within_tol={chk['within_tolerance']}",
                        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
                    )
                )
                consistency_outputs.append({"claim_id": c.claim_id, "result": chk})

        return calc_outputs, consistency_outputs, logs

    @staticmethod
    def _infer_observed_amount(
        claim: AtomicClaim, fields: Dict[str, Any], tl_res: Dict[str, Any],
        doc_fields: Optional[List[Dict[str, Any]]] = None,
    ) -> Optional[float]:
        ev_lower = claim.asserted_event.lower()
        if "bonus" in ev_lower or "corroborating" in ev_lower:
            return None
        if "savings" in ev_lower and claim.source_type.value == "employment":
            if "opening_salary_savings_hkd" in fields:  # documented bank savings, the independent figure
                return float(fields["opening_salary_savings_hkd"])
            return float(tl_res["post_tax_salary_analysis"]["expected_savings_at_assumed_rate_hkd"])
        if claim.source_type.value == "employment":
            # only documents about the claim's own employer count (never another employer's income)
            ents = [e.lower() for e in claim.persons_entities]
            def same_employer(f: Dict[str, Any]) -> bool:
                name = str(f.get("employer") or f.get("company_name") or "").lower()
                core = lambda s: [w for w in re.findall(r"[a-z]+", s) if w not in ("limited", "ltd", "the", "company")][:2]  # noqa: E731
                return bool(name) and any(name in e or e in name or (core(name) and core(name) == core(e)) for e in ents)
            docs = [f for f in (doc_fields or [fields]) if same_employer(f)] if doc_fields else [fields]
            annual = None
            for key in ("ird_assessable_income_hkd", "base_salary_hkd", "claimed_annual_salary_hkd", "ytd_gross_2024_25_hkd"):
                annual = next((float(f[key]) for f in docs if f.get(key) is not None), None)
                if annual is not None:
                    break
            if annual is None:
                return None
            years = _years_in_period(claim.time_period) or 1.0
            if claim.amount is not None and years > 1.5 and abs(claim.amount - annual * years) < abs(claim.amount - annual):
                return round(annual * round(years), 2)  # the claim states a multi-year total
            return annual
        if claim.source_type.value == "property_sale":
            if "net" in ev_lower and "net_proceeds_hkd" in fields:
                return float(fields["net_proceeds_hkd"])
            if "gross_sale_price_hkd" in fields:
                return float(fields["gross_sale_price_hkd"])
            if "property_sale_credits_hkd" in fields:
                return float(fields["property_sale_credits_hkd"])
        cur = (claim.currency or "HKD").lower()
        if claim.source_type.value == "business_sale":  # consideration received, in the claim's currency
            for key in (f"inward_remittance_{cur}", f"consideration_{cur}"):
                if fields.get(key) is not None:
                    return float(fields[key])
        if claim.source_type.value == "investment_income" and claim.amount is not None:
            for key in (f"gross_dividends_{cur}", f"gross_income_{cur}"):
                if fields.get(key) is not None:
                    return float(fields[key])
        if claim.source_type.value == "property_purchase":
            price = fields.get("purchase_price_hkd")
            if price and claim.amount and abs(claim.amount - float(price)) <= 0.05 * float(price):
                return float(price)  # the claim's amount is the purchase price
            if "equity" in ev_lower or "down payment" in ev_lower:
                # compare the equity with the verified funds from the source the claim names
                from_sale = bool(re.search(r"\bsale\b|proceeds", ev_lower))
                if "saving" in ev_lower and from_sale:  # both sources: savings + net sale proceeds
                    return float(tl_res["property_purchase_reconciliation"]["total_verified_liquid_wealth_hkd"])
                if "saving" in ev_lower and "opening_salary_savings_hkd" in fields:
                    return float(fields["opening_salary_savings_hkd"])
                if from_sale:
                    net = tl_res["property_sale_analysis"]["net_sale_proceeds_hkd"]
                    if net:
                        return float(net)
                return float(tl_res["property_purchase_reconciliation"]["total_verified_liquid_wealth_hkd"])
            if "purchase_price_hkd" in fields and claim.amount == float(fields["purchase_price_hkd"]):
                return float(fields["purchase_price_hkd"])
        return None

    @staticmethod
    def _build_plain_text_context(packet: ClientPacket, toolbox: VerificationToolbox) -> str:
        docs_text = []
        for d in packet.documents:
            spans_str = "\n".join(f"  - [{s.span_id}] ({s.section_label}): {s.text}" for s in d.spans)
            docs_text.append(
                f"DOCUMENT {d.evidence_id} ({d.doc_type.value} — {d.title}):\n{d.raw_text}\nINDEXED SPANS:\n{spans_str}"
            )
        comp_str = json.dumps(toolbox._companies, indent=2)
        prop_str = json.dumps(toolbox._properties, indent=2)
        return (
            f"CLIENT NARRATIVE:\n{packet.declaration_narrative}\n\n"
            + "\n\n".join(docs_text)
            + f"\n\nMOCK COMPANY REGISTRY:\n{comp_str}\n\nMOCK LAND REGISTRY:\n{prop_str}"
        )

    @staticmethod
    def _parse_llm_findings(
        resp_json: Dict[str, Any],
        target_claims: List[AtomicClaim],
        consistency_By_claim: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[ClaimFinding]:
        claim_map = {c.claim_id: c for c in target_claims}
        raw_list = resp_json.get("findings", [])
        findings: List[ClaimFinding] = []

        for item in raw_list:
            cid = str(item.get("claim_id", ""))
            if cid not in claim_map:
                continue
            c_obj = claim_map[cid]
            raw_status = str(item.get("status", "unresolved")).lower().strip()
            if raw_status not in ("supported", "unresolved", "potential_red_flag"):
                raw_status = "unresolved"

            arith: Optional[ArithmeticCheckResult] = None
            if consistency_By_claim and cid in consistency_By_claim:
                chk = consistency_By_claim[cid]
                arith = ArithmeticCheckResult(
                    check_name=chk["check_name"],
                    expected_value=float(chk["claimed_value"]),
                    observed_value=float(chk["evidence_value"]),
                    relative_diff_pct=float(chk["relative_diff_pct"]),
                    within_tolerance=bool(chk["within_tolerance"]),
                    formula_used=str(chk["formula_used"]),
                )
            elif item.get("expected_value") is not None and item.get("observed_value") is not None:
                exp_v = float(item["expected_value"])
                obs_v = float(item["observed_value"])
                denom = abs(exp_v) if abs(exp_v) > 0 else 1.0
                diff_p = round(abs(obs_v - exp_v) / denom * 100.0, 2)
                arith = ArithmeticCheckResult(
                    check_name=f"LLM arithmetic for {cid}",
                    expected_value=exp_v,
                    observed_value=obs_v,
                    relative_diff_pct=diff_p,
                    within_tolerance=bool(item.get("within_tolerance", diff_p <= 5.0)),
                    formula_used="LLM-estimated comparison",
                )

            findings.append(
                ClaimFinding(
                    claim_id=cid,
                    extracted_claim=c_obj,
                    status=VerificationStatus(raw_status),
                    rationale=str(item.get("rationale", "")),
                    cited_evidence_ids=[str(x) for x in item.get("cited_evidence_ids", [])],
                    cited_span_ids=[str(x) for x in item.get("cited_span_ids", [])],
                    missing_evidence_explanation=item.get("missing_evidence_explanation"),
                    arithmetic_check=arith,
                )
            )
        return findings

    @staticmethod
    def _render_onboarding_memo(packet: ClientPacket, state: CaseState) -> str:
        lines = [
            f"# Auditable Source-of-Wealth Onboarding Brief — Case `{packet.case_id}`",
            f"- **Client ID**: `{packet.client_id}` (`{packet.client_name_masked}`)",
            f"- **System Variant**: `{state.system_variant}` | **Model**: `{state.model_id}`",
            f"- **Citation & Completion Gate Passed**: `{state.gate_passed}`",
            "",
            "## Findings Summary",
        ]
        for f in state.findings:
            lines.append(
                f"- **`{f.claim_id}` [{f.status.value.upper()}]**: {f.extracted_claim.asserted_event}"
            )
            lines.append(f"  - *Cited Evidence*: `{f.cited_evidence_ids}` | *Spans*: `{f.cited_span_ids}`")
            if f.arithmetic_check:
                lines.append(f"  - *Arithmetic Check*: `{f.arithmetic_check.formula_used}`")
            if f.missing_evidence_explanation:
                lines.append(f"  - *Missing Support*: {f.missing_evidence_explanation}")
            lines.append(f"  - *Rationale*: {f.rationale}")
        lines.append("")
        lines.append(
            "> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. "
            "The agent never approves or rejects client onboarding; final decision rests with the human compliance officer."
        )
        return "\n".join(lines)
