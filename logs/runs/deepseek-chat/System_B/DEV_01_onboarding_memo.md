# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_01`
- **Client ID**: `CLIENT_HK_001` (`CHAN_K_W`)
- **System Variant**: `B` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_01_C1` [SUPPORTED]**: Base annual salary of HKD 1,800,000 (HKD 1,560,000 net after HKD 240,000 Salaries Tax) as Senior Portfolio Manager at HarbourView Asset Management Limited
  - *Cited Evidence*: `['DOC1_IRD_2023_24']` | *Spans*: `['DOC1_S1', 'DOC1_S2']`
  - *Arithmetic Check*: `|1,800,000.00 - 1,800,000.00| / |1,800,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: IRD Salaries Tax Assessment 2023/24 (DOC1_S2) confirms assessable base salary of HKD 1,800,000 and tax payable of HKD 240,000 (net HKD 1,560,000). DOC1_S1 confirms employer HarbourView Asset Management Limited (CR-1892041) and 3-year continuous tenure since 01/04/2021. Company registry lookup MOCK_COMPANY_REGISTRY:CR-1892041 confirms the employer is Live with no filing anomalies or timeline conflicts. Consistency check DEV_01_C1 shows 0.00% difference, within 5.0% tolerance.
- **`DEV_01_C1B` [SUPPORTED]**: Accumulated HKD 1,650,000 in salary savings over 3 years from post-tax annual net income of HKD 1,560,000 at an average ~35% savings rate
  - *Cited Evidence*: `['DOC1_IRD_2023_24', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC1_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `|1,638,000.00 - 1,650,000.00| / |1,650,000.00| = 0.73% (threshold: <= 5.0%)`
  - *Rationale*: Post-tax net annual income of HKD 1,560,000 (DOC1_S2) over 3 years at 35% savings rate yields expected savings of HKD 1,638,000. Bank statement DOC4_S1 documents opening accumulated salary savings of HKD 1,650,000. Consistency check DEV_01_C1B shows 0.73% difference, within 5.0% tolerance. Calculator confirms savings plausible and verified.
- **`DEV_01_C2` [UNRESOLVED]**: Discretionary performance bonus of HKD 600,000 received in March 2024 from HarbourView Asset Management Limited
  - *Cited Evidence*: `['DOC1_IRD_2023_24']` | *Spans*: `['DOC1_S3']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Missing Support*: No documentary evidence of the HKD 600,000 discretionary performance bonus received in March 2024. The IRD assessment DOC1_S3 explicitly notes 'Supplemental bonus filing pending employer IR56B amendment', meaning the bonus has not been assessed or confirmed. No employer IR56B, payslip, or bank credit evidencing the bonus was provided.
  - *Rationale*: The only reference to a bonus is DOC1_S3 stating the supplemental bonus filing is pending employer IR56B amendment. No IR56B, payslip, or bank statement credit confirms receipt of HKD 600,000 in March 2024. Required documentary evidence is missing.
- **`DEV_01_C3` [SUPPORTED]**: Sale of Flat E, 9/F, Block 5, Whampoa Garden for gross consideration of HKD 7,600,000
  - *Cited Evidence*: `['DOC2_WHAMPOA_COMPLETION']` | *Spans*: `['DOC2_S1']`
  - *Arithmetic Check*: `|7,600,000.00 - 7,600,000.00| / |7,600,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: Solicitor Completion Statement DOC2_S1 confirms gross sale consideration of HKD 7,600,000 for Flat E, 9/F, Block 5, Whampoa Garden (PR-KLN-4412) with completion 20 April 2024. Land registry MOCK_LAND_REGISTRY:PR-KLN-4412 confirms sale price HKD 7,600,000, sale date 2024-04-20, previous owner CLIENT_HK_001, owner_or_vendor_verified true. Consistency check DEV_01_C3 shows 0.00% difference.
- **`DEV_01_C4` [SUPPORTED]**: Net sale proceeds of HKD 4,500,000 from Whampoa Garden after redeeming HKD 3,100,000 mortgage
  - *Cited Evidence*: `['DOC2_WHAMPOA_COMPLETION', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC2_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `|4,500,000.00 - 4,500,000.00| / |4,500,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: DOC2_S2 confirms mortgage redemption of HKD 3,100,000 to Bank of China (HK) and net sale proceeds of HKD 4,500,000. DOC4_S1 confirms CHATS credit of +HKD 4,500,000 on 20/04/2024 from Wong & Partners Solicitors (Whampoa Sale Net Proceeds). Land registry MOCK_LAND_REGISTRY:PR-KLN-4412 confirms net_proceeds_hkd 4,500,000 and redeemed_mortgage_hkd 3,100,000. Consistency check DEV_01_C4 shows 0.00% difference.
- **`DEV_01_C5` [SUPPORTED]**: Purchase of Flat B, 18/F, Tower 2, The Belcher's for HKD 14,500,000 with HKD 8,700,000 HSBC mortgage and HKD 5,800,000 equity from Whampoa sale proceeds and salary savings
  - *Cited Evidence*: `['DOC3_BELCHERS_PURCHASE', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC3_S1', 'DOC3_S2', 'DOC4_S2']`
  - *Arithmetic Check*: `|14,500,000.00 - 14,500,000.00| / |14,500,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: DOC3_S1 confirms purchase price HKD 14,500,000 for Flat B, 18/F, Tower 2, The Belcher's (PR-HK-8801) with completion 15 June 2024. DOC3_S2 confirms HSBC mortgage drawdown HKD 8,700,000 and purchaser equity HKD 5,800,000. DOC4_S2 confirms CHATS debit of -HKD 5,800,000 for equity contribution. Land registry MOCK_LAND_REGISTRY:PR-HK-8801 confirms current owner CLIENT_HK_001, acquisition price HKD 14,500,000, mortgage principal HKD 8,700,000, owner_or_vendor_verified true. Calculator reconciliation shows total verified liquid wealth HKD 6,150,000 (salary savings HKD 1,650,000 + net proceeds HKD 4,500,000) against required equity HKD 5,800,000, with unexplained funding gap HKD 0.00 (0.0% of equity), within 5% tolerance. Consistency check DEV_01_C5 shows 0.00% difference.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
