# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_02`
- **Client ID**: `CLIENT_HK_002` (`LUI_T_H`)
- **System Variant**: `A` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_02_C1` [SUPPORTED]**: Employed as Operations Director at Pacific Quantum Logistics Limited since January 2020
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03', 'MOCK_CR-2410988']` | *Spans*: `['DOC1_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Payslip DOC1_S1 shows LUI_T_H as Operations Director at Pacific Quantum Logistics Limited (CR-2410988) with Date Joined 15 January 2020, consistent with employment since January 2020. Registry confirms the company is Live.
- **`DEV_02_C2` [POTENTIAL_RED_FLAG]**: Annual employment income of HKD 2,400,000 for the 2024/25 tax year
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03', 'DOC2_IRD_2024_25']` | *Spans*: `['DOC1_S2', 'DOC2_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Payslip YTD gross salary (DOC1_S2) states HKD 2,400,000, but the IRD assessment (DOC2_S2) reports total assessable employment income (IR56B) of only HKD 960,000 for the same period. The 60% discrepancy far exceeds the +/-5.0% tolerance, indicating conflicting income evidence.
- **`DEV_02_C3` [POTENTIAL_RED_FLAG]**: Accumulated HKD 4,200,000 in personal salary savings over five years
  - *Cited Evidence*: `['DOC4_BANK_STMT_2025_Q3', 'DOC1_PAYSLIP_2025_03']` | *Spans*: `['DOC4_S1', 'DOC4_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Bank statement opening accumulated salary savings balance (DOC4_S1) is only HKD 2,150,000 as of 01/07/2025, versus the asserted HKD 4,200,000. The gap is bridged by an unidentified third-party cashiers order deposit of HKD 6,300,000 (DOC4_S2), which is not salary savings. Savings do not reconcile within tolerance.
- **`DEV_02_C4` [SUPPORTED]**: Purchase of Flat A, 26/F, Taikoo Shing for HKD 16,800,000 with an HKD 8,400,000 mortgage from Standard Chartered Bank
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE', 'MOCK_PR-HK-9204']` | *Spans*: `['DOC3_S1', 'DOC3_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Assignment DOC3_S1 shows purchase price HKD 16,800,000 with completion 01/08/2025; DOC3_S2 shows a first legal charge of HKD 8,400,000 from Standard Chartered Bank (HK) Limited. Land registry PR-HK-9204 corroborates price, lender, and mortgage principal.
- **`DEV_02_C5` [POTENTIAL_RED_FLAG]**: Equity down payment of HKD 8,400,000 for Taikoo Shing funded from personal salary savings
  - *Cited Evidence*: `['DOC4_BANK_STMT_2025_Q3', 'DOC3_TAIKOO_PURCHASE']` | *Spans*: `['DOC4_S1', 'DOC4_S2', 'DOC4_S3']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Equity of HKD 8,400,000 was debited (DOC4_S3), but opening salary savings were only HKD 2,150,000 (DOC4_S1). The shortfall was covered by an unidentified third-party cashiers order deposit of HKD 6,300,000 (DOC4_S2), not personal salary savings. The claim that equity was funded from salary savings is contradicted by the bank statement.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
