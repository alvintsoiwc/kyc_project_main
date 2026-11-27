# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_01`
- **Client ID**: `CLIENT_HK_001` (`CHAN_K_W`)
- **System Variant**: `A` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_01_C1` [SUPPORTED]**: Base annual salary of HKD 1,800,000 (HKD 1,560,000 net after HKD 240,000 Salaries Tax) as Senior Portfolio Manager at HarbourView Asset Management Limited
  - *Cited Evidence*: `['DOC1_IRD_2023_24']` | *Spans*: `['DOC1_S1', 'DOC1_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: DOC1_S2 states Assessable Base Salary Income HKD 1,800,000 and Final Salaries Tax Payable HKD 240,000 (net HKD 1,560,000), matching the claim exactly. DOC1_S1 confirms employer HarbourView Asset Management Limited and period 01/04/2023-31/03/2024. Registry CR-1892041 confirms the employer is Live.
- **`DEV_01_C1B` [POTENTIAL_RED_FLAG]**: Accumulated HKD 1,650,000 in salary savings over 3 years from post-tax annual net income of HKD 1,560,000 at an average ~35% savings rate
  - *Cited Evidence*: `['DOC1_IRD_2023_24', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC1_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: Arithmetic check: 3 years x HKD 1,560,000 net x 35% savings rate = HKD 1,638,000, which is within +/-5.0% of the asserted HKD 1,650,000 (implied rate ~35.26%). However, the savings figure is only corroborated by the client's own bank statement opening balance (DOC4_S1), with no independent payroll or savings evidence; the bonus (DEV_01_C2) is unsupported and the IRD note (DOC1_S3) flags a pending IR56B amendment. The savings-rate reconciliation passes, but the underlying accumulation lacks independent documentary support, warranting a red flag pending corroboration.
- **`DEV_01_C2` [UNRESOLVED]**: Discretionary performance bonus of HKD 600,000 received in March 2024 from HarbourView Asset Management Limited
  - *Cited Evidence*: `['DOC1_IRD_2023_24']` | *Spans*: `['DOC1_S3']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Missing Support*: No IR56B, payslip, bonus letter, or bank credit evidencing the HKD 600,000 discretionary bonus in March 2024. DOC1_S3 explicitly notes the supplemental bonus filing is pending employer IR56B amendment, and DOC4 shows no bonus credit.
  - *Rationale*: The only reference to the bonus is an IRD remark that the supplemental filing is still pending; no documentary evidence of receipt exists, so the claim cannot be verified.
- **`DEV_01_C3` [SUPPORTED]**: Sale of Flat E, 9/F, Block 5, Whampoa Garden for gross consideration of HKD 7,600,000
  - *Cited Evidence*: `['DOC2_WHAMPOA_COMPLETION', 'MOCK_LAND_REGISTRY_PR-KLN-4412']` | *Spans*: `['DOC2_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: DOC2_S1 records Gross Sale Consideration HKD 7,600,000.00 with completion 20 April 2024, and the Land Registry entry PR-KLN-4412 confirms sale_price_hkd 7,600,000 on 2024-04-20 with previous owner CLIENT_HK_001 and purchaser Ng Wai Keung.
- **`DEV_01_C4` [SUPPORTED]**: Net sale proceeds of HKD 4,500,000 from Whampoa Garden after redeeming HKD 3,100,000 mortgage
  - *Cited Evidence*: `['DOC2_WHAMPOA_COMPLETION', 'DOC4_BANK_STMT_2024_Q2', 'MOCK_LAND_REGISTRY_PR-KLN-4412']` | *Spans*: `['DOC2_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: DOC2_S2 shows mortgage redemption HKD 3,100,000 and net proceeds HKD 4,500,000 (7,600,000 - 3,100,000 = 4,500,000). DOC4_S1 confirms the +HKD 4,500,000 CHATS credit from Wong & Partners on 20/04/2024, and the Land Registry records net_proceeds_hkd 4,500,000.
- **`DEV_01_C5` [SUPPORTED]**: Purchase of Flat B, 18/F, Tower 2, The Belcher's for HKD 14,500,000 with HKD 8,700,000 HSBC mortgage and HKD 5,800,000 equity from Whampoa sale proceeds and salary savings
  - *Cited Evidence*: `['DOC3_BELCHERS_PURCHASE', 'DOC4_BANK_STMT_2024_Q2', 'MOCK_LAND_REGISTRY_PR-HK-8801']` | *Spans*: `['DOC3_S1', 'DOC3_S2', 'DOC4_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: DOC3_S1 records purchase price HKD 14,500,000 on 15 June 2024; DOC3_S2 shows HSBC mortgage drawdown HKD 8,700,000 and purchaser equity HKD 5,800,000 (8,700,000 + 5,800,000 = 14,500,000). DOC4_S2 confirms the -HKD 5,800,000 equity debit, and the Land Registry entry PR-HK-8801 matches acquisition price and mortgage principal.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
