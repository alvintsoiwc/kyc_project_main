# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_01`
- **Client ID**: `CLIENT_HK_001` (`CHAN_K_W`)
- **System Variant**: `C` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_01_C1` [SUPPORTED]**: Base annual salary of HKD 1,800,000 (HKD 1,560,000 net after HKD 240,000 Salaries Tax) as Senior Portfolio Manager at HarbourView Asset Management Limited
  - *Cited Evidence*: `['DOC1_IRD_2023_24']` | *Spans*: `['DOC1_S1', 'DOC1_S2']`
  - *Arithmetic Check*: `|1,800,000.00 - 1,800,000.00| / |1,800,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: IRD Salaries Tax Assessment 2023/24 (IRC 6401) confirms employer HarbourView Asset Management Limited (CR-1892041), 3-year continuous tenure since 01/04/2021, assessable base salary HKD 1,800,000, tax payable HKD 240,000, net after tax HKD 1,560,000. Consistency check shows 0.00% difference, within +/-5.0% tolerance. Company registry confirms incorporation 2015-03-12, preceding employment start 2021.
- **`DEV_01_C1B` [SUPPORTED]**: Accumulated HKD 1,650,000 in salary savings over 3 years from post-tax annual net income of HKD 1,560,000 at an average ~35% savings rate
  - *Cited Evidence*: `['DOC1_IRD_2023_24', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC1_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `|1,638,000.00 - 1,650,000.00| / |1,650,000.00| = 0.73% (threshold: <= 5.0%)`
  - *Rationale*: calc_wealth_timeline computes expected savings at 35% rate over 3 years = HKD 1,638,000; claimed HKD 1,650,000 differs by 0.73%, within +/-5.0% tolerance. Bank statement DOC4_S1 confirms opening accumulated salary savings balance of HKD 1,650,000 on 01/04/2024. Implied savings rate ~35.3% is below 55% benchmark and plausible.
- **`DEV_01_C2` [UNRESOLVED]**: Discretionary performance bonus of HKD 600,000 received in March 2024 from HarbourView Asset Management Limited
  - *Cited Evidence*: `['DOC1_IRD_2023_24']` | *Spans*: `['DOC1_S3']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Missing Support*: No IRD tax assessment, employer IR56B bonus filing, payslip, or bank payroll credit evidences the HKD 600,000 discretionary performance bonus received in March 2024. DOC1_S3 explicitly notes 'Supplemental bonus filing pending employer IR56B amendment', so the bonus is not yet corroborated by any official document.
  - *Rationale*: The only reference to the bonus is the pending IR56B amendment note in the IRD assessment; no documentary evidence (payslip, IR56B, or bank credit) confirms receipt of HKD 600,000 in March 2024. Required corroborating document is missing, so claim is unresolved.
- **`DEV_01_C3` [SUPPORTED]**: Sale of Flat E, 9/F, Block 5, Whampoa Garden for gross consideration of HKD 7,600,000
  - *Cited Evidence*: `['DOC2_WHAMPOA_COMPLETION']` | *Spans*: `['DOC2_S1']`
  - *Arithmetic Check*: `|7,600,000.00 - 7,600,000.00| / |7,600,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: Land Registry record PR-KLN-4412 (MOCK_LAND_REGISTRY:PR-KLN-4412) confirms CLIENT_HK_001 as previous owner with sale date 2024-04-20 and sale price HKD 7,600,000; owner_or_vendor_verified true. Solicitor completion statement DOC2_S1 confirms gross sale consideration HKD 7,600,000. Consistency check 0.00% difference, within tolerance.
- **`DEV_01_C4` [SUPPORTED]**: Net sale proceeds of HKD 4,500,000 from Whampoa Garden after redeeming HKD 3,100,000 mortgage
  - *Cited Evidence*: `['DOC2_WHAMPOA_COMPLETION', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC2_S2', 'DOC4_S1']`
  - *Arithmetic Check*: `|4,500,000.00 - 4,500,000.00| / |4,500,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: calc_wealth_timeline reconciles gross sale HKD 7,600,000 minus redeemed mortgage HKD 3,100,000 = net proceeds HKD 4,500,000. DOC2_S2 confirms net sale proceeds remitted to vendor account HKD 4,500,000. DOC4_S1 confirms CHATS credit of +HKD 4,500,000 from Wong & Partners Solicitors on 20/04/2024. Consistency check 0.00% difference, within tolerance.
- **`DEV_01_C5` [SUPPORTED]**: Purchase of Flat B, 18/F, Tower 2, The Belcher's for HKD 14,500,000 with HKD 8,700,000 HSBC mortgage and HKD 5,800,000 equity from Whampoa sale proceeds and salary savings
  - *Cited Evidence*: `['DOC3_BELCHERS_PURCHASE', 'DOC4_BANK_STMT_2024_Q2']` | *Spans*: `['DOC3_S1', 'DOC3_S2', 'DOC4_S2']`
  - *Arithmetic Check*: `|14,500,000.00 - 14,500,000.00| / |14,500,000.00| = 0.00% (threshold: <= 5.0%)`
  - *Rationale*: Land Registry PR-HK-8801 (MOCK_LAND_REGISTRY:PR-HK-8801) confirms CLIENT_HK_001 as current registered owner, acquisition 2024-06-15 at HKD 14,500,000, HSBC mortgage HKD 8,700,000. DOC3_S1/S2 confirm purchase price HKD 14,500,000, mortgage HKD 8,700,000, equity HKD 5,800,000. calc_wealth_timeline: required equity HKD 5,800,000 vs total verified liquid wealth HKD 6,150,000 (salary savings HKD 1,650,000 + net sale proceeds HKD 4,500,000), unexplained funding gap HKD 0.00 (0.0%), within 5% tolerance. DOC4_S2 confirms equity debit of HKD 5,800,000 on 15/06/2024.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
