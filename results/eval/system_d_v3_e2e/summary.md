# Evaluation: system_d_v3_e2e

Model(s): deepseek-flash · generated 2026-12-04T12:38:38

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2). Paraphrase twins intact: 81 files match the manifest frozen on 2026-11-26T22:28:54 (seed 7608).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C_e2e | 1 | **92.9** ± 0.0 | 88.2–97.0 | 93.0 ± 0.0 | 88.4–97.0 | 93.6 | 99.5 | 99.5 | 90.5 |
| D_e2e | 1 | **96.8** ± 0.0 | 94.2–99.1 | 96.3 ± 0.0 | 93.2–98.9 | 96.8 | 98.9 | 98.4 | 94.6 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C_e2e | 96.2 | 0.0 | 9.1 | 0.12 | 0.03 | 0.00 | 8,500 | 0.0052 | 14.2 |
| D_e2e | 96.2 | 0.7 | 13.6 | 0.15 | 0.07 | 0.00 | 59,178 | 0.0233 | 50.9 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C_e2e**: supported → supported 105, unresolved 8; unresolved → supported 2, unresolved 20; potential_red_flag → supported 1, unresolved 1, potential_red_flag 50  
**D_e2e**: supported → supported 112, potential_red_flag 1; unresolved → supported 3, unresolved 19; potential_red_flag → unresolved 2, potential_red_flag 50  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C_e2e vs D_e2e | 187 | 4 | 10 | 0.1796 | 0.1796 | 40 | 2 | 6 | 0.1250 | 0.1250 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## paraphrase split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| C_e2e | 1 | **96.3** ± 0.0 | 92.9–99.2 | 96.3 ± 0.0 | 93.2–98.9 | 96.3 | 98.9 | 100.0 | 94.1 |
| D_e2e | 1 | **96.7** ± 0.0 | 93.4–99.2 | 96.8 ± 0.0 | 94.5–98.9 | 97.9 | 98.9 | 98.4 | 96.2 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| C_e2e | 100.0 | 0.7 | 13.6 | 0.05 | 0.00 | 0.00 | 8,257 | 0.0050 | 12.8 |
| D_e2e | 100.0 | 0.0 | 13.6 | 0.05 | 0.07 | 0.00 | 58,315 | 0.0224 | 43.3 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**C_e2e**: supported → supported 109, unresolved 3, potential_red_flag 1; unresolved → supported 3, unresolved 19; potential_red_flag → potential_red_flag 52  
**D_e2e**: supported → supported 112, unresolved 1; unresolved → supported 3, unresolved 19; potential_red_flag → potential_red_flag 52  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| C_e2e vs D_e2e | 187 | 3 | 4 | 1.0000 | 1.0000 | 40 | 3 | 3 | 0.9688 | 0.9688 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Claim extraction (declaration → atomic claims)

Each answer-key claim is paired with at most one extracted claim (same type, same amount or overlapping wording). Precision = paired / extracted; recall = paired / answer-key claims. Field accuracies are over the paired claims; entity F1 compares the named people and organisations. Mean ± sd over repeats.

| Split | Extractor | Runs | Precision | Recall | **F1** | Type | Amount | Currency | Period start | Entity F1 | Recall by claim type | Tokens / case |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| test | llm:deepseek-flash | 1 | 97.9 ± 0.0 | 100.0 ± 0.0 | **98.9 ± 0.0** | 100.0 ± 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 98.9 ± 0.0 | 100.0 ± 0.0 | employment 100.0, property_purchase 100.0, property_sale 100.0 | 4,070 |
| paraphrase | llm:deepseek-flash | 1 | 100.0 ± 0.0 | 100.0 ± 0.0 | **100.0 ± 0.0** | 100.0 ± 0.0 | 100.0 ± 0.0 | 99.5 ± 0.0 | 98.9 ± 0.0 | 99.8 ± 0.0 | employment 100.0, property_purchase 100.0, property_sale 100.0 | 4,413 |

Runs named `<system>_e2e` verify these extracted claims instead of the answer-key claims, so `C` vs `C_e2e` shows what extraction errors cost the final verdicts.

## Paraphrase stability

Each twin has the same documents and answer key as its test case; only the declaration is reworded (wording, number and month format, sentence order). No verdict should change. **Agreement**: share of claims with the same verdict on both. **Right on both**: same verdict and it is the correct one. **Changed and wrong**: the twin's verdict differs and is wrong, the failure this test looks for.

| System | Claims | Agreement | Right on both | Changed and wrong |
|---|---|---|---|---|
| C_e2e | 187 | 92.0 | 90.9 | 2.7 |
| D_e2e | 187 | 97.9 | 96.3 | 0.5 |

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
