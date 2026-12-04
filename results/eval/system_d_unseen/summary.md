# Evaluation: system_d_unseen

Model(s): deepseek-flash · generated 2026-12-04T13:51:49

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test_unseen split (20 cases, 85 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C | 1 | **96.0** ± 0.0 | 91.8–99.2 | 95.3 ± 0.0 | 90.9–98.8 | 95.3 | 100.0 | 100.0 | 93.6 |
| D | 1 | **99.2** ± 0.0 | 97.5–100.0 | 98.8 ± 0.0 | 96.2–100.0 | 100.0 | 100.0 | 98.8 | 100.0 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C | 100.0 | 6.9 | 0.0 | 0.00 | 0.00 | 0.00 | 8,310 | 0.0052 | 17.5 |
| D | 100.0 | 0.0 | 0.0 | 0.00 | 0.05 | 0.00 | 56,904 | 0.0229 | 57.3 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C**: supported → supported 45, potential_red_flag 2; unresolved → unresolved 9, potential_red_flag 2; potential_red_flag → potential_red_flag 27  
**D**: supported → supported 47; unresolved → unresolved 11; potential_red_flag → potential_red_flag 27  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C vs D | 85 | 1 | 4 | 0.3750 | 0.3750 | 20 | 0 | 3 | 0.2500 | 0.2500 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
