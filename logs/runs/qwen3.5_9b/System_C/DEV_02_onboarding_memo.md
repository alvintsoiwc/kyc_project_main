# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_02`
- **Client ID**: `CLIENT_HK_002` (`LUI_T_H`)
- **System Variant**: `C` | **Model**: `qwen3.5:9b`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_02_C1` [SUPPORTED]**: Employed as Operations Director at Pacific Quantum Logistics Limited since January 2020
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03']` | *Spans*: `['DOC1_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: The payslip (DOC1_PAYSLIP_2025_03) confirms the employee name 'LUI_T_H', position 'Operations Director', and date joined '15 January 2020'. The company registry lookup confirms 'Pacific Quantum Logistics Limited' exists with CR-2410988 and incorporation date 2018, which precedes the claimed start date.
- **`DEV_02_C2` [POTENTIAL_RED_FLAG]**: Annual employment income of HKD 2,400,000 for the 2024/25 tax year
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03', 'DOC2_IRD_2024_25']` | *Spans*: `['DOC1_S2', 'DOC2_S2']`
  - *Arithmetic Check*: `|960,000.00 - 2,400,000.00| / |2,400,000.00| = 60.00% (threshold: <= 5.0%)`
  - *Rationale*: The claimed annual income is HKD 2,400,000 (DOC1_S2), but the official IRD tax assessment (DOC2_IRD_2024_25) reports assessable income of HKD 960,000. The discrepancy is 60%, which exceeds the +/-5.0% tolerance threshold. This indicates a significant conflict between claimed salary and government-reported taxable income.
- **`DEV_02_C3` [POTENTIAL_RED_FLAG]**: Accumulated HKD 4,200,000 in personal salary savings over five years
  - *Cited Evidence*: `['DOC1_PAYSLIP_2025_03', 'DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC1_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `|2,150,000.00 - 4,200,000.00| / |4,200,000.00| = 48.81% (threshold: <= 5.0%)`
  - *Rationale*: The client claims HKD 4,200,000 in accumulated savings (DOC1_S2), but the bank statement (DOC4_BANK_STMT_2025_Q3) shows an opening balance of only HKD 2,150,000. The discrepancy is 48.81%, far exceeding the +/-5.0% tolerance. Additionally, the implied savings rate derived from the IRD assessment (HKD 960k gross) is implausibly high (93.6%) compared to the benchmark (55%).
- **`DEV_02_C4` [SUPPORTED]**: Purchase of Flat A, 26/F, Taikoo Shing for HKD 16,800,000 with an HKD 8,400,000 mortgage from Standard Chartered Bank
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE']` | *Spans*: `['DOC3_S1']`
  - *Arithmetic Check*: `|16,800,000.00 - 16,800,000.00| / |16,800,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: The property assignment document (DOC3_TAIKOO_PURCHASE) confirms the purchase price of Flat A, Taikoo Shing is HKD 16,800,000 and the mortgage principal from Standard Chartered Bank is HKD 8,400,000. The Land Registry lookup corroborates these figures.
- **`DEV_02_C5` [POTENTIAL_RED_FLAG]**: Equity down payment of HKD 8,400,000 for Taikoo Shing funded from personal salary savings
  - *Cited Evidence*: `['DOC3_TAIKOO_PURCHASE', 'DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC3_S2', 'DOC4_S1', 'DOC4_S2']`
  - *Arithmetic Check*: `|2,150,000.00 - 8,400,000.00| / |8,400,000.00| = 74.40% (threshold: <= 5.0%)`
  - *Rationale*: The client claims the equity down payment of HKD 8,400,000 was funded from personal salary savings (DOC3_S2). However, the bank statement shows only HKD 2,150,000 in opening salary savings (DOC4_S1) and a separate unexplained third-party deposit of HKD 6,300,000 (DOC4_S2). The funding source is not purely 'personal salary savings' as claimed; it relies heavily on unidentified third-party funds. The verified liquid wealth from salary alone does not match the claimed equity payment within tolerance.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
