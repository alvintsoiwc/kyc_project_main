# Project Progress & AI Handover Log
**Project**: Evidence-Linked Source-of-Wealth (SoW) Verification Agent for Hong Kong Client Onboarding  
**Course**: HKU COMP7607A (NeurIPS Proposal v7)  
**Last Updated**: 2026-12-14  

---

## Current handover: report feedback revision (14 December 2026)

The latest revised report is [`report/COMP7607_Team63_Final_Project_Report.pdf`](report/COMP7607_Team63_Final_Project_Report.pdf), with its matching [LaTeX source package](report/COMP7607_Team63_Final_Project_Report_LaTeX_Source.zip). The consolidated report revision was prepared on `docs/report-review-fixes`; check Git status for any later edits. The report now has numbered references, a compact main-results table in Section 4.1 (with full metrics in Appendix B), an Officer Mode web UI screenshot (`DEV_02` live `qwen3.5:9b` screening), and no page-1 preprint notice.

The report was revised after pre-submission review feedback. The preserved entries below describe the team's development history; interpret early conclusions as historical observations, not as established or regulatory facts. When wording differs, use the revised report and the saved evaluation records, and retain their sample sizes and limitations:

- The original H2 concerns reductions in unsupported findings and false resolution. Both B and C already scored zero on those measures on the original test, so a reduction cannot be established there. C improved the primary ELVS, a separate result. Development cases (`DEV_01`–`DEV_03`) are described as hand-authored, team-reviewed cases.
- The single-run end-to-end test falsely resolved 2/22 unresolved claims (9.1%) for C and 3/22 (13.6%) for D. The measured C–D ELVS differences were not statistically significant; fresh-seed cases come from the same synthetic generator.
- D's reported 0/202 false alarms in fault injection counts nine correct findings as accepted only after adding a consistency check required by D. It is not a live false-flag rate.
- The playbook ablation was statistically significant; individual RAG, graph, and gate ablations were not after correction. Similarities between playbooks and synthetic gold-label rules may contribute to the observed playbook effect. The graph ablation's 4.5% false-resolution rate is 1/22 unresolved claims.
- In retrieval, TF-IDF significantly exceeded BM25 on clean-data MRR (Holm-adjusted p = 0.0089); under distractors BM25 exceeded SBERT on MRR. Fifteen of 39 counterfactual pairs also change the recorded content of at least one sibling claim, even though each pair targets one gold verdict.
- The ±5% tolerance, fallback tax rate and savings assumptions described below are prototype benchmark rules, not verified HKMA requirements. Results on synthetic cases do not demonstrate deployment readiness or independently establish real-world generalization.

## 1. Purpose of This Document
This file serves as the persistent **AI Handover & Progress Log**. Any future AI coding agent or team member working in this repository should read this file first to understand:
1. The exact repository architecture and file paths.
2. What milestones and workstreams have already been completed.
3. Domain rules frozen from the proposal (including the **±5.0% numeric tolerance** and **Post-Tax Savings Rate** rules).
4. Live experimental results recorded so far on the Development Set (`DEV_01`–`DEV_03`) comparing `deepseek-chat` vs. local `qwen3.5:9b`.
5. Remaining tasks for the **30 November**, **11 December**, and **15 December 2026** deadlines.

---

## 2. Repository Map

```text
project_proposal/
├── SoW_Verification_NeurIPS_Proposal_v7.pdf   # Official project proposal
├── AI_PROGRESS_LOG.md                         # This handover & progress log
├── .env                                       # Contains DEEPSEEK_API_KEY (auto-loaded by src/llm_config.py)
├── data/
│   ├── registries/
│   │   ├── mock_company_registry.json         # 4 synthetic HK Companies Registry records (incl. CR-3109452 trap)
│   │   └── mock_land_registry.json            # 4 synthetic HK Land Registry records (incl. PR-NT-3319 3rd-party trap)
│   ├── policy/
│   │   └── aml_sow_policy_corpus.json         # 5 versioned HKMA AML/SoW guidance excerpts (POL-HKMA-SOW-01..05)
│   └── cases/
│       └── dev/                               # 3 Development Cases (15 atomic claims total)
│           ├── DEV_01_packet.json & DEV_01_gold.json
│           ├── DEV_02_packet.json & DEV_02_gold.json
│           └── DEV_03_packet.json & DEV_03_gold.json
├── src/
│   ├── llm_config.py                          # Endpoint registry for `deepseek-chat` and `qwen3.5-9b-local`
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── models.py                          # Zero-dependency typed dataclasses (ClientPacket, AtomicClaim, GoldCaseRecord, etc.)
│   ├── tools/
│   │   ├── __init__.py
│   │   └── verification_tools.py              # All 6 bounded tools (VerificationToolbox)
│   ├── harness/
│   │   ├── llm_client.py                      # OpenAI-compatible + native Ollama JSON client with token/cost/latency logging
│   │   └── completion_gate.py                 # Deterministic Citation & Completion Gate (CitationCompletionGate)
│   ├── systems/
│   │   ├── __init__.py
│   │   ├── playbooks.py                       # Domain verification playbooks (Employment, Property Sale, Property Purchase)
│   │   └── runner.py                          # SoWVerificationRunner for Systems A, B, C & Ablations
│   └── eval/
│       ├── __init__.py
│       └── metrics.py                         # Primary ELVS (Eq. 1), CCR (Eq. 2), Red-Flag Recall, False-Resolution scorers
└── scripts/
    ├── validate_dataset.py                    # Validates all JSON packets, span character offsets, and gold numeric tolerances
    ├── demo_tools_and_scorer.py               # Standalone demo of the 6 tools, Citation Gate, and ELVS grader
    └── run_dev_benchmark.py                   # CLI runner for dry-run or live A/B/C benchmarks
```

---

## 3. Core Domain & Scoring Rules (Frozen)

1. **Three Permitted Finding Statuses (`VerificationStatus`)**:
   - `supported`: Cited documentary span matches the claim AND any numeric check agrees within **±5.0% tolerance**.
   - `unresolved`: Required documentary evidence is missing or insufficient (must explicitly state `missing_evidence_explanation`).
   - `potential_red_flag`: Cited evidence or registry record conflicts with the claim OR numeric/savings-rate checks fail beyond **±5.0% tolerance**. *(Note: A red flag is a compliance review trigger, never an automated approval/rejection.)*
2. **Post-Tax Employment Savings Rate Rule (`POL-HKMA-SOW-02`)**:
   - Gross salary never converts 100% into accumulated savings.
   - `calc_wealth_timeline` deducts documented IRD Salaries Tax (or 15% default) to obtain **Post-Tax Net Annual Income**, multiplies by `tenure_years * assumed_savings_rate`, and checks whether the client's claimed savings exceed the **55% maximum plausible post-tax savings rate benchmark** or conflict with documented bank balances by >5%.
3. **Primary Metric — Evidence-Linked Verification Score (ELVS, Eq. 1)**:
   $$\text{ELVS} = \frac{100}{N} \sum_{i=1}^{N} S_i E_i A_i$$
   where $S_i \in \{0,1\}$ is status correctness, $E_i \in \{0,1\}$ is valid cited span overlap (or naming the required missing item for `unresolved`), and $A_i \in \{0,1\}$ is arithmetic correctness within ±5%.

---

## 4. Live Experimental Findings on Development Cases (14 Nov 2026)

### 4.1 `deepseek-chat` (DeepSeek V3 API — Fast, Recommended Base Model)
Command:
```bash
python3 scripts/run_dev_benchmark.py --mode live --model deepseek-chat
```
- **Wall-Clock Speed**: **~4.5 to 7.0 seconds per case** (~45 seconds for the entire A/B/C benchmark).
- **API Cost**: **~$0.0025 to $0.0037 per case** (< $0.03 for a full benchmark run).
- **Live Results on `DEV_01`, `DEV_02`, `DEV_03`**:

| System Variant | DEV_01 ELVS | DEV_02 ELVS | DEV_03 ELVS | **Mean ELVS** | Mean $S$ (%) | Mean $E$ (%) | Mean $A$ (%) | Key Observation |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **System A** *(Single-prompt, no tools)* | 83.3 | 100.0 | 75.0 | **86.11** | 86.11% | 100.00% | 100.00% | Failed `DEV_01_C1B` (miscalculated 3-yr 35% post-tax savings rate without calculator) & `DEV_03_C4` (marked missing tax return as red flag). |
| **System B** *(LLM + 6 tools, no playbooks/gate)* | 100.0 | 100.0 | 75.0 | **91.67** | 91.67% | 100.00% | 100.00% | `calc_wealth_timeline` fixed `DEV_01_C1B` (raising `DEV_01` to 100.0), but still missed `DEV_03_C4` without the Employment Playbook. |
| **System C** *(Full Agent: Tools + Playbooks + Gate)* | **100.0** | **100.0** | **100.0** | **100.00** | **100.00%** | **100.00%** | **100.00%** | **100% across all 15 claims in all 3 dev cases.** Zero gate violations. |

### 4.2 `qwen3.5-9b-local` (Local Ollama on MacBook Air — Full A/B/C Run Completed!)
Command:
```bash
caffeinate -i python3 scripts/run_dev_benchmark.py --mode live --model qwen3.5-9b-local
```
- **Wall-Clock Speed**: **~75 to 275 seconds per case** (~29 minutes for the entire 9-call A/B/C benchmark with `caffeinate -i` and native `/api/chat` `think: False`).
- **Live Results on `DEV_01`, `DEV_02`, `DEV_03`**:

| System Variant | DEV_01 ELVS | DEV_02 ELVS | DEV_03 ELVS | **Mean ELVS** | Mean $S$ (%) | Mean $E$ (%) | Mean $A$ (%) | Total Arith Err |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **System A** *(Single-prompt, no tools)* | 83.3 | 60.0 | 50.0 | **64.44** | 79.44% | 91.67% | 78.33% | **3** |
| **System B** *(LLM + 6 tools, no playbooks/gate)* | 83.3 | 100.0 | 75.0 | **86.11** | 86.11% | 100.00% | 100.00% | **0** |
| **System C** *(Full Agent: Tools + Playbooks + Gate)* | 83.3 | **100.0** | **100.0** | **94.44** | **94.44%** | **100.00%** | **100.00%** | **0** |

- **Historical development-set observations (3 cases; exploratory)**:
  - Even on a compact **9B local model (`qwen3.5:9b`)**, adding the 6 deterministic tools (**System B**) jumps Mean ELVS by **+21.67 points** (`64.44` $\rightarrow$ `86.11`) and eliminates all **3 arithmetic errors** (`Mean A: 78.33%` $\rightarrow$ `100.00%`), providing descriptive support for improved arithmetic reliability in these development cases.
  - Adding the domain Playbooks and Citation Gate (**System C**) raises Mean ELVS by another **+8.33 points** (`86.11` $\rightarrow$ `94.44`), achieving **100.0/100 on both `DEV_02` and `DEV_03`**, showing an ELVS increase on these development cases; this does not establish the original H2 reductions in unsupported findings or false resolution.
  - Comparing `deepseek-chat` (`86.11` $\rightarrow$ `91.67` $\rightarrow$ `100.00`) vs. `qwen3.5:9b` (`64.44` $\rightarrow$ `86.11` $\rightarrow$ `94.44`) shows that this small development workflow was run with both model configurations; it does not establish general model-agnostic performance or banking-grade privacy.

---

## 5. Historical DeepSeek vs. Qwen Development-Set Observations

1. **Direct Prompting Errors in the Development Cases (System A)**:
   - Without deterministic tools, `deepseek-chat` (System A) failed the 3-year 35% post-tax savings rate calculation in `DEV_01_C1B` (falsely flagging a legitimate client), while `qwen3.5:9b` (System A) made **3 arithmetic errors**, missed the **60% payslip vs. IRD tax return discrepancy** in `DEV_02_C2`, and scored only **64.44% ELVS**.
2. **Deterministic Tools and Arithmetic in the Development Cases**:
   - Adding the 6 verification tools (**System B**) eliminated **100% of arithmetic errors** across both models (`Mean A: 100.00%`), boosting `qwen3.5:9b` from **64.44% $\rightarrow$ 86.11% (+21.67 ELVS)** and `deepseek-chat` from **86.11% $\rightarrow$ 91.67%–100.00%**.
3. **Playbooks and Citation Gate on the Development Cases**:
   - Adding domain Playbooks and the deterministic Citation & Completion Gate (**System C**) raised `qwen3.5:9b` further to **94.44% ELVS** and locked `deepseek-chat` at **100.00% ELVS** across all 3 development cases.
4. **Exploratory Local-Model Comparison**:
   - A compact 9B local model running inside **System C (`qwen3.5:9b`: 94.44% ELVS)** outperforms a frontier cloud model running without tools (**`deepseek-chat` System A: 86.11% ELVS**).
   - **Nov 20 Model Selection Decision**: We officially pin **`deepseek-chat`** as the primary base model for the held-out evaluation and ablations due to its **100.00% System C accuracy**, **~5s per-case latency**, and **~$0.003 per-case cost**, while retaining the `qwen3.5:9b` results as a small feasibility demonstration of local inference, not proof of banking-grade privacy or production readiness.

---

## 6. Saved Trace & Onboarding Memo Files (`logs/runs/`)

Every live run now automatically saves its full prompt, intermediate tool outputs, raw LLM JSON response, and human compliance onboarding memo in `logs/runs/<model>/System_<A|B|C>/`:
- `logs/runs/deepseek-chat/System_A/DEV_01..03_full_trace.json` & `_onboarding_memo.md`
- `logs/runs/deepseek-chat/System_B/DEV_01..03_full_trace.json` & `_onboarding_memo.md`
- `logs/runs/deepseek-chat/System_C/DEV_01..03_full_trace.json` & `_onboarding_memo.md`

---

## 7. Next Action Items & Remaining Milestones

- [x] **Milestone 1 (Due 15 Nov)**: Schemas, Mock Registries, Policy Corpus, and 3 Initial Dev Cases (`DEV_01`–`DEV_03`) — **COMPLETED**.
- [x] **Milestone 2 (Due 20 Nov)**: Base LLM evaluation on Dev Cases (`deepseek-chat` vs `qwen3.5:9b`) — **COMPLETED**.
- [x] **Milestone 3 Code (Due 30 Nov)**: 6 Core Verification Tools, Systems A/B/C, Citation Gate, and ELVS Scorer — **COMPLETED AHEAD OF SCHEDULE**.
- [x] **Milestone 4 (Due 5–8 Dec)** — **COMPLETED (scaled beyond proposal to 40 `test`, 39 `counterfactual`, 40 `paraphrase`, and 20 `test_unseen` frozen synthetic cases)**:
  1. Generated and SHA-256 froze held-out splits (`data/cases/test/`, `counterfactual/`, `paraphrase/`, `test_unseen/`) with `scripts/check_test_set.py` passing with 0 data problems and 0 calculator disagreements.
  2. Recorded hand-authored, team-reviewed development cases on `DEV_01`–`DEV_03` and exact-by-construction gold keys on generated splits.
  3. Built 39 label-targeted counterfactual twins and 40 paraphrase twins.
- [x] **Milestone 5 (Due 11–15 Dec)** — **COMPLETED**:
  1. Ran Systems A–D, System D ablations, end-to-end claim extraction, paraphrase stability, unseen-seed validation, retrieval benchmarks, and 1,867-fault gate injection.
  2. Compiled the final NeurIPS-format report (`report/COMP7607_Team63_Final_Project_Report.pdf`) and matching LaTeX/figure source bundle (`report/COMP7607_Team63_Final_Project_Report_LaTeX_Source.zip`).

---

## 8. System D (Agentic ReAct Workflow) Error Analysis & Validation Improvement (03–04 Dec 2026)

### 8.1 Architectural Comparison: System C vs. System D
- **System C (`src/systems/runner.py`)**: Executes a fixed Python tool sequence up front across all claims (`parse_document`, `lookup_company`, `lookup_property`, `calc_wealth_timeline`, `check_consistency`), bundles all outputs + playbooks + all claims into **one single LLM call**, and runs a post-hoc deterministic `CitationCompletionGate`.
- **System D (`src/agent/workflow.py`)**: Builds a BM25 RAG index and deterministic AML Knowledge Graph, generates a case-level plan, and investigates **each claim one by one** inside a bounded ReAct loop (`max_steps=6`, `max_tool_calls=10`) with 12 tools (`ToolGateway`), an in-loop grounding gate (`verify_finish`, allowing 1 revision turn before downgrade), and case-level graph reconciliation (`_reconcile`).

### 8.2 Root-Cause Diagnosis on `results/eval/main/` (Test Split: 40 Cases, 187 Claims)
In the initial `main` benchmark (`deepseek-chat`, 3 repeats), System D trailed System C (**65.7%** vs. **98.5%** per-case ELVS) despite achieving **100.0% Evidence (E)** and **100.0% Red-Flag Recall**. Inspecting all **73 majority-vote claim failures** revealed 4 systematic failure modes (driving a **33.3% false-flag rate**):
1. **Cross-claim scope bleed (26/73 failures)**: Investigating one claim in isolation without seeing sibling claims caused equity-funding gaps to bleed onto property purchase-price/mortgage claims (12 claims) and salary-amount mismatches to bleed onto employer-existence (`C1`) claims (10+ claims), plus 1 property-equity claim, 2 savings claims, and 1 bonus claim.
2. **Pending bonuses forced against `$0` (19/73 failures)**: `SYSTEM_PROMPT` Rule 2 instructed the agent to call `check_consistency(claimed, 0)` when nothing was received, turning unfiled/pending bonuses (`unresolved`) into synthetic 100% numeric mismatches (`potential_red_flag`) and causing 1/5 and 0/6 on bonus counterfactual flips.
3. **Over-strict tenure interpretation on `C1` employment claims (17/73 failures)**: Annual IRD tax notices covering `01/04/2024–31/03/2025` were treated as insufficient or contradictory for multi-year employment claims, even when Companies Registry confirmed incorporation prior to the start year and the IRD notice named the employer.
4. **Equity-funding arithmetic mismatches (11/73 failures)**: On `equity=gap_deposit` red flags, System D got Status and Evidence right but failed Arithmetic (`A=0`) by comparing claimed equity against the CHATS debit / completion equity paid, swapping `claimed_value`/`evidence_value`, or omitting `check_id` on `potential_red_flag` verdicts.

### 8.3 Fixes Implemented (`fix/system-d-claim-validation`, PR #4)
- **Cross-claim scoping (`src/agent/workflow.py`, `src/systems/playbooks.py`)**: Passed `other_claims_in_case` into `AgentRunner._investigate`, added Rule 6 to `SYSTEM_PROMPT` scoping each verdict strictly to the target claim, and separated purchase-price/mortgage vs. equity-funding steps in `PLAYBOOK [PROPERTY_PURCHASE]`.
- **Pending-bonus & `C1` employment guidance (`src/agent/workflow.py`, `src/systems/playbooks.py`)**: Removed `"(even zero / nothing received)"` from Rule 2, clarified pending/unfiled bonus handling (`unresolved`), clarified `C1` employment-existence criteria, and specified comparing accumulated salary savings against `opening_salary_savings_hkd` when documented.
- **Grounding-gate & tool-spec hardening (`src/agent/workflow.py`, `src/agent/tools.py`)**: Clarified `claimed_value` vs. `evidence_value` (`total_verified_liquid_wealth_hkd`, not CHATS debit) in `check_consistency`, updated `verify_finish` to catch swapped arguments and enforce a failing `check_consistency` check on equity-funding red flags, and added a case-level read-only cache in `ToolGateway` (preserving per-task `CHK-n` IDs and provenance). Fault injection (`scripts/fault_injection.py`): **86% (1,614/1,867)** faults caught and **0/202** false alarms after nine D inputs were supplemented with a required consistency check.
- **Model registry (`src/llm_config.py`)**: Added `deepseek-flash` endpoint configuration.

### 8.4 Before vs. After Results (`results/eval/system_d_v3/summary.md`, `deepseek-flash`, 3 Repeats)

| Split / Metric | System D (`main`, 3 rep) | System D (`v2`, 1 rep) | **System D (`v3`, 3 rep)** | System C (`v3`, 3 rep) |
| :--- | :---: | :---: | :---: | :---: |
| **Test — Per-case ELVS** | 65.7 ± 2.4 | 98.5 | **99.5 ± 0.6** *(maj CI: 100–100)* | 97.2 ± 1.6 |
| **Test — Status $S$ / Macro-F1** | 69.5 / 53.5 | 100.0 / 100.0 | **100.0 / 100.0** | 95.2 / 97.1 |
| **Test — Evidence $E$ / Arithmetic $A$** | 100.0 / 93.6 | 100.0 / 98.9 | **100.0 / 99.5** | 100.0 / 100.0 |
| **Test — Red-Flag Recall / False Flags** | 100.0 / 33.3% | 100.0 / 0.0% | **100.0 / 0.0%** | 100.0 / 2.2% |
| **Counterfactual — Per-case ELVS** | 70.2 ± 2.1 | 98.4 | **99.3 ± 0.5** *(maj CI: 100–100)* | 97.2 ± 1.2 |
| **Counterfactual — False Flags** | 23.3% | 0.7% | **0.0%** | 2.7% |
| **Counterfactual CCR (39 flipped)** | 74.36% | 100.0% | **100.0%** (39/39) | 100.0% (39/39) |
| **Counterfactual Stability (147 unchanged)** | 56.46% | 99.32% | **100.0%** (147/147) | 96.6% |
| **Cost / Latency per Case (Test)** | \$0.0168 / 30.3s | \$0.0222 / 47.7s | \$0.0227 / 44.7s | \$0.0049 / 13.7s |

- **Takeaway**: System D achieved **100.0% majority-vote accuracy on all 373 claims** across `test` (187/187) and `counterfactual` (186/186), outperforming System C on 4 cases in each split (0 losses) with lower run-to-run variance and **100.0% counterfactual stability**, at ~4.6× the API cost and ~3.3× the latency of System C.

### 8.5 Fresh Unseen-Seed Validation (`results/eval/system_d_unseen/summary.md`, `seed 9999`, 20 Cases / 85 Claims)
To verify out-of-sample generalization after error analysis on `seed 7607`, a brand-new frozen 20-case split (`data/cases/test_unseen/`, `UNSEEN_001`–`UNSEEN_020`, `seed 9999`) was generated without modifying `data/cases/test/` or any prompts/code:

| System | Per-case ELVS | Status $S$ | Evidence $E$ | Arithmetic $A$ | Macro-F1 | False Flags | Cost / Latency per Case |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **System C** | 96.0% | 95.3% | 100.0% | 100.0% | 93.6% | 6.9% | \$0.0052 / 17.5s |
| **System D** | **99.2%** | **100.0%** *(85/85)* | **100.0%** | 98.8% | **100.0%** | **0.0%** | \$0.0229 / 57.3s |

System D beat System C on 3 cases (0 losses) with **0.0% false flags** and **100.0% verdict accuracy**, supporting transfer to fresh draws from the same synthetic generator (paired C–D difference is not statistically significant, and real-world/out-of-distribution generalization remains future work).

### 8.6 System D Ablation Study (`results/eval/system_d_v3/summary.md`, `test` Split, 3 Repeats)

| Variant | Per-case ELVS (mean ± sd) | Status $S$ | Arithmetic $A$ | False Flags | False Resolutions | vs. Full System D |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Full System D** | **99.5 ± 0.6%** | **100.0%** | **99.5%** | **0.0%** | **0.0%** | Baseline (best) |
| `D_no_rag` | 98.9 ± 0.3% | 98.9% | 98.9% | 0.7% | 0.0% | -0.6 pts |
| `D_no_gate` | 98.4 ± 1.3% | 100.0% | 98.9% | 0.0% | 0.0% | -1.1 pts (2× variance, 3.5× arith errors) |
| `D_no_graph` | 98.0 ± 0.7% | 98.4% | 97.9% | 0.0% | **4.5%** | -1.5 pts (introduces false resolutions) |
| `D_no_playbooks` | **78.1 ± 0.2%** | 80.8% | 97.9% | 0.7% | 0.0% | **-21.4 pts** ($p < 0.0001$, Holm-adjusted) |

Playbook removal produced the largest measured ELVS decrease ($p < 0.0001$). The RAG, graph and gate ablations were not statistically significant after correction; their observed differences are exploratory. The graph-removal false-resolution rate represents 1/22 unresolved claims. Shared rules between the playbooks and synthetic gold labels may contribute to the playbook effect.

### 8.7 End-to-End Claim Extraction & Paraphrase Stability (`results/eval/system_d_v3_e2e/summary.md`)
- **LLM Claim Extraction (`deepseek-flash`)**: **98.9% F1** (97.9% P / 100.0% R) on `test`; **100.0% F1** on `paraphrase`.
- **End-to-End Verification (`test`, 40 cases / 187 claims, one repeat)**: **`D_e2e` 96.8% ELVS** vs. **`C_e2e` 92.9% ELVS** (+3.9 pts; D won 6 cases vs. 2; paired difference not statistically significant). False resolution affected **3/22 unresolved claims (13.6%) for D** and **2/22 (9.1%) for C**.
- **End-to-End Paraphrase (`paraphrase`, 40 cases / 187 claims)**: **`D_e2e` 96.7% ELVS** (0.0% false flags) vs. **`C_e2e` 96.3% ELVS**.
- **Paraphrase Stability**: **`D_e2e` 97.9% agreement / 96.3% right-on-both / 0.5% changed-and-wrong** vs. `C_e2e` **92.0% / 90.9% / 2.7%** (>5× fewer paraphrase flips).

---

## 9. Final Report Revision & Submission Cleanup (09–12 Dec 2026)

- **Final Report & LaTeX Source Bundle (PR #9):** Finalized [`report/COMP7607_Team63_Final_Project_Report.pdf`](report/COMP7607_Team63_Final_Project_Report.pdf) and [`report/COMP7607_Team63_Final_Project_Report_LaTeX_Source.zip`](report/COMP7607_Team63_Final_Project_Report_LaTeX_Source.zip) (including `.tex`, `neurips_2024.sty`, `generate_figures.py`, and all 9 figures). Resolved the D v1 failure count audit (`26 + 19 + 17 + 11 = 73`), documented single-repeat residual errors (`4/561` on `test`, `1/85` on `test_unseen`), and clarified in Tables B.1/B.3 that `S/E/A` come from each claim's first saved repeat (`rs[0]`) in `scripts/run_eval.py::majority()`.
- **Repository & README Submission Polish (PR #10, PR #11):** Updated `README.md` to link to the final submission report and LaTeX bundle, added the repository URL and AI Usage Disclosure section, aligned `README.md` claims with the revised report, removed superseded draft report files and duplicate presentation `.pptx`, and verified all dataset integrity checks pass with 0 data problems and 0 leaked secrets.


