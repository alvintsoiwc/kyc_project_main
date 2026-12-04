# Evaluation: system_d_v2

Model(s): deepseek-flash · generated 2026-12-03T17:40:28

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C | 1 | **98.3** ± 0.0 | 95.4–100.0 | 97.9 ± 0.0 | 94.2–100.0 | 97.9 | 100.0 | 100.0 | 97.3 |
| D | 1 | **98.5** ± 0.0 | 96.2–100.0 | 98.9 ± 0.0 | 97.1–100.0 | 100.0 | 100.0 | 98.9 | 100.0 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C | 100.0 | 1.5 | 0.0 | 0.00 | 0.00 | 0.00 | 8,404 | 0.0049 | 15.0 |
| D | 100.0 | 0.0 | 0.0 | 0.00 | 0.05 | 0.00 | 58,688 | 0.0222 | 47.7 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C**: supported → supported 109, unresolved 2, potential_red_flag 2; unresolved → unresolved 22; potential_red_flag → potential_red_flag 52  
**D**: supported → supported 113; unresolved → unresolved 22; potential_red_flag → potential_red_flag 52  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C vs D | 187 | 2 | 4 | 0.6875 | 0.6875 | 40 | 2 | 2 | 1.0000 | 1.0000 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## counterfactual split (39 cases, 186 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C | 1 | **97.2** ± 0.0 | 94.1–99.6 | 96.2 ± 0.0 | 92.1–99.4 | 96.2 | 100.0 | 100.0 | 94.4 |
| D | 1 | **98.4** ± 0.0 | 96.2–100.0 | 98.4 ± 0.0 | 96.2–100.0 | 99.5 | 100.0 | 98.4 | 99.5 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C | 100.0 | 2.7 | 0.0 | 0.00 | 0.00 | 0.00 | 8,855 | 0.0053 | 16.2 |
| D | 100.0 | 0.7 | 0.0 | 0.00 | 0.08 | 0.00 | 62,535 | 0.0240 | 51.3 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C**: supported → supported 120, unresolved 3, potential_red_flag 3; unresolved → unresolved 19, potential_red_flag 1; potential_red_flag → potential_red_flag 40  
**D**: supported → supported 125, potential_red_flag 1; unresolved → unresolved 20; potential_red_flag → potential_red_flag 40  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C vs D | 186 | 2 | 6 | 0.2891 | 0.2891 | 39 | 2 | 4 | 0.8438 | 0.8438 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Counterfactual consistency

Each twin differs from its test case in one fact, which flips exactly one claim's correct verdict. **CCR**: share of those claims where the system is right on both the original and the twin. **Stability**: the same for the claims whose verdict must not change.

| System | Flipped claims | CCR | Unchanged claims | Stability | By edit (right on both / pairs) |
|---|---|---|---|---|---|
| C | 39 | 97.44 | 147 | 94.56 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 6/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 1/1; sale: not_on_title -> ok 4/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D | 39 | 100.0 | 147 | 99.32 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 6/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 1/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
