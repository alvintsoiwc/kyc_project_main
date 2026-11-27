# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_03`
- **Client ID**: `CLIENT_HK_003` (`MA_C_Y`)
- **System Variant**: `C` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_03_C1` [POTENTIAL_RED_FLAG]**: Employed as Chief Technology Consultant at Kowloon Apex Tech Advisory Limited from Jan 2021 to Dec 2023 earning HKD 1,500,000/year (HKD 4,500,000 total)
  - *Cited Evidence*: `['DOC1_KOWLOON_APEX_LETTER']` | *Spans*: `['DOC1_S2']`
  - *Arithmetic Check*: `|1,236,000.00 - 4,500,000.00| / |4,500,000.00| = 72.53% (threshold: <= 5.0%)`
  - *Rationale*: Registry record MOCK_COMPANY_REGISTRY:CR-3109452 shows Kowloon Apex Tech Advisory Limited was incorporated on 2024-09-01, which postdates the claimed employment period (2021-01 to 2023-12). The company could not have employed the client during the claimed period. The employment reference letter (DOC1_S2) asserts the employment, but the registry timeline conflict is a red flag.
- **`DEV_03_C2` [SUPPORTED]**: Employed as Practice Manager at Victoria Peak Surgical Associates Limited with annual salary of HKD 1,260,000
  - *Cited Evidence*: `['DOC2_VICTORIA_PEAK_IRD_2024_25', 'DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC2_S1', 'DOC2_S2', 'DOC3_S1']`
  - *Arithmetic Check*: `|1,236,000.00 - 1,260,000.00| / |1,260,000.00| = 1.90% (threshold: <= 5.0%)`
  - *Rationale*: Employer Victoria Peak Surgical Associates Limited (CR-1402883) is live and incorporated 2011-11-04, preceding employment. IRD assessment (DOC2_S2) shows assessable income HKD 1,236,000, within 1.9% of claimed HKD 1,260,000 (tolerance 5%). Bank statement (DOC3_S1) shows monthly payroll credits of HKD 103,000, consistent with annual salary.
- **`DEV_03_C3` [POTENTIAL_RED_FLAG]**: Sale of Flat C, 12/F, Tower 1, YOHO Town, Yuen Long in February 2025 for HKD 5,900,000 with full proceeds credited to personal account
  - *Cited Evidence*: `['DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC3_S2']`
  - *Arithmetic Check*: `|0.00 - 5,900,000.00| / |5,900,000.00| = 100.00% (threshold: <= 5.0%)`
  - *Rationale*: Land Registry record MOCK_LAND_REGISTRY:PR-NT-3319 shows the property at Flat C, 12/F, Tower 1, YOHO Town, Yuen Long is owned by Lam Siu Fung (third party unrelated), and the client has never appeared on the chain of title. Additionally, bank statement (DOC3_S2) shows no property sale proceeds credited in Q1 2025. The claimed sale and receipt of proceeds are contradicted by registry and bank evidence.
- **`DEV_03_C4` [UNRESOLVED]**: IRD tax assessments or bank payroll records corroborating HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited
  - *Cited Evidence*: `[]` | *Spans*: `[]`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Missing Support*: No IRD tax assessment or bank payroll records corroborating the claimed HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited were provided. The only document is an employment reference letter (DOC1_KOWLOON_APEX_LETTER), which is not an official tax assessment or bank record.
  - *Rationale*: The claim specifically requests IRD tax assessments or bank payroll records to corroborate the salary. Such documents are missing from the provided evidence. Therefore, the document-availability claim is unresolved.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
