# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_02`
- **Client ID**: `CLIENT_HK_002` (`LUI_T_H`)
- **System Variant**: `D` | **Model**: `qwen3.5:9b`
- **Grounding gate**: `all verdicts grounded`

## Findings Summary
- **`DEV_02_C1` [POTENTIAL_RED_FLAG]**: Employed as Operations Director at Pacific Quantum Logistics Limited since January 2020
  - *Cited Evidence*: `['DOC2_IRD_2024_25', 'DOC1_PAYSLIP_2025_03', 'DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC2_S1', 'DOC1_S1']`
  - *Arithmetic Check*: `|960,000.00 - 2,400,000.00| / |2,400,000.00| = 60.00% (threshold: <= 5.0%)`
  - *Rationale*: The IRD tax assessment shows employment only from April 2024 to March 2025, contradicting the claim of continuous employment since January 2020. The salary amount in the payslip (HKD 2.4M YTD) conflicts with the IRD assessment (HKD 960k) by 60%, exceeding the allowed tolerance. An unexplained third-party deposit of HKD 6.3M further complicates the source-of-wealth verification.
- **`DEV_02_C2` [POTENTIAL_RED_FLAG]**: Annual employment income of HKD 2,400,000 for the 2024/25 tax year
  - *Cited Evidence*: `['DOC2_IRD_2024_25']` | *Spans*: `['DOC2_S2']`
  - *Arithmetic Check*: `|960,000.00 - 2,400,000.00| / |2,400,000.00| = 60.00% (threshold: <= 5.0%)`
  - *Rationale*: [gate warning: 'CHK-3' is not a span, document or registry id in this case] The official IRD tax assessment (DOC2) reports HKD 960,000 assessable income for the 2024/25 tax year, which conflicts with the claimed HKD 2,400,000 by 60%. Per verification rules, an official registry record (IRD) overrides employer-provided documents like payslips when there is a >5% discrepancy. This conflict classifies the claim as a potential_red_flag.
- **`DEV_02_C3` [POTENTIAL_RED_FLAG]**: Accumulated HKD 4,200,000 in personal salary savings over five years
  - *Cited Evidence*: `['DOC2_IRD_2024_25', 'DOC4_BANK_STMT_2025_Q3', 'DOC1_PAYSLIP_2025_03', 'DOC3_TAIKOO_PURCHASE']` | *Spans*: `['DOC4_S1', 'DOC4_S2']`
  - *Arithmetic Check*: `|2,150,000.00 - 4,200,000.00| / |4,200,000.00| = 48.81% (threshold: <= 5.0%)`
  - *Rationale*: The claimed HKD 4.2M savings exceeds the documented bank opening balance of HKD 2.15M by 48.81%, which is outside the +/-5% tolerance. The wealth timeline analysis reveals an implausible implied post-tax savings rate of 98.6% and an unexplained funding gap of HKD 6.25M from a third-party deposit, indicating the funds may not originate solely from salary savings.
- **`DEV_02_C4` [POTENTIAL_RED_FLAG]**: Purchase of Flat A, 26/F, Taikoo Shing for HKD 16,800,000 with an HKD 8,400,000 mortgage from Standard Chartered Bank
  - *Cited Evidence*: `['DOC4_BANK_STMT_2025_Q3', 'MOCK_LAND_REGISTRY:PR-HK-9204', 'DOC3_TAIKOO_PURCHASE']` | *Spans*: `['DOC4_S2']`
  - *Arithmetic Check*: `|8,450,000.00 - 8,400,000.00| / |8,400,000.00| = 0.60% (threshold: <= 5.0%)`
  - *Missing Support*: Identity and source verification of the third party who issued the HKD 6,300,000 cashier's order (Ref: CO-99281) is missing. The document does not identify the payer or the relationship to the client.
  - *Rationale*: While the purchase price and mortgage amount match the claim, the equity funding includes a HKD 6,300,000 deposit from an 'Unidentified Third-Party Cashiers Order'. This unexplained third-party source violates AML requirements for source-of-wealth verification, warranting a potential_red_flag status.
- **`DEV_02_C5` [POTENTIAL_RED_FLAG]**: Equity down payment of HKD 8,400,000 for Taikoo Shing funded from personal salary savings
  - *Cited Evidence*: `['DOC4_BANK_STMT_2025_Q3']` | *Spans*: `['DOC4_S2']`
  - *Arithmetic Check*: `|2,150,000.00 - 8,400,000.00| / |8,400,000.00| = 74.40% (threshold: <= 5.0%)`
  - *Rationale*: The claim states the equity was funded from personal salary savings, but the bank statement shows a large unexplained third-party deposit (HKD 6.3M) arriving before the purchase date. The check_consistency result (CHK-6) confirms the verified salary-derived wealth (HKD 2.15M opening balance) differs significantly from the claimed funding amount, indicating the funds likely came from an unidentified third party rather than salary savings.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.

## Agent workflow
- **Policy**: `qwen3.5:9b` · tool calls: 31 · tokens: 85084 · gate revisions: 2
- `DEV_02_C1`: 4 steps, 7 tool calls — finished
- `DEV_02_C2`: 4 steps, 5 tool calls — finished; gate downgraded the verdict
- `DEV_02_C3`: 5 steps, 7 tool calls — finished
- `DEV_02_C4`: 4 steps, 5 tool calls — finished
- `DEV_02_C5`: 6 steps, 7 tool calls — finished

## Case-level alerts (knowledge graph)
- [unexplained_credit] Credit of HKD 6,300,000 on 2025-07-18 (Unidentified Third-Party Cashiers Order Deposit (Ref: CO-99281)) is not linked to any declared source of wealth (threshold HKD 1,680,000). (source: DOC4_S2)
