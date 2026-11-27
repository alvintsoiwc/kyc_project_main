# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_03`
- **Client ID**: `CLIENT_HK_003` (`MA_C_Y`)
- **System Variant**: `B` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_03_C1` [POTENTIAL_RED_FLAG]**: Employed as Chief Technology Consultant at Kowloon Apex Tech Advisory Limited from Jan 2021 to Dec 2023 earning HKD 1,500,000/year (HKD 4,500,000 total)
  - *Cited Evidence*: `['DOC1_KOWLOON_APEX_LETTER']` | *Spans*: `['DOC1_S1', 'DOC1_S2']`
  - *Arithmetic Check*: `|1,236,000.00 - 4,500,000.00| / |4,500,000.00| = 72.53% (threshold: <= 5.0%)`
  - *Rationale*: The employment reference letter (DOC1_S2) asserts employment from 1 Jan 2021 to 31 Dec 2023 at HKD 1,500,000/year (total HKD 4,500,000). However, the company registry record (MOCK_COMPANY_REGISTRY:CR-3109452) shows Kowloon Apex Tech Advisory Limited was incorporated on 2024-09-01, after the claimed employment period, and was dissolved on 2025-11-15. This timeline conflict makes the claimed employment impossible. Additionally, the consistency check compares the claimed total of HKD 4,500,000 against an evidence value of HKD 1,236,000 (from the Victoria Peak IRD assessment), yielding a 72.53% difference, far beyond the 5% tolerance. The claim is therefore a potential red flag.
- **`DEV_03_C2` [SUPPORTED]**: Employed as Practice Manager at Victoria Peak Surgical Associates Limited with annual salary of HKD 1,260,000
  - *Cited Evidence*: `['DOC2_VICTORIA_PEAK_IRD_2024_25', 'DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC2_S1', 'DOC2_S2', 'DOC3_S1']`
  - *Arithmetic Check*: `|1,236,000.00 - 1,260,000.00| / |1,260,000.00| = 1.90% (threshold: <= 5.0%)`
  - *Rationale*: The IRD tax assessment (DOC2_S2) shows assessable income of HKD 1,236,000 for the period 01/04/2024 to 31/03/2025, which is within 1.9% of the claimed annual salary of HKD 1,260,000 (within the 5% tolerance). The bank statement (DOC3_S1) shows monthly payroll credits of HKD 103,000, which annualizes to HKD 1,236,000, consistent with the IRD figure. The company registry record (MOCK_COMPANY_REGISTRY:CR-1402883) confirms the employer is a live company. The claim is supported.
- **`DEV_03_C3` [POTENTIAL_RED_FLAG]**: Sale of Flat C, 12/F, Tower 1, YOHO Town, Yuen Long in February 2025 for HKD 5,900,000 with full proceeds credited to personal account
  - *Cited Evidence*: `['DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC3_S2']`
  - *Arithmetic Check*: `|0.00 - 5,900,000.00| / |5,900,000.00| = 100.00% (threshold: <= 5.0%)`
  - *Rationale*: The land registry record (MOCK_LAND_REGISTRY:PR-NT-3319) shows the property at Flat C, 12/F, Tower 1, YOHO Town, Yuen Long was owned by Lam Siu Fung (a third party) and sold on 2025-02-28 for HKD 5,900,000. The client (CLIENT_HK_003) has never appeared on the chain of title. The bank statement (DOC3_S2) explicitly notes no property sale proceeds were recorded in Q1 2025. The consistency check shows a 100% difference between the claimed HKD 5,900,000 and the observed HKD 0. The claim is a potential red flag.
- **`DEV_03_C4` [UNRESOLVED]**: IRD tax assessments or bank payroll records corroborating HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited
  - *Cited Evidence*: `[]` | *Spans*: `[]`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Missing Support*: No IRD tax assessments or bank payroll records were provided to corroborate the claimed HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited for 2021-2023. The only document referencing this employment is the employment reference letter (DOC1), which is insufficient as independent corroboration. Additionally, the company registry shows the employer was not incorporated until 2024, making such records unlikely to exist.
  - *Rationale*: The claim requires independent documentary evidence such as IRD tax assessments or bank payroll records to verify the annual remuneration. None were provided. The employment letter alone is not sufficient, especially given the company registry timeline conflict. Therefore, the claim is unresolved.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
