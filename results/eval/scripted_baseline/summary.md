# Evaluation: scripted_baseline

Model(s): scripted-policy (no AI) · generated 2026-11-26T22:31:29

> Test set intact: 163 files match the manifest frozen on 2026-11-26T16:30:44 (seed 7607, generator v1.2). Paraphrase twins intact: 81 files match the manifest frozen on 2026-11-26T22:28:54 (seed 7608).

ELVS counts a claim as correct only if the verdict, the cited evidence and the arithmetic are all right. **Primary score (pre-specified, proposal Eq. 1): per-case ELVS**, the equally weighted mean of each case's ELVS, so larger cases do not dominate. Claim-level ELVS (every claim weighs the same) is shown as a secondary view. 95% confidence intervals resample whole cases (2,000 bootstrap samples). With several repeats, the mean ± sd is over repeats, and CIs and paired tests use each claim's majority outcome.

## test split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| D | 1 | **55.0** ± 0.0 | 49.2–61.1 | 52.9 ± 0.0 | 48.4–57.3 | 79.7 | 73.8 | 87.7 | 54.4 |
| D_e2e | 1 | **58.9** ± 0.0 | 53.1–64.8 | 57.2 ± 0.0 | 51.8–62.3 | 77.0 | 80.2 | 87.2 | 50.6 |
| D_no_rag | 1 | **14.7** ± 0.0 | 7.3–24.4 | 9.6 ± 0.0 | 5.6–15.0 | 27.8 | 9.6 | 44.4 | 30.6 |
| D_no_graph | 1 | **55.0** ± 0.0 | 49.2–61.1 | 52.9 ± 0.0 | 48.4–57.3 | 79.7 | 73.8 | 87.7 | 54.4 |
| D_no_gate | 1 | **55.0** ± 0.0 | 49.2–61.1 | 52.9 ± 0.0 | 48.4–57.3 | 79.7 | 73.8 | 87.7 | 54.4 |
| D_no_playbooks | 1 | **55.0** ± 0.0 | 49.2–61.1 | 52.9 ± 0.0 | 48.4–57.3 | 79.7 | 73.8 | 87.7 | 54.4 |
| D_rev | 1 | **55.0** ± 0.0 | 49.2–61.1 | 52.9 ± 0.0 | 48.4–57.3 | 79.7 | 73.8 | 87.7 | 54.4 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| D | 86.5 | 23.0 | 0.0 | 1.23 | 0.57 | 0.00 | 0 | 0.0000 | 0.0 |
| D_e2e | 63.5 | 17.8 | 0.0 | 1.23 | 0.60 | 0.00 | 0 | 0.0000 | 0.1 |
| D_no_rag | 57.7 | 6.7 | 0.0 | 4.22 | 2.60 | — | 0 | 0.0000 | 0.0 |
| D_no_graph | 86.5 | 23.0 | 0.0 | 1.23 | 0.57 | 0.00 | 0 | 0.0000 | 0.0 |
| D_no_gate | 86.5 | 23.0 | 0.0 | 1.23 | 0.57 | 0.00 | 0 | 0.0000 | 0.0 |
| D_no_playbooks | 86.5 | 23.0 | 0.0 | 1.23 | 0.57 | 0.00 | 0 | 0.0000 | 0.0 |
| D_rev | 86.5 | 23.0 | 0.0 | 1.23 | 0.57 | 0.00 | 0 | 0.0000 | 0.1 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**D**: supported → supported 104, potential_red_flag 9; unresolved → potential_red_flag 22; potential_red_flag → supported 7, potential_red_flag 45  
**D_e2e**: supported → supported 111, potential_red_flag 2; unresolved → potential_red_flag 22; potential_red_flag → supported 19, potential_red_flag 33  
**D_no_rag**: supported → unresolved 104, potential_red_flag 9; unresolved → unresolved 22; potential_red_flag → unresolved 22, potential_red_flag 30  
**D_no_graph**: supported → supported 104, potential_red_flag 9; unresolved → potential_red_flag 22; potential_red_flag → supported 7, potential_red_flag 45  
**D_no_gate**: supported → supported 104, potential_red_flag 9; unresolved → potential_red_flag 22; potential_red_flag → supported 7, potential_red_flag 45  
**D_no_playbooks**: supported → supported 104, potential_red_flag 9; unresolved → potential_red_flag 22; potential_red_flag → supported 7, potential_red_flag 45  
**D_rev**: supported → supported 104, potential_red_flag 9; unresolved → potential_red_flag 22; potential_red_flag → supported 7, potential_red_flag 45  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 6 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| D vs D_no_rag | 187 | 81 | 0 | <0.0001 | <0.0001 * | 40 | 35 | 0 | <0.0001 | <0.0001 * |
| D vs D_no_graph | 187 | 0 | 0 | 1.0000 | 1.0000 | 40 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_no_gate | 187 | 0 | 0 | 1.0000 | 1.0000 | 40 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_no_playbooks | 187 | 0 | 0 | 1.0000 | 1.0000 | 40 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_rev | 187 | 0 | 0 | 1.0000 | 1.0000 | 40 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_e2e | 187 | 5 | 13 | 0.0963 | 0.4813 | 40 | 2 | 10 | 0.0605 | 0.3027 |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## counterfactual split (39 cases, 186 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| D | 1 | **51.9** ± 0.0 | 44.8–59.0 | 52.7 ± 0.0 | 47.3–58.1 | 75.3 | 73.7 | 89.8 | 48.5 |
| D_e2e | 1 | **58.3** ± 0.0 | 50.7–66.1 | 59.1 ± 0.0 | 53.8–64.8 | 79.6 | 80.7 | 88.2 | 50.1 |
| D_no_rag | 1 | **9.2** ± 0.0 | 4.4–14.8 | 7.0 ± 0.0 | 3.4–11.4 | 21.0 | 7.0 | 41.4 | 24.9 |
| D_no_graph | 1 | **51.9** ± 0.0 | 44.8–59.0 | 52.7 ± 0.0 | 47.3–58.1 | 75.3 | 73.7 | 89.8 | 48.5 |
| D_no_gate | 1 | **51.9** ± 0.0 | 44.8–59.0 | 52.7 ± 0.0 | 47.3–58.1 | 75.3 | 73.7 | 89.8 | 48.5 |
| D_no_playbooks | 1 | **51.9** ± 0.0 | 44.8–59.0 | 52.7 ± 0.0 | 47.3–58.1 | 75.3 | 73.7 | 89.8 | 48.5 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| D | 72.5 | 23.3 | 5.0 | 1.26 | 0.49 | 0.00 | 0 | 0.0000 | 0.0 |
| D_e2e | 62.5 | 15.1 | 5.0 | 1.21 | 0.56 | 0.00 | 0 | 0.0000 | 0.1 |
| D_no_rag | 47.5 | 10.3 | 0.0 | 4.44 | 2.79 | — | 0 | 0.0000 | 0.0 |
| D_no_graph | 72.5 | 23.3 | 5.0 | 1.26 | 0.49 | 0.00 | 0 | 0.0000 | 0.0 |
| D_no_gate | 72.5 | 23.3 | 5.0 | 1.26 | 0.49 | 0.00 | 0 | 0.0000 | 0.0 |
| D_no_playbooks | 72.5 | 23.3 | 5.0 | 1.26 | 0.49 | 0.00 | 0 | 0.0000 | 0.0 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**D**: supported → supported 111, potential_red_flag 15; unresolved → supported 1, potential_red_flag 19; potential_red_flag → supported 11, potential_red_flag 29  
**D_e2e**: supported → supported 123, potential_red_flag 3; unresolved → supported 1, potential_red_flag 19; potential_red_flag → supported 15, potential_red_flag 25  
**D_no_rag**: supported → unresolved 111, potential_red_flag 15; unresolved → unresolved 20; potential_red_flag → unresolved 21, potential_red_flag 19  
**D_no_graph**: supported → supported 111, potential_red_flag 15; unresolved → supported 1, potential_red_flag 19; potential_red_flag → supported 11, potential_red_flag 29  
**D_no_gate**: supported → supported 111, potential_red_flag 15; unresolved → supported 1, potential_red_flag 19; potential_red_flag → supported 11, potential_red_flag 29  
**D_no_playbooks**: supported → supported 111, potential_red_flag 15; unresolved → supported 1, potential_red_flag 19; potential_red_flag → supported 11, potential_red_flag 29  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 5 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| D vs D_no_rag | 186 | 85 | 0 | <0.0001 | <0.0001 * | 39 | 36 | 0 | <0.0001 | <0.0001 * |
| D vs D_no_graph | 186 | 0 | 0 | 1.0000 | 1.0000 | 39 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_no_gate | 186 | 0 | 0 | 1.0000 | 1.0000 | 39 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_no_playbooks | 186 | 0 | 0 | 1.0000 | 1.0000 | 39 | 0 | 0 | 1.0000 | 1.0000 |
| D vs D_e2e | 186 | 2 | 14 | 0.0042 | 0.0167 * | 39 | 0 | 12 | 0.0005 | 0.0020 * |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## paraphrase split (40 cases, 187 claims)

| System | Runs | **Per-case ELVS** (mean ± sd) | 95% CI | Claim-level ELVS | 95% CI | Status S | Evidence E | Arithmetic A | Macro-F1 |
|---|---|---|---|---|---|---|---|---|---|
| D | 1 | **55.0** ± 0.0 | 49.2–61.1 | 52.9 ± 0.0 | 48.4–57.3 | 79.7 | 73.8 | 87.7 | 54.4 |
| D_e2e | 1 | **37.2** ± 0.0 | 30.7–44.4 | 36.4 ± 0.0 | 31.2–41.2 | 38.5 | 47.1 | 73.3 | 33.9 |

| System | Red-flag recall | False flags | False resolutions | Unsupported facts / case | Arithmetic errors / case | Median numeric error % | Tokens / case | Cost / case (USD) | Seconds / case |
|---|---|---|---|---|---|---|---|---|---|
| D | 86.5 | 23.0 | 0.0 | 1.23 | 0.57 | 0.00 | 0 | 0.0000 | 0.1 |
| D_e2e | 28.9 | 9.6 | 0.0 | 0.70 | 1.25 | 0.00 | 0 | 0.0000 | 0.1 |

<details><summary>Confusion matrices (rows = correct verdict, columns = system verdict; majority over repeats)</summary>

**D**: supported → supported 104, potential_red_flag 9; unresolved → potential_red_flag 22; potential_red_flag → supported 7, potential_red_flag 45  
**D_e2e**: supported → supported 57, unresolved 11, none 45; unresolved → potential_red_flag 13, none 9; potential_red_flag → supported 8, potential_red_flag 15, none 29  

</details>


**Paired comparisons** (same claims / cases). McNemar: claim-level pass/fail. Wilcoxon signed-rank: per-case ELVS (matches the primary score). Holm-adjusted p-values correct for running 1 comparisons.

| Comparison | Claims | Only first right | Only second right | McNemar p | Holm p | Cases | First better | Second better | Wilcoxon p | Holm p |
|---|---|---|---|---|---|---|---|---|---|---|
| D vs D_e2e | 187 | 45 | 14 | <0.0001 | <0.0001 * | 40 | 22 | 1 | <0.0001 | <0.0001 * |

\* Holm-adjusted p < 0.05: the difference is unlikely to be chance, even after allowing for the number of comparisons.

## Claim extraction (declaration → atomic claims)

Each answer-key claim is paired with at most one extracted claim (same type, same amount or overlapping wording). Precision = paired / extracted; recall = paired / answer-key claims. Field accuracies are over the paired claims; entity F1 compares the named people and organisations. Mean ± sd over repeats.

| Split | Extractor | Runs | Precision | Recall | **F1** | Type | Amount | Currency | Period start | Entity F1 | Recall by claim type | Tokens / case |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| test | rules (no AI) | 1 | 94.0 ± 0.0 | 100.0 ± 0.0 | **96.9 ± 0.0** | 88.2 ± 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 78.6 ± 0.0 | 87.1 ± 0.0 | employment 100.0, property_purchase 100.0, property_sale 100.0 | 0 |
| counterfactual | rules (no AI) | 1 | 94.4 ± 0.0 | 100.0 ± 0.0 | **97.1 ± 0.0** | 88.2 ± 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 78.5 ± 0.0 | 87.1 ± 0.0 | employment 100.0, property_purchase 100.0, property_sale 100.0 | 0 |
| paraphrase | rules (no AI) | 1 | 89.7 ± 0.0 | 55.6 ± 0.0 | **68.6 ± 0.0** | 91.3 ± 0.0 | 100.0 ± 0.0 | 100.0 ± 0.0 | 54.8 ± 0.0 | 77.6 ± 0.0 | employment 70.8, property_purchase 43.2, property_sale 0.0 | 0 |

Runs named `<system>_e2e` verify these extracted claims instead of the answer-key claims, so `C` vs `C_e2e` shows what extraction errors cost the final verdicts.

## Counterfactual consistency

Each twin differs from its test case in one fact, which flips exactly one claim's correct verdict. **CCR**: share of those claims where the system is right on both the original and the twin. **Stability**: the same for the claims whose verdict must not change.

| System | Flipped claims | CCR | Unchanged claims | Stability | By edit (right on both / pairs) |
|---|---|---|---|---|---|
| D | 39 | 30.77 | 147 | 79.59 | bonus: credited -> pending 0/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 0/6; income: ird_lower -> match 1/5; income: match -> ird_lower 1/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D_e2e | 39 | 30.77 | 147 | 80.27 | bonus: credited -> pending 0/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 2/6; income: ird_lower -> match 0/5; income: match -> ird_lower 0/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D_no_rag | 39 | 0.0 | 147 | 22.45 | bonus: credited -> pending 0/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 0/6; income: ird_lower -> match 0/5; income: match -> ird_lower 0/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 0/5; sale: ok -> not_on_title 0/1; savings: bank_lower -> match 0/3; savings: match -> bank_lower 0/1 |
| D_no_graph | 39 | 30.77 | 147 | 79.59 | bonus: credited -> pending 0/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 0/6; income: ird_lower -> match 1/5; income: match -> ird_lower 1/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D_no_gate | 39 | 30.77 | 147 | 79.59 | bonus: credited -> pending 0/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 0/6; income: ird_lower -> match 1/5; income: match -> ird_lower 1/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |
| D_no_playbooks | 39 | 30.77 | 147 | 79.59 | bonus: credited -> pending 0/5; bonus: pending -> credited 0/6; equity: gap_deposit -> covered 0/6; income: ird_lower -> match 1/5; income: match -> ird_lower 1/6; sale: docs_missing -> ok 0/1; sale: not_on_title -> ok 5/5; sale: ok -> not_on_title 1/1; savings: bank_lower -> match 3/3; savings: match -> bank_lower 1/1 |

## Paraphrase stability

Each twin has the same documents and answer key as its test case; only the declaration is reworded (wording, number and month format, sentence order). No verdict should change. **Agreement**: share of claims with the same verdict on both. **Right on both**: same verdict and it is the correct one. **Changed and wrong**: the twin's verdict differs and is wrong, the failure this test looks for.

| System | Claims | Agreement | Right on both | Changed and wrong |
|---|---|---|---|---|
| D | 187 | 100.0 | 79.7 | 0.0 |
| D_e2e | 187 | 48.1 | 36.9 | 50.3 |

## Reading this report

- Red-flag recall matters most in AML: a missed red flag can mean onboarding a client with illicit funds.
- False resolutions (an unresolved claim called supported) are the next most serious error.
- Overlapping confidence intervals and p ≥ 0.05 mean the test set cannot separate the two systems.
- Scripted runs (model 'scripted-policy (no AI)') test the workflow with a fixed rule, not a model.
