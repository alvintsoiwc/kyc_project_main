from __future__ import annotations

from typing import Dict

from src.schemas import SourceType

PLAYBOOKS: Dict[SourceType, str] = {
    SourceType.EMPLOYMENT: (
        "PLAYBOOK [EMPLOYMENT INCOME & SAVINGS ACCUMULATION]:\n"
        "1. Call `lookup_company` to verify the employer exists in the Companies Registry and that its "
        "incorporation date precedes the claimed employment start year.\n"
        "2. Call `parse_document` on `tax_assessment` (IRD IRC 6401), `payslip`, and `bank_statement`.\n"
        "3. Call `check_consistency` comparing claimed salary against the official IRD tax assessment "
        "(tolerance: +/-5.0%). If payslip and IRD assessment conflict by >5%, prioritize the IRD conflict "
        "and classify as `potential_red_flag`.\n"
        "4. If accumulated salary savings are claimed, call `calc_wealth_timeline` to deduct IRD Salaries Tax "
        "and verify whether the implied post-tax savings rate is plausible (<=55% benchmark) and matches "
        "documented bank savings within +/-5.0%.\n"
        "5. If a claim specifically asks for missing corroborating documents (such as missing IRD tax assessments, "
        "missing bank payroll statements, or a pending bonus IR56B filing), classify that document-availability "
        "claim as `unresolved` (even if the employer itself has registry issues) and name the exact missing document."
    ),
    SourceType.PROPERTY_SALE: (
        "PLAYBOOK [PROPERTY SALE PROCEEDS]:\n"
        "1. Call `lookup_property` to verify the client was the registered owner/vendor on the Land Registry "
        "chain of title (`previous_owner` or `current_registered_owner`). If owned by an unrelated third party, "
        "classify as `potential_red_flag`.\n"
        "2. Call `parse_document` on `property_assignment` (solicitor completion statement) and `bank_statement`.\n"
        "3. Call `calc_wealth_timeline` to reconcile Gross Sale Price minus Redeemed Mortgage = Net Sale Proceeds.\n"
        "4. Verify that net proceeds were credited to the client's bank account within +/-5.0% tolerance."
    ),
    SourceType.PROPERTY_PURCHASE: (
        "PLAYBOOK [PROPERTY PURCHASE & EQUITY FUNDING RECONCILIATION]:\n"
        "1. Call `lookup_property` and `parse_document` (`property_assignment`) to confirm Purchase Price and "
        "Mortgage Principal.\n"
        "2. Call `calc_wealth_timeline` to compute Required Equity Down Payment = Purchase Price - Mortgage Principal, "
        "and compare against Total Verified Liquid Wealth (verified bank salary savings + verified property sale net proceeds).\n"
        "3. If an unexplained funding gap >5% of required equity exists (or is covered by an unidentified third-party "
        "cashier's order), classify as `potential_red_flag`."
    ),
    SourceType.BUSINESS_SALE: (
        "PLAYBOOK [BUSINESS / SHAREHOLDING SALE PROCEEDS]:\n"
        "1. Call `lookup_company` to confirm the company exists, its incorporation date fits the claimed founding date, "
        "and the client is a director/owner.\n"
        "2. Read the share purchase agreement and the bank statement; call `check_consistency` comparing the claimed sale "
        "price with the amount actually received (+/-5.0%).\n"
        "3. Screen the purchaser, the ordering customer and every bank in the payment chain against sanctions lists "
        "(OFAC SDN / UN). Any match with a designated person or entity is a `potential_red_flag` even when the amounts "
        "reconcile, and must be escalated."
    ),
    SourceType.INVESTMENT_INCOME: (
        "PLAYBOOK [INVESTMENT HOLDINGS & DIVIDEND INCOME]:\n"
        "1. Read the brokerage/custody statement: holding size, how the shares were acquired, and income received.\n"
        "2. Corroborate the issuer and its per-share dividend against the issuer's public filings (e.g. SEC EDGAR "
        "10-K XBRL data), then call `check_consistency`: shares x dividend per share vs. the dividends received.\n"
        "3. A claimed insider role at a listed company (director, officer, >10% holder) must appear in the "
        "regulator's public filings (SEC Forms 3/4/5, proxy statement; HKEX disclosure of interests). If the role is "
        "absent from the filings or contradicted by the custody records, classify as `potential_red_flag`."
    ),
}
