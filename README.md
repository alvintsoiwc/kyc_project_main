# Evidence-Linked Source-of-Wealth (SoW) Verification Agent for Hong Kong Client Onboarding

**Course**: HKU COMP7607A  
**Repository**: https://github.com/alvintsoiwc/kyc_project_main  
**Team Members**:
- Fung Chin Chun (`u3665702@connect.hku.hk`)
- Tsoi Wai Chit Alvin (`u3666009@connect.hku.hk`)
- Lam Leung Fong (`u3665643@connect.hku.hk`)

---

## Overview
An evidence-linked, human-supervised Source-of-Wealth (SoW) verification agent for Hong Kong AML/CFT client onboarding. The system extracts atomic SoW claims, reconciles them against client-supplied documentary evidence and mock Hong Kong company/land registries using 6 deterministic verification tools, enforces a Citation & Completion Gate, and produces an auditable onboarding brief for a human compliance officer.

- **Final Project Report**: See [`report/COMP7607_Team63_Final_Project_Report.pdf`](report/COMP7607_Team63_Final_Project_Report.pdf) ([LaTeX source](report/COMP7607_Team63_Final_Project_Report_LaTeX_Source.zip))
- **Milestone Presentation (30 Nov 2026)**: See [`Team63_SoW_Verification_Immersive_Anime_v5_ELVS_Robot.pptx`](Team63_SoW_Verification_Immersive_Anime_v5_ELVS_Robot.pptx)
- **Detailed AI & Team Progress Log**: See [`AI_PROGRESS_LOG.md`](AI_PROGRESS_LOG.md)
- **Project Proposal**: See [`SoW_Verification_NeurIPS_Proposal_v7.pdf`](SoW_Verification_NeurIPS_Proposal_v7.pdf)

---

## Quick Start

### Easiest: use the launcher (Windows & macOS)
- **Windows**: double-click `Launch_Windows.bat` (or run `python launcher.py --ui`)
- **macOS**: double-click `Launch_Mac.command` (or run `python3 launcher.py --ui`).
  First time only, if Finder refuses to open it: `chmod +x Launch_Mac.command`

This opens the **web UI** at <http://127.0.0.1:8766> (keep the black window open; close it to stop). No extra packages needed for core workflows.
Requires Python 3.9+. Optional packages (`pypdf`, `pydantic`, `sentence-transformers`, `scikit-learn`) are listed in `requirements.txt`.

**Two modes** (switch in the bottom-left sidebar above **Settings**; the choice is remembered):
- **Officer** (default): only the screens a compliance officer uses (**Start**, **Progress**, **Report**, **Cases**, and **Ask**). There is no answer key, no ELVS/scores, no answer-key simulations and no system letters. An unscreened case can be screened from **Cases** (or **Report**) either with the connected AI model or offline with rule-based screening (System D, which never sees the answer key).
- **Working a real client file** (Cases → *New client case*): enter the client's name, paste their declaration or upload it as a PDF, and drop in their documents (text PDFs, .txt or .md). Each document's text is read (`pypdf`), its type is guessed (you can change it) and every line becomes a citable passage. The claims are extracted from the declaration by the AI model or the offline rules; review, edit or add them on the case page, then press **Screen with AI** (or the offline rule-based screening) to run the System D agent. Every screening is saved with the case and opens as a Final report; Ask and Graph & search work on the case too. Cases are stored on this computer under `data/cases/officer/` (git-ignored) and are never scored, because they have no answer key. Notes: an uploaded declaration is never used as evidence; scanned PDFs need OCR first; registry checks use the project's **mock** HK registries, so confirm a "not in the registry" result with the real registries.
- **Research**: everything, including the benchmark and testing pages (**Verify**, **Results**, **Evaluation**, **Registries**, **Tools**) and the answer key, trace and scoring tabs of each report.

**Running a live AI screening in the Web UI (DeepSeek):**
1. Open **Settings → Model connection** (bottom-left) and enter your `DEEPSEEK_API_KEY` (or export it in your shell / `.env`).
2. Go to **Cases** and open a sample case (e.g. `DEV_01`) or click **New client case** to upload your own documents.
3. Click **Screen with AI** (`deepseek-chat` / `deepseek-flash`) and step through the 5 human-in-the-loop checkpoints in **Progress** (*Find statements → Review statements → Plan checks → Check evidence → Prepare report*).
4. Review the screening conclusion, verdict counts, evidence trails, PDF/brief export, and **Ask** assistant on **Report** (note: *Try a guided sample* on **Start** runs offline rule-based screening with no AI).

| Page | What it shows |
| :--- | :--- |
| **Cases** | Each client's declaration, the claims to verify, and their documents with citable evidence spans highlighted (answer key on request) |
| **Verify** | Run Systems A/B/C (and ablations) on chosen cases, simulated or live (DeepSeek / local Qwen), with a live progress log |
| **Results** | Benchmark summary (ELVS, S/E/A, red-flag recall) and a claim × system pass/fail matrix; includes saved runs from `logs/runs` |
| **Report** | MedScout-style report per case & system, in tabs: **Summary** (screening conclusion, verdict distribution, what needs attention, next steps), **Findings** (one page per claim: what the client declared, linked evidence, arithmetic, **linked claims**, case alerts, next action), **Claim graph** (client → claim → evidence / linked claims / alerts), **Final report** (download as Markdown or print to PDF), **Source log**, **Trace**, **Answer key** |
| **Final report** | MedScout-style management summary per case: screening conclusion, key findings, what to do next, what to ask the client; uses the best available run automatically |
| **Ask** | Case assistant: ask about a whole case or one claim. The model (DeepSeek / local Qwen) calls the agent tools (document search, knowledge graph, registries, consistency checks, policy) and every cited id is verified; *Offline* mode answers by retrieval with no AI |
| **Registries / Tools** | The mock HK company & land registries and policy corpus; try any of the 6 verification tools by hand |
| **Settings → Model connection** | Enter a DeepSeek API key (memory only, or saved to `.env`); check Ollama |
| **Graph & search** | The case knowledge graph (client, employers, properties, accounts, money flows, claims) with graph alerts, and the RAG search box |

### System D: agentic workflow (RAG + knowledge graph)
Systems B and C run a fixed tool sequence and then make one model call. System D is an agent: for each claim the model decides which tool to call, reads the result, and decides again (a bounded ReAct loop, as in MedScout).

```
intake -> index (BM25 RAG + knowledge graph) -> plan (model) -> investigate each claim (model picks tools, <= 6 steps, sibling-claim context)
       -> grounding gate (cited ids must come from this claim's tool results; numbers must come from a non-swapped CHK check;
          one revision, then supported -> unresolved) -> reconcile (graph alerts, cross-claim checks) -> brief
```

- **RAG** (`src/agent/rag.py`): BM25 over the citable evidence spans and the policy corpus; amounts are normalised so `HKD 1,800,000` matches `1800000`.
- **Knowledge graph** (`src/agent/graph.py`), built to an approved schema, **`data/kg_schema.json`**, written from AML practice before looking at the cases. It sets out:
  - 11 entity types and 19 relation types;
  - source tiers: T1 registry/IRD, T2 bank/solicitor/broker, T3 payslip/letter, T0 the client's claim, plus external screening;
  - 11 risk rules (R1–R11), each with its AML reason.

  The code only creates relations the schema allows; anything else is refused and logged. It only runs the rules the schema lists. Every edge keeps the span or registry record it came from. Claims are assertions, never evidence. Instances are filled in deterministically from the registries and documents. Money flows are typed (`PROCEEDS_OF`, `PAID_BY`, `ROUTED_VIA`, `FUNDED`), and parties are screened offline against a local copy of the OFAC SDN list (`data/external/ofac_sdn_compact.json`). Tools: `graph_lookup`, `graph_path`, `trace_funds`.
- **Agent tools** (`src/agent/tools.py`): 12 read-only tools via `ToolGateway` (with a case-level read-only cache preserving per-task provenance and fresh `CHK-n` arithmetic check IDs): the core verification tools plus `search_documents`, `read_document`, `graph_lookup`, `graph_path`, `trace_funds`, `lookup_public_records`, and `read_playbook`.

```bash
python3 scripts/run_agent.py --model deepseek-flash             # live (DeepSeek V3)
python3 scripts/run_agent.py --model qwen3.5-9b-local --cases DEV_01
python3 scripts/run_agent.py --scripted                         # offline: fixed rule drives the loop, no AI
```
`--scripted` (and System D in the UI's *Simulated* mode) runs the real workflow with a naive rule choosing the steps. It never sees the answer key, and its score (55.0 ELVS on `test`) is a baseline, not an agent result. Live traces are saved to `logs/runs/<model>/System_D/`, including `<case>_graph.json`.

### Held-out test sets (frozen)
The 3 dev cases were used while building the systems, so scores on them are not evidence.
- **`data/cases/test/`**: **40 generated cases (187 claims: 113 supported, 22 unresolved, 52 red flags)** whose answer keys are known by construction (`src/datagen/generator.py`; seed `7607`), with isolated registry records in `data/registries/test/`.
- **`data/cases/counterfactual/`**: **39 targeted twins (186 claims)**, each applying one label-targeted scenario edit to its test case that flips exactly one claim's gold verdict (`PAIRS.json`: 39 flipped, 147 unchanged).
- **`data/cases/paraphrase/`**: **40 reworded twins (187 claims, seed `7608`)**, preserving all documents and answer keys while varying phrasing, currency/number formatting, dates, and sentence order.
- **`data/cases/test_unseen/`**: **20 fresh out-of-sample cases (85 claims: 47 supported, 11 unresolved, 27 red flags, seed `9999`)**, generated and frozen after System D's error-analysis redesign to test transfer to fresh draws from the same synthetic generator.

```bash
python3 scripts/generate_cases.py --verify                       # verify frozen test + counterfactual split (seed 7607)
python3 scripts/generate_cases.py --verify --split test_unseen   # verify frozen unseen validation split (seed 9999)
python3 scripts/make_paraphrase_twins.py --verify                # verify frozen paraphrase twins (seed 7608)
python3 scripts/check_test_set.py                                # data-validity checks: answer keys, lookups, graph rules (no model)
python3 scripts/run_agent.py --scripted --cases TEST_001 TEST_002
```

Rules (also in `data/cases/test/MANIFEST.json`):
- Develop on `data/cases/dev` only.
- Do not change prompts, playbooks, code or the graph schema after looking at a frozen split's results (any post-error-analysis iteration is reported separately and validated on a fresh unseen seed).
- Report test scores separately from dev scores.

### Evaluation (`scripts/run_eval.py`)
```bash
# Systems C vs D on test + counterfactual twins, 3 repeats each (API model; resumable)
python3 scripts/run_eval.py --name system_d_v3 --model deepseek-flash --splits test counterfactual --systems C D --repeats 3 --workers 4
# System D component ablations on test (3 repeats)
python3 scripts/run_eval.py --name system_d_v3 --model deepseek-flash --splits test --systems D_no_rag D_no_graph D_no_gate D_no_playbooks --repeats 3 --workers 4
# End-to-end claim extraction (Objective 1) + paraphrase stability
python3 scripts/run_eval.py --name system_d_v3_e2e --model deepseek-flash --splits test paraphrase --systems C D --claims extracted --repeats 1 --workers 4
# Out-of-sample validation on the fresh 20-case unseen split (seed 9999)
python3 scripts/run_eval.py --name system_d_unseen --model deepseek-flash --splits test_unseen --systems C D --repeats 1 --workers 4
# Deterministic safety-gate fault injection (no model)
python3 scripts/fault_injection.py
```
`results/eval/<name>/summary.md` reports, for each system:
- **per-case ELVS** (primary, as pre-specified in the proposal: the mean of each case's ELVS) and claim-level ELVS, with S, E and A, mean ± sd over repeats and bootstrap 95% confidence intervals that resample whole cases;
- macro-F1 over the three verdicts, and a confusion matrix;
- red-flag recall, false-flag rate and false-resolution rate;
- unsupported facts and arithmetic errors per case, and the median numeric error;
- tokens, cost and time per case;
- paired tests between systems: an exact McNemar test on claims and an exact Wilcoxon signed-rank test on per-case ELVS, both Holm-corrected for the number of comparisons;
- claim extraction (with `--claims extracted`): precision, recall and F1 of the extracted claims against the answer key, the accuracy of each field (type, amount, currency, period), entity F1, and `X` vs `X_e2e` (what extraction errors cost the final verdicts);
- counterfactual consistency (CCR) on the twins and paraphrase stability on the reworded twins.

Claim extraction (`src/extract/claims.py`) reads only the client's declaration and follows a fixed annotation guideline with one worked example from the dev split. A rule-based extractor (no AI) is the baseline, and `--scripted` uses it.

**Evidence-support check and independent reviewer** (`src/harness/support_check.py`). Both gates check that a cited id exists and was retrieved, not that the cited text is about the claim. The support check fails a verdict when none of its citations mentions the claim's amounts, organisations or property. The LLM reviewer (proposal Fig. 1) is a fresh model call with no tools that judges whether the cited texts justify the verdict. `C_rev` and `D_rev` run the system and then the review:
- a failed `supported` becomes `unresolved`;
- a red flag is never removed, only annotated.

```bash
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test --systems C_rev D_rev                  # support check
python3 scripts/run_eval.py --name main_llmrev --model deepseek-chat --splits test --systems C_rev D_rev --reviewer llm
```

**Retrieval comparison** (`scripts/retrieval_benchmark.py`, no model): TF-IDF vs BM25 vs Sentence-BERT (`all-MiniLM-L6-v2`) vs a hybrid. The task is ranking each claim's gold evidence span among all spans of the case, with and without planted look-alike distractors (amount changed by 8–25%, year shifted, another company's name). It reports top-1 accuracy, MRR and recall@3 with case-bootstrap CIs and Holm-corrected Wilcoxon tests, written to `results/retrieval/summary.md`. It needs `pip install sentence-transformers` (or use `--no-embed`).

`results/eval/scripted_baseline/` holds the rule-driven (no AI) baseline (55.0 ELVS). `results/fault_injection/summary.md` covers 12 fault types (1,867 injected faults, dev and test):
- System D's gate catches **86%** (1,614/1,867) and System C's gate **45%** (846/1,867).
- Neither gate catches off-topic faults where the verdict cites a real, retrieved span or registry record about something else. The support check catches **78%** of off-topic spans and **87%** of off-topic registry records.
- None of the three raised a false alarm on the 202 correct findings (**0%**).

Text menu instead: `python launcher.py` (Windows) or `python3 launcher.py` (macOS). The UI alone: `python ui/server.py`.

On Windows, use `python` instead of `python3` in the commands below.

### 1. Validate Schemas, Registries & Development Cases
```bash
python3 scripts/validate_dataset.py
```

### 2. Run Standalone Demo of the 6 Tools, Citation Gate & ELVS Scorer
```bash
python3 scripts/demo_tools_and_scorer.py
```

### 3. Run Systems A, B, and C on the 3 Development Cases
- **Offline Dry-Run**:
  ```bash
  python3 scripts/run_dev_benchmark.py --mode dry-run
  ```
- **Live Run with DeepSeek (`deepseek-chat`)** *(reads `DEEPSEEK_API_KEY` from `.env`)*:
  ```bash
  python3 scripts/run_dev_benchmark.py --mode live --model deepseek-chat
  ```
- **Live Run with Local Qwen 3.5 9B (`qwen3.5:9b` via Ollama)**:
  ```bash
  caffeinate -i python3 scripts/run_dev_benchmark.py --mode live --model qwen3.5-9b-local
  ```

---

## Key Evaluation Results

### Held-Out Benchmark Summary (DeepSeek V3, 3 Repeats)

| System | `test` Per-Case ELVS (40 cases / 187 claims) | `test` Macro-F1 | `test` False Flags | `counterfactual` ELVS (39 twins) | CCR / Stability | `test_unseen` ELVS (20 cases, seed 9999) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **System A** *(No tools)* | 71.2 ± 0.9 | 72.2 | 9.6% | 70.8 ± 1.4 | 76.9% / 68.0% | — |
| **System B** *(+ Tools)* | 88.3 ± 0.6 | 85.0 | 3.0% | 90.3 ± 1.2 | 97.4% / 83.7% | — |
| **System C** *(+ Playbooks & Gate)* | 97.2–98.5 | 96.9–97.1 | 2.2–3.0% | 97.2–97.6 | 94.9–100.0% / 96.6% | 96.0 (6.9% FF) |
| **System D (v1, initial)** | 65.7 ± 2.4 | 53.5 | 33.3% | 70.2 ± 2.1 | 74.4% / 56.5% | — |
| **System D (v3, fixed)** | **99.5 ± 0.6** | **100.0** | **0.0%** | **99.3 ± 0.5** | **100.0% / 100.0%** | **99.2 (0.0% FF)** |

> *Note: Initial `main` runs (A, B, C, D v1) used `deepseek-chat`, whereas revised `system_d_v3` and `test_unseen` runs (paired C and D v3) used `deepseek-flash`; paired C vs. D v3 differences are not statistically significant (see final report Section 4).*

- **System D Ablations (`results/eval/system_d_v3/summary.md`, `test`, 3 repeats):** Full D **99.5%** vs. `D_no_rag` 98.9%, `D_no_gate` 98.4% (2× variance), `D_no_graph` 98.0% (4.5% false resolutions), `D_no_playbooks` **78.1%** (*−21.4 pts, Holm p < 0.0001*).
- **End-to-End Claim Extraction & Paraphrase Stability (`results/eval/system_d_v3_e2e/summary.md`):** Extraction F1 **98.9%** (`test`) / **100.0%** (`paraphrase`); **`D_e2e` 96.8%** vs. `C_e2e` **92.9%** ELVS on `test`; paraphrase stability **97.9% agreement / 0.5% changed-and-wrong** for `D_e2e` vs. 92.0% / 2.7% for `C_e2e`.
- **Evidence Retrieval under Look-Alike Distractors (`results/retrieval/summary.md`):** Amount-normalized BM25 holds at **63.6% Top-1 / 75.6% MRR** (**0.4%** distractor-first) and Hybrid reaches **76.3% MRR**, whereas dense `all-MiniLM-L6-v2` collapses to 41.0% Top-1 / 19.4% distractor-first (*Holm p < 0.0001*).

### Development Benchmark Summary (`DEV_01`–`DEV_03`, Cloud vs. Local 9B Privacy)

| Model | System A (No Tools) | System B (+ 6 Tools) | System C (+ Playbooks & Gate) |
| :--- | :---: | :---: | :---: |
| **`deepseek-chat` (Cloud API)** | 86.11 ELVS | 91.67–100.00 ELVS | **100.00 ELVS** |
| **`qwen3.5:9b` (Local Ollama)** | 64.44 ELVS | 86.11 ELVS | **94.44 ELVS** |

---

## AI Usage Disclosure

- **Models Evaluated as Part of the System:** Large language models (`deepseek-chat`, `deepseek-flash`, and local `qwen3.5:9b` via Ollama) are the verification models evaluated in our experiments; all prompts, playbooks, tool schemas, and deterministic gates are documented in this repository.
- **Development & Editorial Assistance:** Generative AI coding and writing assistants were used during development for code scaffolding, debugging, refactoring, and editorial polishing. All HKMA AML domain modeling, experimental design, dataset integrity checks, trace audits, and final report claims were independently reviewed, verified, and owned by the team members. See [`AI_PROGRESS_LOG.md`](AI_PROGRESS_LOG.md) for the detailed development log.
