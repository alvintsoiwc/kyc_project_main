# Evidence-Linked Source-of-Wealth (SoW) Verification Agent for Hong Kong Client Onboarding

**Course**: HKU COMP7607 / COMP7608B  
**Team Members**:
- Fung Chin Chun (`u3665702@connect.hku.hk`)
- Tsoi Wai Chit Alvin (`u3666009@connect.hku.hk`)
- Lam Leung Fong (`u3665643@connect.hku.hk`)

---

## Overview
An evidence-linked, human-supervised Source-of-Wealth (SoW) verification agent for Hong Kong AML/CFT client onboarding. The system extracts atomic SoW claims, reconciles them against client-supplied documentary evidence and mock Hong Kong company/land registries using 6 deterministic verification tools, enforces a Citation & Completion Gate, and produces an auditable onboarding brief for a human compliance officer.

- **Detailed AI & Team Progress Log**: See [AI_PROGRESS_LOG.md](file:///Users/alvintsoiwc/Desktop/HKU/7607_project/project_proposal/AI_PROGRESS_LOG.md)
- **Project Proposal**: See [SoW_Verification_NeurIPS_Proposal_v7.pdf](file:///Users/alvintsoiwc/Desktop/HKU/7607_project/project_proposal/SoW_Verification_NeurIPS_Proposal_v7.pdf)

---

## Quick Start

### Easiest: use the launcher (Windows & macOS)
- **Windows**: double-click `Launch_Windows.bat` (or run `python launcher.py`)
- **macOS**: double-click `Launch_Mac.command` (or run `python3 launcher.py`).
  First time only, if Finder refuses to open it: `chmod +x Launch_Mac.command`

This opens the **web UI** at <http://127.0.0.1:8766> (keep the black window open; close it to stop). No extra packages needed.
Requires Python 3.9+. `pydantic` is optional: a built-in fallback is used when it is not installed.

**Two modes** (switch at the top right; the choice is remembered):
- **Officer** (default): only the screens a compliance officer uses. These are **Cases**, **Final report**, **Ask** and **Graph & search**. There is no answer key, no ELVS/scores, no answer-key simulations and no system letters. An unscreened case can be screened straight from its Final report, either with the connected AI model or offline with rule-based screening (System D, which never sees the answer key).
- **Working a real client file** (Cases → *New client case*): enter the client's name, paste their declaration or upload it as a PDF, and drop in their documents (text PDFs, .txt or .md). Each document's text is read (`pypdf`), its type is guessed (you can change it) and every line becomes a citable passage. The claims are extracted from the declaration by the AI model or the offline rules; review, edit or add them on the case page, then press **Screen with AI** (or the offline rule-based screening) to run the System D agent. Every screening is saved with the case and opens as a Final report; Ask and Graph & search work on the case too. Cases are stored on this computer under `data/cases/officer/` (git-ignored) and are never scored, because they have no answer key. Notes: an uploaded declaration is never used as evidence; scanned PDFs need OCR first; registry checks use the project's **mock** HK registries, so confirm a "not in the registry" result with the real registries.
- **Research**: everything, including the benchmark and testing pages (**Verify**, **Results**, **Evaluation**, **Registries**, **Tools**) and the answer key, trace and scoring tabs of each report.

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
intake -> index (BM25 RAG + knowledge graph) -> plan (model) -> investigate each claim (model picks tools, <= 6 steps)
       -> grounding gate (cited ids must come from this claim's tool results; numbers must come from a CHK check;
          one revision, then supported -> unresolved) -> reconcile (graph alerts, cross-claim checks) -> brief
```

- **RAG** (`src/agent/rag.py`): BM25 over the citable evidence spans and the policy corpus; amounts are normalised so `HKD 1,800,000` matches `1800000`.
- **Knowledge graph** (`src/agent/graph.py`), built to an approved schema, **`data/kg_schema.json`**, written from AML practice before looking at the cases. It sets out:
  - 10 entity types and 18 relation types;
  - source tiers: T1 registry/IRD, T2 bank/solicitor/broker, T3 payslip/letter, T0 the client's claim;
  - 9 risk rules (R1–R9), each with its AML reason.

  The code only creates relations the schema allows; anything else is refused and logged. It only runs the rules the schema lists. Every edge keeps the span or registry record it came from. Claims are assertions, never evidence. Instances are filled in deterministically from the registries and documents. Money flows are typed (`PROCEEDS_OF`, `PAID_BY`, `ROUTED_VIA`, `FUNDED`), and parties are screened offline against a local copy of the OFAC SDN list (`data/external/ofac_sdn_compact.json`). Tools: `graph_lookup`, `graph_path`, `trace_funds`.
- **Agent tools** (`src/agent/tools.py`): the 6 verification tools plus `search_documents`, `read_document`, `graph_lookup`, `graph_path`, `trace_funds`, `read_playbook`.

```bash
python3 scripts/run_agent.py --model deepseek-chat              # live
python3 scripts/run_agent.py --model qwen3.5-9b-local --cases DEV_01
python3 scripts/run_agent.py --scripted                         # offline: fixed rule drives the loop, no AI
```
`--scripted` (and System D in the UI's *Simulated* mode) runs the real workflow with a naive rule choosing the steps. It never sees the answer key, and its score (about 40 ELVS) is a baseline, not an agent result. Live traces are saved to `logs/runs/<model>/System_D/`, including `<case>_graph.json`.

### Held-out test set (frozen)
The 3 dev cases were used while building the systems, so scores on them are not evidence. `data/cases/test/` holds **40 generated cases (187 claims: 113 supported, 22 unresolved, 52 red flags)** whose answer keys are known by construction (`src/datagen/generator.py`; seed 7607). Each case has its own registry records in `data/registries/test/`, which only test cases see.

```bash
python3 scripts/generate_cases.py --verify     # check the test set is unchanged since it was frozen (SHA-256 manifest)
python3 scripts/check_test_set.py              # data-validity checks: answer keys, registry lookups, graph rules (no model)
python3 scripts/run_agent.py --scripted --cases TEST_001 TEST_002
```

Rules (also in `data/cases/test/MANIFEST.json`):
- Develop on `data/cases/dev` only.
- Do not change prompts, playbooks, code or the graph schema after looking at test results.
- Report test scores separately from dev scores.

The generator draws names, amounts, dates and wording variants at random, with one random stream per section of a case.

**Counterfactual twins** (`data/cases/counterfactual/`): 39 twins, each identical to its test case except for one fact. Examples: IRD income lowered, the client removed from the land title, a deposit gap closed. Each edit flips exactly one claim's correct verdict, and `PAIRS.json` lists which claims must flip (39) and which must not (147).

### Evaluation (`scripts/run_eval.py`)
```bash
# Systems A-D on the test set and its twins, 3 repeats each (API model; resumable)
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test counterfactual --systems A B C D --repeats 3 --workers 4
# what each component of the agent contributes
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test --systems D_no_rag D_no_graph D_no_gate D_no_playbooks --repeats 3
python3 scripts/fault_injection.py             # does each gate catch injected mistakes? (no model)
```
```bash
# end to end: the model first extracts the claims from the declaration (Objective 1), then verifies them
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test --systems C D --claims extracted --repeats 3
```
`results/eval/<name>/summary.md` reports, for each system:
- **per-case ELVS** (primary, as pre-specified in the proposal: the mean of each case's ELVS) and claim-level ELVS, with S, E and A, mean ± sd over repeats and bootstrap 95% confidence intervals that resample whole cases;
- macro-F1 over the three verdicts, and a confusion matrix;
- red-flag recall, false-flag rate and false-resolution rate;
- unsupported facts and arithmetic errors per case, and the median numeric error;
- tokens, cost and time per case;
- paired tests between systems: an exact McNemar test on claims and an exact Wilcoxon signed-rank test on per-case ELVS, both Holm-corrected for the number of comparisons;
- claim extraction (with `--claims extracted`): precision, recall and F1 of the extracted claims against the answer key, the accuracy of each field (type, amount, currency, period), entity F1, and `X` vs `X_e2e` (what extraction errors cost the final verdicts);
- counterfactual consistency (CCR) on the twins.

Claim extraction (`src/extract/claims.py`) reads only the client's declaration and follows a fixed annotation guideline with one worked example from the dev split. A rule-based extractor (no AI) is the baseline, and `--scripted` uses it.

**Paraphrase twins** (`data/cases/paraphrase/`, counterfactual test iii): 40 twins with the same documents and answer key as their test case, with the declaration reworded (wording, number format such as `HK$` or `1.176 million`, month format, sentence order). Every amount is checked to be unchanged. No verdict should change, and the report's *Paraphrase stability* section measures this. The twins are frozen with their own manifest (`python3 scripts/make_paraphrase_twins.py --verify`).
```bash
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test paraphrase --systems C D
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test paraphrase --systems C D --claims extracted
```

**Evidence-support check and independent reviewer** (`src/harness/support_check.py`). Both gates check that a cited id exists and was retrieved, not that the cited text is about the claim. The support check fails a verdict when none of its citations mentions the claim's amounts, organisations or property. The LLM reviewer (proposal Fig. 1) is a fresh model call with no tools that judges whether the cited texts justify the verdict. `C_rev` and `D_rev` run the system and then the review:
- a failed `supported` becomes `unresolved`;
- a red flag is never removed, only annotated.

```bash
python3 scripts/run_eval.py --name main --model deepseek-chat --splits test --systems C_rev D_rev                  # support check
python3 scripts/run_eval.py --name main_llmrev --model deepseek-chat --splits test --systems C_rev D_rev --reviewer llm
```

**Retrieval comparison** (`scripts/retrieval_benchmark.py`, no model): TF-IDF vs BM25 vs Sentence-BERT (`all-MiniLM-L6-v2`) vs a hybrid. The task is ranking each claim's gold evidence span among all spans of the case, with and without planted look-alike distractors (amount changed by 8–25%, year shifted, another company's name). It reports top-1 accuracy, MRR and recall@3 with case-bootstrap CIs and Holm-corrected Wilcoxon tests, written to `results/retrieval/summary.md`. It needs `pip install sentence-transformers` (or use `--no-embed`).

`results/eval/scripted_baseline/` holds the rule-driven (no AI) baseline. `results/fault_injection/summary.md` covers 12 fault types (1,867 injected faults, dev and test):
- System D's gate catches 86% and System C's gate 45%.
- Neither gate catches the off-topic faults, where the verdict cites a real, retrieved span or registry record about something else. The support check catches 78% of off-topic spans and 87% of off-topic registry records.
- None of the three raised a false alarm on the 202 correct findings.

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

## Development Benchmark Summary (`DEV_01`–`DEV_03`)

| Model | System A (No Tools) | System B (+ 6 Tools) | System C (+ Playbooks & Gate) |
| :--- | :---: | :---: | :---: |
| **`deepseek-chat` (API)** | 86.11 ELVS | 91.67–100.00 ELVS | **100.00 ELVS** |
| **`qwen3.5:9b` (Local)** | 64.44 ELVS | 86.11 ELVS | **94.44 ELVS** |
