# Auditable Source-of-Wealth Onboarding Brief — Case `DEV_03`
- **Client ID**: `CLIENT_HK_003` (`MA_C_Y`)
- **System Variant**: `D` | **Model**: `qwen3.5:9b`
- **Grounding gate**: `all verdicts grounded`

## Findings Summary
- **`DEV_03_C1` [POTENTIAL_RED_FLAG]**: Employed as Chief Technology Consultant at Kowloon Apex Tech Advisory Limited from Jan 2021 to Dec 2023 earning HKD 1,500,000/year (HKD 4,500,000 total)
  - *Cited Evidence*: `['DOC1_KOWLOON_APEX_LETTER']` | *Spans*: `['DOC1_S1', 'DOC1_S2']`
  - *Rationale*: The Companies Registry record shows the company was incorporated on 2024-09-01 and struck off in 2025, making it impossible for the client to have been employed there from Jan 2021 to Dec 2023. The employment reference letter (DOC1) claims a tenure that predates the company's existence, creating an unresolvable contradiction.
- **`DEV_03_C2` [SUPPORTED]**: Employed as Practice Manager at Victoria Peak Surgical Associates Limited with annual salary of HKD 1,260,000
  - *Cited Evidence*: `['DOC2_VICTORIA_PEAK_IRD_2024_25', 'DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC2_S1', 'DOC2_S2', 'DOC3_S1']`
  - *Arithmetic Check*: `|1,236,000.00 - 1,260,000.00| / |1,260,000.00| = 1.90% (threshold: <= 5.0%)`
  - *Rationale*: The employer exists and was incorporated before the claimed employment period. The IRD tax assessment confirms an annual income of HKD 1,236,000, which is within 5% of the claimed HKD 1,260,000. Bank statements corroborate monthly salary deposits consistent with the assessed income.
- **`DEV_03_C3` [POTENTIAL_RED_FLAG]**: Sale of Flat C, 12/F, Tower 1, YOHO Town, Yuen Long in February 2025 for HKD 5,900,000 with full proceeds credited to personal account
  - *Cited Evidence*: `['DOC3_BANK_STMT_2025_Q1']` | *Spans*: `['DOC3_S2']`
  - *Missing Support*: Official Land Registry record for 'Flat C, YOHO Town' showing MA_C_Y as vendor, and a Sale and Purchase Agreement or solicitor completion statement confirming the HKD 5.9M sale price and proceeds transfer.
  - *Rationale*: The bank statement explicitly notes no property sale proceeds were received in Q1 2025, contradicting the claim of a HKD 5.9M credit in February 2025. Furthermore, the Land Registry search did not return a record for 'Flat C, YOHO Town' with MA_C_Y as the owner/vendor, raising concerns about the authenticity of the sale event.
- **`DEV_03_C4` [POTENTIAL_RED_FLAG]**: IRD tax assessments or bank payroll records corroborating HKD 1,500,000 annual remuneration from Kowloon Apex Tech Advisory Limited
  - *Cited Evidence*: `['DOC1_KOWLOON_APEX_LETTER']` | *Spans*: `['DOC1_S1', 'DOC1_S2']`
  - *Rationale*: The company 'Kowloon Apex Tech Advisory Limited' was incorporated on 2024-09-01 and dissolved in 2025, which contradicts the claimed employment period of 2021-2023. The registry record explicitly flags a timeline conflict because the company could not have employed staff before its incorporation date.

> **Compliance Governance Safeguard**: This brief is an evidence-linked verification aid. The agent never approves or rejects client onboarding; final decision rests with the human compliance officer.

## Agent workflow
- **Policy**: `qwen3.5:9b` · tool calls: 12 · tokens: 51100 · gate revisions: 2
- `DEV_03_C1`: 4 steps, 2 tool calls — finished
- `DEV_03_C2`: 5 steps, 4 tool calls — finished
- `DEV_03_C3`: 4 steps, 4 tool calls — finished
- `DEV_03_C4`: 4 steps, 2 tool calls — finished

## Case-level alerts (knowledge graph)
- [employer_registry_issue] Employer Kowloon Apex Tech Advisory Limited [CR-3109452]: status Dissolved (Striking Off); Company incorporated on 2024-09-01 (cannot have employed staff in 2021-2023); Struck off register on 2025-11-15 for failure to file Annual Returns (source: MOCK_COMPANY_REGISTRY:CR-3109452, DOC1_S1)
- [client_not_on_title] DEV_03_C3 concerns Flat C, 12/F, Tower 1, YOHO Town, Yuen Long, New Territories [PR-NT-3319], but the client never appears on its land-registry chain of title. (source: MOCK_LAND_REGISTRY:PR-NT-3319)
