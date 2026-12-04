from __future__ import annotations

from typing import Dict

from src.schemas import SourceType

PLAYBOOKS: Dict[SourceType, str] = {
    SourceType.EMPLOYMENT: (
        "PLAYBOOK [EMPLOYMENT INCOME & SAVINGS ACCUMULATION]:\n"
        "1. Call `lookup_company` to verify the employer exists in the Companies Registry and that its "
        "incorporation date precedes the claimed employment start year. For an employment-existence/role/tenure claim "
        "(no dollar amount), classify as `supported` when the company is active and incorporated before the claimed "
        "start year AND the current-year IRD tax assessment or payroll statement names that employer (an annual IRD "
        "assessment covering only the latest tax year is normal and does not contradict or leave multi-year tenure "
        "unverified). Do not flag an employment-existence claim for a salary-amount conflict covered by another claim.\n"
        "2. Call `parse_document` on `tax_assessment` (IRD IRC 6401), `payslip`, and `bank_statement`.\n"
        "3. Call `check_consistency` comparing claimed salary against the official IRD tax assessment "
        "(tolerance: +/-5.0%). If payslip and IRD assessment conflict by >5%, prioritize the IRD conflict "
        "and classify the salary claim as `potential_red_flag`.\n"
        "4. If accumulated salary savings are claimed, call `calc_wealth_timeline` to deduct IRD Salaries Tax "
        "and check whether the implied post-tax savings rate is plausible (<=55% benchmark). When calling "
        "`check_consistency` for claimed salary savings, set `claimed_value` = claimed savings and `evidence_value` = "
        "the documented bank opening savings balance (`opening_salary_savings_hkd`) whenever present in the bank "
        "statement (only fall back to `expected_savings_at_assumed_rate_hkd` if no bank savings balance is documented).\n"
        "5. If a claim asserts a bonus or income item whose corroborating filing is pending or absent from the packet "
        "(e.g., IRD notice remarks that the bonus filing/amendment is outstanding and no bank credit appears), or "
        "specifically asks for missing corroborating documents (such as missing IRD tax assessments or missing bank "
        "payroll statements), classify it as `unresolved` (NOT `potential_red_flag`, and do not compare against 0) "
        "and name the exact missing document."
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
        "Distinguish purchase-price/mortgage claims from equity-funding claims:\n"
        "1. For a PURCHASE PRICE & MORTGAGE claim (asserting the property address, price, and mortgage lender/principal): "
        "call `lookup_property` and inspect `property_assignment` to confirm Purchase Price and Mortgage Principal, and "
        "check consistency against the assignment. If price and mortgage match within +/-5.0%, classify this claim as "
        "`supported` — do NOT flag it for an equity funding gap that belongs to a separate equity-funding claim.\n"
        "2. For an EQUITY DOWN-PAYMENT / FUNDING-SOURCE claim: call `calc_wealth_timeline` to compute Required Equity "
        "Down Payment = Purchase Price - Mortgage Principal and Total Verified Liquid Wealth (verified bank salary "
        "savings + verified property sale net proceeds), then call `check_consistency` with `claimed_value` = claimed "
        "equity and `evidence_value` = `total_verified_liquid_wealth_hkd` (NOT the bank CHATS debit or completion "
        "statement equity paid).\n"
        "3. If an unexplained funding gap >5% of required equity exists (or is covered by an unidentified third-party "
        "cashier's order or unexplained cash deposit), classify the equity-funding claim as `potential_red_flag`."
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
