# Evaluation: smoke_test

Model(s): deepseek-chat · generated 2026-11-28T18:09:38

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test split (1 cases, 6 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C | 1 | **100.0** ± 0.0 | —–— | 100.0 ± 0.0 | —–— | 100.0 | 100.0 | 100.0 | 100.0 |
| D | 1 | **66.7** ± 0.0 | —–— | 66.7 ± 0.0 | —–— | 66.7 | 100.0 | 100.0 | 45.2 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C | 100.0 | 0.0 | 0.0 | 0.00 | 0.00 | 0.00 | 6,970 | 0.0029 | 4.3 |
| D | 100.0 | 40.0 | 0.0 | 0.00 | 0.00 | 0.00 | 63,922 | 0.0211 | 32.4 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C**: supported → supported 4; unresolved → unresolved 1; potential_red_flag → potential_red_flag 1  
**D**: supported → supported 3, potential_red_flag 1; unresolved → potential_red_flag 1; potential_red_flag → potential_red_flag 1  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C vs D | 6 | 2 | 0 | 0.5000 | 0.5000 | 1 | 1 | 0 | 1.0000 | 1.0000 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
