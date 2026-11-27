# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_02`
- **Client ID**: `CLIENT_HK_002` (`LUI_T_H`)
- **System Variant**: `B` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_02_C1` [SUPPORTED]**: Employed as Operations Director at Pacific Quantum Logistics Limited since January 2020
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03']` | *Spans*: `['DOC1_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Payslip DOC1_S1 confirms position 'Operations Director' at Pacific Quantum Logistics Limited (CR-2410988) with 'Date Joined: 15 January 2020', consistent with employment since January 2020. Company registry MOCK_COMPANY_REGISTRY:CR-2410988 confirms the entity is live with no timeline conflict.
- **`DEV_02_C2` [POTENTIAL_RED_FLAG]**: Annual employment income of HKD 2,400,000 for the 2024/25 tax year
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03', 'DOC2_IRD_2024_25']` | *Spans*: `['DOC1_S2', 'DOC2_S2']`
  - *Arithmetic Check*: `|960,000.00 - 2,400,000.00| / |2,400,000.00| = 60.00% (threshold: <= 5.0%)`
  - *Rationale*: Payslip DOC1_S2 shows YTD gross of HKD 2,400,000, but the IRD Salaries Tax Assessment DOC2_S2 reports employer-reported assessable income (IR56B) of only HKD 960,000 for 2024/25. The 60.0% discrepancy far exceeds the 5.0% tolerance, indicating a conflict between the declared income and the IRD filing.
- **`DEV_02_C3` [POTENTIAL_RED_FLAG]**: Accumulated HKD 4,200,000 in personal salary savings over five years
  - *Cited Evidence*: `['DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC4_S1']`
  - *Arithmetic Check*: `|2,150,000.00 - 4,200,000.00| / |4,200,000.00| = 48.81% (threshold: <= 5.0%)`
  - *Rationale*: Bank statement DOC4_S1 shows opening accumulated salary savings of only HKD 2,150,000 as of 01/07/2025, versus the claimed HKD 4,200,000. The 48.81% shortfall exceeds the 5.0% tolerance. Additionally, the calculator's max plausible savings (HKD 2,244,000) based on IRD-assessed income cannot support the claimed figure.
- **`DEV_02_C4` [SUPPORTED]**: Purchase of Flat A, 26/F, Taikoo Shing for HKD 16,800,000 with an HKD 8,400,000 mortgage from Standard Chartered Bank
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE']` | *Spans*: `['DOC3_S1', 'DOC3_S2']`
  - *Arithmetic Check*: `|16,800,000.00 - 16,800,000.00| / |16,800,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: Assignment DOC3_S1 confirms purchase price of HKD 16,800,000 for Flat A, 26/F, Taikoo Shing (PR-HK-9204), and DOC3_S2 confirms the HKD 8,400,000 first legal charge in favour of Standard Chartered Bank (HK) Limited. Land registry MOCK_LAND_REGISTRY:PR-HK-9204 corroborates the acquisition price, mortgage lender, and principal with owner verification true.
- **`DEV_02_C5` [POTENTIAL_RED_FLAG]**: Equity down payment of HKD 8,400,000 for Taikoo Shing funded from personal salary savings
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE', 'DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC3_S2', 'DOC4_S1', 'DOC4_S2', 'DOC4_S3']`
  - *Arithmetic Check*: `|2,150,000.00 - 8,400,000.00| / |8,400,000.00| = 74.40% (threshold: <= 5.0%)`
  - *Rationale*: DOC3_S2 confirms HKD 8,400,000 equity paid at completion, but DOC4_S1 shows only HKD 2,150,000 in accumulated salary savings. DOC4_S2 reveals an unidentified third-party cashier's order deposit of HKD 6,300,000 on 18/07/2025, and DOC4_S3 shows the HKD 8,400,000 equity debit. The funding gap of HKD 6,250,000 (74.4% of equity) exceeds the 5.0% tolerance, and the equity was not funded from personal salary savings as claimed.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
