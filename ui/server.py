"""Local web UI for the SoW Verification Agent.

Standard library only (http.server). Binds to 127.0.0.1: it can start live LLM
runs and hold an API key in memory, so it is a local tool, not a network service.

    python ui/server.py [--port 8766] [--no-browser]

JSON API
  GET  /api/status                 model connection status
  GET  /api/cases                  case summaries
  GET  /api/cases/<id>             packet + gold answer key
  GET  /api/registries             company / land registries + policy corpus
  GET  /api/saved                  saved run traces under logs/runs
  GET  /api/saved/<model>          one saved model's traces, scored against gold
  POST /api/runs                   start a run {cases, systems, mode, model}
  GET  /api/runs                   jobs this session
  GET  /api/runs/<id>?since=N      job status, log lines after N, results
  POST /api/runs/<id>/stop         stop after the current case
  GET  /api/graph/<case>           the case knowledge graph + alerts (System D)
  POST /api/search                 RAG search {case_id, query, kind: document|policy|all}
  POST /api/tool                   run one tool {case_id, tool, args} (verification or agent tools)
  POST /api/settings               {deepseek_api_key, save}

Officer workspace (uploaded client files; stored under data/cases/officer, git-ignored)
  POST /api/officer/cases                      create {client_name, reference, declaration, uploads, extract_model}
  POST /api/officer/cases/<id>/documents       add files {uploads: [{name, data_b64, doc_type?}]}
  POST /api/officer/cases/<id>/documents/remove {evidence_id}
  POST /api/officer/cases/<id>/doctype         {evidence_id, doc_type}
  POST /api/officer/cases/<id>/details         {client_name, reference, declaration}
  POST /api/officer/cases/<id>/claims          replace the claims {claims: [...]}
  POST /api/officer/cases/<id>/extract         re-extract claims from the declaration {model}
  POST /api/officer/cases/<id>/delete
  GET  /api/officer/files/<id>/<evidence_id>   the original uploaded file
  GET  /api/officer/screenings                 saved screenings (all officer cases)
  GET  /api/officer/screenings/<screening_id>  one saved screening, as a result list
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import webbrowser
from dataclasses import asdict, is_dataclass
from enum import Enum
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
sys.path.insert(0, str(ROOT_DIR))

from src.eval import score_case_elvs  # noqa: E402
from src.llm_config import MODEL_REGISTRY  # noqa: E402
from src.schemas import (  # noqa: E402
    ArithmeticCheckResult,
    AtomicClaim,
    CaseState,
    ClaimFinding,
    ClientPacket,
    GoldCaseRecord,
    VerificationStatus,
)
from src.agent import AgentRunner, CaseGraph, build_case_index  # noqa: E402
from src.ask import CaseAssistant  # noqa: E402
from src.report import (  # noqa: E402
    build_management,
    build_officer_brief,
    build_report,
    management_markdown,
    officer_brief_markdown,
    render_markdown,
)
from src.agent.tools import ToolGateway  # noqa: E402
from src.systems import SoWVerificationRunner  # noqa: E402
from src.tools import VerificationToolbox  # noqa: E402
from src.officer import store as officer  # noqa: E402
from src.officer.intake import DOC_TYPE_LABEL  # noqa: E402

CASES_DIR = ROOT_DIR / "data" / "cases" / "dev"
CASE_DIRS = [CASES_DIR, ROOT_DIR / "data" / "cases" / "demo",  # demo cases use real public APIs
             ROOT_DIR / "data" / "cases" / "test"]  # frozen held-out test set (scripts/generate_cases.py)
LOGS_DIR = ROOT_DIR / "logs" / "runs"
ENV_FILE = ROOT_DIR / ".env"
SYSTEMS = ["A", "B", "C", "D", "C_no_calc", "C_no_gate", "C_no_playbooks"]
TOOLS = ["parse_document", "lookup_company", "lookup_property",
         "calc_wealth_timeline", "check_consistency", "search_policy", "lookup_public_records"]
AGENT_TOOLS = ["search_documents", "read_document", "graph_lookup", "graph_path", "trace_funds", "read_playbook"]
NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


def _load_benchmark_module():
    """Reuse the offline simulator from scripts/run_dev_benchmark.py (single source of truth)."""
    spec = importlib.util.spec_from_file_location("run_dev_benchmark", ROOT_DIR / "scripts" / "run_dev_benchmark.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


BENCH = _load_benchmark_module()


# ----------------------------------------------------------------------------- helpers
def jsonable(obj: Any) -> Any:
    if is_dataclass(obj) and not isinstance(obj, type):
        return jsonable(asdict(obj))
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    return obj


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def case_ids() -> List[str]:
    return officer.case_ids() + sorted(p.name[: -len("_packet.json")] for d in CASE_DIRS for p in d.glob("*_packet.json"))


def case_dir(cid: str) -> Path:
    return next(d for d in CASE_DIRS if (d / f"{cid}_packet.json").exists())


def load_case(cid: str):
    if officer.is_officer_case(cid):
        return officer.load(cid)
    if cid not in case_ids():
        raise KeyError(f"Unknown case '{cid}'")
    d = case_dir(cid)
    packet = ClientPacket.model_validate_json((d / f"{cid}_packet.json").read_text(encoding="utf-8"))
    gold = GoldCaseRecord.model_validate_json((d / f"{cid}_gold.json").read_text(encoding="utf-8"))
    return packet, gold


def registries(split: str = "dev"):
    from src.registries import load_registries
    return load_registries(split)


def case_public_records(packet, cid: str) -> List[Dict[str, Any]]:
    """Mock public records for this split, plus the officer's hand-entered records for real cases."""
    from src.registries import load_public_records
    recs = load_public_records()
    if packet.split == officer.SPLIT:
        recs = recs + officer.public_records(cid)
    return recs


def case_gateway(cid: str) -> ToolGateway:
    packet, gold = load_case(cid)
    companies, properties, policies = registries(packet.split)
    pub = case_public_records(packet, cid)
    graph = CaseGraph.build(packet, companies, properties, [g.gold_claim for g in gold.gold_claims],
                            public_records=pub)
    return ToolGateway(packet, VerificationToolbox(packet), build_case_index(packet, policies), graph)


def finding_from_dict(d: Dict[str, Any]) -> ClaimFinding:
    ac = d.get("arithmetic_check")
    return ClaimFinding(
        claim_id=d["claim_id"],
        extracted_claim=AtomicClaim.from_dict(d["extracted_claim"]),
        status=VerificationStatus(d["status"]),
        rationale=d.get("rationale", ""),
        cited_evidence_ids=list(d.get("cited_evidence_ids") or []),
        cited_span_ids=list(d.get("cited_span_ids") or []),
        cited_excerpts=list(d.get("cited_excerpts") or []),
        missing_evidence_explanation=d.get("missing_evidence_explanation"),
        arithmetic_check=ArithmeticCheckResult(**ac) if ac else None,
    )


def make_result(source: str, state_dict: Dict[str, Any], gold: GoldCaseRecord, findings: List[ClaimFinding]) -> Dict[str, Any]:
    return {
        "source": source,
        "case_id": state_dict["case_id"],
        "system": state_dict["system_variant"],
        "model": state_dict["model_id"],
        "state": state_dict,
        # officer cases are real work with no answer key: nothing to score
        "score": None if gold.split == officer.SPLIT else jsonable(score_case_elvs(gold, findings)),
    }


def env_file_values() -> Dict[str, str]:
    vals: Dict[str, str] = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"').strip("'")
    return vals


def save_env_value(key: str, value: str) -> None:
    lines = []
    if ENV_FILE.exists():
        lines = [l for l in ENV_FILE.read_text(encoding="utf-8").splitlines() if not l.strip().startswith(f"{key}=")]
    lines.append(f"{key}={value}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


def model_status() -> Dict[str, Any]:
    out = {}
    for key, cfg in MODEL_REGISTRY.items():
        info: Dict[str, Any] = {"key": key, "provider": cfg.provider_name, "model_id": cfg.model_id,
                                "base_url": cfg.base_url}
        if cfg.api_key_env_var == "DEEPSEEK_API_KEY":
            k = os.environ.get("DEEPSEEK_API_KEY", "")
            info.update(kind="api", ready=bool(k), detail=("Key set (…" + k[-4:] + ")") if k else "No API key set")
        else:
            try:
                with urllib.request.urlopen(cfg.base_url.rstrip("/") + "/models", timeout=2) as r:
                    names = [m.get("id") for m in json.loads(r.read().decode("utf-8")).get("data", [])]
                has = cfg.model_id in names
                info.update(kind="local", ready=has,
                            detail="Running, model available" if has else f"Running, but '{cfg.model_id}' not pulled")
            except Exception:
                info.update(kind="local", ready=False, detail="Ollama not reachable")
        out[key] = info
    return out


# ----------------------------------------------------------------------------- jobs
class Job:
    def __init__(self, cases: List[str], systems: List[str], mode: str, model: str, review: bool = False,
                 extract_first: bool = False) -> None:
        self.id = time.strftime("%H%M%S-") + uuid.uuid4().hex[:4]
        self.cases, self.systems, self.mode, self.model = cases, systems, mode, model
        self.status = "running"
        self.error: Optional[str] = None
        self.log: List[str] = []
        self.results: List[Dict[str, Any]] = []
        self.stop = False
        self.current: Optional[str] = None
        self.started = time.time()
        self.finished: Optional[float] = None
        self.lock = threading.Lock()
        self.review_enabled = review
        self.extract_first = extract_first
        self.demo_source = (officer.meta(cases[0]).get("demo_source") if len(cases) == 1 and officer.is_officer_case(cases[0])
                            else cases[0] if len(cases) == 1 and re.match(r"^(DEV|DEMO)_", cases[0]) else None)
        self.pending_review: Optional[Dict[str, Any]] = None
        self.review_event = threading.Event()
        self.pace_event = threading.Event()
        self.agent_log_wait = 0.0
        self.review_history: List[Dict[str, Any]] = []
        self.review_decision = None

    def wait_for_review(self, kind: str, payload: Dict[str, Any]) -> Any:
        with self.lock:
            if self.stop:
                return False
            self.review_event.clear()
            self.review_decision = None
            self.pending_review = {"id": uuid.uuid4().hex, "kind": kind, **jsonable(payload)}
            if self.demo_source:
                self.pending_review["approved_ids"] = []
        self.add_log(f"[Review] Waiting for officer to review {kind}.")
        self.review_event.wait()
        with self.lock:
            stopped = self.stop
            decision = self.review_decision
            if not stopped and self.demo_source:
                self.log.append(time.strftime("%H:%M:%S ") + f"[Review] Officer continued after {kind} review.")
            self.pending_review = None
        if not stopped and not self.demo_source:
            self.add_log(f"[Review] Officer continued after {kind} review.")
        return False if stopped else (decision if self.demo_source else True)

    def add_log(self, msg: str) -> None:
        with self.lock:
            self.log.append(time.strftime("%H:%M:%S ") + msg)

    def agent_activity(self, msg: str) -> None:
        self.add_log(msg)
        # Reviewed offline runs deliberately pace real events for demonstration.
        # The event releases the delay immediately when the user stops the run.
        if self.review_enabled and self.mode == "dry-run" and not self.stop:
            started = time.perf_counter()
            self.pace_event.wait(0.5 if self.demo_source else 0.25)
            self.agent_log_wait += time.perf_counter() - started

    def summary(self) -> Dict[str, Any]:
        return {"id": self.id, "status": self.status, "mode": self.mode, "model": self.model,
                "cases": self.cases, "systems": self.systems, "error": self.error, "current": self.current,
                "total": len(self.cases) * len(self.systems), "completed": len(self.results),
                "started": self.started, "finished": self.finished, "pending_review": self.pending_review,
                "demo_source": self.demo_source, "review_enabled": self.review_enabled, "extract_first": self.extract_first,
                "label": f"{'Live · ' + self.model if self.mode == 'live' else 'Simulated'} · {time.strftime('%H:%M', time.localtime(self.started))}"}

    def run(self) -> None:
        try:
            if self.extract_first:
                cid = self.cases[0]
                self.current = f"Extracting statements · {cid}"
                self.agent_activity("[Extraction] Reading the declaration using offline rules (no AI).")
                if self.stop:
                    raise InterruptedError("Stopped before statement extraction")
                def extraction_progress(done: int, total: int) -> None:
                    if self.stop:
                        raise InterruptedError("Stopped during statement extraction")
                    self.agent_activity(f"[Extraction progress] {done}/{total} declaration sentences processed")
                extraction = extract_claims(cid, "offline", progress=extraction_progress)
                if extraction.get("note"):
                    self.agent_activity("[Extraction] " + extraction["note"])
                self.agent_activity(f"[Extraction] Found {extraction['claims']} statements; preparing them for review.")
                if self.stop:
                    raise InterruptedError("Stopped after statement extraction")
                if not extraction["claims"]:
                    raise ValueError("No statements were found. Open the case and add or extract statements before screening.")
            loaded = {cid: load_case(cid) for cid in self.cases}
            runner = None
            if self.mode == "live" and any(s != "D" for s in self.systems):
                runner = SoWVerificationRunner(model_key=self.model, verbose=True)
                runner._log = self.add_log  # stream the runner's progress into the UI
            agent = None
            if "D" in self.systems:
                agent = AgentRunner(model_key=self.model, scripted=self.mode != "live", log=self.agent_activity,
                                    should_stop=lambda: self.stop,
                                    review=self.wait_for_review if self.review_enabled else None,
                                    log_wait_seconds=lambda: self.agent_log_wait,
                                    claims_origin="extracted" if self.extract_first else "saved",
                                    review_extra=bool(self.review_enabled and self.demo_source))
            for sys_var in self.systems:
                for cid in self.cases:
                    if self.stop:
                        self.add_log("Stopped by user.")
                        self.status = "stopped"
                        return
                    packet, gold = loaded[cid]
                    self.current = f"System {sys_var} · {cid}"
                    self.add_log(f"System {sys_var} · {cid} — started")
                    if sys_var == "D":
                        self.agent_log_wait = 0.0
                        state = agent.run_case(packet, [gc.gold_claim for gc in gold.gold_claims])
                        if self.review_history:
                            state.prompt_trace.setdefault("agent", {})["human_reviews"] = list(self.review_history)
                        findings = state.findings
                        source = "live" if self.mode == "live" else "scripted_agent"
                    elif runner is not None:
                        claims = [gc.gold_claim for gc in gold.gold_claims]
                        state = runner.run_case(packet, claims, system_variant=sys_var)
                        findings = state.findings
                        source = "live"
                    else:
                        findings = BENCH.simulate_system_behavior(sys_var, packet, gold)
                        state = CaseState(case_id=cid, system_variant=sys_var, model_id="scripted simulation",
                                          extracted_claims=[gc.gold_claim for gc in gold.gold_claims],
                                          findings=findings, gate_passed=False)
                        state.draft_memo = SoWVerificationRunner._render_onboarding_memo(packet, state).replace(
                            "**Citation & Completion Gate Passed**: `False`",
                            "**Citation & Completion Gate**: `not run (scripted simulation)`")
                        source = "simulated"
                    res = make_result(source, jsonable(state), gold, findings)
                    if packet.split == officer.SPLIT:  # keep the officer's screening on disk with the case
                        res["screening_id"] = officer.save_screening(cid, res)
                        self.add_log(f"Screening saved with the case ({res['screening_id']})")
                    with self.lock:
                        self.results.append(res)
                    n_claims = len(gold.gold_claims)
                    if len(findings) < n_claims:
                        self.add_log(f"WARNING: the model returned findings for only {len(findings)} of {n_claims} "
                                     "claims; missing claims score as wrong (see the report's prompt trace).")
                    if res["score"]:
                        self.add_log(f"System {sys_var} · {cid} — ELVS {res['score']['elvs_score']:.1f}/100")
                    else:
                        self.add_log(f"System {sys_var} · {cid} — done")
            self.status = "done"
        except InterruptedError as exc:
            self.status = "stopped"
            self.add_log(str(exc))
        except Exception as exc:  # surfaced in the UI
            self.status = "error"
            self.error = f"{type(exc).__name__}: {exc}"
            self.add_log("ERROR " + self.error)
            traceback.print_exc()
        finally:
            self.current = None
            self.finished = time.time()


JOBS: Dict[str, Job] = {}


# ----------------------------------------------------------------------------- API
def api_cases() -> List[Dict[str, Any]]:
    out = []
    for cid in case_ids():
        try:
            packet, gold = load_case(cid)
        except Exception:  # a damaged officer case must not hide every other case
            traceback.print_exc()
            continue
        is_off = packet.split == officer.SPLIT
        counts: Dict[str, int] = {}
        if not is_off:
            for gc in gold.gold_claims:
                counts[gc.gold_status.value] = counts.get(gc.gold_status.value, 0) + 1
        row = {"case_id": cid, "client_id": packet.client_id, "client_name": packet.client_name_masked,
               "scenario": packet.scenario_tag, "documents": len(packet.documents),
               "claims": len(gold.gold_claims), "gold_counts": counts,
               "narrative": packet.declaration_narrative}
        if is_off:
            m = officer.meta(cid)
            row.update(officer.summary(cid), client_full_name=m.get("client_name"), reference=m.get("reference"), demo_source=m.get("demo_source"))
        out.append(row)
    return out


def api_case(cid: str) -> Dict[str, Any]:
    packet, gold = load_case(cid)
    out = {"packet": jsonable(packet.to_dict()), "gold": jsonable(gold.to_dict())}
    if packet.split == officer.SPLIT:
        m = officer.meta(cid)
        out["officer"] = {**m, "screenings": officer.list_screenings(cid, full=False), "doc_types": DOC_TYPE_LABEL,
                          "public_records": officer.public_records(cid)}
    return out


def extract_claims(cid: str, model: str, progress=None) -> Dict[str, Any]:
    """Claims from the declaration (model if chosen and reachable, else the no-AI rules), then saved to the case."""
    from src.extract.claims import LLMClaimExtractor, RuleClaimExtractor
    packet, _ = load_case(cid)
    if not packet.declaration_narrative.strip():
        raise ValueError("Add the client's declaration first: claims are extracted from it.")
    note = ""
    if model and model != "offline":
        try:
            claims, info = LLMClaimExtractor(model).extract(packet)
        except Exception as exc:  # fall back so the officer is never stuck
            claims, info = RuleClaimExtractor().extract(packet, progress=progress)
            note = f"The model could not be used ({type(exc).__name__}: {str(exc)[:160]}); the offline rules were used instead."
    else:
        claims, info = RuleClaimExtractor().extract(packet, progress=progress)
    saved = officer.save_claims(cid, [jsonable(asdict(c)) for c in claims])
    if not saved and not note:
        note = "No claims were found in the declaration. Add them by hand below."
    return {"claims": len(saved), "extractor": info.get("extractor"), "note": note}


def officer_post(cid: str, action: str, body: Dict[str, Any]) -> Dict[str, Any]:
    if action == "documents":
        return {"warnings": officer.add_documents(cid, list(body.get("uploads") or []))}
    if action == "documents/remove":
        officer.remove_document(cid, str(body.get("evidence_id") or ""))
        return {"ok": True}
    if action == "doctype":
        officer.set_doc_type(cid, str(body.get("evidence_id") or ""), str(body.get("doc_type") or ""))
        return {"ok": True}
    if action == "details":
        officer.update_details(cid, body.get("client_name"), body.get("declaration"), body.get("reference"))
        return {"ok": True}
    if action == "claims":
        return {"claims": len(officer.save_claims(cid, list(body.get("claims") or [])))}
    if action == "extract":
        return extract_claims(cid, str(body.get("model") or "offline"))
    if action == "public":
        return {"record": officer.add_public_record(cid, body.get("record") or {})}
    if action == "public/remove":
        officer.remove_public_record(cid, str(body.get("record_id") or ""))
        return {"ok": True}
    if action == "delete":
        if any(j.status == "running" and cid in j.cases for j in JOBS.values()):
            raise ValueError("This case is being screened; stop the screening first.")
        officer.delete(cid)
        return {"ok": True}
    raise KeyError("not found")


def find_screening(sid: str) -> Dict[str, Any]:
    for r in officer.all_screenings():
        if r.get("screening_id") == sid:
            return r
    raise KeyError(f"No saved screening '{sid}'")


def api_saved_list() -> List[Dict[str, Any]]:
    out = []
    if LOGS_DIR.exists():
        for mdir in sorted(p for p in LOGS_DIR.iterdir() if p.is_dir()):
            traces = sorted(mdir.glob("System_*/*_full_trace.json"))
            if traces:
                out.append({"model": mdir.name, "traces": len(traces),
                            "systems": sorted({t.parent.name[len("System_"):] for t in traces}),
                            "modified": max(t.stat().st_mtime for t in traces)})
    return out


def api_saved(model: str) -> Dict[str, Any]:
    if not NAME_RE.match(model):
        raise KeyError("bad model name")
    mdir = LOGS_DIR / model
    if not mdir.is_dir():
        raise KeyError(f"No saved runs for '{model}'")
    results = []
    for t in sorted(mdir.glob("System_*/*_full_trace.json")):
        st = read_json(t)
        try:
            _, gold = load_case(st["case_id"])
        except KeyError:
            continue
        findings = [finding_from_dict(f) for f in st.get("findings", [])]
        results.append(make_result("saved", st, gold, findings))
    return {"model": model, "results": results}


def api_graph(cid: str) -> Dict[str, Any]:
    gw = case_gateway(cid)
    return {**gw.graph.to_dict(), "alerts": gw.graph.case_alerts(), "trace_funds": gw.graph.trace_funds()}


def find_result(source: str, system: str, cid: str) -> Dict[str, Any]:
    if source.startswith("job:"):
        job = JOBS[source[4:]]
        with job.lock:
            results = list(job.results)
    elif source.startswith("saved:"):
        results = api_saved(source[6:])["results"]
    elif source.startswith("screening:"):
        results = [find_screening(source[10:])]
    else:
        raise KeyError("unknown result source")
    for r in results:
        if r["system"] == system and r["case_id"] == cid:
            return r
    raise KeyError(f"No result for System {system} on {cid}")


def _read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _manifest_status(script: str) -> str:
    try:
        out = subprocess.run([sys.executable, str(ROOT_DIR / "scripts" / script), "--verify"], capture_output=True,
                             text=True, timeout=60)
        return (out.stdout or out.stderr).strip()
    except Exception as exc:  # the page still works without the check
        return f"could not check ({exc})"


def api_evaluation() -> Dict[str, Any]:
    """Everything the evaluation scripts wrote under results/, for the Evaluation page."""
    res = ROOT_DIR / "results"
    runs = []
    for d in sorted((res / "eval").glob("*")) if (res / "eval").exists() else []:
        if (d / "summary.json").exists():
            runs.append({"name": d.name, "summary": read_json(d / "summary.json"), "markdown": _read_text(d / "summary.md")})
    def block(sub: str) -> Dict[str, Any]:
        d = res / sub
        return {"summary": read_json(d / "summary.json") if (d / "summary.json").exists() else None,
                "markdown": _read_text(d / "summary.md")}
    retrieval = block("retrieval")
    if retrieval["summary"]:  # the per-claim rows are large and not needed on the page
        for r in retrieval["summary"].get("results", []):
            r.pop("claims", None)
    example = {}
    t, p = ROOT_DIR / "data/cases/test/TEST_001_packet.json", ROOT_DIR / "data/cases/paraphrase/PARA_001_packet.json"
    if t.exists() and p.exists():
        example = {"original": read_json(t)["declaration_narrative"], "paraphrase": read_json(p)["declaration_narrative"]}
    counts = {s: len(list((ROOT_DIR / "data/cases" / s).glob("*_packet.json")))
              for s in ("dev", "demo", "test", "counterfactual", "paraphrase") if (ROOT_DIR / "data/cases" / s).exists()}
    return {"runs": runs, "retrieval": retrieval, "fault_injection": block("fault_injection"),
            "llm_reviewer": block("fault_injection_llm_reviewer"), "paraphrase_example": example, "case_counts": counts,
            "frozen": {"test": _manifest_status("generate_cases.py"),
                       "paraphrase": _manifest_status("make_paraphrase_twins.py")}}


def api_report(source: str, system: str, cid: str) -> Dict[str, Any]:
    """Final report (MedScout-style brief) with evidence, linked claims and next actions for one result."""
    r = find_result(source, system, cid)
    packet, gold = load_case(cid)
    companies, properties, policies = registries(packet.split)
    pub = case_public_records(packet, cid)
    g = CaseGraph.build(packet, companies, properties, [g.gold_claim for g in gold.gold_claims],
                        public_records=pub)
    graph = g.to_dict()
    # schema risk-rule alerts come from the case data, so every run's report gets them (System D already has them)
    state = dict(r["state"])
    existing = " ".join(state.get("open_questions") or [])
    extra = [f"[{a['kind']}] {a['message']} (source: {', '.join(a['provenance'])})" for a in g.case_alerts()
             if a["message"] not in existing]
    state["open_questions"] = list(state.get("open_questions") or []) + extra
    rep = build_report(state, packet, companies, properties, policies, graph=graph, source=r["source"],
                       scoring=r.get("score"))
    reviews = ((state.get("prompt_trace") or {}).get("agent") or {}).get("human_reviews") or []
    not_approved = {entry["checkpoint"]: entry.get("not_approved_ids", []) for entry in reviews if entry.get("not_approved_ids")}
    if not_approved:
        warning = "Human review incomplete: " + "; ".join(f"{kind}: {', '.join(ids)}" for kind, ids in not_approved.items()) + ". Unselected statements or plans were not assessed; unselected findings retain their original status but were not approved."
        if rep["decision"]["tone"] == "clear":
            rep["decision"]["tone"] = "query"
            rep["decision"]["title"] = "Human review incomplete"
        rep["decision"]["reason"] += " " + warning
        rep["questions"].insert(0, {"claim_ids": [], "text": warning, "status": None})
    mgmt = build_management(rep)
    brief = build_officer_brief(rep)
    demo_source = officer.meta(cid).get("demo_source") if packet.split == officer.SPLIT else None
    notice = f"> Synthetic guided demo based on {demo_source}. Materials were reprocessed from sample text; results are for demonstration.\n\n" if demo_source else ""
    if not_approved:
        notice += "> " + warning + "\n\n"
    return {"report": rep, "markdown": notice + render_markdown(rep), "management": mgmt,
            "management_markdown": notice + management_markdown(mgmt),
            "brief": brief, "brief_markdown": notice + officer_brief_markdown(brief), "score": r.get("score"), "review_unapproved": not_approved}


def api_ask(body: Dict[str, Any]) -> Dict[str, Any]:
    """One Ask turn: a question about a case (optionally one claim, optionally a run's findings)."""
    cid = str(body.get("case_id") or "")
    question = str(body.get("question") or "").strip()[:2000]
    if not question:
        raise ValueError("Type a question first.")
    packet, gold = load_case(cid)
    claims = [jsonable(g.gold_claim) for g in gold.gold_claims]
    report = None
    if body.get("source") and body.get("system"):
        report = api_report(str(body["source"]), str(body["system"]), cid)["report"]
    focus = str(body.get("claim_id") or "") or None
    model = str(body.get("model") or "offline")
    history = [h for h in (body.get("history") or []) if isinstance(h, dict)][-8:]
    assistant = CaseAssistant(model_key=None if model == "offline" else model, offline=model == "offline")
    return assistant.answer(case_gateway(cid), packet, claims, report, question, history, focus)


def api_search(body: Dict[str, Any]) -> Dict[str, Any]:
    gw = case_gateway(str(body.get("case_id")))
    kind = body.get("kind") if body.get("kind") in ("document", "policy", "all") else "all"
    query = str(body.get("query", ""))[:300]
    return {"query": query, "hits": gw.rag.search(query, k=int(body.get("k") or 6), kind=kind),
            "passages": len(gw.rag.passages)}


def api_tool(body: Dict[str, Any]) -> Any:
    tool = body.get("tool")
    if tool not in TOOLS and tool not in AGENT_TOOLS:
        raise ValueError(f"Unknown tool '{tool}'")
    args = body.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("args must be a JSON object")
    if tool in AGENT_TOOLS:
        obs = case_gateway(str(body.get("case_id"))).run(tool, args, task_id="manual")
        if not obs.ok:
            raise ValueError(obs.output.get("error", "tool failed"))
        return {"output": jsonable(obs.output), "latency_ms": obs.latency_ms, "evidence_ids": obs.evidence_ids}
    packet, _ = load_case(str(body.get("case_id")))
    t0 = time.perf_counter()
    out = getattr(VerificationToolbox(packet), tool)(**args)
    return {"output": jsonable(out), "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}


class Handler(BaseHTTPRequestHandler):
    server_version = "SoWVerifyUI/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet console
        pass

    def _send(self, code: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self, limit: int = 1_000_000) -> Dict[str, Any]:
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("request too large" + (" (uploads are limited to about 60 MB at a time)" if limit > 1_000_000 else ""))
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}

    def _static(self, rel: str) -> None:
        path = (STATIC_DIR / (rel or "index.html")).resolve()
        if STATIC_DIR.resolve() not in path.parents or not path.is_file():
            path = STATIC_DIR / "index.html"
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _check_origin(self) -> bool:
        # Reject cross-site POSTs: only this page may start runs or set keys.
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        return origin is None or origin.split("://", 1)[-1] == host

    def do_GET(self) -> None:
        url = urllib.parse.urlsplit(self.path)
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        try:
            if not parts or parts[0] != "api":
                return self._static("/".join(parts))
            route = parts[1:]
            if route == ["status"]:
                return self._send(200, {"models": model_status(), "systems": SYSTEMS, "tools": TOOLS,
                                        "agent_tools": AGENT_TOOLS})
            if route == ["cases"]:
                return self._send(200, api_cases())
            if len(route) == 2 and route[0] == "cases":
                return self._send(200, api_case(route[1]))
            if route == ["officer", "screenings"]:
                return self._send(200, [{k: v for k, v in r.items() if k not in ("state", "score")}
                                        for r in officer.all_screenings()])
            if len(route) == 3 and route[:2] == ["officer", "screenings"]:
                return self._send(200, {"results": [find_screening(route[2])]})
            if len(route) == 4 and route[:2] == ["officer", "files"]:
                path, name = officer.original_file(route[2], route[3])
                data = path.read_bytes()
                ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
                self.send_header("Content-Disposition", "inline; filename*=UTF-8''" + urllib.parse.quote(name))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return None
            if route == ["registries"]:
                return self._send(200, {
                    "companies": read_json(ROOT_DIR / "data/registries/mock_company_registry.json"),
                    "properties": read_json(ROOT_DIR / "data/registries/mock_land_registry.json"),
                    "policies": read_json(ROOT_DIR / "data/policy/aml_sow_policy_corpus.json")})
            if len(route) == 4 and route[0] == "report":
                data = api_report(route[1], route[2], route[3])
                fmt = urllib.parse.parse_qs(url.query).get("format", [""])[0]
                if fmt in ("md", "summary", "brief"):
                    body = data["markdown" if fmt == "md" else "brief_markdown"].encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="{route[3]}_System_{route[2]}_{"full_report" if fmt == "md" else "officer_brief"}.md"')
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return None
                return self._send(200, data)
            if len(route) == 2 and route[0] == "graph":
                return self._send(200, api_graph(route[1]))
            if route == ["evaluation"]:
                return self._send(200, api_evaluation())
            if route == ["saved"]:
                return self._send(200, api_saved_list())
            if len(route) == 2 and route[0] == "saved":
                return self._send(200, api_saved(route[1]))
            if route == ["runs"]:
                return self._send(200, [j.summary() for j in sorted(JOBS.values(), key=lambda j: -j.started)])
            if len(route) == 2 and route[0] == "runs":
                job = JOBS[route[1]]
                q = urllib.parse.parse_qs(url.query)
                since = int(q.get("since", ["0"])[0])
                with job.lock:
                    return self._send(200, {**job.summary(), "log": job.log[since:], "log_len": len(job.log),
                                            "results": job.results})
            self._send(404, {"error": "not found"})
        except KeyError as exc:
            self._send(404, {"error": str(exc).strip("'\"")})
        except Exception as exc:
            traceback.print_exc()
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    def do_POST(self) -> None:
        if not self._check_origin():
            return self._send(403, {"error": "cross-origin request refused"})
        parts = [p for p in urllib.parse.urlsplit(self.path).path.split("/") if p][1:]
        try:
            body = self._body(60_000_000 if parts[:1] == ["officer"] else 1_000_000)
            if parts == ["officer", "cases"]:
                demo_source = str(body.get("demo_source") or "")
                if demo_source and demo_source not in {"DEV_01", "DEV_02", "DEV_03"}:
                    raise ValueError("Unknown guided demo case.")
                cid, warnings = officer.create(str(body.get("client_name") or ""), str(body.get("declaration") or ""),
                                               list(body.get("uploads") or []), str(body.get("reference") or ""), demo_source=demo_source)
                ext = {"claims": 0, "note": ""}
                if body.get("defer_extract") is not True:
                    try:
                        ext = extract_claims(cid, str(body.get("extract_model") or "offline"))
                    except ValueError as exc:
                        ext["note"] = str(exc)
                return self._send(200, {"case_id": cid, "warnings": warnings, **ext})
            if len(parts) >= 4 and parts[:2] == ["officer", "cases"]:
                officer.case_path(parts[2])  # 404 for unknown ids
                return self._send(200, officer_post(parts[2], "/".join(parts[3:]), body))
            if parts == ["runs"]:
                cases = [c for c in body.get("cases", []) if c in case_ids()]
                systems = [s for s in body.get("systems", []) if s in SYSTEMS]
                mode = "live" if body.get("mode") == "live" else "dry-run"
                model = body.get("model", "deepseek-chat")
                if not cases or not systems:
                    raise ValueError("Pick at least one case and one system.")
                extract_first = body.get("extract_first") is True
                review = body.get("review") is True
                if extract_first and (len(cases) != 1 or systems != ["D"] or mode != "dry-run" or not review or not officer.is_officer_case(cases[0])):
                    raise ValueError("Fresh extraction requires one officer case, System D, offline mode and review.")
                if any(j.status == "running" and (extract_first or j.extract_first) and set(cases).intersection(j.cases) for j in JOBS.values()):
                    raise ValueError("A fresh extraction or screening is already running for this case.")
                for c in cases:
                    existing_claims = load_case(c)[1].gold_claims if officer.is_officer_case(c) else []
                    if extract_first and existing_claims:
                        raise ValueError("Fresh extraction cannot overwrite existing statements; open a new case.")
                    if officer.is_officer_case(c) and not existing_claims and not extract_first:
                        raise ValueError(f"{c} has no claims to verify yet: extract or add the claims first.")
                if model not in MODEL_REGISTRY:
                    raise ValueError(f"Unknown model '{model}'")
                if any(j.status == "running" and j.mode == "live" for j in JOBS.values()) and mode == "live":
                    raise ValueError("A live run is already in progress.")
                if review and (len(cases) != 1 or systems != ["D"]):
                    raise ValueError("Review checkpoints require one case and System D.")
                job = Job(cases, systems, mode, model, review=review, extract_first=extract_first)
                JOBS[job.id] = job
                threading.Thread(target=job.run, daemon=True).start()
                return self._send(200, job.summary())
            if len(parts) == 3 and parts[0] == "runs" and parts[2] == "stop":
                job = JOBS[parts[1]]
                with job.lock:
                    job.stop = True
                    job.review_event.set()
                    job.pace_event.set()
                return self._send(200, {"ok": True})
            if len(parts) == 3 and parts[0] == "runs" and parts[2] == "continue":
                job = JOBS[parts[1]]
                with job.lock:
                    pending = job.pending_review
                    if job.stop or not pending or body.get("review_id") != pending["id"]:
                        raise ValueError("This review is no longer pending. Refresh the run before continuing.")
                    if job.demo_source:
                        ids = body.get("approved_ids")
                        allowed = {str(item.get("claim_id")) for item in pending.get("claims", [])}
                        approved = set(pending.get("approved_ids", []))
                        if not isinstance(ids, list) or not ids or any(not isinstance(x, str) for x in ids):
                            raise ValueError("Select at least one item to approve.")
                        selected = set(ids)
                        if len(selected) != len(ids) or not selected <= allowed or selected & approved:
                            raise ValueError("Selection contains an invalid or already approved item. Refresh and try again.")
                        approved.update(selected)
                        not_approved = [item["claim_id"] for item in pending["claims"] if item["claim_id"] not in approved]
                        job.review_decision = {"approved_ids":[item["claim_id"] for item in pending["claims"] if item["claim_id"] in approved], "not_approved_ids":not_approved}
                        job.review_history.append({"checkpoint":pending["kind"], **job.review_decision, "at":time.time()})
                        job.log.append(time.strftime("%H:%M:%S ") + f"[Review] Approved {len(approved)} {pending['kind']} item(s); {len(not_approved)} not approved for this run.")
                        remaining = len(not_approved)
                        job.review_event.set()
                    else:
                        remaining = 0
                        job.pending_review = None
                        job.review_event.set()
                return self._send(200, {"ok": True, "not_approved":remaining})
            if parts == ["ask"]:
                return self._send(200, api_ask(body))
            if parts == ["search"]:
                return self._send(200, api_search(body))
            if parts == ["tool"]:
                return self._send(200, api_tool(body))
            if parts == ["settings"]:
                key = str(body.get("deepseek_api_key", "")).strip()
                if key:
                    os.environ["DEEPSEEK_API_KEY"] = key
                    if body.get("save"):
                        save_env_value("DEEPSEEK_API_KEY", key)
                return self._send(200, {"models": model_status()})
            self._send(404, {"error": "not found"})
        except KeyError as exc:
            self._send(404, {"error": str(exc).strip("'\"")})
        except (ValueError, TypeError) as exc:
            self._send(400, {"error": str(exc)})
        except Exception as exc:
            traceback.print_exc()
            self._send(500, {"error": f"{type(exc).__name__}: {exc}"})


def main() -> None:
    ap = argparse.ArgumentParser(description="SoW Verification Agent web UI")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    url = f"http://127.0.0.1:{args.port}/"
    try:
        httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        print(f"Port {args.port} is busy — the UI may already be running. Opening {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return
    print(f"SoW Verification UI running at {url}\nKeep this window open while you work; press Ctrl+C to stop.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
