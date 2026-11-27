# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_02`
- **Client ID**: `CLIENT_HK_002` (`LUI_T_H`)
- **System Variant**: `C` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_02_C1` [SUPPORTED]**: Employed as Operations Director at Pacific Quantum Logistics Limited since January 2020
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03']` | *Spans*: `['DOC1_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Payslip header (DOC1_S1) states 'Date Joined: 15 January 2020' and position 'Operations Director' at Pacific Quantum Logistics Limited (CR-2410988). Company registry (MOCK_COMPANY_REGISTRY:CR-2410988) confirms incorporation on 2018-07-19, which precedes the claimed 2020 start year, and company status is Live with no timeline conflict.
- **`DEV_02_C2` [POTENTIAL_RED_FLAG]**: Annual employment income of HKD 2,400,000 for the 2024/25 tax year
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03', 'DOC2_IRD_2024_25']` | *Spans*: `['DOC1_S2', 'DOC2_S2']`
  - *Arithmetic Check*: `|960,000.00 - 2,400,000.00| / |2,400,000.00| = 60.00% (threshold: <= 5.0%)`
  - *Rationale*: Claimed annual income of HKD 2,400,000 conflicts with the IRD IRC 6401 assessment (DOC2_S2) reporting IR56B assessable employment income of HKD 960,000 for 2024/25. The payslip (DOC1_S2) shows YTD gross of HKD 2,400,000, but per playbook the IRD conflict (>5%, here 60.0%) takes priority and is classified as a potential red flag.
- **`DEV_02_C3` [POTENTIAL_RED_FLAG]**: Accumulated HKD 4,200,000 in personal salary savings over five years
  - *Cited Evidence*: `['DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC4_S1']`
  - *Arithmetic Check*: `|2,150,000.00 - 4,200,000.00| / |4,200,000.00| = 48.81% (threshold: <= 5.0%)`
  - *Rationale*: Claimed accumulated salary savings of HKD 4,200,000 conflicts with documented bank salary savings of HKD 2,150,000 (DOC4_S1), a 48.81% variance beyond the 5% tolerance. Additionally, the calc_wealth_timeline post-tax analysis based on the IRD-assessed income of HKD 960,000 yields a maximum plausible savings of HKD 2,244,000, which cannot support the claimed HKD 4,200,000.
- **`DEV_02_C4` [SUPPORTED]**: Purchase of Flat A, 26/F, Taikoo Shing for HKD 16,800,000 with an HKD 8,400,000 mortgage from Standard Chartered Bank
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE']` | *Spans*: `['DOC3_S1', 'DOC3_S2']`
  - *Arithmetic Check*: `|16,800,000.00 - 16,800,000.00| / |16,800,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: Assignment (DOC3_S1) confirms purchase price HKD 16,800,000 and (DOC3_S2) confirms first legal charge of HKD 8,400,000 in favour of Standard Chartered Bank (HK) Limited. Land Registry record MOCK_LAND_REGISTRY:PR-HK-9204 matches acquisition price, mortgage principal, lender, and acquisition date 2025-08-01, with owner_or_vendor_verified true.
- **`DEV_02_C5` [POTENTIAL_RED_FLAG]**: Equity down payment of HKD 8,400,000 for Taikoo Shing funded from personal salary savings
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE', 'DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC3_S2', 'DOC4_S1', 'DOC4_S2', 'DOC4_S3']`
  - *Arithmetic Check*: `|2,150,000.00 - 8,400,000.00| / |8,400,000.00| = 74.40% (threshold: <= 5.0%)`
  - *Rationale*: Required equity of HKD 8,400,000 (DOC3_S2) cannot be funded from verified salary savings of HKD 2,150,000 (DOC4_S1). The equity debit of HKD 8,400,000 (DOC4_S3) was only possible because of an unidentified third-party cashiers order deposit of HKD 6,300,000 (DOC4_S2). calc_wealth_timeline shows an unexplained funding gap of HKD 6,250,000 (74.4% of required equity), far exceeding the 5% tolerance.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
