# Evaluation: system_d_v3

Model(s): deepseek-flash · generated 2026-12-04T13:33:11

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C | 3 | **97.2** ± 1.6 | 96.7–99.6 | 96.5 ± 2.0 | 95.8–99.5 | 95.2 | 100.0 | 100.0 | 97.1 |
| D | 3 | **99.5** ± 0.6 | 100.0–100.0 | 99.3 ± 0.8 | 100.0–100.0 | 100.0 | 100.0 | 99.5 | 100.0 |
| D_no_rag | 3 | **98.9** ± 0.3 | 98.0–100.0 | 98.6 ± 0.3 | 97.4–100.0 | 98.9 | 99.5 | 98.9 | 99.5 |
| D_no_graph | 3 | **98.0** ± 0.7 | 98.0–100.0 | 97.5 ± 0.8 | 97.4–100.0 | 98.4 | 98.4 | 97.9 | 99.1 |
| D_no_gate | 3 | **98.4** ± 1.3 | 98.9–100.0 | 98.0 ± 1.5 | 98.4–100.0 | 100.0 | 100.0 | 98.9 | 100.0 |
| D_no_playbooks | 3 | **78.1** ± 0.2 | 74.2–83.1 | 78.6 ± 0.5 | 76.2–82.6 | 80.8 | 99.5 | 97.9 | 79.0 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C | 100.0 | 2.2 | 0.0 | 0.00 | 0.00 | 0.00 | 8,419 | 0.0049 | 13.7 |
| D | 100.0 | 0.0 | 0.0 | 0.01 | 0.02 | 0.00 | 59,273 | 0.0227 | 44.7 |
| D_no_rag | 100.0 | 0.7 | 0.0 | 0.01 | 0.05 | 0.00 | 57,220 | 0.0223 | 49.4 |
| D_no_graph | 100.0 | 0.0 | 4.5 | 0.05 | 0.06 | 0.00 | 53,607 | 0.0211 | 47.8 |
| D_no_gate | 100.0 | 0.0 | 0.0 | 0.01 | 0.07 | 0.00 | 58,310 | 0.0223 | 48.2 |
| D_no_playbooks | 100.0 | 0.7 | 0.0 | 0.03 | 0.13 | 0.00 | 65,316 | 0.0256 | 58.5 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C**: supported → supported 110, unresolved 1, potential_red_flag 2; unresolved → unresolved 21, potential_red_flag 1; potential_red_flag → potential_red_flag 52  
**D**: supported → supported 113; unresolved → unresolved 22; potential_red_flag → potential_red_flag 52  
**D_no_rag**: supported → supported 112, potential_red_flag 1; unresolved → unresolved 22; potential_red_flag → potential_red_flag 52  
**D_no_graph**: supported → supported 113; unresolved → supported 1, unresolved 21; potential_red_flag → potential_red_flag 52  
**D_no_gate**: supported → supported 113; unresolved → unresolved 22; potential_red_flag → potential_red_flag 52  
**D_no_playbooks**: supported → supported 78, unresolved 34, potential_red_flag 1; unresolved → unresolved 22; potential_red_flag → potential_red_flag 52  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 5 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C vs D | 187 | 0 | 4 | 0.1250 | 0.5000 | 40 | 0 | 4 | 0.1250 | 0.5000 |
| D vs D_no_rag | 187 | 2 | 0 | 0.5000 | 1.0000 | 40 | 2 | 0 | 0.5000 | 1.0000 |
| D vs D_no_graph | 187 | 2 | 0 | 0.5000 | 1.0000 | 40 | 2 | 0 | 0.5000 | 1.0000 |
| D vs D_no_gate | 187 | 1 | 0 | 1.0000 | 1.0000 | 40 | 1 | 0 | 1.0000 | 1.0000 |
| D vs D_no_playbooks | 187 | 38 | 0 | <0.0001 | <0.0001 * | 40 | 34 | 0 | <0.0001 | <0.0001 * |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## counterfactual split (39 cases, 186 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C | 3 | **97.2** ± 1.2 | 96.6–99.6 | 96.5 ± 1.7 | 95.8–99.5 | 96.8 | 100.0 | 100.0 | 97.2 |
| D | 3 | **99.3** ± 0.5 | 100.0–100.0 | 99.1 ± 0.6 | 100.0–100.0 | 99.5 | 99.5 | 99.5 | 100.0 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C | 100.0 | 2.7 | 0.0 | 0.00 | 0.00 | 0.00 | 8,767 | 0.0052 | 16.2 |
| D | 100.0 | 0.0 | 0.0 | 0.02 | 0.03 | 0.00 | 61,633 | 0.0237 | 52.2 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C**: supported → supported 123, potential_red_flag 3; unresolved → unresolved 19, potential_red_flag 1; potential_red_flag → potential_red_flag 40  
**D**: supported → supported 126; unresolved → unresolved 20; potential_red_flag → potential_red_flag 40  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C vs D | 186 | 0 | 4 | 0.1250 | 0.1250 | 39 | 0 | 4 | 0.1250 | 0.1250 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Counterfactual consistency

Each twin differs from its test case in one fact, which flips exactly one claim's correct verdict. **CCR**: share of those claims where the system is right on both the original and the twin. **Stability**: the same for the claims whose verdict must not change.

| System | Flipped claims | CCR | Unchanged claims | Stability | By edit (right on both / pairs) |
|---|---|---|---|---|---|
| C | 39 | 100.0 | 147 | 96.6 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 6/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 1/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D | 39 | 100.0 | 147 | 100.0 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 6/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 1/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
