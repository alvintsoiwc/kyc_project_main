# Evaluation: main

Model(s): deepseek-chat · generated 2026-11-28T21:15:20

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| A | 3 | **71.2** ± 0.9 | 67.8–76.3 | 70.0 ± 0.9 | 67.5–74.0 | 74.3 | 100.0 | 94.7 | 72.2 |
| B | 3 | **88.3** ± 0.6 | 83.3–92.4 | 89.0 ± 0.3 | 84.8–92.6 | 88.8 | 100.0 | 100.0 | 85.0 |
| C | 3 | **98.5** ± 0.2 | 96.8–99.6 | 98.0 ± 0.3 | 95.8–99.5 | 97.9 | 100.0 | 100.0 | 96.9 |
| D | 3 | **65.7** ± 2.4 | 56.8–70.4 | 62.9 ± 1.9 | 55.1–67.2 | 69.5 | 100.0 | 93.6 | 53.5 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| A | 100.0 | 9.6 | 0.0 | 0.00 | 0.28 | 0.00 | 17,783 | 0.0057 | 5.6 |
| B | 100.0 | 3.0 | 0.0 | 0.00 | 0.00 | 0.00 | 5,565 | 0.0023 | 4.9 |
| C | 100.0 | 3.0 | 0.0 | 0.00 | 0.00 | 0.00 | 5,936 | 0.0024 | 4.7 |
| D | 100.0 | 33.3 | 0.0 | 0.00 | 0.30 | 0.00 | 50,615 | 0.0168 | 30.3 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**A**: supported → supported 70, unresolved 33, potential_red_flag 10; unresolved → unresolved 19, potential_red_flag 3; potential_red_flag → potential_red_flag 52  
**B**: supported → supported 94, unresolved 17, potential_red_flag 2; unresolved → unresolved 20, potential_red_flag 2; potential_red_flag → potential_red_flag 52  
**C**: supported → supported 111, potential_red_flag 2; unresolved → unresolved 20, potential_red_flag 2; potential_red_flag → potential_red_flag 52  
**D**: supported → supported 70, unresolved 17, potential_red_flag 26; unresolved → unresolved 3, potential_red_flag 19; potential_red_flag → potential_red_flag 52  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 4 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| A vs B | 187 | 0 | 34 | <0.0001 | <0.0001 * | 40 | 0 | 27 | <0.0001 | <0.0001 * |
| B vs C | 187 | 0 | 17 | <0.0001 | <0.0001 * | 40 | 0 | 17 | <0.0001 | <0.0001 * |
| C vs D | 187 | 71 | 2 | <0.0001 | <0.0001 * | 40 | 32 | 1 | <0.0001 | <0.0001 * |
| A vs D | 187 | 37 | 19 | 0.0222 | 0.0222 * | 40 | 20 | 6 | 0.0611 | 0.0611 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## counterfactual split (39 cases, 186 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| A | 3 | **70.8** ± 1.4 | 64.7–76.6 | 71.2 ± 1.6 | 66.3–75.8 | 75.3 | 100.0 | 95.2 | 70.2 |
| B | 3 | **90.3** ± 1.2 | 87.6–93.9 | 90.1 ± 0.8 | 87.4–93.4 | 89.2 | 100.0 | 100.0 | 86.6 |
| C | 3 | **97.6** ± 0.8 | 95.7–99.6 | 97.1 ± 0.8 | 95.2–99.4 | 96.2 | 100.0 | 100.0 | 97.4 |
| D | 3 | **70.2** ± 2.1 | 64.5–77.3 | 69.4 ± 2.5 | 63.3–76.0 | 74.7 | 100.0 | 96.8 | 59.5 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| A | 95.0 | 10.3 | 0.0 | 0.00 | 0.24 | 0.00 | 17,762 | 0.0057 | 5.4 |
| B | 100.0 | 2.7 | 0.0 | 0.00 | 0.00 | 0.00 | 5,677 | 0.0024 | 5.0 |
| C | 100.0 | 3.4 | 0.0 | 0.00 | 0.00 | 0.00 | 6,053 | 0.0025 | 5.8 |
| D | 100.0 | 23.3 | 0.0 | 0.00 | 0.17 | 0.00 | 51,943 | 0.0173 | 31.4 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**A**: supported → supported 81, unresolved 32, potential_red_flag 13; unresolved → unresolved 18, potential_red_flag 2; potential_red_flag → supported 2, potential_red_flag 38  
**B**: supported → supported 109, unresolved 14, potential_red_flag 3; unresolved → unresolved 19, potential_red_flag 1; potential_red_flag → potential_red_flag 40  
**C**: supported → supported 121, potential_red_flag 5; unresolved → unresolved 20; potential_red_flag → potential_red_flag 40  
**D**: supported → supported 91, unresolved 16, potential_red_flag 19; unresolved → unresolved 5, potential_red_flag 15; potential_red_flag → potential_red_flag 40  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 4 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| A vs B | 186 | 0 | 36 | <0.0001 | <0.0001 * | 39 | 0 | 25 | <0.0001 | <0.0001 * |
| B vs C | 186 | 2 | 15 | 0.0023 | 0.0047 * | 39 | 2 | 15 | 0.0027 | 0.0054 * |
| C vs D | 186 | 55 | 3 | <0.0001 | <0.0001 * | 39 | 30 | 1 | <0.0001 | <0.0001 * |
| A vs D | 186 | 24 | 21 | 0.7660 | 0.7660 | 39 | 12 | 8 | 0.8897 | 0.8897 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Counterfactual consistency

Each twin differs from its test case in one fact, which flips exactly one claim's correct verdict. **CCR**: share of those claims where the system is right on both the original and the twin. **Stability**: the same for the claims whose verdict must not change.

| System | Flipped claims | CCR | Unchanged claims | Stability | By edit (right on both / pairs) |
|---|---|---|---|---|---|
| A | 39 | 76.92 | 147 | 68.03 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 3/6; income: ird_lower -> match 5/5; income: match -> ird_lower 3/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 4/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 2/3; savings: match -> bank_lower 1/1 |
| B | 39 | 97.44 | 147 | 83.67 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 6/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| C | 39 | 94.87 | 147 | 96.6 | bonus: credited -> pending 5/5; bonus: pending -> credited 6/6; equity: gap_deposit -> covered 5/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D | 39 | 74.36 | 147 | 56.46 | bonus: credited -> pending 1/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 6/6; income: ird_lower -> match 5/5; income: match -> ird_lower 6/6; sale: docs_missing -> ok 1/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
