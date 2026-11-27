# Retrieval comparison: finding the evidence for each claim

Query = the claim; candidates = every evidence span in the case (plus look-alike distractors in the second table of each split). Top-1 = the first hit is gold evidence; MRR = mean of 1/rank of the first gold span; R@3 = gold span in the top 3; 'Distractor first' = the top hit was a planted look-alike. Rates are per-case means (%), 95% CI by case bootstrap. Embedding model: `sentence-transformers/all-MiniLM-L6-v2`.

## dev · no distractors (3 cases, 15 claims, 8.2 candidates / claim)

| Method | Top-1 | 95% CI | MRR | 95% CI | R@3 | Distractor first |
|---|---|---|---|---|---|---|
| tfidf | 86.1 | 75.0–100.0 | 93.1 | 87.5–100.0 | 100.0 | — |
| bm25 | 94.4 | 83.3–100.0 | 97.2 | 91.7–100.0 | 100.0 | — |
| embed | 86.1 | 75.0–100.0 | 91.7 | 83.3–100.0 | 100.0 | — |
| hybrid | 94.4 | 83.3–100.0 | 97.2 | 91.7–100.0 | 100.0 | — |

## dev · with distractors (3 cases, 15 claims, 11.6 candidates / claim)

| Method | Top-1 | 95% CI | MRR | 95% CI | R@3 | Distractor first |
|---|---|---|---|---|---|---|
| tfidf | 77.8 | 50.0–100.0 | 88.9 | 75.0–100.0 | 100.0 | 16.7 |
| bm25 | 86.1 | 75.0–100.0 | 93.1 | 87.5–100.0 | 100.0 | 0.0 |
| embed | 72.8 | 60.0–83.3 | 84.3 | 80.0–91.7 | 91.7 | 13.3 |
| hybrid | 86.1 | 75.0–100.0 | 93.1 | 87.5–100.0 | 100.0 | 0.0 |

## test · no distractors (40 cases, 187 claims, 10.6 candidates / claim)

| Method | Top-1 | 95% CI | MRR | 95% CI | R@3 | Distractor first |
|---|---|---|---|---|---|---|
| tfidf | 67.9 | 62.9–73.1 | 78.0 | 74.6–81.4 | 89.0 | — |
| bm25 | 63.6 | 59.1–68.6 | 75.6 | 72.6–79.0 | 83.6 | — |
| embed | 60.4 | 54.2–66.6 | 74.2 | 70.3–78.2 | 89.8 | — |
| hybrid | 60.4 | 55.6–65.4 | 74.4 | 71.1–77.9 | 83.5 | — |

Paired per-case MRR (exact Wilcoxon signed-rank, Holm-corrected):

| Comparison | Cases first better | Cases second better | p | Holm p |
|---|---|---|---|---|
| tfidf vs bm25 | 21 | 4 | 0.0015 | 0.0089 * |
| tfidf vs embed | 22 | 9 | 0.0351 | 0.1404 |
| tfidf vs hybrid | 23 | 7 | 0.0023 | 0.0116 * |
| bm25 vs embed | 17 | 14 | 0.3698 | 1.0000 |
| bm25 vs hybrid | 12 | 10 | 0.3923 | 1.0000 |
| embed vs hybrid | 15 | 14 | 0.8355 | 1.0000 |

## test · with distractors (40 cases, 187 claims, 12.9 candidates / claim)

| Method | Top-1 | 95% CI | MRR | 95% CI | R@3 | Distractor first |
|---|---|---|---|---|---|---|
| tfidf | 64.2 | 57.9–70.7 | 75.7 | 71.7–79.9 | 85.2 | 7.6 |
| bm25 | 63.6 | 59.1–68.6 | 75.6 | 72.5–79.0 | 83.6 | 0.4 |
| embed | 41.0 | 34.5–48.3 | 63.0 | 58.8–67.6 | 79.5 | 19.4 |
| hybrid | 63.9 | 59.3–68.7 | 76.3 | 73.0–79.6 | 84.0 | 0.4 |

Paired per-case MRR (exact Wilcoxon signed-rank, Holm-corrected):

| Comparison | Cases first better | Cases second better | p | Holm p |
|---|---|---|---|---|
| tfidf vs bm25 | 20 | 10 | 0.4930 | 1.0000 |
| tfidf vs embed | 27 | 8 | <0.0001 | <0.0001 * |
| tfidf vs hybrid | 19 | 15 | 0.9563 | 1.0000 |
| bm25 vs embed | 32 | 5 | <0.0001 | <0.0001 * |
| bm25 vs hybrid | 11 | 13 | 0.5982 | 1.0000 |
| embed vs hybrid | 2 | 34 | <0.0001 | <0.0001 * |

Dev cases were used while building the system; report the test split. Distractors are planted copies with one fact changed (amount ±8–25%, year shifted, or another company's name).
