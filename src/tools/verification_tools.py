from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.schemas import ClientPacket

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_COMPANY_REG_PATH = ROOT_DIR / "data" / "registries" / "mock_company_registry.json"
DEFAULT_LAND_REG_PATH = ROOT_DIR / "data" / "registries" / "mock_land_registry.json"
DEFAULT_POLICY_PATH = ROOT_DIR / "data" / "policy" / "aml_sow_policy_corpus.json"
DEFAULT_PUBLIC_RECORDS_PATH = ROOT_DIR / "data" / "registries" / "mock_public_records.json"


class VerificationToolbox:
    """Bounded, read-only deterministic verification tools for SoW claims (Section 3.1)."""

    def __init__(
        self,
        packet: ClientPacket,
        company_registry_path: Path = DEFAULT_COMPANY_REG_PATH,
        land_registry_path: Path = DEFAULT_LAND_REG_PATH,
        policy_corpus_path: Path = DEFAULT_POLICY_PATH,
        public_records_path: Path = DEFAULT_PUBLIC_RECORDS_PATH,
        numeric_tolerance_pct: float = 5.0,
        max_plausible_savings_rate: float = 0.55,
    ) -> None:
        self.packet = packet
        self.numeric_tolerance_pct = numeric_tolerance_pct
        self.max_plausible_savings_rate = max_plausible_savings_rate

        self._companies: List[Dict[str, Any]] = json.loads(
            company_registry_path.read_text(encoding="utf-8")
        ).get("companies", [])
        self._properties: List[Dict[str, Any]] = json.loads(
            land_registry_path.read_text(encoding="utf-8")
        ).get("properties", [])
        # generated test cases carry their own registry records (see src/registries.py)
        if company_registry_path == DEFAULT_COMPANY_REG_PATH and land_registry_path == DEFAULT_LAND_REG_PATH:
            from src.registries import load_registries
            self._companies, self._properties, _ = load_registries(getattr(packet, "split", "dev"))
        self._policies: List[Dict[str, Any]] = json.loads(
            policy_corpus_path.read_text(encoding="utf-8")
        ).get("policies", [])
        self._public_records: List[Dict[str, Any]] = (
            json.loads(public_records_path.read_text(encoding="utf-8")).get("records", [])
            if public_records_path.exists()
            else []
        )

    # ------------------------------------------------------------------
    # Tool 1: parse_document
    # ------------------------------------------------------------------
    def parse_document(
        self,
        evidence_id: Optional[str] = None,
        doc_type: Optional[str] = None,
        query_keyword: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Retrieve pre-extracted text, spans, and structured fields from client documents."""
        matched_docs = []
        for doc in self.packet.documents:
            if evidence_id and doc.evidence_id.lower() != evidence_id.lower():
                continue
            if doc_type and doc.doc_type.value.lower() != doc_type.lower():
                continue

            spans_out = []
            for s in doc.spans:
                if query_keyword and query_keyword.lower() not in s.text.lower():
                    continue
                spans_out.append(
                    {
                        "span_id": s.span_id,
                        "section_label": s.section_label,
                        "text": s.text,
                        "char_range": [s.start_char, s.end_char],
                    }
                )

            if query_keyword and not spans_out and query_keyword.lower() not in doc.raw_text.lower():
                continue

            matched_docs.append(
                {
                    "evidence_id": doc.evidence_id,
                    "doc_type": doc.doc_type.value,
                    "title": doc.title,
                    "issue_date": doc.issue_date,
                    "structured_fields": doc.structured_fields,
                    "spans": spans_out if spans_out else [
                        {
                            "span_id": s.span_id,
                            "section_label": s.section_label,
                            "text": s.text,
                            "char_range": [s.start_char, s.end_char],
                        }
                        for s in doc.spans
                    ],
                }
            )

        return {
            "tool": "parse_document",
            "matched_count": len(matched_docs),
            "documents": matched_docs,
        }

    # ------------------------------------------------------------------
    # Tool 2: lookup_company
    # ------------------------------------------------------------------
    def lookup_company(
        self,
        company_name: Optional[str] = None,
        cr_number: Optional[str] = None,
        claimed_employment_start_year: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Look up company registration details and check employment date compatibility."""
        results = []
        for comp in self._companies:
            cr_match = cr_number and comp["cr_number"].lower() == cr_number.lower()
            name_match = company_name and (
                company_name.lower() in comp["company_name_en"].lower()
                or comp["company_name_en"].lower() in company_name.lower()
            )
            if cr_match or name_match:
                inc_year = int(comp["incorporation_date"].split("-")[0])
                timeline_conflict = False
                conflict_reason = None
                if claimed_employment_start_year is not None and claimed_employment_start_year < inc_year:
                    timeline_conflict = True
                    conflict_reason = (
                        f"Claimed employment start year ({claimed_employment_start_year}) precedes "
                        f"official incorporation date ({comp['incorporation_date']})."
                    )
                results.append(
                    {
                        **comp,
                        "registry_source_id": f"MOCK_COMPANY_REGISTRY:{comp['cr_number']}",
                        "timeline_conflict": timeline_conflict,
                        "conflict_reason": conflict_reason,
                    }
                )

        return {
            "tool": "lookup_company",
            "found": len(results) > 0,
            "records": results,
        }

    # ------------------------------------------------------------------
    # Tool 3: lookup_property
    # ------------------------------------------------------------------
    def lookup_property(
        self,
        property_id: Optional[str] = None,
        address_query: Optional[str] = None,
        expected_owner_or_vendor: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Look up land registry title, consideration, mortgage, and ownership match."""
        results = []
        # Address matching ranks properties by shared *distinctive* words (estate / street names), ignoring
        # generic words ("flat", "tower", "hong kong", ...) that every address contains.
        generic = {"flat", "tower", "block", "floor", "hong", "kong", "kowloon", "island", "road", "street", "new",
                   "territories", "phase", "house", "court", "building", "with", "from", "purchase", "sale", "sold",
                   "mortgage", "proceeds", "funded", "equity", "salary", "savings", "client", "personal", "account"}
        q_toks = {t for t in re.findall(r"[a-z0-9']{4,}", (address_query or "").lower())
                  if t not in generic and not t.isdigit()}
        scores = {p["property_id"]: len(q_toks & set(re.findall(r"[a-z0-9']{4,}", p["address"].lower())))
                  for p in self._properties}
        # a full address quoted in the query identifies the flat exactly (several flats share an estate name)
        exact = {p["property_id"] for p in self._properties
                 if address_query and p["address"].lower().split(", hong kong")[0] in address_query.lower()}
        best = max(scores.values(), default=0)
        for prop in self._properties:
            id_match = property_id and prop["property_id"].lower() == property_id.lower()
            addr_match = bool(address_query) and (prop["property_id"] in exact if exact else
                                                  best > 0 and scores[prop["property_id"]] == best)
            if id_match or addr_match:
                owner_match = True
                ownership_warning = None
                if expected_owner_or_vendor:
                    target = expected_owner_or_vendor.lower()
                    curr = (prop.get("current_registered_owner") or "").lower()
                    prev = (prop.get("previous_owner") or "").lower()
                    if target not in curr and target not in prev:
                        owner_match = False
                        ownership_warning = (
                            f"Client '{expected_owner_or_vendor}' is neither current owner "
                            f"('{prop.get('current_registered_owner')}') nor previous owner "
                            f"('{prop.get('previous_owner')}') on Land Registry record {prop['property_id']}."
                        )
                results.append(
                    {
                        **prop,
                        "registry_source_id": f"MOCK_LAND_REGISTRY:{prop['property_id']}",
                        "owner_or_vendor_verified": owner_match,
                        "ownership_warning": ownership_warning,
                    }
                )

        return {
            "tool": "lookup_property",
            "found": len(results) > 0,
            "records": results,
        }

    # ------------------------------------------------------------------
    # Tool 4: calc_wealth_timeline
    # ------------------------------------------------------------------
    def calc_wealth_timeline(
        self,
        annual_gross_salary_hkd: float = 0.0,
        annual_tax_payable_hkd: Optional[float] = None,
        tenure_years: float = 1.0,
        assumed_savings_rate: float = 0.35,
        claimed_accumulated_savings_hkd: Optional[float] = None,
        documented_bank_savings_hkd: Optional[float] = None,
        property_sale_gross_hkd: float = 0.0,
        redeemed_mortgage_hkd: float = 0.0,
        property_purchase_price_hkd: float = 0.0,
        new_mortgage_principal_hkd: float = 0.0,
    ) -> Dict[str, Any]:
        """Deterministic Python calculator for post-tax salary savings, net sale proceeds, and property equity funding."""
        # 1. Post-tax salary & savings rate calculation
        effective_tax_hkd = (
            annual_tax_payable_hkd
            if annual_tax_payable_hkd is not None
            else round(annual_gross_salary_hkd * 0.15, 2)
        )
        annual_net_income_hkd = max(0.0, annual_gross_salary_hkd - effective_tax_hkd)
        cumulative_net_income_hkd = round(annual_net_income_hkd * tenure_years, 2)
        expected_savings_at_rate_hkd = round(cumulative_net_income_hkd * assumed_savings_rate, 2)
        max_plausible_savings_hkd = round(
            cumulative_net_income_hkd * self.max_plausible_savings_rate, 2
        )

        implied_savings_rate = (
            round(claimed_accumulated_savings_hkd / cumulative_net_income_hkd, 4)
            if (claimed_accumulated_savings_hkd is not None and cumulative_net_income_hkd > 0)
            else None
        )

        savings_rate_plausible = True
        savings_flags: List[str] = []
        if implied_savings_rate is not None and implied_savings_rate > self.max_plausible_savings_rate:
            savings_rate_plausible = False
            savings_flags.append(
                f"Implied post-tax savings rate ({implied_savings_rate * 100:.1f}%) exceeds maximum "
                f"plausible benchmark ({self.max_plausible_savings_rate * 100:.1f}%)."
            )

        if (
            claimed_accumulated_savings_hkd is not None
            and documented_bank_savings_hkd is not None
            and claimed_accumulated_savings_hkd > 0
        ):
            bank_diff_pct = (
                abs(documented_bank_savings_hkd - claimed_accumulated_savings_hkd)
                / claimed_accumulated_savings_hkd
                * 100.0
            )
            if bank_diff_pct > self.numeric_tolerance_pct:
                savings_rate_plausible = False
                savings_flags.append(
                    f"Documented bank salary savings (HKD {documented_bank_savings_hkd:,.2f}) differs from "
                    f"claimed salary savings (HKD {claimed_accumulated_savings_hkd:,.2f}) by {bank_diff_pct:.2f}% "
                    f"(> {self.numeric_tolerance_pct}% tolerance)."
                )

        # 2. Property sale net proceeds
        net_sale_proceeds_hkd = round(max(0.0, property_sale_gross_hkd - redeemed_mortgage_hkd), 2)

        # 3. Property purchase equity requirement & funding gap reconciliation
        required_equity_hkd = round(
            max(0.0, property_purchase_price_hkd - new_mortgage_principal_hkd), 2
        )
        verified_salary_savings_used = (
            documented_bank_savings_hkd
            if documented_bank_savings_hkd is not None
            else expected_savings_at_rate_hkd
        )
        total_verified_liquid_wealth_hkd = round(
            verified_salary_savings_used + net_sale_proceeds_hkd, 2
        )
        unexplained_funding_gap_hkd = round(
            max(0.0, required_equity_hkd - total_verified_liquid_wealth_hkd), 2
        )
        funding_gap_pct = (
            round(unexplained_funding_gap_hkd / required_equity_hkd * 100.0, 2)
            if required_equity_hkd > 0
            else 0.0
        )
        funding_reconciled = funding_gap_pct <= self.numeric_tolerance_pct

        return {
            "tool": "calc_wealth_timeline",
            "post_tax_salary_analysis": {
                "annual_gross_salary_hkd": annual_gross_salary_hkd,
                "annual_tax_payable_hkd": effective_tax_hkd,
                "annual_net_after_tax_hkd": annual_net_income_hkd,
                "tenure_years": tenure_years,
                "cumulative_net_after_tax_hkd": cumulative_net_income_hkd,
                "assumed_savings_rate": assumed_savings_rate,
                "expected_savings_at_assumed_rate_hkd": expected_savings_at_rate_hkd,
                "max_plausible_savings_hkd": max_plausible_savings_hkd,
                "claimed_accumulated_savings_hkd": claimed_accumulated_savings_hkd,
                "documented_bank_savings_hkd": documented_bank_savings_hkd,
                "implied_post_tax_savings_rate": implied_savings_rate,
                "savings_plausible_and_verified": savings_rate_plausible,
                "savings_warnings": savings_flags,
            },
            "property_sale_analysis": {
                "gross_sale_price_hkd": property_sale_gross_hkd,
                "redeemed_mortgage_hkd": redeemed_mortgage_hkd,
                "net_sale_proceeds_hkd": net_sale_proceeds_hkd,
            },
            "property_purchase_reconciliation": {
                "purchase_price_hkd": property_purchase_price_hkd,
                "new_mortgage_principal_hkd": new_mortgage_principal_hkd,
                "required_equity_down_payment_hkd": required_equity_hkd,
                "total_verified_liquid_wealth_hkd": total_verified_liquid_wealth_hkd,
                "unexplained_funding_gap_hkd": unexplained_funding_gap_hkd,
                "funding_gap_pct_of_equity": funding_gap_pct,
                "within_5pct_tolerance": funding_reconciled,
            },
        }

    # ------------------------------------------------------------------
    # Tool 5: check_consistency
    # ------------------------------------------------------------------
    def check_consistency(
        self,
        check_name: str,
        claimed_value: float,
        evidence_value: float,
        tolerance_pct: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Deterministic numeric consistency check with +/- 5% default tolerance."""
        tol = tolerance_pct if tolerance_pct is not None else self.numeric_tolerance_pct
        denom = abs(claimed_value) if abs(claimed_value) > 0 else 1.0
        abs_diff = abs(evidence_value - claimed_value)
        rel_diff_pct = round((abs_diff / denom) * 100.0, 2)
        within_tol = rel_diff_pct <= tol

        return {
            "tool": "check_consistency",
            "check_name": check_name,
            "claimed_value": claimed_value,
            "evidence_value": evidence_value,
            "absolute_difference": round(abs_diff, 2),
            "relative_diff_pct": rel_diff_pct,
            "tolerance_pct": tol,
            "within_tolerance": within_tol,
            "recommended_status": "supported" if within_tol else "potential_red_flag",
            "formula_used": f"|{evidence_value:,.2f} - {claimed_value:,.2f}| / |{claimed_value:,.2f}| = {rel_diff_pct:.2f}% (threshold: <= {tol:.1f}%)",
        }

    # ------------------------------------------------------------------
    # Tool 6: search_policy
    # ------------------------------------------------------------------
    def search_policy(self, query: str, top_k: int = 2) -> Dict[str, Any]:
        """Keyword/lexical retrieval over the versioned HKMA AML/SoW guidance corpus."""
        query_tokens = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
        scored = []
        for pol in self._policies:
            haystack = f"{pol['title']} {pol['text']}".lower()
            hay_tokens = set(re.findall(r"[a-z0-9]{3,}", haystack))
            overlap = len(query_tokens & hay_tokens)
            scored.append((overlap, pol))

        scored.sort(key=lambda x: x[0], reverse=True)
        top_matches = [item[1] for item in scored[:top_k]]
        return {
            "tool": "search_policy",
            "query": query,
            "results": top_matches,
        }

    # ------------------------------------------------------------------
    # Tool 7: lookup_public_records
    # ------------------------------------------------------------------
    def lookup_public_records(
        self,
        subject: Optional[str] = None,
        kind: Optional[str] = None,
        record_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Search the mock public-records registry (court cases, bankruptcy, enforcement, news).

        Matches on the subject's id or name, the record id, and optionally the record kind
        (court_case | bankruptcy | enforcement_action | news_article).
        """
        results = []
        q = (subject or "").lower()
        for rec in self._public_records:
            if record_id and rec.get("record_id") != record_id:
                continue
            if kind and rec.get("kind") != kind:
                continue
            hay = f"{rec.get('subject_id', '')} {rec.get('subject_name', '')}".lower()
            if subject and q not in hay:
                continue
            results.append({
                **rec,
                "registry_source_id": f"PUB:{rec.get('record_id')}",
            })
        return {
            "tool": "lookup_public_records",
            "found": len(results) > 0,
            "records": results,
        }
