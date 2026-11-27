# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_03`
- **Client ID**: `CLIENT_HK_003` (`MA_C_Y`)
- **System Variant**: `A` | **Model**: `deepseek-chat`
- **Citation & Completion Gate Passed**: `True`

## Findings Summary
- **`DEV_03_C1` [POTENTIAL_RED_FLAG]**: Employed as Chief Technology Consultant at Kowloon Apex Tech Advisory Limited from Jan 2021 to Dec 2023 earning HKD 1,500,000/year (HKD 4,500,000 total)
  - *Cited Evidence*: `['DOC1_KOWLOON_APEX_LETTER', 'MOCK_CR-3109452']` | *Spans*: `['DOC1_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: The employment letter (DOC1_S2) states employment from 1 Jan 2021 to 31 Dec 2023 at HKD 1,500,000/year totaling HKD 4,500,000, matching the claim numerically. However, the company registry shows Kowloon Apex Tech Advisory Limited (CR-3109452) was incorporated on 2024-09-01, which is after the asserted employment period, and was dissolved on 2025-11-15. A company incorporated in 2024 cannot have employed the client during 2021-2023, so the documentary evidence conflicts with the registry record, constituting a red flag.
- **`DEV_03_C2` [SUPPORTED]**: Employed as Practice Manager at Victoria Peak Surgical Associates Limited with annual salary of HKD 1,260,000
  - *Cited Evidence*: `['DOC2_VICTORIA_PEAK_IRD_2024_25', 'DOC3_BANK_STMT_2025_Q1', 'MOCK_CR-1402883']` | *Spans*: `['DOC2_S1', 'DOC2_S2', 'DOC3_S1']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: The IRD assessment (DOC2_S2) shows assessable income of HKD 1,236,000 for 2024/25, which is within 5% of the claimed HKD 1,260,000 (difference ~1.9%). The employer Victoria Peak Surgical Associates Limited (CR-1402883) is a live registered company, and bank statements (DOC3_S1) show monthly payroll credits of HKD 103,000 (annualized HKD 1,236,000), corroborating the employment and salary.
- **`DEV_03_C3` [POTENTIAL_RED_FLAG]**: Sale of Flat C, 12/F, Tower 1, YOHO Town, Yuen Long in February 2025 for HKD 5,900,000 with full proceeds credited to personal account
  - *Cited Evidence*: `['MOCK_PR-NT-3319', 'DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC3_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Rationale*: The land registry record for Flat C, 12/F, Tower 1, YOHO Town, Yuen Long (PR-NT-3319) shows the current registered owner is Lam Siu Fung (third party unrelated), and explicitly notes that CLIENT_HK_003 has never appeared on the chain of title. The sale price of HKD 5,900,000 matches the claim, but the client is not the seller. Additionally, the bank statement (DOC3_S2) confirms no property sale proceeds or solicitor CHATS transfers were recorded in Q1 2025, contradicting the claim that full proceeds were credited to the personal account. This is a direct conflict with the claim.
- **`DEV_03_C4` [POTENTIAL_RED_FLAG]**: IRD tax assessments or bank payroll records corroborating HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited
  - *Cited Evidence*: `['DOC1_KOWLOON_APEX_LETTER', 'MOCK_CR-3109452']` | *Spans*: `['DOC1_S2']`
  - *Arithmetic Check*: `LLM-estimated comparison`
  - *Missing Support*: No IRD tax assessment or bank payroll records were provided to corroborate the HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited; only an employment letter exists, and the company registry shows the company was incorporated in 2024, after the asserted employment period.
  - *Rationale*: The claim asserts that IRD tax assessments or bank payroll records corroborate the HKD 1,500,000 annual remuneration. No such documents are present in the evidence. The only supporting document is the employment letter (DOC1_S2), but the company registry shows Kowloon Apex Tech Advisory Limited was incorporated on 2024-09-01, making employment in 2021-2023 impossible. Therefore, the corroborating evidence is missing and the available evidence conflicts with the claim.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.
