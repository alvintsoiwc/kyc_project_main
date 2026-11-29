/* SoW Verify — single-page UI for the Source-of-Wealth Verification Agent. No dependencies. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const VIEW = () => $("#view");

async function api(path, opts) {
  const r = await fetch("/api" + path, opts);
  let j;
  try { j = await r.json(); } catch { throw new Error(`Server returned ${r.status}`); }
  if (!r.ok) throw new Error(j.error || `Error ${r.status}`);
  return j;
}
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

function toast(msg, bad = false) {
  const t = document.createElement("div");
  t.className = "toast" + (bad ? " bad" : "");
  t.textContent = msg;
  $("#toasts").append(t);
  setTimeout(() => t.remove(), bad ? 6000 : 3000);
}

/* ------------------------------------------------------------------ state */
const S = {
  status: null, cases: null, caseData: {}, registries: null,
  jobs: {}, jobOrder: [], saved: {}, savedList: null,
  showGold: false, activeJob: null, poller: null,
  ask: { chats: {}, busy: false },
  mode: localStorage.getItem("sow-mode") === "research" ? "research" : "officer",
  caseQuery: "",
};

/* ------------------------------------------------------------------ workspace mode
   Officer: the screens a compliance officer uses (cases, final report, ask, graph & search),
   with no answer key, scores, simulations or benchmark plumbing.
   Research: everything, including Verify, Results, Evaluation, Registries and Tools. */
const OFFICER = () => S.mode === "officer";
const RESEARCH_ROUTES = new Set(["verify", "results", "evaluation", "registries", "tools"]);
const OFFICER_REPORT_TABS = new Set(["summary", "findings", "graph", "brief", "sources"]);
// Benchmark twins (counterfactual / paraphrase) are test fixtures, not clients.
const isTwinCase = (id) => /^(CF|PARA)_/.test(id);
// Runs an officer may rely on: real model output or the rule-driven agent; never the answer-key simulation or ablations.
const officerUsable = (r) => r.source !== "simulated" && !/^(C|D)_no/.test(r.system);
const screeningLabel = (r) => {
  const how = r.source === "scripted_agent" ? "Offline rule-based screening (no AI)" : `AI screening · ${r.state?.model_id || r.sourceLabel || ""}`;
  const when = String(r.sourceLabel || "").replace(/ · (Simulated|Live · [^·]+?) · /, " · ");
  return `${how} · ${when}`;
};
function setMode(m) {
  S.mode = m === "research" ? "research" : "officer";
  localStorage.setItem("sow-mode", S.mode);
  document.body.dataset.mode = S.mode;
  $$(".mode-switch button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === S.mode)));
}

const STATUS_LABEL = { supported: "Supported", unresolved: "Unresolved", potential_red_flag: "Red flag" };
const SYS_INFO = {
  A: "Single prompt, no tools",
  B: "LLM + 6 verification tools",
  C: "Tools + playbooks + citation gate",
  D: "Agent: plans, picks tools step by step (RAG + knowledge graph), self-verified",
  C_no_calc: "Ablation: C without the calculator",
  C_no_gate: "Ablation: C without the citation gate",
  C_no_playbooks: "Ablation: C without playbooks",
};
const SOURCE_TYPE = { employment: "Employment", property_sale: "Property sale", property_purchase: "Property purchase", business_sale: "Business sale", investment_income: "Investment income" };

const verdict = (s) => `<span class="v ${esc(s || "none")}">${esc(STATUS_LABEL[s] || "—")}</span>`;
const hkd = (n) => (n == null ? "—" : "HKD " + Number(n).toLocaleString("en-US", { maximumFractionDigits: 2 }));
const pct = (n, d = 1) => (n == null ? "—" : Number(n).toFixed(d) + "%");
const scenario = (t) => {
  const s = String(t || "").replace(/_/g, " ").replace(/\|/g, " · ").replace(/=/g, ": ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};
const sysName = (s) => "System " + s.replace(/_/g, " ");

async function getCases() { return S.cases || (S.cases = await api("/cases")); }
async function getCase(id) { return S.caseData[id] || (S.caseData[id] = await api("/cases/" + encodeURIComponent(id))); }
async function getStatus(force) { if (force || !S.status) S.status = await api("/status"); return S.status; }

function spanMap(packet) {
  const m = {};
  for (const d of packet.documents) for (const s of d.spans) m[s.span_id] = { ...s, doc_title: d.title, doc_type: d.doc_type };
  return m;
}

/* ------------------------------------------------------------------ mini markdown (memo) */
function inlineMd(s) {
  return esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>").replace(/\*([^*]+)\*/g, "<i>$1</i>");
}
function md(text) {
  const out = []; let inList = false; let table = null;
  const flushTable = () => {
    if (!table) return;
    const [head, ...body] = table;
    out.push(`<div class="table-wrap"><table><thead><tr>${head.map((c) => `<th>${inlineMd(c)}</th>`).join("")}</tr></thead><tbody>${
      body.map((r) => `<tr>${r.map((c) => `<td>${inlineMd(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
    table = null;
  };
  for (const raw of String(text || "").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (/^\s*\|/.test(line)) {  // markdown table row
      const cells = line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      if (cells.every((c) => /^:?-{2,}:?$/.test(c))) continue;  // separator row
      (table = table || []).push(cells);
      continue;
    }
    flushTable();
    if (/^\s*<\/?(details|summary)/i.test(line)) continue;  // html wrappers in the reports
    const li = line.match(/^(\s*)- (.*)$/);
    if (li) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li style="margin-left:${li[1].length * 9}px">${inlineMd(li[2])}</li>`);
      continue;
    }
    if (inList) { out.push("</ul>"); inList = false; }
    if (line.startsWith("## ")) out.push(`<h2>${inlineMd(line.slice(3))}</h2>`);
    else if (line.startsWith("# ")) out.push(`<h1>${inlineMd(line.slice(2))}</h1>`);
    else if (line.startsWith("> ")) out.push(`<blockquote>${inlineMd(line.slice(2))}</blockquote>`);
    else if (line.trim()) out.push(`<p>${inlineMd(line)}</p>`);
  }
  if (inList) out.push("</ul>");
  flushTable();
  return `<div class="md">${out.join("")}</div>`;
}

/* ------------------------------------------------------------------ router */
const ROUTES = {};
const TAB_OF = { case: "cases", report: "final" };

async function route() {
  const [name = "start", ...args] = location.hash.slice(1).split("/").map(decodeURIComponent);
  const view = ROUTES[name] ? name : "start";
  if (["case", "final", "ask", "graph"].includes(view) && args[0]) S.selectedCase = args[0];
  const tab = TAB_OF[view] || view;
  renderJourney(tab);
  $$(".tabs a").forEach((a) => { if (a.dataset.section === tab) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  $("#workspace-menu").classList.toggle("current", view === "connection" || view === "about");
  $("#workspace-menu").open = false;
  try {
    if (OFFICER() && RESEARCH_ROUTES.has(view)) return researchOnly(view);
    await ROUTES[view](...args);
  } catch (e) {
    VIEW().innerHTML = `<div class="callout bad"><b>Could not load this page.</b> ${esc(e.message)}</div>`;
  }
}
window.addEventListener("hashchange", () => { route(); window.scrollTo(0, 0); });

function researchOnly(view) {
  const name = { verify: "Verify", results: "Results", evaluation: "Evaluation", registries: "Registries", tools: "Tools" }[view];
  VIEW().innerHTML = `<div class="page-heading"><h1>${esc(name)}</h1></div>
    <section class="panel empty stack"><p><b>${esc(name)}</b> is a research page (benchmarks, scoring and testing). It is hidden in Officer mode.</p>
      <div class="row" style="justify-content:center"><a class="button-link" href="#cases">Back to cases</a>
      <button type="button" class="primary" id="go-research">Switch to Research mode</button></div></section>`;
  $("#go-research").onclick = () => { setMode("research"); route(); };
}

/* A navigation aid only: the underlying case and report routes stay unchanged. */
function renderJourney(tab) {
  const nav = $("#journey");
  const steps = [["start", "Start", "Choose or create a case"], ["progress", "Progress", "Follow screening activity"], ["final", "Report", "Review findings and evidence"]];
  nav.hidden = !steps.some(([key]) => key === tab);
  if (!nav.hidden) nav.innerHTML = steps.map(([key, title, detail], i) => `<a href="#${key === "final" && S.selectedCase ? "final/" + encodeURIComponent(S.selectedCase) : key}" class="journey-step ${tab === key ? "current" : ""}" ${tab === key ? 'aria-current="step"' : ""}><span class="journey-number">${i + 1}</span><span><b>${title}</b><small>${detail}</small></span></a>`).join("");
}

/* The progress view presents the actual System D events and optional review checkpoints. */
const JOURNEY_STAGES = [
  ["Find statements", /\[Extraction\]/i], ["Review statements", /\[Intake\]/i], ["Plan checks", /\[Plan\]/i],
  ["Check evidence", /\[(Investigate|Gate|Verdict)(?:\s|\])/i], ["Prepare report", /\[Brief\]/i],
];
ROUTES.progress = async () => {
  await syncJobs();
  VIEW().innerHTML = `<div class="page-heading"><h1>Verification progress</h1><p>Review the statements and plan, then follow the agent's evidence checks.</p></div><div id="journey-progress"></div>`;
  renderJourneyProgress();
};
function activityEvent(line) {
  const text = String(line).replace(/^\d\d:\d\d:\d\d\s*/, "");
  let m;
  if ((m = text.match(/^\[(Extraction|Planning|Evidence|Report) progress\]\s*(.*)/))) return [{Extraction:"Statement extraction",Planning:"Plan coverage",Evidence:"Evidence checks",Report:"Report preparation"}[m[1]], m[2]];
  if ((m = text.match(/^\[Extraction\]\s*(.*)/))) return ["Statement extraction", m[1]];
  if ((m = text.match(/^\[Statement (.+?)\]\s*(.*)/))) return ["Statement · " + m[1], m[2]];
  if ((m = text.match(/^\[Investigate (.+?)\]\s*(.*)/))) return ["Checking statement", `${m[1]} · ${m[2]}`];
  if ((m = text.match(/^\[([^\]]+?)\s*·\s*([^\]]+)\]\s*(\S+)\s*(.*?)\s*->\s*(.*)$/))) return ["Tool · " + m[3].replace(/_/g, " "), `${m[1]} · ${m[2]} · ${m[4]} → ${m[5]}`];
  if ((m = text.match(/^\[Plan\]\s*(.*)/))) return ["Plan", m[1]];
  if ((m = text.match(/^\[Verdict (.+?)\]\s*(.*)/))) return ["Finding · " + m[1], m[2]];
  if ((m = text.match(/^\[Gate (.+?)\]\s*(.*)/))) return ["Evidence check · " + m[1], m[2]];
  if ((m = text.match(/^\[(Intake|Index|Brief|Reconcile|Review)\]\s*(.*)/))) return [{Intake:"Case materials",Index:"Evidence index",Brief:"Report",Reconcile:"Reconciliation",Review:"Human review"}[m[1]], m[2]];
  return [/ERROR|WARNING/.test(text) ? "Attention" : "Activity", text];
}
function reviewMark(c, enabled, approved = []) {
  const done = approved.includes(c.claim_id);
  return enabled ? `<label class="demo-review-mark"><input type="checkbox" data-review-mark="${esc(c.claim_id)}" ${done || S.demoReviewMarks?.[c.claim_id] ? "checked" : ""} ${done ? "disabled" : ""}> ${done ? "Approved" : "Select to continue"}</label>` : "";
}
function reviewHtml(pending, demo = false) {
  if (!pending) return "";
  const approved = pending.approved_ids || [];
  const selected = (pending.claims || []).filter((c) => !approved.includes(c.claim_id) && S.demoReviewMarks?.[c.claim_id]).length;
  const consequence = pending.kind === "findings" ? "Unchecked findings remain in the report and will be identified as not approved." : "Unchecked items will not be investigated in this run and will be shown as not assessed in the report.";
  const controls = demo ? `<p class="small muted">Select at least one item, then continue. ${consequence} Approving an item does not establish that it is true.</p><div class="row"><button type="button" id="review-select-all">Select all</button><button type="button" class="primary" id="review-continue" ${selected ? "" : "disabled"}>Continue with selected (${selected})</button><button type="button" class="danger" id="review-stop">Stop screening</button></div>` : "";
  if (pending.kind === "claims") return `<section class="panel review-request"><div class="review-heading"><span class="review-icon">!</span><div><h2>Your review: statements to check</h2><p>Read these statements before the agent plans its checks.</p></div></div>
    <p class="small muted">${pending.origin === "extracted" ? "These statements were extracted from the declaration during this run using offline rules. Check them carefully before continuing." : pending.split === "officer" ? "These are the statements currently saved for this client." : "This sample uses statements supplied with the test case; they were not newly extracted during this run."}</p>
    <div class="review-cards">${(pending.claims || []).map((c) => `<article class="review-card"><b>${esc(c.claim_id)} · ${esc(SOURCE_TYPE[c.source_type] || c.source_type)}</b><p>${esc(c.asserted_event)}</p><span class="small muted">${esc(c.period || "Period not stated")}${c.amount != null ? " · " + esc(hkd(c.amount)) : ""}</span>${reviewMark(c, demo, approved)}</article>`).join("") || "<p>No statements were supplied.</p>"}</div>
    <p class="small muted">${pending.split === "officer" ? "To change statements, stop this run and edit the case." : "These original sample statements are read-only. To edit statements, start a guided sample from the Start page."}</p>${demo ? controls : '<div class="row"><button type="button" class="primary" id="review-continue">Confirm statements and plan checks →</button><button type="button" class="danger" id="review-stop">Stop screening</button></div>'}</section>`;
  if (pending.kind === "plan") return `<section class="panel review-request"><div class="review-heading"><span class="review-icon">!</span><div><h2>Your review: verification plan</h2><p>The agent has proposed the following checks. Review them before evidence research starts.</p></div></div>
    <div class="review-cards">${(pending.claims || []).map((c) => { const p = pending.plan?.[c.claim_id] || {}; const steps = Array.isArray(p.first_steps) ? p.first_steps : []; return `<article class="review-card"><b>${esc(c.claim_id)} · ${esc(c.asserted_event)}</b><p>Playbook: ${esc(SOURCE_TYPE[p.playbook] || p.playbook || "Not specified")}</p>${steps.length ? `<ul>${steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : '<p class="small muted">The agent will select tools during the investigation.</p>'}${p.watch_for ? `<p class="small">Watch for: ${esc(p.watch_for)}</p>` : ""}${reviewMark(c, demo, approved)}</article>`; }).join("")}</div>
    <p class="small muted">Approving the plan does not change it. Tools may be selected during the investigation.</p>${demo ? controls : '<div class="row"><button type="button" class="primary" id="review-continue">Confirm plan and check evidence →</button><button type="button" class="danger" id="review-stop">Stop screening</button></div>'}</section>`;
  if (pending.kind === "findings") return `<section class="panel review-request"><div class="review-heading"><span class="review-icon">!</span><div><h2>Your review: evidence findings</h2><p>Review the findings and their citations before the report is prepared.</p></div></div><div class="review-cards">${(pending.claims || []).map((c) => `<article class="review-card"><b>${esc(c.claim_id)} · ${esc(c.asserted_event)}</b><p>${verdict(c.status)}</p><p>${esc(c.rationale)}</p><p class="small muted">Citations: ${(c.citations || []).length ? c.citations.map((id) => idLink(id, pending.case_id)).join(", ") : "None supplied"}</p>${reviewMark(c, demo, approved)}</article>`).join("")}</div>${controls}</section>`;
  return "";
}
// Completed milestones are the prepared plan, each finding logged, and the
// prepared brief. This is work recorded, not an estimate of remaining time.
function milestoneProgress(job) {
  if (!job?.systems?.includes("D") || job.systems.length !== 1 || job.cases?.length !== 1) return null;
  const logs = job.log || [];
  const intake = logs.map((line) => line.match(/\[Intake\].*?:\s*\d+ documents,\s*(\d+) claims/)).find(Boolean);
  if (!intake) return null;
  const claims = Number(intake[1]);
  const plan = logs.some((line) => /\[Plan\]\s*\d+ tasks:/.test(line)) ? 1 : 0;
  const findings = new Set(logs.map((line) => line.match(/\[Verdict ([^\]]+)\]/)?.[1]).filter(Boolean)).size;
  const brief = logs.some((line) => /\[Brief\]/.test(line)) ? 1 : 0;
  const total = claims + 2;
  const completed = Math.min(total, plan + Math.min(findings, claims) + brief);
  // A finished run may include failed or unresolved tasks; 100% means that
  // processing ended, not that all statements were verified successfully.
  return {percent: job.status === "done" ? 100 : Math.round(100 * completed / total), completed, total};
}
// A demo's line shows stages reached; approvals and events come from the run.
function demoJourney(job) {
  const logs = job.log || [], pending = job.pending_review;
  const has = (re) => logs.some((line) => re.test(line));
  const extracted = has(/\[Extraction\].*Found [1-9]\d* statements/);
  const noneExtracted = has(/\[Extraction\].*Found 0 statements/);
  const intake = has(/\[Intake\]/), plan = has(/\[Plan\]\s*\d+ tasks:/);
  const claimsApproved = has(/\[Review\] Officer continued after claims review/);
  const planApproved = has(/\[Review\] Officer continued after plan review/);
  const investigating = has(/\[(Investigate|Verdict|Gate)\s/);
  const brief = has(/\[Brief\]/), reportStarted = has(/\[Report progress\]/);
  const extractionStarted = has(/\[Extraction\]/);
  const reviewRequested = job.review_enabled === true || !!pending || has(/\[Review\]/);
  const states = [
    extracted ? ["done", "Extracted"] : noneExtracted ? ["interrupted", "No statements found"] : intake && !extractionStarted ? ["used", "Existing statements"] : extractionStarted ? ["active", "Finding statements"] : ["waiting", "Not started"],
    pending?.kind === "claims" ? ["attention", "Your selection needed"] : claimsApproved ? ["done", "Selection confirmed"] : intake && !reviewRequested && (plan || investigating || job.status === "done") ? ["used", "No review requested"] : intake ? ["active", "Preparing review"] : ["waiting", "Not started"],
    pending?.kind === "plan" ? ["attention", "Your selection needed"] : planApproved ? ["done", "Selection confirmed"] : plan && !reviewRequested && (investigating || brief || job.status === "done") ? ["used", "No review requested"] : plan || has(/\[Plan\]/) ? ["active", "Preparing plan"] : ["waiting", "Not started"],
    pending?.kind === "findings" ? ["attention", "Your approval needed"] : brief || reportStarted ? ["done", "Checks finished"] : investigating ? ["active", "Checking evidence"] : ["waiting", "Not started"],
    job.status === "done" ? ["done", "Report ready"] : brief || reportStarted ? ["active", "Preparing report"] : ["waiting", "Not started"],
  ];
  if (job.status === "error" || job.status === "stopped") {
    for (const state of states) if (state[0] === "active" || state[0] === "attention") { state[0] = "interrupted"; state[1] = job.status === "error" ? "Stopped by error" : "Stopped"; }
  }
  const reached = states.reduce((n, state, i) => state[0] !== "waiting" ? i : n, -1);
  return {states, reached, width:Math.max(0, reached) * 25};
}
function demoStageLines(logs, stage) {
  return logs.filter((line) => {
    if (stage === 0) return /\[Extraction(?: progress)?\]|\[Statement [^\]]+\].*Extracted from declaration/.test(line);
    if (stage === 1) return /\[Intake\]|\[Statement |\[Review\].*claims/.test(line);
    if (stage === 2) return /\[Index\]|\[Plan\]|\[Planning progress\]|\[Review\].*plan/.test(line);
    if (stage === 3) return /\[(Investigate|Gate|Verdict)\s|\[Evidence progress\]|\[[^\]]+ · [^\]]+\]|\[Reconcile\]|\[Review\].*findings/.test(line);
    return /\[Report progress\]|\[Brief\]|\[Saved Trace\]|Screening saved|System .* — (done|ELVS)|\[Review\].*report/.test(line);
  });
}
// Percentages count work actually performed; review marks are local until approval.
function demoStageProgress(job, journey, stage) {
  const [state] = journey.states[stage];
  if (state === "used") return null;
  const logs = job.log || [];
  const counter = (tag) => {
    const re = new RegExp(`\\[${tag} progress\\] (\\d+)\\/(\\d+)`);
    const m = [...logs].reverse().map((line) => line.match(re)).find(Boolean);
    return m ? {done:Number(m[1]), total:Number(m[2])} : null;
  };
  const selected = job.pending_review?.claims?.filter((c) => S.demoReviewMarks?.[c.claim_id]).length || 0;
  if (state === "done" && stage !== 3) return {percent:100, label:stage === 4 ? "report ready" : "completed"};
  if (stage === 0) {
    const n = counter("Extraction");
    if (n && n.total) return {percent:Math.round(100 * Math.min(n.done,n.total) / (n.total + 1)), label:`${n.done}/${n.total} sentences processed · save included`};
  }
  if (stage === 1 && job.pending_review?.kind === "claims") {
    const n = job.pending_review.claims.length;
    return {percent:n ? Math.round(100 * selected / n) : 0, label:`${selected}/${n} selected`};
  }
  if (stage === 2) {
    const n = counter("Planning");
    const total = n?.total || (job.pending_review?.kind === "plan" ? job.pending_review.claims.length : 0);
    if (total) {
      const checked = n ? Math.min(n.done,total) : total;
      const reviewed = job.pending_review?.kind === "plan" ? Math.min(selected,total) : 0;
      return {percent:Math.round(100 * (checked + reviewed) / (2 * total)), label:`${checked}/${total} plan entries checked${job.pending_review?.kind === "plan" ? ` · ${reviewed}/${total} selected` : ""}`};
    }
  }
  if (stage === 3) {
    const n = counter("Evidence");
    if (n && n.total) { const findingsApproved = logs.some((line) => /\[Review\] Officer continued after findings review/.test(line)); const reviewed = job.pending_review?.kind === "findings" ? selected : (state === "done" || findingsApproved ? n.total : 0); return {percent:Math.round(100 * (Math.min(n.done,n.total) + Math.min(reviewed,n.total)) / (2 * n.total)), label:`${n.done}/${n.total} processed${job.pending_review?.kind === "findings" ? ` · ${reviewed}/${n.total} selected` : findingsApproved ? " · review completed" : " · review follows"}`}; }
    const intake = logs.map((line) => line.match(/\[Intake\].*?:\s*\d+ documents,\s*(\d+) claims/)).find(Boolean);
    if (!intake || !Number(intake[1])) return null;
    const total = Number(intake[1]);
    const verdicts = new Set(logs.map((line) => line.match(/\[Verdict ([^\]]+)\]/)?.[1]).filter(Boolean)).size;
    return {percent:Math.round(Math.min(verdicts,total) * 100 / total), label:`${Math.min(verdicts,total)}/${total} findings reported`};
  }
  if (stage === 4) {
    const n = counter("Report");
    if (n && n.total) return {percent:Math.round(100 * Math.min(n.done,n.total) / (n.total + 1)), label:`${n.done}/${n.total} preparation steps · final save included`};
  }
  if (state === "waiting" || state === "attention") return {percent:0, label:state === "attention" ? "awaiting approval" : "not started"};
  return null;
}
function demoLineWidth(job, journey) {
  const stage = journey.reached;
  if (stage < 0) return 0;
  const state = journey.states[stage][0];
  const measure = demoStageProgress(job, journey, stage);
  const fraction = state === "used" ? 1 : Math.max(0, Math.min(1, (measure?.percent || 0) / 100));
  // Five stages share four intervals: extraction and review each use half of
  // the first interval, then planning, evidence and report each use one.
  if (stage === 0) return 12.5 * fraction;
  if (stage === 1) return 12.5 + 12.5 * fraction;
  return (stage - 1) * 25 + fraction * 25;
}
function demoStagePanel(job, journey, stage) {
  const names = ["Find statements", "Review statements", "Plan checks", "Check evidence", "Prepare report"];
  const lines = demoStageLines(job.log || [], stage);
  let empty = "No activity has been recorded for this step yet.";
  if (stage === 0 && journey.states[0][0] === "used") empty = "This screening used existing statements. Extraction was not run as part of this screening.";
  if (stage === 1 && journey.states[1][0] === "used") empty = "A human statement approval was not requested for this run.";
  if (stage === 2 && journey.states[2][0] === "used") empty = "A human plan approval was not requested for this run.";
  const current = Math.max(0, journey.reached);
  const currentLines = demoStageLines(job.log || [], current);
  const reviewMessage = {claims:"Review the statements to continue", plan:"Review the plan to continue", findings:"Review the findings to continue", report:"Review the draft report to continue"};
  const latest = job.status === "done" ? ["Screening complete", "Report is ready to review"] : job.pending_review ? ["Your review is needed", reviewMessage[job.pending_review.kind] || "Review the pending items"] : currentLines.length ? activityEvent(currentLines[currentLines.length - 1]) : [names[current], journey.states[current][1]];
  const activityState = job.pending_review ? "waiting" : job.status === "running" ? "live" : job.status === "done" ? "complete" : "stopped";
  const activityLabel = {waiting:"Review needed",live:"Working",complete:"Complete",stopped:"Stopped"}[activityState];
  return `<details class="demo-stage-detail activity-strip ${activityState}" id="demo-stage-activity" ${S.demoActivityOpen ? "open" : ""}><summary><span class="agent-mark" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 3v3M7 7h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-6a3 3 0 0 1 3-3Zm1 5h.01M16 12h.01M9 16h6"/></svg></span><span class="demo-activity-line"><b>Agent activity</b><span>${esc(latest[0])} · ${esc(latest[1])}</span></span><span class="activity-state">${esc(activityLabel)}</span><span class="demo-activity-toggle">Details</span></summary>
    <div class="demo-activity-details"><div class="demo-detail-head"><div><h3>${esc(names[stage])}</h3><p class="small muted">${esc(journey.states[stage][1])} · latest recorded activity</p></div><button type="button" class="small" id="follow-stage">Follow current step</button></div>
    ${lines.length ? `<ol class="demo-stage-events">${lines.slice(-6).reverse().map(activityEvent).map(([title,detail],i) => `<li class="${i === 0 ? "latest" : ""}"><span class="activity-dot"></span><div><b>${esc(title)}</b><p>${esc(detail)}</p></div></li>`).join("")}</ol>${lines.length > 6 ? `<p class="small muted">Showing the latest 6 of ${lines.length} updates; the full activity is below.</p>` : ""}` : `<p class="small muted">${esc(empty)}</p>`}</div></details>`;
}
function renderJourneyProgress() {
  const el = $("#journey-progress"); if (!el) return;
  const oldTimeline = $(".agent-timeline", el);
  const oldJobId = el.dataset.jobId;
  const oldDemoLine = $(".demo-line", el);
  const previousDemoWidth = oldDemoLine ? Number(oldDemoLine.dataset.progress) || 0 : 0;
  const oldMeter = $("#milestone-progress", el);
  const oldPercent = oldMeter ? Number(oldMeter.getAttribute("aria-valuenow")) || 0 : 0;
  const atBottom = !oldTimeline || oldTimeline.scrollHeight - oldTimeline.scrollTop - oldTimeline.clientHeight < 48;
  const scrollPosition = oldTimeline?.scrollTop || 0;
  const jobs = S.jobOrder.map((id) => S.jobs[id]).filter(Boolean);
  const job = S.jobs[S.progressJob] || S.jobs[S.activeJob] || jobs[0];
  if (!job) { el.innerHTML = `<section class="panel empty"><h2>No screening started</h2><p>Choose a case and start screening to follow its progress.</p><a class="button-link primary" href="#cases">Choose a case</a></section>`; return; }
  if (S.demoStageJob !== job.id) { S.demoStageJob = job.id; S.demoStageSelection = null; S.demoActivityOpen = false; S.demoLogOpen = false; }
  const logs = job.log || [];
  const pending = job.pending_review;
  const markKey = pending ? job.id + ":" + pending.id : null;
  S.demoReviewMarksByKey = S.demoReviewMarksByKey || {};
  S.demoReviewMarks = markKey ? (S.demoReviewMarksByKey[markKey] ||= {}) : {};
  const options = jobs.map((j) => `<option value="${esc(j.id)}" ${j.id === job.id ? "selected" : ""}>${esc((j.cases || []).join(", "))} · ${esc(j.status)} · ${esc(j.id)}</option>`).join("");
  const stages = JOURNEY_STAGES.map(([name, pattern]) => { const observed = job.systems?.includes("D") && logs.some((line) => pattern.test(line)); const existing = name === "Find statements" && !observed && logs.some((line) => /\[Intake\]/.test(line)); const waiting = (pending?.kind === "claims" && name === "Review statements") || (pending?.kind === "plan" && name === "Plan checks"); return `<li class="journey-stage ${observed ? "observed" : ""} ${waiting ? "waiting" : ""}"><span class="stage-number">${waiting ? "!" : observed ? "✓" : existing ? "–" : "·"}</span><b>${esc(name)}</b><small>${waiting ? "Your review needed" : observed ? "Activity recorded" : existing ? "Existing statements" : "Waiting"}</small></li>`; }).join("");
  const lines = logs.map(activityEvent);
  const progress = milestoneProgress(job);
  const demo = !!job.demo_source && job.systems?.length === 1 && job.systems[0] === "D" && job.cases?.length === 1;
  const demoState = demo ? demoJourney(job) : null;
  const demoWidth = demo ? demoLineWidth(job, demoState) : 0;
  const demoStartWidth = oldJobId === job.id ? previousDemoWidth : 0;
  const selectedStage = demo ? (Number.isInteger(S.demoStageSelection) ? S.demoStageSelection : Math.max(0, demoState.reached)) : null;
  const demoSteps = demo ? JOURNEY_STAGES.map(([name], i) => {
    const [state, label] = demoState.states[i];
    const measure = demoStageProgress(job, demoState, i);
    const loading = state === "active" && job.status === "running" && !pending;
    return `<li class="demo-step ${esc(state)}"><button type="button" data-demo-stage="${i}" aria-pressed="${selectedStage === i}" ${i === demoState.reached && state === "active" ? 'aria-current="step"' : ""}><span class="demo-step-dot">${state === "done" ? "✓" : state === "attention" ? "!" : state === "used" ? "–" : i + 1}</span><b>${esc(name)}</b><small>${esc(label)}</small><small class="demo-step-measure">${loading ? '<span class="demo-stage-spinner" role="img" aria-label="Working"></span>' : ""}${measure ? `${measure.percent}% · ${esc(measure.label)}` : state === "active" ? "Working · progress unavailable" : ""}</small></button></li>`;
  }).join("") : "";
  el.dataset.jobId = job.id;
  el.innerHTML = `<label class="field progress-picker">Screening<select id="progress-job">${options}</select></label>
    <section class="panel progress-panel stack"><header><div><h2>${pending ? "Waiting for your review" : job.status === "running" ? "Screening in progress" : job.status === "done" ? "Screening complete" : "Screening " + esc(job.status)}</h2><p class="muted small">${job.mode === "live" ? "AI screening" : "Offline rule-based screening (no AI)"} · ${esc((job.cases || []).join(", "))}</p></div>${pending ? "" : `<span class="pill ${esc(job.status)}">${esc(job.status)}</span>`}</header>
      ${demo ? `<div class="meter-heading"><b>Screening progress</b></div>
      <div class="demo-journey"><div class="demo-line" aria-hidden="true" data-progress="${demoWidth}" style="--demo-vertical-fill:${demoStartWidth}%"><span class="demo-line-fill" style="width:${demoStartWidth}%"></span></div><ol class="demo-step-list">${demoSteps}</ol></div>
      ${demoStagePanel(job, demoState, selectedStage)}
      <p class="small muted">The line follows measured stage work and submitted selections. Unchecked items are not approved; percentages do not imply verification success.</p>` : progress ? `<div class="meter-heading"><b>Screening progress</b><strong>${progress.percent}%</strong></div>
      <div class="milestone-track" id="milestone-progress" role="progressbar" aria-label="Recorded screening milestone progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${progress.percent}"><div id="milestone-fill" class="milestone-fill ${job.status === "running" && !pending ? "moving" : ""}" style="width:${oldJobId === job.id ? oldPercent : 0}%"></div></div>
      <p class="small muted">${job.status === "done" ? "Processing finished. Review the report for supported, unresolved or flagged statements." : `${progress.completed} of ${progress.total} milestones recorded · the plan, findings and report update this percentage.`}</p>` : job.status === "running" && !pending ? '<div class="live-track" role="status" aria-label="Screening is running; completion percentage is unavailable"><div></div></div>' : ""}
      ${demo ? "" : `<ol class="journey-stages">${stages}</ol>`}
      <p class="small muted">${demo ? "Synthetic sample. " : "Highlighted steps reflect recorded activity. "}${job.mode === "dry-run" ? "This screening uses offline rules, not an AI model. The activity is paced; duration varies by case and review time." : "The agent is working on this run now."}</p>
      ${job.error ? `<div class="callout bad">${esc(job.error)}</div>` : ""}</section>
    ${reviewHtml(pending, demo)}
    ${demo ? `<details class="panel full-activity" id="demo-full-activity" ${S.demoLogOpen ? "open" : ""}><summary>All agent activity · ${lines.length} updates</summary><p class="small muted">Recorded statements, plans, tools, checks and outcomes from this run.</p>${lines.length ? `<ol class="agent-timeline">${lines.map(([title,detail]) => `<li><span class="activity-dot"></span><div><b>${esc(title)}</b><p>${esc(detail)}</p></div></li>`).join("")}</ol>` : '<p class="muted">Waiting for activity…</p>'}</details>` : `<section class="panel stack"><header><div><h2>Agent activity ${job.status === "running" && !pending ? '<span class="streaming-indicator">● Live</span>' : ""}</h2><p class="small muted">Recorded statements, plans, tools, checks and outcomes from this run.${job.mode === "dry-run" ? " Offline activity is deliberately paced so you can follow it; no AI model is used." : ""}</p></div><span class="small muted">${lines.length} updates</span></header>${lines.length ? `<ol class="agent-timeline">${lines.map(([title, detail]) => `<li><span class="activity-dot"></span><div><b>${esc(title)}</b><p>${esc(detail)}</p></div></li>`).join("")}</ol>` : '<p class="muted">Waiting for the agent to start…</p>'}</section>`}
    <div class="row">${job.status === "running" && !pending ? '<button type="button" class="danger" id="progress-stop">Stop screening</button>' : ""}
      ${(job.cases || []).map((cid) => { const r = (job.results || []).find((x) => x.case_id === cid && (!OFFICER() || officerUsable(x))); const src = r?.screening_id ? "screening:" + r.screening_id : "job:" + job.id; return `<a class="button-link" href="#case/${encodeURIComponent(cid)}">Open case</a>${r ? `<a class="button-link primary" href="#final/${encodeURIComponent(cid)}/${encodeURIComponent(src)}/${encodeURIComponent(r.system)}">View report →</a>` : ""}`; }).join("")}</div>`;
  const timeline = $(".agent-timeline", el);
  if (timeline) timeline.scrollTop = oldJobId !== job.id || atBottom ? timeline.scrollHeight : scrollPosition;
  if (demo) requestAnimationFrame(() => { const line = $(".demo-line", el); const fill = $(".demo-line-fill", el); if (line && fill) { line.style.setProperty("--demo-vertical-fill", demoWidth + "%"); fill.style.width = demoWidth + "%"; } });
  if (progress) requestAnimationFrame(() => { const fill = $("#milestone-fill", el); if (fill) fill.style.width = progress.percent + "%"; });
  $("#progress-job").onchange = (e) => { S.progressJob = e.target.value; renderJourneyProgress(); };
  $$("[data-demo-stage]", el).forEach((button) => button.onclick = () => { const i = Number(button.dataset.demoStage); S.demoStageSelection = i; renderJourneyProgress(); $(`[data-demo-stage="${i}"]`, el)?.focus(); });
  const follow = $("#follow-stage", el);
  if (follow) follow.onclick = () => { S.demoStageSelection = null; renderJourneyProgress(); };
  const detail = $("#demo-stage-activity", el); if (detail) detail.ontoggle = () => { S.demoActivityOpen = detail.open; };
  const full = $("#demo-full-activity", el); if (full) full.ontoggle = () => { S.demoLogOpen = full.open; };
  $$("[data-review-mark]", el).forEach((checkbox) => checkbox.onchange = () => { const id = checkbox.dataset.reviewMark; S.demoReviewMarks[id] = checkbox.checked; renderJourneyProgress(); $$("[data-review-mark]", el).find((c) => c.dataset.reviewMark === id)?.focus(); });
  const selectAll = $("#review-select-all", el);
  if (selectAll && pending) selectAll.onclick = () => { for (const c of pending.claims || []) if (!(pending.approved_ids || []).includes(c.claim_id)) S.demoReviewMarks[c.claim_id] = true; renderJourneyProgress(); $("#review-select-all", el)?.focus(); };
  const stop = $("#review-stop") || $("#progress-stop");
  if (stop) stop.onclick = async () => { stop.disabled = true; try { await post(`/runs/${encodeURIComponent(job.id)}/stop`, {}); toast("Stopping screening…"); } catch (e) { stop.disabled = false; toast(e.message, true); } };
  const next = $("#review-continue");
  if (next && pending) next.onclick = async () => { next.disabled = true; try {
    const ids = demo ? (pending.claims || []).filter((c) => !(pending.approved_ids || []).includes(c.claim_id) && S.demoReviewMarks[c.claim_id]).map((c) => c.claim_id) : null;
    const response = await post(`/runs/${encodeURIComponent(job.id)}/continue`, demo ? {review_id:pending.id, approved_ids:ids} : {review_id:pending.id});
    if (demo && response.not_approved) toast(`Continuing with selected items; ${response.not_approved} not approved`);
    else toast("Review confirmed");
  } catch (e) { next.disabled = false; toast(e.message, true); } };
  const reviewKey = demo && pending ? job.id + ":" + pending.id : null;
  if (reviewKey && S.demoReviewKey !== reviewKey) requestAnimationFrame(() => $(".review-request", el)?.scrollIntoView({behavior:"smooth", block:"nearest"}));
  S.demoReviewKey = reviewKey;
}


/* The entry screen keeps case setup separate from the case library. */
ROUTES.start = async () => {
  VIEW().innerHTML = `<div class="page-heading"><h1>Start a source-of-wealth check</h1><p>Check what a client has declared against supporting documents. Create a case or explore the sample cases.</p></div>
    <div class="start-options"><button type="button" class="start-option" id="start-upload"><span class="start-option-icon" aria-hidden="true">＋</span><span><b>Upload client documents</b><small>Add a declaration and supporting evidence</small></span><span aria-hidden="true">→</span></button><a class="start-option" href="#cases"><span class="start-option-icon" aria-hidden="true">▤</span><span><b>Open existing cases</b><small>Return to cases and reports</small></span><span aria-hidden="true">→</span></a></div>
    <section class="panel guided-demo"><header><div><h2>Try a guided sample</h2><p class="small muted">Fill the form with synthetic material, review it, then run extraction and screening from the beginning.</p></div></header><div class="row"><label class="field">Sample case<select id="demo-select"><option value="DEV_01">DEV_01 · Employment and property</option><option value="DEV_02">DEV_02</option><option value="DEV_03">DEV_03</option></select></label><button type="button" id="demo-load">Load sample materials</button></div><p class="small muted">Sample materials are reconstructed from synthetic text. A new editable case is created, with no benchmark score; results can differ from the original sample because documents are reprocessed and mock registries are used.</p></section>
    ${await newCasePanel(false)}`;
  bindNewCase();
  $("#start-upload").onclick = () => { $("#new-case").open = true; $("#new-case").scrollIntoView({behavior:"smooth", block:"start"}); };
  $("#demo-load").onclick = async () => {
    const button = $("#demo-load"); button.disabled = true;
    try {
      const current = $("#nc-form");
      if ((current.client.value.trim() || current.decl.value.trim() || S.newCase.files.length) && !confirm("Replace the unsaved case details and materials with this sample?")) return;
      const id = $("#demo-select").value;
      const {packet} = await getCase(id);
      const synthetic = packet.documents.map((d, i) => new File([d.raw_text || ""], `${id}_${i + 1}_${String(d.evidence_id).replace(/[^A-Za-z0-9_-]/g, "_")}.txt`, {type:"text/plain"}));
      const files = await readFiles(synthetic);
      files.forEach((f, i) => { f.doc_type = packet.documents[i].doc_type; });
      S.newCase = {files, demoSource:id};
      const form = $("#nc-form");
      form.client.value = packet.client_name_masked;
      form.ref.value = `Synthetic guided demo · ${id}`;
      form.decl.value = packet.declaration_narrative;
      form.model.value = "offline"; form.model.disabled = true; form.model.onchange();
      $("#demo-setup-note").hidden = false;
      $("#nc-go").textContent = "Create case and start demo";
      renderNewFiles(); $("#new-case").open = true;
      $("#new-case").scrollIntoView({behavior:"smooth", block:"start"});
    } catch (e) { toast("Could not load sample materials: " + e.message, true); }
    finally { button.disabled = false; }
  };
};

/* ------------------------------------------------------------------ Cases */
ROUTES.cases = async () => {
  const all = await getCases();
  const officer = OFFICER();
  const pool = officer ? all.filter((c) => !isTwinCase(c.case_id)) : all;
  const q = S.caseQuery.trim().toLowerCase();
  const cases = q ? pool.filter((c) => [c.case_id, c.client_id, c.client_name, c.narrative, scenario(c.scenario)].join(" ").toLowerCase().includes(q)) : pool;
  VIEW().innerHTML = `
    <div class="page-heading">
      <h1>Cases</h1>
      <p>${officer ? `Clients awaiting source-of-wealth review. Open a case to read the declaration and documents, then go to its screening report.`
        : `Each case is a Hong Kong client's source-of-wealth declaration plus the documents they supplied.
      The agent splits the declaration into atomic claims and checks each one against the documents and the mock company and land registries.`}</p>
    </div>
    <div class="row"><a class="button-link primary" href="#start">+ Create a case</a></div>
    <div class="case-filter" id="sample-cases"><input type="search" id="case-q" placeholder="Search by client, case id or what they declared…" value="${esc(S.caseQuery)}">
      <span class="muted small">${cases.length} of ${pool.length} case${pool.length === 1 ? "" : "s"}${officer && pool.length < all.length ? " · benchmark twins hidden" : ""}</span></div>
    ${cases.some((c) => c.officer) ? `<h2 class="list-heading">Your cases</h2><div class="grid3">${cases.filter((c) => c.officer).map(officerCaseCard).join("")}</div>
      <h2 class="list-heading">Sample cases <span class="muted small">synthetic, from the project data set</span></h2>` : ""}
    <div class="grid3">${cases.filter((c) => !c.officer).map((c) => `
      <a class="panel card" href="#case/${esc(c.case_id)}">
        <span class="case-id">${esc(c.case_id)} · ${esc(c.client_id)}</span>
        <h2>${esc(scenario(c.scenario))}</h2>
        <p class="narr">${esc(c.narrative)}</p>
        <div class="meta"><span>Client <b>${esc(c.client_name)}</b></span><span>${c.documents} documents</span><span>${c.claims} claims</span></div>
      </a>`).join("") || `<p class="muted">No case matches "${esc(S.caseQuery)}".</p>`}
    </div>`;
  const input = $("#case-q");
  input.oninput = () => {
    S.caseQuery = input.value;
    const pos = input.selectionStart;
    ROUTES.cases().then(() => { const i = $("#case-q"); i.focus(); i.setSelectionRange(pos, pos); });
  };
};

function highlightDoc(doc) {
  const text = doc.raw_text || "";
  const ranges = [];
  for (const s of doc.spans || []) {
    let a = s.start_char, b = s.end_char;
    if (text.slice(a, b) !== s.text) { a = text.indexOf(s.text); b = a + s.text.length; }
    if (a >= 0 && s.text) ranges.push({ a, b, s });
  }
  ranges.sort((x, y) => x.a - y.a);
  let html = "", pos = 0;
  for (const r of ranges) {
    if (r.a < pos) continue;
    html += esc(text.slice(pos, r.a));
    html += `<mark class="span" id="span-${esc(r.s.span_id)}" title="${esc(r.s.span_id)}${r.s.section_label ? " · " + esc(r.s.section_label) : ""}">${esc(text.slice(r.a, r.b))}<sup>${esc(r.s.span_id.split("_").pop())}</sup></mark>`;
    pos = r.b;
  }
  return html + esc(text.slice(pos));
}

function fieldsKv(obj) {
  const entries = Object.entries(obj || {});
  if (!entries.length) return "";
  return `<dl class="kv">${entries.map(([k, v]) => `<dt>${esc(k.replace(/_/g, " "))}</dt><dd>${esc(typeof v === "number" && v > 999 ? v.toLocaleString("en-US") : Array.isArray(v) ? v.join(", ") : v)}</dd>`).join("")}</dl>`;
}

ROUTES.case = async (id, focusSpan) => {
  const data = await getCase(id);
  if (data.officer) return officerCase(id, data, focusSpan);
  const { packet, gold } = data;
  const officer = OFFICER();
  const g = S.showGold && !officer;
  VIEW().innerHTML = `
    <div class="crumbs"><a href="#cases">Cases</a> › ${esc(id)}</div>
    <div class="page-heading row">
      <div><h1>${esc(packet.client_name_masked)}</h1>
      <p>${esc(scenario(packet.scenario_tag))}</p></div>
      <span class="spacer"></span>
      <a class="button-link" href="#graph/${esc(id)}">Knowledge graph</a>
      <a class="button-link" href="#ask/${esc(id)}">Ask about this case</a>
      ${officer ? `<a class="button-link" href="#final/${esc(id)}">Existing report →</a>`
        : `<a class="button-link primary" href="#verify/${esc(id)}">Verify this case →</a>`}
    </div>
    <div class="meta"><span>Case <b>${esc(id)}</b></span><span>Client ID <b>${esc(packet.client_id)}</b></span>${officer ? "" : `<span>Split <b>${esc(packet.split)}</b></span>`}<span>${packet.documents.length} documents</span></div>
    <section class="panel"><header><h2>Client declaration</h2><span class="muted small">What the client says about where their wealth came from</span></header>
      <p>${esc(packet.declaration_narrative)}</p></section>
    <section class="panel">
      <header><div><h2>Claims to verify</h2><p class="muted small">Atomic claims extracted from the declaration.</p></div>
        ${officer ? "" : `<button type="button" id="gold-toggle" class="small">${g ? "Hide" : "Show"} answer key</button>`}</header>
      <div class="table-wrap"><table>
        <thead><tr><th>Claim</th><th>Type</th><th>Asserted event</th><th>Period</th><th class="num">Amount</th>${g ? "<th>Expected verdict</th>" : ""}</tr></thead>
        <tbody>${gold.gold_claims.map((gc) => `<tr>
          <td class="mono small">${esc(gc.claim_id)}</td>
          <td><span class="tag">${esc(SOURCE_TYPE[gc.gold_claim.source_type] || gc.gold_claim.source_type)}</span></td>
          <td>${esc(gc.gold_claim.asserted_event)}${g && (gc.adjudication_notes || gc.required_missing_evidence) ? `<div class="muted small" style="margin-top:4px">${esc(gc.required_missing_evidence ? "Missing: " + gc.required_missing_evidence : gc.adjudication_notes)}</div>` : ""}</td>
          <td class="small">${esc(gc.gold_claim.time_period)}</td>
          <td class="num small">${esc(hkd(gc.gold_claim.amount))}</td>
          ${g ? `<td>${verdict(gc.gold_status)}<div class="small mono muted">${gc.supporting_or_conflicting_span_ids.map((s) => `<a href="#case/${esc(id)}/${esc(s)}">${esc(s)}</a>`).join(" ")}</div></td>` : ""}
        </tr>`).join("")}</tbody></table></div>
      ${g ? `<p class="muted small" style="margin-top:10px">${esc(gold.case_notes)}</p>` : ""}
    </section>
    <section class="panel stack"><header><div><h2>Documents</h2><p class="muted small">Highlighted passages are the evidence spans an answer can cite.</p></div></header>
      ${packet.documents.map((d) => `
        <details class="doc" id="doc-${esc(d.evidence_id)}">
          <summary><span>${esc(d.title)}</span><span class="tag">${esc(d.doc_type.replace(/_/g, " "))}</span>
            <span class="muted small mono">${esc(d.evidence_id)}</span><span class="spacer"></span><span class="muted small">${esc(d.issue_date || "")}</span></summary>
          <div class="doc-body">
            <pre class="doctext">${highlightDoc(d)}</pre>
            ${Object.keys(d.structured_fields || {}).length ? `<details><summary class="small">Structured fields</summary>${fieldsKv(d.structured_fields)}</details>` : ""}
          </div>
        </details>`).join("")}
    </section>
    ${officer ? `<section class="panel stack"><header><div><h2>Start a new sample screening</h2><p class="small muted">This is a synthetic sample. Its supplied statements will be reviewed before the agent plans or checks evidence.</p></div></header>${await screeningPanel(id, false)}</section>` : ""}`;
  if (officer) bindScreening(id);
  if ($("#gold-toggle")) $("#gold-toggle").onclick = () => { S.showGold = !S.showGold; ROUTES.case(id); };
  if (focusSpan) {
    const m = document.getElementById("span-" + focusSpan);
    if (m) {
      m.closest("details").open = true;
      requestAnimationFrame(() => { m.scrollIntoView({ block: "center" }); m.classList.add("flash"); });
    }
  }
};

/* ------------------------------------------------------------------ Officer workspace: upload a client file, review claims, screen */
const DOC_TYPES = {
  payslip: "Payslip", tax_assessment: "Tax assessment (IRD)", bank_statement: "Bank statement",
  employment_contract: "Employment contract / letter", property_assignment: "Property assignment",
  provisional_asp: "Provisional sale agreement", mortgage_statement: "Mortgage statement",
  share_purchase_agreement: "Share purchase agreement", brokerage_statement: "Brokerage statement",
  other_document: "Other document", narrative_declaration: "Client declaration (not evidence)",
};
const fmtBytes = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB");
const invalidateCase = (cid) => { S.cases = null; if (cid) delete S.caseData[cid]; S.screeningList = null; S.saved = {}; S.reports = {}; };

function readFiles(fileList) {
  return Promise.all([...fileList].map((f) => new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res({ name: f.name, size: f.size, data_b64: String(r.result).split(",")[1] || "" });
    r.onerror = () => rej(new Error("Could not read " + f.name));
    r.readAsDataURL(f);
  })));
}

/* A drop zone; onFiles(list of {name,size,data_b64}) is called with what was dropped or picked. */
function dropzoneHtml(id, hint) {
  return `<div class="dropzone" id="${id}" tabindex="0" role="button" aria-label="Add documents">
    <input type="file" id="${id}-input" multiple accept=".pdf,.txt,.md,application/pdf,text/plain" hidden>
    <b>Drop PDF files here</b> or <span class="link">browse</span><div class="small muted">${esc(hint)}</div></div>`;
}
function bindDropzone(id, onFiles) {
  const dz = $("#" + id), input = $("#" + id + "-input");
  if (!dz) return;
  const take = async (files) => {
    const ok = [...files].filter((f) => /\.(pdf|txt|md)$/i.test(f.name));
    if (ok.length < files.length) toast("Only PDF, .txt and .md files are accepted; others were skipped.", true);
    if (ok.length) onFiles(await readFiles(ok));
  };
  dz.onclick = () => input.click();
  dz.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } };
  input.onchange = () => { take(input.files); input.value = ""; };
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("over"); };
  dz.ondragleave = () => dz.classList.remove("over");
  dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("over"); take(e.dataTransfer.files); };
}

async function modelChoices() {
  const st = await getStatus();
  const ready = Object.values(st.models || {}).filter((m) => m.ready);
  return [...ready.map((m) => [m.key, `AI · ${m.model_id}`]), ["offline", "Offline rules (no AI)"]];
}

async function newCasePanel(open) {
  S.newCase = S.newCase || { files: [] };
  const opts = await modelChoices();
  return `<details class="panel new-case" id="new-case" ${open || S.newCase.files.length ? "open" : ""}>
    <summary><h2>New client case</h2><span class="muted small">Add client details, a declaration and supporting documents</span></summary>
    <form id="nc-form" class="stack" style="margin-top:14px">
      <div class="callout info small" id="demo-setup-note" hidden>Guided sample: edit the details or materials before starting. The demo runs offline extraction and screening without AI and asks for your review before checking evidence.</div>
      <h3>1 · Client details</h3>
      <div class="grid2">
        <label class="field">Client name<input name="client" required placeholder="e.g. Chan Tai Man" autocomplete="off"></label>
        <label class="field">Reference <span class="muted small">(optional)</span><input name="ref" placeholder="e.g. Private banking onboarding · RM Lee" autocomplete="off"></label>
      </div>
      <h3>2 · Client declaration</h3>
      <label class="field">Client's source-of-wealth declaration
        <textarea name="decl" rows="4" placeholder="Paste what the client declared about where their wealth came from, or upload the signed declaration as a PDF below."></textarea>
        <span class="help">The declaration is what gets checked. It is never used as evidence.</span></label>
      <h3>3 · Supporting documents</h3>
      ${dropzoneHtml("nc-drop", "Payslips, IRD tax notices, bank statements, sale and purchase agreements, the signed declaration… Text PDFs only (scans need OCR first). Max 20 MB per file.")}
      <ul class="file-list" id="nc-files"></ul>
      <div class="row">
        <details class="setup-advanced"><summary>Advanced: choose how to find statements</summary><label class="field">Find statements with<select name="model">${opts.map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("")}</select></label></details>
        <span class="spacer"></span>
        <button type="submit" class="primary big" id="nc-go">Create case and review</button>
      </div>
      <p class="small muted" id="nc-model-info">Statements will be found using: <b>${esc(opts[0]?.[1] || "Offline rules (no AI)")}</b>. Files stay on this computer. If an AI model is selected, the declaration is sent to that model; AI screening later sends document passages to it. Offline rules use no AI.</p>
    </form></details>`;
}

function renderNewFiles() {
  const el = $("#nc-files");
  if (!el) return;
  el.innerHTML = S.newCase.files.map((f, i) => `<li><span class="file-icon" aria-hidden="true">${/\.pdf$/i.test(f.name) ? "PDF" : "TXT"}</span>
    <span class="file-name">${esc(f.name)}</span><span class="muted small">${fmtBytes(f.size)}</span>
    <button type="button" class="small" data-rm="${i}" aria-label="Remove ${esc(f.name)}">Remove</button></li>`).join("");
  $$("[data-rm]", el).forEach((b) => b.onclick = () => { S.newCase.files.splice(+b.dataset.rm, 1); renderNewFiles(); });
}

function bindNewCase() {
  const form = $("#nc-form");
  if (!form) return;
  form.model.onchange = () => { $("#nc-model-info").textContent = `Statements will be found using: ${form.model.selectedOptions[0]?.textContent || form.model.value}. Files stay on this computer. If an AI model is selected, the declaration is sent to that model; AI screening later sends document passages to it. Offline rules use no AI.`; };
  renderNewFiles();
  bindDropzone("nc-drop", (files) => {
    for (const f of files) S.newCase.files = S.newCase.files.filter((x) => x.name !== f.name).concat([f]);
    renderNewFiles();
  });
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (!form.decl.value.trim() && !S.newCase.files.length) { toast("Add the declaration or at least one document.", true); return; }
    const btn = $("#nc-go");
    btn.disabled = true;
    btn.textContent = form.model.value === "offline" ? "Reading documents…" : "Reading documents and finding claims…";
    let created = null;
    try {
      const guided = !!S.newCase.demoSource;
      const r = await post("/officer/cases", { client_name: form.client.value, reference: form.ref.value, declaration: form.decl.value,
        uploads: S.newCase.files.map(({ name, data_b64, doc_type }) => ({ name, data_b64, doc_type })), extract_model: form.model.value, defer_extract: guided, demo_source:S.newCase.demoSource || "" });
      created = r.case_id;
      if (guided) {
        const job = await post("/runs", {cases:[r.case_id], systems:["D"], mode:"dry-run", model:"deepseek-chat", review:true, extract_first:true});
        S.jobs[job.id] = {...job, log:[], results:[]}; S.jobOrder.unshift(job.id); S.activeJob = job.id; S.progressJob = job.id; S.selectedCase = r.case_id;
        S.afterJob = {id:job.id, fn:() => invalidateCase(r.case_id)};
        S.newCase = {files:[]}; invalidateCase();
        if (r.warnings?.length) toast(r.warnings.join(" · "), true);
        startPolling(job.id); location.hash = "progress"; return;
      }
      S.newCase = { files: [] };
      invalidateCase();
      S.officerNotice = { cid: r.case_id, warnings: r.warnings || [], note: r.note, claims: r.claims };
      location.hash = "case/" + r.case_id;
    } catch (err) {
      if (created) { S.newCase = {files:[]}; invalidateCase(); toast("Case created, but the demo could not start: " + err.message, true); location.hash = "case/" + created; return; }
      toast(err.message, true);
      btn.disabled = false; btn.textContent = "Create case and review";
    }
  };
}

function screeningSummary(s) {
  if (!s) return `<span class="pill notready">Not screened</span>`;
  const c = s.counts || {};
  return `<span class="small">${c.potential_red_flag ? `<span class="v potential_red_flag">${c.potential_red_flag} red flag</span> ` : ""}${c.unresolved ? `<span class="v unresolved">${c.unresolved} unresolved</span> ` : ""}${!c.potential_red_flag && !c.unresolved ? '<span class="v supported">all supported</span>' : ""}</span>`;
}

function officerCaseCard(c) {
  return `<a class="panel card officer-card" href="#case/${esc(c.case_id)}">
    <span class="case-id">${esc(c.case_id)} · created ${esc(c.created || "")}${c.demo_source ? ` · synthetic demo ${esc(c.demo_source)}` : ""}</span>
    <h2>${esc(c.client_full_name || c.client_name)}</h2>
    ${c.reference ? `<p class="small muted">${esc(c.reference)}</p>` : ""}
    <div class="row">${screeningSummary(c.last_screening)}</div>
    <div class="meta"><span>${c.documents} documents</span><span>${c.claims} claims</span><span>${c.screenings} screening${c.screenings === 1 ? "" : "s"}</span></div></a>`;
}

const CLAIM_TYPES = SOURCE_TYPE;
function claimRowHtml(c, i) {
  const ents = (c.persons_entities || []).slice(1).join("; ");
  return `<tr data-row="${i}">
    <td><select name="source_type">${Object.entries(CLAIM_TYPES).map(([k, l]) => `<option value="${k}" ${k === c.source_type ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></td>
    <td><textarea name="asserted_event" rows="2" placeholder="What the client asserts">${esc(c.asserted_event || "")}</textarea>
      <input name="entities" value="${esc(ents)}" placeholder="Organisations / people named (separate with ;)" class="small"></td>
    <td><input name="time_period" value="${esc(c.time_period || "")}" placeholder="2024-04 to 2025-03" size="14"></td>
    <td class="num"><input name="amount" value="${c.amount ?? ""}" inputmode="decimal" placeholder="—" size="12"></td>
    <td><button type="button" class="small" data-del="${i}" aria-label="Delete claim">Delete</button></td></tr>`;
}

async function officerCase(id, data, focusSpan) {
  const { packet, gold, officer: meta } = data;
  const claims = gold.gold_claims.map((g) => g.gold_claim);
  const screenings = meta.screenings || [];
  const last = screenings[screenings.length - 1];
  const notice = S.officerNotice && S.officerNotice.cid === id ? S.officerNotice : null;
  S.officerNotice = null;
  const opts = await modelChoices();
  const step = !packet.documents.length ? 1 : !claims.length ? 2 : !last ? 3 : 4;
  const steps = [["Documents", packet.documents.length + " uploaded"], ["Claims", claims.length + " to verify"],
    ["Screen", last ? screenings.length + " run" + (screenings.length > 1 ? "s" : "") : "not yet"], ["Report", last ? "ready" : "—"]];
  VIEW().innerHTML = `
    <div class="crumbs"><a href="#cases">Cases</a> › ${esc(id)}</div>
    ${meta.demo_source ? `<div class="callout info">Synthetic guided demo based on ${esc(meta.demo_source)}. Documents were reprocessed from sample text and results are for demonstration.</div>` : ""}
    <div class="page-heading row">
      <div><h1>${esc(meta.client_name || packet.client_name_masked)}</h1>
        <p>${esc(meta.reference || "Uploaded client file")} · created ${esc(meta.created || "")}</p></div>
      <span class="spacer"></span>
      <a class="button-link" href="#graph/${esc(id)}">Knowledge graph</a>
      <a class="button-link" href="#ask/${esc(id)}">Ask about this case</a>
      ${last ? `<a class="button-link primary" href="#final/${esc(id)}/screening:${esc(last.screening_id)}/D">Screening report →</a>` : ""}
    </div>
    <section class="panel case-checklist"><header><div><h2>Review this case</h2><p class="muted small">Check the information below, then start screening.</p></div></header>
      <div class="checklist-row"><div><b>Client declaration</b><small>${packet.declaration_narrative ? "Added" : "Not added"}</small></div><button type="button" data-review="sec-decl">View or edit</button></div>
      <div class="checklist-row"><div><b>Supporting documents</b><small>${packet.documents.length} uploaded</small></div><button type="button" data-review="sec-docs">Review documents</button></div>
      <div class="checklist-row"><div><b>Statements to check</b><small>${claims.length} found</small></div><button type="button" data-review="sec-claims">Review statements</button></div>
      <div class="checklist-row"><div><b>Screening</b><small>${last ? "Report available" : "Not started"}</small></div>${last ? `<a class="button-link primary" href="#final/${encodeURIComponent(id)}/screening:${encodeURIComponent(last.screening_id)}/D">View report</a>` : '<button type="button" class="primary" data-review="sec-screen">Start screening</button>'}</div>
    </section>
    ${notice ? `<div class="callout ${notice.warnings.length || notice.note ? "warn" : "good"}"><b>Case created.</b> ${notice.claims} claim${notice.claims === 1 ? "" : "s"} found in the declaration. Review them below, then run the screening.
      ${notice.note ? `<div class="small">${esc(notice.note)}</div>` : ""}${notice.warnings.length ? `<ul class="small">${notice.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}</div>` : ""}
    <div class="callout info small">Registry checks use the project's <b>mock</b> Hong Kong company and land registries. "Not in the registry" means not found in that mock data: confirm with the real Companies Registry and Land Registry before relying on it.</div>

    <details class="case-detail" id="detail-decl"><summary>Client declaration</summary><section class="panel stack" id="sec-decl"><header><div><h2>Client declaration</h2><p class="muted small">What the client says about where their wealth came from. Claims are extracted from this text.</p></div>
        ${meta.declaration_file ? `<a class="small" href="/api/officer/files/${esc(id)}/DECLARATION" target="_blank" rel="noopener">Original: ${esc(meta.declaration_file.name)}</a>` : ""}</header>
      <form id="decl-form" class="stack"><div class="grid2">
          <label class="field">Client name<input name="client" value="${esc(meta.client_name || "")}"></label>
          <label class="field">Reference<input name="ref" value="${esc(meta.reference || "")}"></label></div>
        <textarea name="decl" rows="5" placeholder="Paste the client's declaration">${esc(packet.declaration_narrative)}</textarea>
        <div class="row"><button type="submit">Save details</button><span class="muted small" id="decl-msg"></span></div></form></section>

    </details><details class="case-detail" id="detail-claims"><summary>Statements to check · ${claims.length}</summary><section class="panel stack" id="sec-claims"><header><div><h2>Statements to check</h2><p class="muted small">Review what the client said before screening. You can change or add statements below.</p></div></header>
      <div class="statement-cards">${claims.length ? claims.map((c) => `<article class="statement-card"><b>${esc(SOURCE_TYPE[c.source_type] || c.source_type || "Statement")}</b><p>${esc(c.asserted_event || "No description")}</p><div class="small muted">${esc(c.time_period || "Period not stated")}${c.amount != null ? " · " + esc(hkd(c.amount)) : ""}</div></article>`).join("") : '<p class="muted small">No statements found yet. Add one below or extract them from the declaration.</p>'}</div>
      <details class="statement-editor"><summary>Edit or add statements</summary><header class="row">
        <div class="row"><select id="ex-model" aria-label="Extract with">${opts.map(([k, l]) => `<option value="${esc(k)}">${esc(l)}</option>`).join("")}</select>
          <button type="button" id="ex-go">Re-extract from declaration</button></div></header>
      <div class="table-wrap"><table class="claim-edit"><thead><tr><th>Type</th><th>Claim</th><th>Period</th><th class="num">Amount (HKD)</th><th></th></tr></thead>
        <tbody id="claim-rows">${claims.map(claimRowHtml).join("")}</tbody></table></div>
      ${claims.length ? "" : `<p class="muted small" id="no-claims">No claims yet. Extract them from the declaration or add them by hand.</p>`}
      <div class="row"><button type="button" id="cl-add">+ Add claim</button><span class="spacer"></span>
        <span class="muted small" id="cl-msg"></span><button type="button" class="primary" id="cl-save">Save statements</button></div></details></section>

    </details><details class="case-detail" id="detail-docs"><summary>Supporting documents · ${packet.documents.length}</summary><section class="panel stack" id="sec-docs"><header><div><h2>Documents</h2><p class="muted small">Each highlighted line is a passage the agent can cite. Check the detected type; change it if it is wrong.</p></div></header>
      ${dropzoneHtml("doc-drop", "Add more documents to this case")}
      ${packet.documents.map((d) => { const f = (meta.files || {})[d.evidence_id];
        return `<details class="doc" id="doc-${esc(d.evidence_id)}">
          <summary><span>${esc(d.title)}</span><span class="muted small mono">${esc(d.evidence_id)}</span><span class="spacer"></span>
            <span class="muted small">${esc(d.issue_date || "")} · ${d.spans.length} passages</span></summary>
          <div class="doc-body stack">
            <div class="row small"><label class="field" style="min-width:240px">Document type<select data-doctype="${esc(d.evidence_id)}">${Object.entries(DOC_TYPES).map(([k, l]) =>
              `<option value="${k}" ${k === d.doc_type ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
              <span class="spacer"></span>
              ${f ? `<a class="button-link small" href="/api/officer/files/${esc(id)}/${esc(d.evidence_id)}" target="_blank" rel="noopener">Open original (${esc(f.name)})</a>` : ""}
              <button type="button" class="small danger" data-rmdoc="${esc(d.evidence_id)}">Remove</button></div>
            <pre class="doctext">${highlightDoc(d)}</pre>
            ${Object.keys(d.structured_fields || {}).length ? `<details><summary class="small">Amounts read from the document</summary>${fieldsKv(d.structured_fields)}</details>` : ""}
          </div></details>`; }).join("") || `<p class="muted">No documents yet.</p>`}
    </section>

    </details><details class="case-detail" id="detail-public"><summary>Public records · ${(meta.public_records || []).length}</summary><section class="panel stack" id="sec-public"><header><div><h2>Public profile</h2>
        <p class="muted small">Court, enforcement and news records about the client and linked parties. These feed the knowledge graph and the screening report.</p></div></header>
      ${(meta.public_records || []).length ? `<ul class="file-list" id="pub-list">${meta.public_records.map((r) => `
        <li><div class="file-name"><b>${esc((r.kind || "").replace(/_/g, " "))}</b> · ${esc(r.title)}
          <span class="muted small" style="display:block">${esc(r.source || "")}${r.date ? " · " + esc(r.date) : ""} · severity ${esc(r.severity || "?")}${r.disposition ? " · " + esc(r.disposition) : ""}</span></div>
          <button type="button" class="small danger" data-rmpub="${esc(r.record_id)}">Remove</button></li>`).join("")}</ul>` : `<p class="muted small">No public records yet. Add the court cases, enforcement actions and news coverage you have found.</p>`}
      <details class="doc"><summary class="small">+ Add a public record</summary>
        <form id="pub-form" class="stack" style="margin-top:10px">
          <div class="grid3">
            <label class="field">Kind<select name="kind">${["court_case", "bankruptcy", "enforcement_action", "news_article"].map((k) => `<option value="${k}">${esc(k.replace(/_/g, " "))}</option>`).join("")}</select></label>
            <label class="field">Severity<select name="severity">${["high", "medium", "low"].map((s) => `<option value="${s}" ${s === "medium" ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>
            <label class="field">Date<input name="date" placeholder="YYYY-MM-DD"></label></div>
          <label class="field">Title<input name="title" placeholder="e.g. High Court Action HCMP 1234/2024"></label>
          <div class="grid2">
            <label class="field">Source <span class="muted small">(court, regulator, newspaper)</span><input name="source" placeholder="e.g. High Court of the HKSAR"></label>
            <label class="field">Disposition <span class="muted small">(optional)</span><input name="disposition" placeholder="e.g. Pending trial"></label></div>
          <label class="field">Summary<textarea name="summary" rows="2" placeholder="One or two lines about the record"></textarea></label>
          <div class="row"><button type="submit" class="primary">Add record</button><span class="muted small" id="pub-msg"></span></div>
        </form></details>
    </section>

    </details><details class="case-detail" id="detail-screen"><summary>Screening and history</summary><section class="panel stack" id="sec-screen"><header><div><h2>Start screening</h2>
        <p class="muted small">The agent plans, then checks each claim step by step: it searches the documents, reads the knowledge graph and registries, runs the arithmetic, and every verdict must cite what it found.</p></div></header>
      ${claims.length ? await screeningPanel(id, !!last) : `<p class="muted">Add at least one claim to screen this case.</p>`}
      ${screenings.length ? `<h3>Screening history</h3><div class="table-wrap"><table><thead><tr><th>When</th><th>How</th><th>Result</th><th></th></tr></thead><tbody>
        ${[...screenings].reverse().map((s) => `<tr><td class="small">${esc(s.saved)}</td><td class="small">${s.source === "scripted_agent" ? "Offline rule-based (no AI)" : "AI · " + esc(s.model)}</td>
          <td>${screeningSummary(s)}</td><td><a href="#final/${esc(id)}/screening:${esc(s.screening_id)}/D">Report →</a></td></tr>`).join("")}</tbody></table></div>` : ""}
    </section>
    </details><div class="row"><span class="spacer"></span><button type="button" class="danger small" id="case-delete">Delete this case</button></div>`;

  $$("[data-review]").forEach((button) => button.onclick = () => {
    const section = document.getElementById(button.dataset.review);
    const details = section.closest("details.case-detail");
    if (details) details.open = true;
    section.scrollIntoView({behavior:"smooth", block:"start"});
  });
  // declaration + details
  $("#decl-form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      await post(`/officer/cases/${id}/details`, { client_name: f.client.value, reference: f.ref.value, declaration: f.decl.value });
      invalidateCase(id); toast("Saved. Re-extract the claims if the declaration changed.");
      route();
    } catch (err) { toast(err.message, true); }
  };
  // claims
  const rowsEl = $("#claim-rows");
  const collect = () => $$("tr[data-row]", rowsEl).map((tr) => ({
    source_type: $("[name=source_type]", tr).value, asserted_event: $("[name=asserted_event]", tr).value,
    persons_entities: $("[name=entities]", tr).value.split(";").map((x) => x.trim()).filter(Boolean),
    time_period: $("[name=time_period]", tr).value, amount: $("[name=amount]", tr).value.replace(/[, ]/g, "") || null, currency: "HKD",
  }));
  const dirty = () => { $("#cl-msg").textContent = "Unsaved changes"; };
  const bindRows = () => {
    $$("[data-del]", rowsEl).forEach((b) => b.onclick = () => { b.closest("tr").remove(); dirty(); });
    $$("input,textarea,select", rowsEl).forEach((el) => el.oninput = dirty);
  };
  bindRows();
  $("#cl-add").onclick = () => {
    rowsEl.insertAdjacentHTML("beforeend", claimRowHtml({ source_type: "employment", persons_entities: [] }, Date.now()));
    if ($("#no-claims")) $("#no-claims").remove();
    bindRows(); dirty();
    $("tr:last-child textarea", rowsEl).focus();
  };
  $("#cl-save").onclick = async () => {
    try {
      const r = await post(`/officer/cases/${id}/claims`, { claims: collect() });
      invalidateCase(id); toast(`Saved ${r.claims} claim${r.claims === 1 ? "" : "s"}`); route();
    } catch (err) { toast(err.message, true); }
  };
  $("#ex-go").onclick = async () => {
    if (claims.length && !confirm("Replace the current claims with a fresh extraction from the declaration?")) return;
    const b = $("#ex-go"); b.disabled = true; b.textContent = "Extracting…";
    try {
      const r = await post(`/officer/cases/${id}/extract`, { model: $("#ex-model").value });
      invalidateCase(id); toast(`${r.claims} claim${r.claims === 1 ? "" : "s"} found` + (r.note ? " — " + r.note : ""), !!r.note); route();
    } catch (err) { toast(err.message, true); b.disabled = false; b.textContent = "Re-extract from declaration"; }
  };
  // documents
  bindDropzone("doc-drop", async (files) => {
    toast(`Reading ${files.length} file${files.length > 1 ? "s" : ""}…`);
    try {
      const r = await post(`/officer/cases/${id}/documents`, { uploads: files.map(({ name, data_b64 }) => ({ name, data_b64 })) });
      invalidateCase(id);
      (r.warnings || []).forEach((w) => toast(w, true));
      route();
    } catch (err) { toast(err.message, true); }
  });
  $$("[data-doctype]").forEach((sel) => sel.onchange = async () => {
    if (sel.value === "narrative_declaration" && !confirm("Use this file as the client's declaration? It will be removed from the evidence and its text will replace the declaration.")) { route(); return; }
    try { await post(`/officer/cases/${id}/doctype`, { evidence_id: sel.dataset.doctype, doc_type: sel.value }); invalidateCase(id); toast("Document type updated"); route(); }
    catch (err) { toast(err.message, true); }
  });
  $$("[data-rmdoc]").forEach((b) => b.onclick = async () => {
    if (!confirm(`Remove ${b.dataset.rmdoc} from this case? The uploaded file is deleted too.`)) return;
    try { await post(`/officer/cases/${id}/documents/remove`, { evidence_id: b.dataset.rmdoc }); invalidateCase(id); route(); }
    catch (err) { toast(err.message, true); }
  });
  // public profile
  $("#pub-form").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target;
    try {
      await post(`/officer/cases/${id}/public`, { record: {
        kind: f.kind.value, severity: f.severity.value, date: f.date.value, title: f.title.value,
        source: f.source.value, summary: f.summary.value, disposition: f.disposition.value } });
      invalidateCase(id); toast("Public record added."); route();
    } catch (err) { toast(err.message, true); }
  };
  $$("[data-rmpub]").forEach((b) => b.onclick = async () => {
    if (!confirm(`Remove the public record "${b.dataset.rmpub}"?`)) return;
    try { await post(`/officer/cases/${id}/public/remove`, { record_id: b.dataset.rmpub }); invalidateCase(id); route(); }
    catch (err) { toast(err.message, true); }
  });
  $("#case-delete").onclick = async () => {
    if (!confirm(`Delete ${id} (${meta.client_name || ""}) with all its documents and screenings? This cannot be undone.`)) return;
    try { await post(`/officer/cases/${id}/delete`, {}); invalidateCase(id); toast("Case deleted"); location.hash = "cases"; }
    catch (err) { toast(err.message, true); }
  };
  if (claims.length) bindScreening(id);
  if (focusSpan) {
    const m = document.getElementById("span-" + focusSpan);
    if (m) { m.closest("details").open = true; const section = m.closest("details.case-detail"); if (section) section.open = true; requestAnimationFrame(() => { m.scrollIntoView({ block: "center" }); m.classList.add("flash"); }); }
  }
}

/* ------------------------------------------------------------------ Verify */
ROUTES.verify = async (preCase) => {
  const [cases, status] = await Promise.all([getCases(), getStatus(true)]);
  const models = status.models;
  const modelOpts = Object.values(models).map((m) => `<option value="${esc(m.key)}">${esc(m.key)} — ${esc(m.provider)}</option>`).join("");
  VIEW().innerHTML = `
    <div class="page-heading"><h1>Verify</h1>
      <p>Run the verification systems on one or more cases. Each claim gets a verdict, cited evidence and an arithmetic check, and is scored against the answer key.</p></div>
    <div class="split">
      <form class="panel stack" id="run-form">
        <fieldset><legend>Cases</legend>
          <p class="small muted">Test cases (TEST_*) are the frozen held-out set: run them with <code>scripts/run_eval.py</code>, not by accident here.</p>
          ${cases.map((c) => `<label class="check"><input type="checkbox" name="case" value="${esc(c.case_id)}" ${preCase ? (preCase === c.case_id ? "checked" : "") : (!c.case_id.startsWith("TEST_") ? "checked" : "")}>
            <span><b>${esc(c.case_id)}</b> · ${esc(c.client_name)}<small>${esc(scenario(c.scenario))}</small></span></label>`).join("")}
        </fieldset>
        <fieldset><legend>Systems</legend>
          ${["A", "B", "C", "D"].map((s) => `<label class="check"><input type="checkbox" name="sys" value="${s}" checked><span><b>${sysName(s)}</b><small>${esc(SYS_INFO[s])}</small></span></label>`).join("")}
          <details><summary class="small muted">Ablations</summary><div class="stack" style="gap:9px">
            ${["C_no_calc", "C_no_gate", "C_no_playbooks"].map((s) => `<label class="check"><input type="checkbox" name="sys" value="${s}"><span><b>${esc(s)}</b><small>${esc(SYS_INFO[s])}</small></span></label>`).join("")}
          </div></details>
        </fieldset>
        <fieldset><legend>Mode</legend>
          <div class="seg"><label><input type="radio" name="mode" value="dry-run" checked>Simulated</label><label><input type="radio" name="mode" value="live">Live AI model</label></div>
          <p class="muted small" id="mode-help"></p>
          <label class="field" id="model-field" hidden>Model<select name="model">${modelOpts}</select></label>
          <div id="model-status"></div>
        </fieldset>
        <button type="submit" class="primary big" id="start">Start verification</button>
      </form>
      <div class="stack" id="progress"></div>
    </div>`;

  const form = $("#run-form");
  const sync = () => {
    const live = form.mode.value === "live";
    $("#model-field").hidden = !live;
    $("#mode-help").innerHTML = live
      ? "Calls the selected AI model for real. Systems A–C make one model call per case; System D makes several per claim (about 3–6), so it is slower, especially on a local model."
      : "Offline and instant. <b>Not AI output.</b> A–C: a scripted simulation built from the answer key, with each system's typical mistakes injected. D: the real agent workflow driven by a fixed rule instead of a model (it never sees the answer key), to show the loop.";
    const m = models[form.model.value];
    $("#model-status").innerHTML = live && m ? `<div class="callout ${m.ready ? "good" : "warn"} small">
      <b>${esc(m.model_id)}</b>: ${esc(m.detail)}${m.ready ? "" : ` — <a href="#connection">set up the connection</a>`}</div>` : "";
  };
  form.addEventListener("change", sync);
  sync();
  form.onsubmit = async (e) => {
    e.preventDefault();
    const body = {
      cases: $$("input[name=case]:checked", form).map((i) => i.value),
      systems: $$("input[name=sys]:checked", form).map((i) => i.value),
      mode: form.mode.value, model: form.model.value,
    };
    if (body.mode === "live" && !models[body.model].ready && !confirm(`${body.model} does not look ready (${models[body.model].detail}). Start anyway?`)) return;
    try {
      const job = await post("/runs", body);
      S.jobs[job.id] = { ...job, log: [], results: [] };
      S.jobOrder.unshift(job.id);
      S.activeJob = job.id;
      startPolling(job.id);
      renderProgress();
    } catch (err) { toast(err.message, true); }
  };
  renderProgress();
};

function renderProgress() {
  const el = $("#progress");
  if (!el) return;
  const job = S.jobs[S.activeJob];
  if (!job) {
    el.innerHTML = `<section class="panel empty"><h2>No run yet</h2><p style="margin-top:6px">Pick cases and systems, then press <b>Start verification</b>.<br>
      Real DeepSeek results from earlier runs are already under <a href="#results">Results</a>.</p></section>`;
    return;
  }
  const pairs = [];
  for (const s of job.systems) for (const c of job.cases) pairs.push(`System ${s} · ${c}`);
  const done = new Set(job.results.map((r) => `System ${r.system} · ${r.case_id}`));
  el.innerHTML = `
    <section class="panel stack">
      <header><div class="row"><h2>${job.mode === "live" ? "Live run · " + esc(job.model) : "Simulated run"}</h2>
        <span class="pill ${esc(job.status)}">${esc(job.status)}</span></div>
        <div class="row">${job.status === "running" ? `<button type="button" class="danger small" id="stop">Stop</button>` : ""}
        ${job.results.length ? `<a class="button-link small primary" href="#results/job:${esc(job.id)}">View results →</a>` : ""}</div></header>
      <div class="stepper">${pairs.map((p) => `<span class="${done.has(p) ? "done" : job.current === p ? "now" : ""}">${esc(p.replace("System ", ""))}</span>`).join("")}</div>
      ${job.error ? `<div class="callout bad">${esc(job.error)}</div>` : ""}
      <pre class="feed" id="feed">${job.log.map((l) => (/ERROR|WARNING/.test(l) ? `<span class="err">${esc(l)}</span>` : esc(l))).join("\n") || "Starting…"}</pre>
    </section>
    ${job.results.some((r) => r.score) ? `<section class="panel"><header><h2>Scores so far</h2></header>${summaryTable(job.results.filter((r) => r.score), "job:" + job.id, true)}</section>` : ""}`;
  const feed = $("#feed"); feed.scrollTop = feed.scrollHeight;
  const stop = $("#stop");
  if (stop) stop.onclick = async () => { await post(`/runs/${job.id}/stop`, {}); toast("Stopping after the current case…"); };
}

function startPolling(id) {
  clearTimeout(S.poller);
  const tick = async () => {
    const job = S.jobs[id];
    try {
      const d = await api(`/runs/${id}?since=${job.log.length}`);
      const progressChanged = d.log.length > 0 || d.status !== job.status || d.pending_review?.id !== job.pending_review?.id || d.results?.length !== job.results?.length;
      job.log.push(...d.log);
      Object.assign(job, { ...d, log: job.log });
      renderProgress();
      renderRunchip();
      renderScreenStatus();
      if (progressChanged) renderJourneyProgress();
      if (d.status === "running") S.poller = setTimeout(tick, 250);
      else {
        toast(d.status === "done" ? (OFFICER() ? "Screening finished" : `Run finished — ${d.results.length} result(s)`) : `Run ${d.status}`, d.status === "error");
        if (S.afterJob && S.afterJob.id === id) { const fn = S.afterJob.fn; S.afterJob = null; fn(d); }
      }
    } catch (e) { S.poller = setTimeout(tick, 2000); }
  };
  tick();
}

function renderRunchip() {
  const job = S.jobs[S.activeJob];
  $("#runchip").innerHTML = job && job.status === "running"
    ? (OFFICER() ? `<a href="#progress"><span class="pill running">Screening</span> ${esc(job.cases.join(", "))} · View progress</a>`
      : `<a href="#verify"><span class="pill running">Running</span> ${esc(job.current || "")}</a>`) : "";
}

/* ------------------------------------------------------------------ Results */
function aggregate(results) {
  const by = {};
  for (const r of results) (by[r.system] ||= []).push(r);
  const order = Object.keys(SYS_INFO);
  return Object.keys(by).sort((a, b) => order.indexOf(a) - order.indexOf(b)).map((sys) => {
    const rs = by[sys], n = rs.length, mean = (f) => rs.reduce((t, r) => t + (f(r) || 0), 0) / n;
    const rf = rs.map((r) => r.score.red_flag_recall).filter((v) => v != null);
    return {
      sys, n, elvs: mean((r) => r.score.elvs_score), S: mean((r) => r.score.mean_S), E: mean((r) => r.score.mean_E), A: mean((r) => r.score.mean_A),
      rf: rf.length ? rf.reduce((a, b) => a + b, 0) / rf.length : null, fr: mean((r) => r.score.false_resolution_rate),
      arith: rs.reduce((t, r) => t + r.score.arithmetic_error_count, 0),
      tokens: rs.reduce((t, r) => t + (r.state.total_tokens || 0), 0), cost: rs.reduce((t, r) => t + (r.state.estimated_cost_usd || 0), 0),
      secs: rs.reduce((t, r) => t + (r.state.wall_clock_seconds || 0), 0),
    };
  });
}

function summaryTable(results, sourceId, compact = false) {
  const rows = aggregate(results);
  const showCost = results.some((r) => r.state.total_tokens);
  if (compact) return `<div class="table-wrap"><table><thead><tr><th>System</th><th>Mean ELVS</th><th class="num">Cases</th>${showCost ? '<th class="num">Cost</th>' : ""}</tr></thead>
    <tbody>${rows.map((r) => `<tr><td><b>${esc(sysName(r.sys))}</b></td>
      <td style="min-width:150px"><div class="row" style="flex-wrap:nowrap"><b class="mono">${r.elvs.toFixed(1)}</b><div class="bar" style="flex:1"><i style="width:${r.elvs}%"></i></div></div></td>
      <td class="num">${r.n}</td>${showCost ? `<td class="num">$${r.cost.toFixed(4)}</td>` : ""}</tr>`).join("")}</tbody></table></div>`;
  return `<div class="table-wrap"><table>
    <thead><tr><th>System</th><th>Mean ELVS</th><th class="num">Status (S)</th><th class="num">Evidence (E)</th><th class="num">Arithmetic (A)</th>
      <th class="num">Red-flag recall</th><th class="num">False resolution</th><th class="num">Arith. errors</th>${showCost ? '<th class="num">Tokens</th><th class="num">Cost</th>' : ""}</tr></thead>
    <tbody>${rows.map((r) => `<tr>
      <td><b>${esc(sysName(r.sys))}</b><div class="muted small">${esc(SYS_INFO[r.sys] || "")} · ${r.n} case${r.n > 1 ? "s" : ""}</div></td>
      <td style="min-width:150px"><div class="row" style="flex-wrap:nowrap"><b class="mono">${r.elvs.toFixed(1)}</b><div class="bar" style="flex:1"><i style="width:${r.elvs}%"></i></div></div></td>
      <td class="num">${pct(r.S)}</td><td class="num">${pct(r.E)}</td><td class="num">${pct(r.A)}</td><td class="num">${pct(r.rf)}</td>
      <td class="num">${pct(r.fr)}</td><td class="num ${r.arith ? "no" : ""}">${r.arith}</td>
      ${showCost ? `<td class="num">${r.tokens.toLocaleString()}</td><td class="num">$${r.cost.toFixed(4)}</td>` : ""}
    </tr>`).join("")}</tbody></table></div>`;
}

async function syncJobs() {
  const list = await api("/runs");
  for (const j of list.reverse()) {
    if (S.jobs[j.id]) continue;
    const d = await api(`/runs/${j.id}`);
    S.jobs[j.id] = d;
    S.jobOrder.unshift(j.id);
    if (!S.activeJob || d.status === "running") S.activeJob = j.id;
    if (d.status === "running") startPolling(j.id);
  }
}

async function listSources() {
  await syncJobs();
  if (!S.savedList) S.savedList = await api("/saved");
  const src = [];
  for (const id of S.jobOrder) {
    const j = S.jobs[id];
    if (j.results.length) src.push({ id: "job:" + id, label: `This session · ${j.label || id}`, kind: j.mode === "live" ? "live" : "sim" });
  }
  for (const s of S.savedList) src.push({ id: "saved:" + s.model, label: `Saved runs · ${s.model} (${s.traces} traces)`, kind: "saved" });
  if (!S.screeningList) S.screeningList = await api("/officer/screenings");
  for (const s of [...S.screeningList].reverse()) src.push({ id: "screening:" + s.screening_id, label: `Saved screening · ${s.saved}`, kind: "screening", case_id: s.case_id });
  return src;
}

async function sourceResults(id) {
  if (id.startsWith("job:")) { const j = S.jobs[id.slice(4)]; if (!j) throw new Error("That run is no longer in this session."); return j.results; }
  if (id.startsWith("screening:")) {
    if (!S.saved[id]) S.saved[id] = (await api("/officer/screenings/" + encodeURIComponent(id.slice(10)))).results;
    return S.saved[id];
  }
  if (id.startsWith("saved:")) {
    const m = id.slice(6);
    if (!S.saved[m]) S.saved[m] = (await api("/saved/" + encodeURIComponent(m))).results;
    return S.saved[m];
  }
  throw new Error("Unknown result source");
}

function sourceNote(id, results) {
  const srcs = new Set(results.map((r) => r.source));
  const agentNote = srcs.has("scripted_agent") ? `<div class="callout warn"><b>System D here is driven by a fixed rule, not AI.</b> It runs the real agent workflow (RAG, knowledge graph, tools, grounding gate) with a naive heuristic choosing the steps, so its score is a baseline, not the agent's result. Run System D live for real model behaviour.</div>` : "";
  srcs.delete("scripted_agent");
  if (!srcs.size) return agentNote;
  return agentNote + sourceNoteOne(id, [...srcs][0]);
}
function sourceNoteOne(id, src) {
  if (src === "simulated") return `<div class="callout warn"><b>Scripted simulation, not AI output.</b> Findings come from the answer key with each system's typical mistakes injected, to illustrate how Systems A, B and C differ. Use a live run for real model behaviour.</div>`;
  if (src === "saved") return `<div class="callout info"><b>Real model output</b> saved earlier in <code>logs/runs/${esc(id.slice(6))}</code>, re-scored against the answer key now.</div>`;
  return `<div class="callout info"><b>Real model output</b> from a live run in this session. Traces are also saved to <code>logs/runs</code>.</div>`;
}

ROUTES.results = async (sourceId) => {
  const sources = (await listSources()).filter((s) => s.kind !== "screening");
  if (!sources.length) {
    VIEW().innerHTML = `<div class="page-heading"><h1>Results</h1></div><section class="panel empty">No results yet. <a href="#verify">Run a verification</a>.</section>`;
    return;
  }
  const id = sourceId && sources.some((s) => s.id === sourceId) ? sourceId : sources[0].id;
  const results = (await sourceResults(id)).filter((r) => r.score);  // officer cases have no answer key
  if (!results.length) {
    VIEW().innerHTML = `<div class="page-heading"><h1>Results</h1></div><section class="panel empty">This result set has no benchmark cases (officer cases are not scored).</section>`;
    return;
  }
  const cases = [...new Set(results.map((r) => r.case_id))].sort();
  const systems = aggregate(results).map((r) => r.sys);
  VIEW().innerHTML = `
    <div class="page-heading row"><div><h1>Results</h1>
      <p>ELVS (Evidence-Linked Verification Score) counts a claim as correct only if the verdict, the cited evidence <i>and</i> the arithmetic are all right.</p></div></div>
    <label class="field" style="max-width:520px">Result set<select id="src">${sources.map((s) => `<option value="${esc(s.id)}" ${s.id === id ? "selected" : ""}>${esc(s.label)}</option>`).join("")}</select></label>
    ${sourceNote(id, results)}
    <section class="panel"><header><h2>Benchmark summary</h2><span class="muted small">Mean over ${cases.length} case${cases.length > 1 ? "s" : ""}</span></header>${summaryTable(results, id)}</section>
    ${cases.map((cid) => caseMatrix(cid, results.filter((r) => r.case_id === cid), systems, id)).join("")}`;
  $("#src").onchange = (e) => { location.hash = "results/" + e.target.value; };
};

function caseMatrix(cid, rs, systems, sourceId) {
  const bySys = Object.fromEntries(rs.map((r) => [r.system, r]));
  const claimIds = [...new Set(rs.flatMap((r) => r.score.claim_details.map((c) => c.claim_id)))];
  const detail = (sys, cl) => bySys[sys]?.score.claim_details.find((c) => c.claim_id === cl);
  const gold = rs[0].score.claim_details;
  return `<section class="panel">
    <header><h2>${esc(cid)}</h2><a href="#case/${esc(cid)}" class="small">View case documents</a></header>
    <div class="table-wrap"><table class="matrix">
      <thead><tr><th>Claim</th><th>Expected</th>${systems.map((s) => `<th>${esc(sysName(s))}</th>`).join("")}</tr></thead>
      <tbody>
      ${claimIds.map((cl) => `<tr><td class="mono small">${esc(cl)}</td><td>${verdict(gold.find((g) => g.claim_id === cl)?.gold_status)}</td>
        ${systems.map((s) => { const d = detail(s, cl); if (!d) return "<td class='muted'>—</td>";
          return `<td><a href="#report/${esc(sourceId)}/${esc(s)}/${esc(cid)}" title="Status ${d.S_i} · Evidence ${d.E_i} · Arithmetic ${d.A_i}">
            <span class="${d.joint_pass ? "cell-pass" : "cell-fail"}">${d.joint_pass ? "✓" : "✗"}</span> ${verdict(d.predicted_status)}</a></td>`; }).join("")}</tr>`).join("")}
      <tr><td colspan="2"><b>Case ELVS</b></td>${systems.map((s) => bySys[s] ? `<td><a href="#report/${esc(sourceId)}/${esc(s)}/${esc(cid)}"><b class="mono">${bySys[s].score.elvs_score.toFixed(1)}</b> · report →</a></td>` : "<td>—</td>").join("")}</tr>
      </tbody></table></div></section>`;
}

/* ------------------------------------------------------------------ Report (MedScout-style: summary, findings, claim graph, final report) */
const REPORT_TABS = [["summary", "Summary"], ["findings", "Findings"], ["graph", "Claim graph"], ["brief", "Full report"],
  ["sources", "Source log"], ["trace", "Trace"], ["scoring", "Answer key"]];
const DECISION_ICON = { hold: "!", query: "?", clear: "✓" };
const REL_LABEL = { depends_on: "Depends on", supports: "Supports", same_entity: "Same entity", shared_evidence: "Shared evidence" };

function unapprovedWarning(data) {
  const groups = Object.entries(data.review_unapproved || {}).filter(([, ids]) => ids.length);
  if (!groups.length) return "";
  const labels = {claims:"Statements not assessed", plan:"Plans not assessed", findings:"Findings not approved"};
  return `<div class="callout warn"><b>Human review incomplete.</b> ${groups.map(([kind, ids]) => `${esc(labels[kind] || kind)}: ${ids.map(esc).join(", ")}`).join(" · ")}. Unselected statements and plans were not assessed. Unselected findings keep their original status but have not been approved by the reviewer.</div>`;
}
ROUTES.report = async (sourceId, sys, cid, tab = "summary", claimId = "") => {
  if (!sourceId || !sys || !cid) return reportPicker(sourceId);
  const results = await sourceResults(sourceId);
  const r = results.find((x) => x.system === sys && x.case_id === cid);
  if (!r) throw new Error("Result not found.");
  const key = `${sourceId}|${sys}|${cid}`;
  S.reports = S.reports || {};
  if (!S.reports[key] || S.reports[key].v !== r.state) {
    VIEW().innerHTML = `<div class="empty">Preparing the report…</div>`;
    S.reports[key] = { v: r.state, data: await api(`/report/${encodeURIComponent(sourceId)}/${encodeURIComponent(sys)}/${encodeURIComponent(cid)}`) };
  }
  const { report: rep, markdown } = S.reports[key].data;
  const { packet, officer: caseMeta } = await getCase(cid);
  const base = `#report/${esc(sourceId)}/${esc(sys)}/${esc(cid)}`;
  const ctx = { r, rep, markdown, packet, cid, sys, sourceId, base, spans: spanMap(packet) };
  const tabs = OFFICER() ? REPORT_TABS.filter(([k]) => OFFICER_REPORT_TABS.has(k)) : REPORT_TABS;
  if (!tabs.some(([k]) => k === tab)) tab = "summary";
  const body = {
    summary: () => reportSummary(ctx),
    findings: () => (claimId ? claimDetail(ctx, claimId) : findingsTab(ctx)),
    graph: () => claimGraphTab(ctx, claimId),
    brief: () => `<article class="panel brief-document">${briefHtml(markdown, cid)}</article>`,
    sources: () => sourcesTab(ctx),
    trace: () => traceTab(ctx),
    scoring: () => scoringTab(ctx),
  }[tab]();
  const simulated = rep.simulated;
  VIEW().innerHTML = `
    <div class="crumbs no-print">${OFFICER() ? `<a href="#final/${esc(cid)}">Final report</a> › ${esc(cid)} › detailed report`
      : `<a href="#results/${esc(sourceId)}">Results</a> › ${esc(sysName(sys))} › ${esc(cid)}`}</div>
    ${caseMeta?.demo_source ? `<div class="callout info">Synthetic guided demo based on ${esc(caseMeta.demo_source)}. Documents were reprocessed from sample text; results are for demonstration.</div>` : ""}
    ${unapprovedWarning(S.reports[key].data)}
    <div class="page-heading report-head"><div><h1>Onboarding report · ${esc(rep.client_name)}</h1>
      <p>${esc(scenario(rep.scenario))}</p>
      <div class="meta"><span class="pill ${simulated ? "sim" : "live"}">${r.source === "scripted_agent" ? "Rule-driven agent (no AI)" : simulated ? "Scripted simulation" : "Model output"}</span>
        ${OFFICER() ? "" : `<span>${esc(sysName(sys))} — ${esc(SYS_INFO[sys] || "")}</span>`}<span>Model <b>${esc(rep.model)}</b></span><span>Case <b>${esc(cid)}</b></span></div></div>
      <div class="row no-print"><a class="button-link" href="/api/report/${encodeURIComponent(sourceId)}/${encodeURIComponent(sys)}/${encodeURIComponent(cid)}?format=md" download>Download report (.md)</a>
        <button type="button" class="primary" id="print-report">Print / Save PDF</button></div></div>
    <nav class="report-tabs no-print" aria-label="Report views">${tabs.map(([k, l]) =>
      `<a href="${base}/${k}" ${k === tab ? 'aria-current="page"' : ""}>${esc(l)}${k === "findings" ? ` <b>${rep.claims.length}</b>` : k === "sources" ? ` <b>${rep.source_log.length}</b>` : ""}</a>`).join("")}</nav>
    ${body}`;
  $("#print-report").onclick = () => {
    if (tab !== "brief") { location.hash = `${base.slice(1)}/brief`; setTimeout(() => window.print(), 300); } else window.print();
  };
  $$("[data-ask]").forEach((a) => a.addEventListener("click", () => {
    S.ask.chats[cid] = S.ask.chats[cid] || { messages: [], run: null, model: null };
    S.ask.chats[cid].run = a.dataset.ask;
  }));
  const picker = $("#graph-claim");
  if (picker) picker.onchange = () => { location.hash = `${base.slice(1)}/graph/${picker.value}`; };
  $$("[data-attn]").forEach((b) => b.onclick = () => {
    const open = b.getAttribute("aria-expanded") === "true";
    $$("[data-attn]").forEach((x) => x.setAttribute("aria-expanded", "false"));
    $$(".attention-detail").forEach((x) => x.hidden = true);
    if (!open) { b.setAttribute("aria-expanded", "true"); $("#attn-" + b.dataset.attn).hidden = false; }
  });
};

/* ------------------------------------------------------------------ Final report (MedScout management summary) */
const SYS_RANK = { D: 0, C: 1, B: 2, A: 3 };
async function allResults() {
  const out = [];
  for (const s of await listSources()) {
    try { for (const r of await sourceResults(s.id)) if (!(s.id.startsWith("job:") && r.screening_id)) out.push({ ...r, sourceId: s.id, sourceLabel: s.label, order: out.length }); } catch { /* skip */ }
  }
  return out;
}
// Officer mode: one screening per result set (its strongest system), not a choice between benchmark systems.
function onePerSource(runs) {
  const by = {};
  for (const r of runs) (by[r.sourceId] ||= []).push(r);
  return Object.values(by).map(bestRun);
}
function bestRun(runs) {
  const score = (r) => [r.source === "simulated" || r.source === "scripted_agent" ? 1 : 0, SYS_RANK[r.system] ?? 9, r.order];
  return [...runs].sort((a, b) => { const x = score(a), y = score(b); for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0; })[0];
}

// Use the selected screening's claims as recorded, without inferring balances or dates.
function wealthTimeline(rows, reportLink) {
  const dateKey = (row) => {
    const period = String(row.claim?.time_period || "").trim();
    const match = period.match(/^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?(?:\b|$)/);
    return match ? `${match[1]}-${match[2] || "01"}-${match[3] || "01"}` : "9999-99-99";
  };
  const entries = [...(rows || [])].filter((row) => row.claim).sort((a, b) => dateKey(a).localeCompare(dateKey(b)));
  if (!entries.length) return `<p class="muted small">No statements were recorded for this screening.</p>`;
  return `<p class="muted small">Statements from this screening, ordered by their recorded period. Amounts are as declared; this is not a calculated balance.</p>
    <ol class="wealth-timeline">${entries.map((row) => {
      const c = row.claim, entities = (c.persons_entities || []).filter(Boolean);
      const amount = c.amount == null || c.amount === "" ? "Amount not recorded" : `${c.currency || "Currency not recorded"} ${Number.isFinite(Number(c.amount)) ? Number(c.amount).toLocaleString() : c.amount}`;
      return `<li><div class="wealth-date">${esc(c.time_period || "Date not recorded")}</div><div class="wealth-event"><div class="row"><strong>${esc(SOURCE_TYPE[c.source_type] || c.source_type || "Statement")}</strong>${row.finding?.status ? verdict(row.finding.status) : `<span class="tag">Not assessed</span>`}</div><p>${esc(c.asserted_event || "Event not recorded")}</p><p class="small muted">${esc(entities.length ? entities.join(" · ") : "Entity not recorded")} · ${esc(amount)}</p><a class="small no-print" href="${reportLink}/findings/${encodeURIComponent(c.claim_id)}">Review ${esc(c.claim_id)} and evidence →</a></div></li>`;
    }).join("")}</ol>`;
}

async function loadReportGraph(cid, container) {
  container.innerHTML = `<p class="muted small">Loading the current case graph…</p>`;
  try {
    const graph = await api("/graph/" + encodeURIComponent(cid));
    if (!container.isConnected) return;
    if (!(graph.nodes || []).length) { container.innerHTML = `<p class="muted small">No graph items are available for this case.</p>`; return; }
    container.innerHTML = `<p class="small muted">This network reflects current case materials and mock registry data, which may have changed since this screening. Connections are recorded relationships, not confirmed findings. Select a node to inspect its sources on the graph page.</p>
      <label class="check"><input type="checkbox" class="report-graph-mentions"><span>Show document mentions</span></label>
      <div class="kg-wrap report-network"></div><p class="small no-print"><a href="#graph/${encodeURIComponent(cid)}">Open knowledge graph details →</a></p>`;
    const toggle = container.querySelector(".report-graph-mentions"), network = container.querySelector(".report-network");
    const draw = () => {
      const { svg, nodes } = renderFullNetwork(graph, cid, toggle.checked);
      network.innerHTML = `${svg}<div class="kg-legend">${Object.entries(NODE_TYPE).filter(([type]) => nodes.some((n) => n.type === type)).map(([type, label]) => `<span><i class="t-${esc(type)}"></i>${esc(label)}</span>`).join("")}<span><i class="flag"></i>Flagged</span>${toggle.checked ? "" : `<span>Document mentions are hidden.</span>`}</div>`;
      network.querySelectorAll(".kg-node").forEach((node) => {
        const open = () => { location.hash = `graph/${encodeURIComponent(cid)}/${encodeURIComponent(node.dataset.id)}`; };
        node.onclick = open;
        node.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } };
      });
    };
    toggle.onchange = draw;
    draw();
  } catch (err) {
    if (container.isConnected) container.innerHTML = `<p class="small muted">The graph could not be loaded: ${esc(err.message)}. <a href="#graph/${encodeURIComponent(cid)}">Open the graph page</a>.</p>`;
  }
}

ROUTES.final = async (cid, sourceId, sys) => {
  VIEW().innerHTML = `<div class="empty">Loading…</div>`;
  const officer = OFFICER();
  if (!cid && S.selectedCase) cid = S.selectedCase;
  const cases = (await getCases()).filter((c) => !officer || !isTwinCase(c.case_id) || c.case_id === cid);
  const runs = (await allResults()).filter((r) => !officer || officerUsable(r));
  if (!cases.length) { VIEW().innerHTML = `<div class="page-heading"><h1>Report</h1><p>Create a case to begin.</p></div><a class="button-link primary" href="#start">Start a case</a>`; return; }
  if (!cid || !cases.some((c) => c.case_id === cid)) {
    VIEW().innerHTML = `<div class="page-heading"><h1>Report</h1><p>Choose a case to see its screening report or start screening.</p></div><div class="grid3">${cases.map((c) => `<a class="panel card" href="#final/${encodeURIComponent(c.case_id)}"><h2>${esc(c.client_name)}</h2><span class="muted small">${esc(c.case_id)} · ${runs.some((r) => r.case_id === c.case_id) ? "Report available" : "Not screened"}</span></a>`).join("")}</div>`;
    return;
  }
  const withRuns = new Set(runs.map((r) => r.case_id));
  if (!cid || !cases.some((c) => c.case_id === cid)) cid = (cases.find((c) => withRuns.has(c.case_id)) || cases[0]).case_id;
  let caseRuns = runs.filter((r) => r.case_id === cid && !r.system.startsWith("C_no"));
  if (officer) caseRuns = onePerSource(caseRuns);
  const chosen = (sourceId && caseRuns.find((r) => r.sourceId === sourceId && r.system === sys)) || bestRun(caseRuns);
  const picker = `<label class="field no-print" style="max-width:520px">Case<select onchange="location.hash='final/'+this.value">${cases.map((c) =>
      `<option value="${esc(c.case_id)}" ${c.case_id === cid ? "selected" : ""}>${esc(c.case_id)} · ${esc(c.client_name)}${withRuns.has(c.case_id) ? "" : officer ? " (not screened)" : " (not run)"}</option>`).join("")}</select></label>`;
  const head = `<div class="page-heading no-print"><h1>Report</h1><p>The screening conclusion for a client and what the compliance officer should do next, built from the verified findings.</p></div>`;
  if (!chosen) {
    VIEW().innerHTML = `${head}${picker}${officer ? await screeningPanel(cid, false)
      : `<section class="panel empty">No verification has been run for ${esc(cid)} yet.
      <a href="#verify/${esc(cid)}">Run it on the Verify page</a> (Simulated takes a few seconds; Live uses DeepSeek or local Qwen).</section>`}`;
    if (officer) bindScreening(cid);
    return;
  }
  const path = `${encodeURIComponent(chosen.sourceId)}/${encodeURIComponent(chosen.system)}/${encodeURIComponent(cid)}`;
  const data = await api(`/report/${path}`);
  const b = data.brief, rep = data.report;
  const full = `#report/${esc(chosen.sourceId)}/${esc(chosen.system)}/${esc(cid)}`;
  const simulated = chosen.source === "simulated" || chosen.source === "scripted_agent";
  const demoSource = cases.find((c) => c.case_id === cid)?.demo_source;
  VIEW().innerHTML = `${head}${picker}
    ${demoSource ? `<div class="callout info">Synthetic guided demo based on ${esc(demoSource)}. Documents were reprocessed from sample text; results are for demonstration.</div>` : ""}
    ${unapprovedWarning(data)}
    <div class="row no-print"><label class="field" style="min-width:min(100%,520px)">Based on<select id="final-run">${caseRuns.map((r) =>
        `<option value="${esc(r.sourceId)}|${esc(r.system)}" ${r === chosen ? "selected" : ""}>${officer ? esc(screeningLabel(r)) : `${esc(sysName(r.system))} · ${esc(r.sourceLabel)}`}${r === bestRun(caseRuns) ? " (recommended)" : ""}</option>`).join("")}</select></label>
      <span class="spacer"></span>
      <a class="button-link" href="/api/report/${path}?format=brief" download>Download brief</a>
      <a class="button-link" href="/api/report/${path}?format=md" download>Download audit trail</a>
      <button type="button" class="primary" id="print-final">Print / Save PDF</button></div>
    <article class="management-summary stack">
      <div class="management-meta"><span>Onboarding screening · ${esc(b.date)}</span><span><b>${esc(b.client_name)}</b> · ${esc(b.client_id)} · ${esc(cid)}</span>
        <span>${officer ? "" : esc(sysName(b.system)) + " · "}${esc(b.model)}</span>${simulated ? `<span class="pill sim">${officer ? "Offline rule-based" : "Simulated run"}</span>` : '<span class="pill live">Model output</span>'}</div>
      ${simulated ? (officer ? `<div class="callout warn small">This conclusion comes from the offline rule-based screening (no AI model). Treat it as a first pass and re-screen with an AI model below when one is connected.</div>`
        : `<div class="callout warn small">This conclusion comes from a simulated run (no language model). Run the case live on <a href="#verify/${esc(cid)}">Verify</a> for real model findings.</div>`) : ""}
      <section class="decision decision-visual ${esc(b.tone)}"><span class="decision-icon" aria-hidden="true">${DECISION_ICON[b.tone] || "!"}</span>
        <div><div class="decision-label">Screening conclusion</div><h2>${esc(b.conclusion)}</h2><p>${esc(b.reason)}</p>
          <div class="row small" style="margin-top:10px">${verdict("supported")} ${b.counts.supported} &nbsp; ${verdict("unresolved")} ${b.counts.unresolved} &nbsp; ${verdict("potential_red_flag")} ${b.counts.potential_red_flag}</div>
          <div class="no-print" style="margin-top:14px"><a class="button-link" id="ask-report-case" href="#ask/${encodeURIComponent(cid)}">Ask about this case →</a></div></div></section>
      ${b.sanctions ? `<div class="callout bad"><b>Possible sanctions exposure.</b> A finding or alert mentions a sanctions list. Do not accept or move the related funds until the MLRO has reviewed it.</div>` : ""}
      <section class="panel"><header><div><h2>What needs attention</h2><p class="small muted">The items that stop or delay onboarding, most serious first</p></div><a class="small no-print" href="${full}/findings">Full evidence trail →</a></header>
        ${b.findings.length ? `<div class="key-findings">${b.findings.map((f) => `<details class="key-finding ${esc(f.status || "none")}">
          <summary><span><span class="attention-topic">${esc(f.topic)}</span><strong>${esc(f.label)}</strong><span class="muted small">${esc(f.claim_id)}</span></span>${verdict(f.status)}</summary>
          <p>${esc(f.detail)}</p>
          <div class="row small no-print"><a href="${full}/findings/${esc(f.claim_id)}">View evidence →</a><a href="#ask/${esc(cid)}/${esc(f.claim_id)}">Ask about this claim →</a></div></details>`).join("")}</div>` : `<p class="muted">No items needing attention were listed in this summary. Review the full evidence trail for all findings.</p>`}
        ${b.confirmed.length ? `<p class="small muted" style="margin-top:10px"><b>Also confirmed:</b> ${[...new Set(b.confirmed.map((x) => x.topic))].map(esc).join(" · ")}</p>` : ""}</section>
      <section class="panel next-steps"><header><div><h2>What to do next</h2><p class="small muted">Follow-up actions for the compliance officer, in order</p></div><b>${b.actions.length} step${b.actions.length === 1 ? "" : "s"}</b></header>
        <ol class="next-steps-list">${b.actions.map((a, i) => `<li><span class="next-step-number">${String(i + 1).padStart(2, "0")}</span><span>${esc(a)}</span></li>`).join("")}</ol></section>
      <section class="panel report-support"><h2>Supporting details</h2><p class="small muted">Open a section for the underlying requests, alerts, records and case context.</p>
      ${b.client_requests.length ? `<details class="report-disclosure"><summary>Ask the client for <span class="muted small">${b.client_requests.length} item(s)</span></summary><p class="small muted">Documents and explanations to request, with a deadline</p>
        <ul class="client-requests">${b.client_requests.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></details>` : ""}
      ${b.alerts.length ? `<details class="report-disclosure"><summary>Case alerts <span class="muted small">${b.alerts.length} item(s)</span></summary><p class="small muted">Account activity or registry checks that still need an explanation</p>
        <ul class="client-requests">${b.alerts.map((a) => `<li><b>${esc(a.kind)}.</b> ${esc(a.message)}</li>`).join("")}</ul></details>` : ""}
      ${b.public_records.length ? `<details class="report-disclosure"><summary>Public profile <span class="muted small">${b.public_records.length} item(s)</span></summary><p class="small muted">Court, enforcement and media records about the client and linked parties</p>
        <ul class="client-requests">${b.public_records.map((r) => `<li><b>${esc((r.kind || "").replace(/_/g, " "))}</b> (${esc(r.severity || "?")}) · ${esc(r.source || "public record")} · ${esc(r.date || "date unknown")} — ${esc(r.title)}${r.disposition ? ` <span class="muted small">(${esc(r.disposition)})</span>` : ""}</li>`).join("")}</ul></details>` : ""}
      <details class="report-disclosure" id="report-graph"><summary>Knowledge graph</summary><div id="report-graph-content"><p class="small muted">Open to load the current case graph.</p></div></details>
      <details class="report-disclosure"><summary>Source of wealth timeline <span class="muted small">${(rep.claims || []).length} statement(s)</span></summary>${wealthTimeline(rep.claims, full)}</details>
      </section>
      <p class="small muted">Decision support for the compliance officer: the system never approves or rejects onboarding.
        <a class="no-print" href="${full}">Open the detailed report</a> for every finding, its evidence and the claim graph.</p>
    </article>
    ${officer ? `<details class="panel no-print"><summary>Re-screen this case</summary>${await screeningPanel(cid, true)}</details>` : ""}`;
  let graphLoaded = false;
  $("#report-graph").ontoggle = (e) => {
    if (e.currentTarget.open && !graphLoaded) { graphLoaded = true; loadReportGraph(cid, $("#report-graph-content")); }
  };
  $("#print-final").onclick = () => {
    const disclosures = [...document.querySelectorAll(".management-summary details")];
    const previouslyOpen = disclosures.map((d) => d.open);
    disclosures.forEach((d) => { d.open = true; });
    const restore = () => disclosures.forEach((d, i) => { d.open = previouslyOpen[i]; });
    try { window.print(); } finally { restore(); }
  };
  $("#ask-report-case").onclick = () => {
    S.ask.chats[cid] = S.ask.chats[cid] || { messages: [], run: null, model: null };
    S.ask.chats[cid].run = `${chosen.sourceId}|${chosen.system}`;
  };
  if (officer) bindScreening(cid);
  $("#final-run").onchange = (e) => { const [s, y] = e.target.value.split("|"); location.hash = `final/${cid}/${s}/${y}`; };
};

/* Officer mode: screen a case from the Final report page (System D agent; never the answer-key simulation). */
function runningJobFor(cid) {
  return S.jobOrder.map((id) => S.jobs[id]).find((j) => j && j.status === "running" && j.cases.includes(cid));
}
async function screeningPanel(cid, rescreen) {
  const status = await getStatus(true);
  const models = Object.values(status.models || {});
  const ai = models.find((m) => m.ready && m.key === "deepseek-chat") || models.find((m) => m.ready);
  const job = runningJobFor(cid);
  if (job) return `<section class="panel screen-run" id="screen-run"><h2>Screening ${esc(cid)}…</h2>
    <p class="muted" id="screen-status">${esc(screenStatusText(job))}</p>
    <div class="row"><button type="button" class="danger small" id="screen-stop" data-job="${esc(job.id)}">Stop</button></div></section>`;
  return `<section class="panel screen-run" id="screen-run">
    ${rescreen ? "" : `<h2>${esc(cid)} has not been screened yet</h2>`}
    <p class="muted">The agent checks each statement in the declaration against the client's documents and the project’s mock company and land registries,
      then writes the screening conclusion, key findings and what to ask the client.</p>
    <p class="small muted">AI screening sends document passages to the selected model. Offline rules use no AI and are a first pass.</p>
    <div class="row">
      <button type="button" class="primary" data-screen="live" ${ai ? `data-model="${esc(ai.key)}"` : "disabled"}>Screen with AI${ai ? ` · ${esc(ai.model_id)}` : ""}</button>
      <button type="button" data-screen="dry-run">Offline rule-based screening (no AI)</button>
    </div>
    <p class="small muted">${ai ? (ai.kind === "local" ? "A local model can take several minutes per case." : "Usually takes a minute or two per case.")
      : `No AI model is connected. <a href="#connection">Set up the model connection</a>, or run the offline screening as a first pass.`}</p></section>`;
}
function screenStatusText(job) {
  const last = [...(job.log || [])].reverse().find((l) => !/ELVS/.test(l));
  return `${job.mode === "live" ? "AI screening with " + job.model : "Offline rule-based screening"}${last ? " · " + last.replace(/^\d\d:\d\d:\d\d\s*/, "") : ""}`;
}
function renderScreenStatus() {
  const el = $("#screen-status");
  const job = S.jobs[S.activeJob];
  if (el && job) el.textContent = screenStatusText(job);
}
function bindScreening(cid) {
  $$("[data-screen]").forEach((b) => b.onclick = async () => {
    const mode = b.dataset.screen;
    try {
      const job = await post("/runs", { cases: [cid], systems: ["D"], mode, model: b.dataset.model || "deepseek-chat", review: true });
      S.jobs[job.id] = { ...job, log: [], results: [] };
      S.jobOrder.unshift(job.id);
      S.activeJob = job.id;
      S.afterJob = { id: job.id, fn: (d) => {
        S.screeningList = null; S.cases = null; delete S.caseData[cid];
        const sid = d.results?.[0]?.screening_id;
        const here = location.hash.startsWith("#final") || location.hash.startsWith("#case/" + cid);
        if (d.status === "done" && here) location.hash = sid ? `final/${cid}/screening:${sid}/D` : `final/${cid}/job:${job.id}/D`;
        else if (here) route();
      } };
      S.progressJob = job.id;
      startPolling(job.id);
      location.hash = "progress";
    } catch (err) { toast(err.message, true); }
  });
  const stop = $("#screen-stop");
  if (stop) stop.onclick = async () => { await post(`/runs/${stop.dataset.job}/stop`, {}); toast("Stopping after the current claim…"); };
}

/* Report tab with no report chosen yet: list every report available, grouped by case. */
async function reportPicker(sourceId) {
  const sources = await listSources();
  if (!sources.length) {
    VIEW().innerHTML = `<div class="page-heading"><h1>Reports</h1></div>
      <section class="panel empty">No reports yet. <a href="#verify">Run a verification</a> first (Simulated mode takes a few seconds).</section>`;
    return;
  }
  const id = sourceId && sources.some((s) => s.id === sourceId) ? sourceId : sources[0].id;
  const results = await sourceResults(id);
  const cases = [...new Set(results.map((r) => r.case_id))].sort();
  VIEW().innerHTML = `
    <div class="page-heading"><h1>Reports</h1>
      <p>Choose a case and system to open its onboarding report: summary, findings with linked claims, claim graph and the final report (download or print to PDF).</p></div>
    <label class="field" style="max-width:520px">Result set<select id="rep-src">${sources.map((s) => `<option value="${esc(s.id)}" ${s.id === id ? "selected" : ""}>${esc(s.label)}</option>`).join("")}</select></label>
    ${sourceNote(id, results)}
    <div class="grid3">${cases.map((cid) => {
      const rs = results.filter((r) => r.case_id === cid).sort((a, b) => a.system.localeCompare(b.system));
      return `<section class="panel card"><span class="case-id">${esc(cid)}</span>
        <div class="stack" style="gap:8px">${rs.map((r) => {
          const c = (s) => r.state.findings.filter((f) => f.status === s).length;
          return `<a class="button-link" style="justify-content:space-between" href="#report/${esc(id)}/${esc(r.system)}/${esc(cid)}">
            <span>${esc(sysName(r.system))}</span><span class="small">${c("potential_red_flag") ? `<span class="v potential_red_flag">${c("potential_red_flag")} red flag</span>` : ""}
            ${c("unresolved") ? `<span class="v unresolved">${c("unresolved")} unresolved</span>` : ""} ${!c("potential_red_flag") && !c("unresolved") ? '<span class="v supported">all supported</span>' : ""} →</span></a>`;
        }).join("")}</div></section>`;
    }).join("")}</div>`;
  $("#rep-src").onchange = (e) => { location.hash = "report/" + e.target.value; };
}

const claimLink = (ctx, id, label) => `<a class="mono" href="${ctx.base}/findings/${esc(id)}">${esc(label || id)}</a>`;
const findingStatus = (row) => row.finding?.status;

function decisionBanner(rep) {
  const d = rep.decision;
  return `<section class="decision decision-visual ${esc(d.tone)}"><span class="decision-icon" aria-hidden="true">${DECISION_ICON[d.tone] || "!"}</span>
    <div><div class="decision-label">Screening conclusion</div><h2>${esc(d.title)}</h2><p>${esc(d.reason)}</p>
    <p class="small muted">This report is a verification aid. The agent never approves or rejects onboarding; the decision rests with the compliance officer.</p></div></section>`;
}

function distribution(ctx) {
  const { rep } = ctx;
  const n = rep.claims.length;
  const keys = ["supported", "unresolved", "potential_red_flag"];
  return `<section class="panel distribution"><header><div><h2>Verdict distribution</h2><p class="small muted">${n} claims checked against ${rep.documents} client documents and the mock HK registries</p></div>
      <span class="small muted">${rep.source_log.length} evidence items cited · ${rep.alerts.length} case alerts</span></header>
    <div class="distribution-bar" aria-label="Verdict distribution; counts listed below">${keys.filter((k) => rep.counts[k]).map((k) =>
      `<span class="distribution-segment ${k}" style="flex:${rep.counts[k]}" title="${esc(STATUS_LABEL[k])}: ${rep.counts[k]}"></span>`).join("")}
      ${rep.counts.missing ? `<span class="distribution-segment none" style="flex:${rep.counts.missing}" title="No verdict: ${rep.counts.missing}"></span>` : ""}</div>
    <div class="distribution-legend">${keys.map((k) => `<a href="${ctx.base}/findings"><span class="legend-dot ${k}"></span>${esc(STATUS_LABEL[k])} <b>${rep.counts[k]}</b></a>`).join("")}
      ${rep.counts.missing ? `<span><span class="legend-dot none"></span>No verdict <b>${rep.counts.missing}</b></span>` : ""}</div>
    <details class="verdict-help"><summary class="small">What do these verdicts mean?</summary><ul class="small">
      <li><b>Supported:</b> cited documents and registry records corroborate the claim, and any amount is within ±5%.</li>
      <li><b>Unresolved:</b> the evidence needed to decide is missing; the report names what to request.</li>
      <li><b>Red flag:</b> the evidence contradicts the claim (or a registry/sanctions problem exists) and must be escalated.</li></ul></details></section>`;
}

function linkedChips(ctx, row) {
  return row.linked.map((l) => `<a class="chip ${esc(l.status || "none")}" href="${ctx.base}/findings/${esc(l.claim_id)}" title="${esc(l.reasons.map((x) => x.text).join("; "))}">
    ${esc(l.claim_id.split("_").pop())} · ${esc(l.reasons.map((x) => REL_LABEL[x.relation]).join(", "))}</a>`).join("");
}

function reportSummary(ctx) {
  const { rep } = ctx;
  const attention = rep.claims.filter((row) => findingStatus(row) !== "supported" || !row.next_action.startsWith("No action"));
  const order = { potential_red_flag: 0, undefined: 0, unresolved: 1, supported: 2 };
  attention.sort((a, b) => (order[findingStatus(a)] ?? 0) - (order[findingStatus(b)] ?? 0));
  return `${rep.simulated ? `<div class="callout warn"><b>Simulated run.</b> These findings were produced without a language model, to show the workflow. Use a live run for real model behaviour.</div>` : ""}
    ${decisionBanner(rep)}
    ${distribution(ctx)}
    <section class="panel attention-panel"><header><div><h2>What needs attention</h2><p class="small muted">Select a finding for details</p></div><b>${attention.length} finding${attention.length === 1 ? "" : "s"}</b></header>
      ${attention.length ? `<div class="attention-grid">${attention.map((row, i) => {
        const c = row.claim, f = row.finding || {};
        return `<button type="button" class="attention-card ${esc(f.status || "none")}" data-attn="${i}" aria-expanded="false">
            <span class="attention-topic">${esc(SOURCE_TYPE[c.source_type] || c.source_type)} · ${esc(c.claim_id)}</span>
            <strong>${esc(c.asserted_event)}</strong>${verdict(f.status)}<span class="attention-hint">Show details ↓</span></button>
          <div class="attention-detail" id="attn-${i}" hidden>
            <div class="attention-steps">
              <div><b>1 · Client declared</b><p>${esc(c.asserted_event)}</p>${c.amount != null ? `<p class="small muted">${esc((c.currency || "HKD") + " " + Number(c.amount).toLocaleString())} · ${esc(c.time_period)}</p>` : ""}</div>
              <div><b>2 · Review found</b><p>${esc(f.rationale || "No assessment returned.")}</p></div>
              <div><b>3 · Next action</b><p>${esc(row.next_action)}</p></div></div>
            ${row.linked.length ? `<div class="row small"><span class="muted">Linked claims:</span>${linkedChips(ctx, row)}</div>` : ""}
            <div class="row"><a class="button-link small" href="${ctx.base}/findings/${esc(c.claim_id)}">Full finding →</a>
              <a class="button-link small" href="${ctx.base}/graph/${esc(c.claim_id)}">Claim graph →</a></div></div>`;
      }).join("")}</div>` : `<p class="muted">Nothing needs attention: every claim is supported.</p>`}</section>
    <section class="panel next-steps"><header><div><h2>Next steps</h2><p class="small muted">Actions for the compliance officer, most serious first</p></div><b>${rep.questions.length} item${rep.questions.length === 1 ? "" : "s"}</b></header>
      ${rep.questions.length ? `<ol class="next-steps-list">${rep.questions.map((q, i) => `<li><span class="next-step-number">${String(i + 1).padStart(2, "0")}</span>
        <span>${q.claim_ids.map((x) => claimLink(ctx, x)).join(", ")}${q.claim_ids.length ? " · " : ""}${esc(q.text)}</span></li>`).join("")}</ol>` : `<p class="muted">None.</p>`}</section>`;
}

function findingsTab(ctx) {
  const { rep, r } = ctx;
  const key = !OFFICER();
  const score = Object.fromEntries((r.score?.claim_details || []).map((d) => [d.claim_id, d]));
  return `<section class="panel"><header><div><h2>Findings</h2><p class="small muted">Select a claim to see its evidence, linked claims and next action.</p></div></header>
    <div class="table-wrap"><table><thead><tr><th>Claim</th><th>Type</th><th>Verdict</th><th>Declared</th><th class="num">Evidence</th><th>Linked claims</th>${key ? "<th>Answer key</th>" : ""}</tr></thead>
    <tbody>${rep.claims.map((row) => { const c = row.claim, d = score[c.claim_id];
      return `<tr><td>${claimLink(ctx, c.claim_id, c.claim_id + " →")}</td><td><span class="tag">${esc(SOURCE_TYPE[c.source_type] || c.source_type)}</span></td>
        <td>${verdict(findingStatus(row))}${row.downgraded ? ' <span class="tag">gate</span>' : ""}</td><td class="small">${esc(c.asserted_event)}</td>
        <td class="num">${row.records.filter((x) => x.relationships.includes("Cited in assessment")).length}</td>
        <td class="small">${linkedChips(ctx, row) || '<span class="muted">—</span>'}</td>
        ${key ? `<td>${d ? `<span class="${d.joint_pass ? "cell-pass" : "cell-fail"}">${d.joint_pass ? "✓" : "✗"}</span>` : "—"}</td>` : ""}</tr>`; }).join("")}</tbody></table></div></section>`;
}

function evidenceItem(ctx, x) {
  const link = /^DOC\d+_S\d+$/.test(x.id) ? `<a class="mono" href="#case/${esc(ctx.cid)}/${esc(x.id)}">${esc(x.id)}</a>` : idLink(x.id, ctx.cid);
  return `<li class="ev ${esc(x.kind)}${x.missing ? " missing" : ""}"><div class="row small"><b>${link}</b><span class="tag">${esc(x.kind)}</span>
      <span class="muted">${esc(x.source)}${x.location ? " · " + esc(x.location) : ""}</span><span class="spacer"></span><span class="muted">${esc(x.relationships.join(" · "))}</span></div>
    ${x.text ? `<p>${esc(x.text)}</p>` : x.missing ? `<p class="no small">This id does not exist in the client packet or registries (invalid citation).</p>` : ""}</li>`;
}

function claimDetail(ctx, claimId) {
  const { rep } = ctx;
  const idx = rep.claims.findIndex((row) => row.claim.claim_id === claimId);
  if (idx < 0) return `<div class="empty">This claim is not in the report.</div>`;
  const row = rep.claims[idx], c = row.claim, f = row.finding || {}, ac = f.arithmetic_check;
  const next = rep.claims[idx + 1], prev = rep.claims[idx - 1];
  return `<article class="claim-detail stack">
    <p class="small muted"><a href="${ctx.base}/findings">← Findings</a> / ${esc(c.claim_id)}</p>
    <header class="claim-title row"><div><h2>Understanding this finding</h2><p class="muted">${esc(SOURCE_TYPE[c.source_type] || c.source_type)} · ${esc(c.claim_id)}</p></div><span class="spacer"></span>${verdict(f.status)}</header>
    <section class="assessment-card ${esc(f.status || "none")}"><h3>What the review found</h3><p>${esc(f.rationale || "No assessment returned.")}</p>
      ${row.downgraded ? `<p class="small no">This finding failed the ${esc(rep.gate.kind)} at least once (revised or downgraded).</p>` : ""}</section>
    <div class="detail-columns">
      <section class="panel"><h3>What the client declared</h3><p>${esc(c.asserted_event)}</p>
        <dl class="kv small"><dt>Period</dt><dd>${esc(c.time_period)}</dd>${c.amount != null ? `<dt>Amount</dt><dd>${esc((c.currency || "HKD") + " " + Number(c.amount).toLocaleString())}</dd>` : ""}
          <dt>Parties</dt><dd>${esc((c.persons_entities || []).join(" · "))}</dd></dl></section>
      <section class="panel"><h3>Evidence linked to this claim</h3>
        ${row.records.length ? `<ul class="evidence-list">${row.records.map((x) => evidenceItem(ctx, x)).join("")}</ul>` : `<p class="muted">No evidence was cited for this finding.</p>`}
        ${f.missing_evidence_explanation ? `<div class="quote missing"><span class="src">Missing evidence</span>${esc(f.missing_evidence_explanation)}</div>` : ""}</section></div>
    ${ac ? `<section class="panel"><h3>Arithmetic check</h3><dl class="kv small"><dt>Check</dt><dd>${esc(ac.check_name)}</dd>
      <dt>Declared / evidenced</dt><dd>${Number(ac.expected_value).toLocaleString()} / ${Number(ac.observed_value).toLocaleString()} (${esc(ac.relative_diff_pct)}% difference, ${ac.within_tolerance ? '<span class="ok">within ±5%</span>' : '<span class="no">outside ±5%</span>'})</dd>
      <dt>Formula</dt><dd class="mono">${esc(ac.formula_used)}</dd></dl></section>` : ""}
    <section class="panel"><h3>Linked claims</h3>
      ${row.linked.length ? `<ul class="linked-list">${row.linked.map((l) => `<li class="linked ${esc(l.status || "none")}"><div class="row">${claimLink(ctx, l.claim_id)} ${verdict(l.status)}</div>
        <p class="small">${esc(l.asserted_event)}</p><ul class="small">${l.reasons.map((x) => `<li><span class="tag">${esc(REL_LABEL[x.relation])}</span> ${esc(x.text)}</li>`).join("")}</ul></li>`).join("")}</ul>`
        : `<p class="muted small">No other claim shares an entity, evidence or a funding dependency with this one.</p>`}</section>
    ${row.alerts.length ? `<section class="panel"><h3>Case alerts on this claim</h3><ul class="alerts">${row.alerts.map((a) => `<li><span class="tag">${esc(a.kind.replace(/_/g, " "))}</span> ${esc(a.message)}${a.sources.length ? ` <span class="muted small">— ${a.sources.map((x) => idLink(x, ctx.cid)).join(", ")}</span>` : ""}</li>`).join("")}</ul></section>` : ""}
    <section class="callout ${f.status === "potential_red_flag" ? "bad" : f.status === "unresolved" ? "warn" : "good"}"><b>Next action:</b> ${esc(row.next_action)}</section>
    <div class="row no-print">${prev ? `<a class="button-link" href="${ctx.base}/findings/${esc(prev.claim.claim_id)}">← Previous</a>` : ""}
      <a class="button-link" href="${ctx.base}/graph/${esc(c.claim_id)}">Explore claim graph</a>
      <a class="button-link" data-ask="${esc(ctx.sourceId)}|${esc(ctx.sys)}" href="#ask/${esc(ctx.cid)}/${esc(c.claim_id)}">Ask about this claim</a><span class="spacer"></span>
      ${next ? `<a class="button-link primary" href="${ctx.base}/findings/${esc(next.claim.claim_id)}">Next finding →</a>` : ""}</div></article>`;
}

function claimGraphTab(ctx, claimId) {
  const { rep } = ctx;
  const row = rep.claims.find((x) => x.claim.claim_id === claimId) || rep.claims[0];
  if (!row) return `<div class="empty">No claims.</div>`;
  const c = row.claim, f = row.finding || {};
  const kinds = [["document", "Client documents"], ["registry", "Registry records"], ["policy", "Policy"], ["unknown", "Invalid citations"]];
  return `<section class="panel stack"><header><div><h2>Claim graph</h2><p class="small muted">Follow the links from the client to the claim, the evidence behind its verdict, and the claims it depends on.
      The full case graph (accounts, money flows, registries) is on <a href="#graph/${esc(ctx.cid)}">Graph &amp; search</a>.</p></div></header>
    <label class="field" style="max-width:640px">Choose a claim<select id="graph-claim">${rep.claims.map((x) => `<option value="${esc(x.claim.claim_id)}" ${x === row ? "selected" : ""}>${esc(x.claim.claim_id)} · ${esc(x.claim.asserted_event)}</option>`).join("")}</select></label>
    <div class="graph-path">
      <section class="graph-node client"><h3>Client</h3><p>${esc(rep.client_name)}</p><p class="small muted">${esc(rep.client_id)}</p></section>
      <section class="graph-node claim ${esc(f.status || "none")}"><h3>Claim ${esc(c.claim_id)}</h3><p>${esc(c.asserted_event)}</p>${verdict(f.status)}</section>
      <div class="graph-branches">
        ${kinds.map(([k, label]) => { const recs = row.records.filter((x) => x.kind === k); return recs.length ? `<div class="graph-group"><h4>${esc(label)}</h4>${recs.map((x) =>
          `<section class="graph-node ev ${esc(k)}"><h3>${/^DOC\d+_S\d+$/.test(x.id) ? `<a href="#case/${esc(ctx.cid)}/${esc(x.id)}">${esc(x.id)}</a>` : esc(x.id)} · ${esc(x.source)}</h3>
            <p class="small">${esc(x.relationships.join(" · "))}</p>${x.text ? `<details><summary class="small">Read passage</summary><p class="small">${esc(x.text)}</p></details>` : ""}</section>`).join("")}</div>` : ""; }).join("")}
        ${row.linked.length ? `<div class="graph-group"><h4>Linked claims</h4>${row.linked.map((l) => `<section class="graph-node linked ${esc(l.status || "none")}">
          <h3><a href="${ctx.base}/graph/${esc(l.claim_id)}">${esc(l.claim_id)}</a> ${verdict(l.status)}</h3><p class="small">${esc(l.reasons.map((x) => x.text).join("; "))}</p></section>`).join("")}</div>` : ""}
        ${row.alerts.length ? `<div class="graph-group"><h4>Case alerts</h4>${row.alerts.map((a) => `<section class="graph-node alert"><h3>${esc(a.kind.replace(/_/g, " "))}</h3><p class="small">${esc(a.message)}</p></section>`).join("")}</div>` : ""}
        ${!row.records.length && !row.linked.length && !row.alerts.length ? `<p class="empty">No evidence has been linked to this claim.</p>` : ""}
      </div></div>
    <div class="graph-assessment"><p><b>Assessment</b> ${esc(f.rationale || "—")}</p><p><b>Next action</b> ${esc(row.next_action)}</p></div></section>`;
}

function sourcesTab(ctx) {
  const { rep } = ctx;
  return `<section class="panel"><header><div><h2>Source log</h2><p class="small muted">Every evidence id cited in a finding or raised by a case alert, and the claims that rely on it.</p></div></header>
    <div class="table-wrap"><table><thead><tr><th>ID</th><th>Type</th><th>Source</th><th>Content</th><th>Cited by</th></tr></thead>
    <tbody>${rep.source_log.map((x) => `<tr><td>${idLink(x.id, ctx.cid)}</td><td><span class="tag">${esc(x.kind)}</span></td>
      <td class="small">${esc(x.source)}${x.location ? `<div class="muted">${esc(x.location)}</div>` : ""}</td><td class="small">${esc(x.text)}</td>
      <td class="small">${x.cited_by.map((id) => claimLink(ctx, id)).join(", ") || (x.in_alerts.length ? `<span class="muted">alert: ${esc(x.in_alerts.join(", ").replace(/_/g, " "))}</span>` : "—")}</td></tr>`).join("")}</tbody></table></div></section>`;
}

function traceTab(ctx) {
  const st = ctx.r.state, agent = st.prompt_trace?.agent, rep = ctx.rep;
  return `<div class="stats">
      <div class="stat"><b>${rep.run.tool_calls}</b><span>Tool calls</span></div>
      ${rep.run.model_calls != null ? `<div class="stat"><b>${rep.run.model_calls}</b><span>Model calls</span></div>` : ""}
      <div class="stat"><b>${(rep.run.tokens || 0).toLocaleString()}</b><span>Tokens</span></div>
      <div class="stat"><b>$${Number(rep.run.cost_usd || 0).toFixed(4)}</b><span>Cost</span></div>
      <div class="stat"><b>${esc(rep.run.wall_s)}s</b><span>Wall time</span></div>
      <div class="stat"><b>${rep.gate.passed ? "Passed" : "Caught " + rep.gate.violations.length}</b><span>${esc(rep.gate.kind)}</span></div></div>
    ${st.gate_violations?.length ? `<div class="callout warn"><b>The ${agent ? "grounding gate" : "citation gate"} caught ${st.gate_violations.length} problem(s):</b><ul>${st.gate_violations.map((v) => `<li class="small">${esc(v)}</li>`).join("")}</ul></div>` : ""}
    ${agent ? agentTrace(agent, ctx.cid) : ""}
    ${st.tool_logs?.length && !agent ? `<section class="panel"><header><h2>Tool calls</h2><span class="muted small">${st.tool_logs.length} deterministic tool calls</span></header>
      <div class="tools-list">${st.tool_logs.map((t) => `<div class="toolcall"><span class="muted mono">#${t.step_idx}</span><code>${esc(t.tool_name)}</code>
        <div><div>${esc(t.output_summary)}</div><div class="muted small mono">${esc(JSON.stringify(t.arguments))}</div></div></div>`).join("")}</div></section>` : ""}
    ${st.draft_memo ? `<details class="panel"><summary>Memo written by the system during the run (Markdown)</summary>${md(st.draft_memo)}</details>` : ""}
    ${st.prompt_trace && Object.keys(st.prompt_trace).length ? `<details class="panel"><summary>${agent ? "Raw trace (plan, limits, system prompt, every step as JSON)" : "Prompt trace (what was sent to and returned by the model)"}</summary>
      <div class="stack">${Object.entries(st.prompt_trace).map(([k, v]) => `<details><summary class="small">${esc(k.replace(/_/g, " "))}</summary><pre class="json">${esc(typeof v === "string" ? v : JSON.stringify(v, null, 2))}</pre></details>`).join("")}</div></details>` : ""}`;
}

function scoringTab(ctx) {
  const { r } = ctx, st = r.state, sc = r.score;
  if (!sc) return `<div class="callout info">This is an officer case: it has no answer key, so there is nothing to score.</div>`;
  const details = Object.fromEntries(sc.claim_details.map((d) => [d.claim_id, d]));
  return `<div class="callout info">This tab compares the run with the answer key (the benchmark's gold labels). A real compliance report would not have one; it is here for evaluation.</div>
    <div class="stats"><div class="stat"><b>${sc.elvs_score.toFixed(1)}</b><span>ELVS vs answer key</span></div>
      <div class="stat"><b>${pct(sc.mean_S * (sc.mean_S <= 1 ? 100 : 1))}</b><span>Status (S)</span></div>
      <div class="stat"><b>${pct(sc.mean_E * (sc.mean_E <= 1 ? 100 : 1))}</b><span>Evidence (E)</span></div>
      <div class="stat"><b>${pct(sc.mean_A * (sc.mean_A <= 1 ? 100 : 1))}</b><span>Arithmetic (A)</span></div></div>
    ${st.findings.length < sc.num_gold_claims ? `<div class="callout bad"><b>The model returned findings for only ${st.findings.length} of ${sc.num_gold_claims} claims.</b> The missing claims count as wrong.</div>` : ""}
    <section class="panel"><header><h2>Findings vs answer key</h2></header>
      <ul class="findings">${st.findings.map((f) => findingCard(f, details[f.claim_id], ctx.spans, ctx.cid)).join("")}</ul></section>`;
}

/* Markdown renderer for the final report (headings, lists, tables, quotes); claim sections become cards. */
function briefHtml(src, cid) {
  const inl = (s) => inlineMd(s).replace(/(^|[\s(])_([^_]+)_(?=[\s).,;:]|$)/g, "$1<i>$2</i>")
    .replace(/\[((?:DOC\d+_S\d+))\]/g, (m, id) => `[<a class="mono" href="#case/${esc(cid)}/${id}">${id}</a>]`);
  const lines = String(src || "").split("\n");
  const out = []; let list = null, card = false, table = null;
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  const closeTable = () => { if (table) { out.push(`<div class="table-wrap"><table><thead><tr>${table[0].map((x) => `<th>${inl(x)}</th>`).join("")}</tr></thead><tbody>${table.slice(2).map((r) => `<tr>${r.map((x) => `<td>${inl(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`); table = null; } };
  const closeCard = () => { if (card) { out.push("</section>"); card = false; } };
  for (const raw of lines) {
    const line = raw.replace(/\s+$/, "");
    if (/^\|.*\|$/.test(line)) { closeList(); (table = table || []).push(line.slice(1, -1).split("|").map((x) => x.trim())); continue; }
    closeTable();
    let m;
    if ((m = line.match(/^- (.*)$/))) { if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; } out.push(`<li>${inl(m[1])}</li>`); continue; }
    if ((m = line.match(/^\d+\. (.*)$/))) { if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; } out.push(`<li>${inl(m[1])}</li>`); continue; }
    closeList();
    if (line.startsWith("### ")) {
      closeCard();
      const st = /Potential red flag$/.test(line) ? "potential_red_flag" : /Unresolved$/.test(line) ? "unresolved" : /Supported$/.test(line) ? "supported" : "none";
      out.push(`<section class="brief-claim ${st}"><h3>${inl(line.slice(4))}</h3>`); card = true;
    } else if (line.startsWith("## ")) { closeCard(); out.push(`<h2>${inl(line.slice(3))}</h2>`); }
    else if (line.startsWith("# ")) { closeCard(); out.push(`<h1>${inl(line.slice(2))}</h1>`); }
    else if (line.startsWith("> ")) out.push(`<blockquote>${inl(line.slice(2))}</blockquote>`);
    else if (line.trim()) out.push(`<p>${inl(line)}</p>`);
  }
  closeList(); closeTable(); closeCard();
  return `<div class="md">${out.join("")}</div>`;
}

function idLink(x, cid) {
  if (/^MOCK_/.test(x)) return OFFICER() ? `<span class="mono" title="Registry record">${esc(x)}</span>` : `<a class="mono" href="#registries">${esc(x)}</a>`;
  if (/^DOC\d+_S\d+$/.test(x)) return `<a class="mono" href="#case/${esc(cid)}/${esc(x)}">${esc(x)}</a>`;
  return `<span class="mono">${esc(x)}</span>`;
}
function alertHtml(q, cid) {
  const m = q.match(/^\[([a-z_-]+)\]\s*(.*?)(?:\s*\(source: (.*)\))?$/);
  if (!m) return esc(q);
  return `<span class="tag">${esc(m[1].replace(/[_-]/g, " "))}</span> ${esc(m[2])}${m[3] ? ` <span class="muted small">— ${m[3].split(", ").map((x) => idLink(x, cid)).join(", ")}</span>` : ""}`;
}
function agentStep(s, cid) {
  if (s.action === "tool_calls") return `<li><div class="small"><b>Step ${s.step}</b> · ${s.calls.length} tool call${s.calls.length > 1 ? "s" : ""}${s.thought ? ` — <i>${esc(s.thought)}</i>` : ""}</div>
    ${s.calls.map((c) => `<div class="toolcall"><span class="muted mono">${esc(c.call_id || "—")}</span><code>${esc(c.tool)}</code>
      <div><div>${c.duplicate ? '<span class="no">duplicate call skipped</span>' : esc(c.summary)}${c.check_id ? ` <span class="tag">${esc(c.check_id)}</span>` : ""}</div>
      <div class="muted small mono">${esc(JSON.stringify(c.arguments))}</div>
      ${c.evidence_ids?.length ? `<div class="small">returned ${c.evidence_ids.slice(0, 8).map((x) => idLink(x, cid)).join(" ")}${c.evidence_ids.length > 8 ? " …" : ""}</div>` : ""}</div></div>`).join("")}</li>`;
  if (s.action === "finish") return `<li><div class="small"><b>Step ${s.step}</b> · verdict ${verdict(s.status)}${s.check_id ? ` using <span class="tag">${esc(s.check_id)}</span>` : ""}${s.cited?.length ? ` citing ${s.cited.map((x) => idLink(x, cid)).join(" ")}` : ""}${s.thought ? ` — <i>${esc(s.thought)}</i>` : ""}</div>
    ${s.gate_problems?.length ? `<div class="callout bad small"><b>Grounding gate rejected this verdict:</b><ul>${s.gate_problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>` : `<div class="small ok">Grounding gate: passed</div>`}</li>`;
  if (s.action === "format_error") return `<li><div class="small no"><b>Step ${s.step}</b> · unreadable reply: ${esc(s.error)}</div><pre class="json">${esc(s.raw)}</pre></li>`;
  return `<li class="small muted"><b>Step ${s.step}</b> · ${esc(s.action.replace(/_/g, " "))}</li>`;
}
function agentTrace(a, cid) {
  const plan = a.plan || {};
  return `<section class="panel stack"><header><div><h2>Agent trace</h2>
      <p class="muted small">${esc((a.workflow || []).join(" → "))}. The ${esc(a.policy)} chose every tool call below; Python ran the tools, checked each citation and number, and recorded where every id came from.</p></div>
      <span class="muted small">RAG ${a.rag_passages} passages · graph ${a.graph?.nodes} nodes / ${a.graph?.edges} edges · ${a.llm_calls?.length || 0} model calls</span></header>
    <div class="table-wrap"><table><thead><tr><th>Claim</th><th>Playbook</th><th>Planned first steps</th><th>Watch for</th><th class="num">Steps</th><th class="num">Tools</th><th>Outcome</th></tr></thead>
      <tbody>${(a.tasks || []).map((t) => { const p = plan[t.claim_id] || {};
        return `<tr><td class="mono small">${esc(t.claim_id)}</td><td><span class="tag">${esc(SOURCE_TYPE[p.playbook] || p.playbook || "—")}</span></td>
          <td class="small">${esc((p.first_steps || []).join("; ") || (p.added_by ? "(added by coverage check)" : "—"))}</td><td class="small">${esc(p.watch_for || "—")}</td>
          <td class="num">${t.steps.length}</td><td class="num">${t.tool_calls}</td>
          <td class="small ${t.downgraded || /stopped|failed|exhausted|malformed/.test(t.stop_reason) ? "no" : ""}">${esc(t.stop_reason)}${t.revisions ? ` · ${t.revisions} revision` : ""}</td></tr>`; }).join("")}</tbody></table></div>
    ${(a.tasks || []).map((t) => `<details class="doc"><summary><span class="mono">${esc(t.claim_id)}</span><span class="muted small">${t.steps.length} steps · ${t.tool_calls} tool calls</span><span class="spacer"></span><span class="small">${esc(t.stop_reason)}</span></summary>
      <div class="doc-body"><ol class="steps">${t.steps.map((s) => agentStep(s, cid)).join("")}</ol></div></details>`).join("")}
  </section>`;
}

function findingCard(f, d, spans, cid) {
  const c = f.extracted_claim, ac = f.arithmetic_check;
  const wrong = d && d.predicted_status !== d.gold_status;
  return `<li class="finding ${esc(f.status)}">
    <div class="top"><b>${esc(f.claim_id)}</b>${verdict(f.status)}<span class="tag">${esc(SOURCE_TYPE[c.source_type] || c.source_type)}</span>
      <span class="spacer"></span>${d ? `<span class="${d.joint_pass ? "ok" : "no"} small">${d.joint_pass ? "✓ matches answer key" : "✗ " + (wrong ? "expected " + (STATUS_LABEL[d.gold_status] || d.gold_status) : "evidence or arithmetic wrong")}</span>` : ""}</div>
    <h3>${esc(c.asserted_event)}</h3>
    <div class="meta"><span>${esc((c.persons_entities || []).join(" · "))}</span><span>${esc(c.time_period)}</span>${c.amount != null ? `<span>${esc(hkd(c.amount))}</span>` : ""}</div>
    ${f.rationale ? `<p class="rationale">${esc(f.rationale)}</p>` : ""}
    ${f.cited_span_ids.map((sid) => { const s = spans[sid];
      return s ? `<div class="quote"><span class="src"><a href="#case/${esc(cid)}/${esc(sid)}">${esc(sid)}</a> · ${esc(s.doc_title)}</span>${esc(s.text)}</div>`
               : `<div class="quote missing"><span class="src">${esc(sid)}</span>Cited span does not exist in the client packet.</div>`; }).join("")}
    ${f.missing_evidence_explanation ? `<div class="quote missing"><span class="src">Missing evidence</span>${esc(f.missing_evidence_explanation)}</div>` : ""}
    ${ac ? `<dl class="kv small"><dt>Arithmetic check</dt><dd>${esc(ac.check_name)}</dd><dt>Expected / observed</dt><dd>${esc(Number(ac.expected_value).toLocaleString())} / ${esc(Number(ac.observed_value).toLocaleString())} (${esc(ac.relative_diff_pct)}% diff, ${ac.within_tolerance ? '<span class="ok">within ±5%</span>' : '<span class="no">outside ±5%</span>'})</dd><dt>Formula</dt><dd class="mono">${esc(ac.formula_used)}</dd></dl>` : ""}
    ${d ? `<div class="scoreline"><span>Status ${d.S_i ? "✓" : "✗"}</span><span>Evidence ${d.E_i ? "✓" : "✗"}</span><span>Arithmetic ${d.A_i ? "✓" : "✗"}</span><span>Expected: ${esc(STATUS_LABEL[d.gold_status] || d.gold_status)}</span></div>` : ""}
  </li>`;
}

/* ------------------------------------------------------------------ Registries */
ROUTES.registries = async () => {
  const R = S.registries || (S.registries = await api("/registries"));
  VIEW().innerHTML = `
    <div class="page-heading"><h1>Registries & policy</h1><p>The mock Hong Kong reference data the tools check claims against. All records are synthetic.</p></div>
    <section class="panel"><header><h2>Company registry</h2><span class="muted small">Version ${esc(R.companies.registry_version)}</span></header>
      <div class="table-wrap"><table><thead><tr><th>CR no.</th><th>Company</th><th>Incorporated</th><th>Status</th><th>Business</th><th>Directors</th><th>Anomalies</th></tr></thead>
      <tbody>${R.companies.companies.map((c) => `<tr><td class="mono small">${esc(c.cr_number)}</td><td><b>${esc(c.company_name_en)}</b><div class="muted small">${esc(c.company_name_zh || "")}</div></td>
        <td class="small">${esc(c.incorporation_date)}</td><td><span class="tag">${esc(c.company_status)}</span></td><td class="small">${esc(c.business_nature)}</td>
        <td class="small">${esc((c.directors || []).join(", "))}</td><td class="small ${c.filing_anomalies?.length ? "no" : "muted"}">${esc((c.filing_anomalies || []).join("; ") || "None")}</td></tr>`).join("")}</tbody></table></div></section>
    <section class="panel"><header><h2>Land registry</h2><span class="muted small">Version ${esc(R.properties.registry_version)}</span></header>
      <div class="table-wrap"><table><thead><tr><th>Property</th><th>Address</th><th>Owner</th><th>Acquired</th><th>Sold</th><th>Mortgage</th><th>Encumbrances</th></tr></thead>
      <tbody>${R.properties.properties.map((p) => `<tr><td class="mono small">${esc(p.property_id)}<div class="muted">${esc(p.lot_number || "")}</div></td><td class="small">${esc(p.address)}</td>
        <td class="small">${esc(p.current_registered_owner)}${p.previous_owner ? `<div class="muted">prev. ${esc(p.previous_owner)}</div>` : ""}</td>
        <td class="small">${esc(p.acquisition_date || "—")}<div class="muted">${esc(hkd(p.acquisition_price_hkd))}</div></td>
        <td class="small">${esc(p.sale_date || "—")}${p.sale_price_hkd ? `<div class="muted">${esc(hkd(p.sale_price_hkd))}</div>` : ""}</td>
        <td class="small">${esc(p.mortgage_lender || "—")}${p.mortgage_principal_hkd ? `<div class="muted">${esc(hkd(p.mortgage_principal_hkd))}</div>` : ""}</td>
        <td class="small">${esc((p.encumbrances || []).join("; "))}</td></tr>`).join("")}</tbody></table></div></section>
    <section class="panel stack"><header><div><h2>AML / SoW policy excerpts</h2><p class="muted small">${esc(R.policies.disclaimer || "")}</p></div></header>
      ${R.policies.policies.map((p) => `<details class="doc"><summary><span>${esc(p.title)}</span><span class="muted small mono">${esc(p.policy_id)}</span></summary>
        <div class="doc-body"><p class="muted small">${esc(p.source_ref || "")}</p><p>${esc(p.text)}</p></div></details>`).join("")}</section>`;
};

/* ------------------------------------------------------------------ Tools */
const TOOL_HELP = {
  parse_document: ["Read a client document's text, evidence spans and structured fields.", { doc_type: "payslip" }],
  lookup_company: ["Look up a company and check that it existed when the client says they started working there.", { company_name: "Pacific Quantum Logistics Limited", claimed_employment_start_year: 2015 }],
  lookup_property: ["Look up a property and check the client is (or was) the registered owner.", { address_query: "YOHO Town", expected_owner_or_vendor: "CLIENT_HK_003" }],
  calc_wealth_timeline: ["Deterministic calculator: post-tax savings, net sale proceeds and purchase funding gap.", { annual_gross_salary_hkd: 1800000, annual_tax_payable_hkd: 240000, tenure_years: 3, assumed_savings_rate: 0.35, claimed_accumulated_savings_hkd: 1650000, property_sale_gross_hkd: 7600000, redeemed_mortgage_hkd: 3100000, property_purchase_price_hkd: 14500000, new_mortgage_principal_hkd: 8700000 }],
  check_consistency: ["Compare a claimed number with a document number (±5% tolerance).", { check_name: "Declared salary vs IRD assessment", claimed_value: 1800000, evidence_value: 1800000 }],
  search_policy: ["Search the AML / source-of-wealth policy excerpts.", { query: "property sale proceeds source of wealth", top_k: 2 }],
  search_documents: ["Agent tool · RAG: BM25 search over the case's citable passages.", { query: "net sale proceeds" }],
  read_document: ["Agent tool: one document's spans, fields and uncited lines.", { evidence_id: "DOC1_IRD_2023_24" }],
  graph_lookup: ["Agent tool · knowledge graph: an entity and all its relations, with provenance.", { entity: "CLIENT_HK_003" }],
  graph_path: ["Agent tool · knowledge graph: shortest registry / money link between two entities.", { source: "CLIENT_HK_003", target: "YOHO Town" }],
  trace_funds: ["Agent tool · knowledge graph: the client's accounts, dated credits/debits and unexplained credits.", {}],
  read_playbook: ["Agent tool: load a verification playbook (skill).", { source_type: "employment" }],
};

ROUTES.tools = async () => {
  const [cases, status] = await Promise.all([getCases(), getStatus()]);
  VIEW().innerHTML = `
    <div class="page-heading"><h1>Verification tools</h1><p>Try the tools the systems call: the six verification tools, plus the agent's retrieval and knowledge-graph tools. They are plain Python: no AI involved, same input always gives the same output.</p></div>
    <div class="split">
      <form class="panel stack" id="tool-form">
        <label class="field">Case<select name="case">${cases.map((c) => `<option value="${esc(c.case_id)}">${esc(c.case_id)} · ${esc(c.client_name)}</option>`).join("")}</select></label>
        <label class="field">Tool<select name="tool"><optgroup label="Verification tools">${status.tools.map((t) => `<option>${esc(t)}</option>`).join("")}</optgroup>
          <optgroup label="Agent tools (RAG + knowledge graph)">${(status.agent_tools || []).map((t) => `<option>${esc(t)}</option>`).join("")}</optgroup></select><span class="help" id="tool-help"></span></label>
        <label class="field">Arguments (JSON)<textarea name="args" class="mono" rows="11" spellcheck="false"></textarea></label>
        <button type="submit" class="primary big">Run tool</button>
      </form>
      <section class="panel"><header><h2>Output</h2><span class="muted small" id="tool-meta"></span></header><pre class="json" id="tool-out">Run a tool to see its output.</pre></section>
    </div>`;
  const form = $("#tool-form");
  const fill = () => { const [help, ex] = TOOL_HELP[form.tool.value] || ["", {}]; $("#tool-help").textContent = help; form.args.value = JSON.stringify(ex, null, 2); };
  form.tool.onchange = fill; fill();
  form.onsubmit = async (e) => {
    e.preventDefault();
    let args;
    try { args = JSON.parse(form.args.value || "{}"); } catch (err) { toast("Arguments are not valid JSON: " + err.message, true); return; }
    try {
      const r = await post("/tool", { case_id: form.case.value, tool: form.tool.value, args });
      $("#tool-out").textContent = JSON.stringify(r.output, null, 2);
      $("#tool-meta").textContent = `${r.latency_ms} ms`;
    } catch (err) { $("#tool-out").textContent = "Error: " + err.message; $("#tool-meta").textContent = ""; }
  };
};

/* ------------------------------------------------------------------ Graph & search */
const NODE_TYPE = {
  client: "Client", company: "Company", property: "Property", account: "Bank account", transaction: "Transaction",
  document: "Document", claim: "Claim", person: "Person", institution: "Bank / institution", security: "Security",
};
const COL = { claim: 0.06, document: 0.27, client: 0.47, account: 0.6, security: 0.6, transaction: 0.76, company: 0.74, property: 0.74, person: 0.93, institution: 0.93 };

function layoutGraph(nodes, edges, W, H) {
  // Deterministic force layout seeded by type columns (no randomness: same graph, same picture).
  const idx = Object.fromEntries(nodes.map((n, i) => [n.id, i]));
  const byCol = {};
  nodes.forEach((n) => (byCol[COL[n.type] ?? 0.5] ||= []).push(n));
  Object.entries(byCol).forEach(([x, ns]) => ns.forEach((n, i) => { n.x = +x * W; n.y = ((i + 1) / (ns.length + 1)) * H; n.hx = +x * W; }));
  const links = edges.map((e) => [idx[e.src], idx[e.dst], e.rel === "MENTIONS" ? 0.15 : 1]).filter((l) => l[0] != null && l[1] != null);
  for (let it = 0; it < 420; it++) {
    const t = 1 - it / 420, f = nodes.map(() => [0, 0]);
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      let dx = nodes[i].x - nodes[j].x, dy = nodes[i].y - nodes[j].y; const d2 = Math.max(dx * dx + dy * dy, 25), d = Math.sqrt(d2);
      const rep = 9000 / d2; f[i][0] += (dx / d) * rep; f[i][1] += (dy / d) * rep; f[j][0] -= (dx / d) * rep; f[j][1] -= (dy / d) * rep;
    }
    for (const [a, b, w] of links) {
      const dx = nodes[b].x - nodes[a].x, dy = nodes[b].y - nodes[a].y, d = Math.max(Math.hypot(dx, dy), 1), k = ((d - 150) / d) * 0.035 * w;
      f[a][0] += dx * k; f[a][1] += dy * k; f[b][0] -= dx * k; f[b][1] -= dy * k;
    }
    nodes.forEach((n, i) => {
      f[i][0] += (n.hx - n.x) * 0.05; f[i][1] += (H / 2 - n.y) * 0.002;
      n.x = Math.min(W - 70, Math.max(70, n.x + Math.max(-30, Math.min(30, f[i][0])) * t * 3));
      n.y = Math.min(H - 26, Math.max(26, n.y + Math.max(-30, Math.min(30, f[i][1])) * t * 3));
    });
  }
}

function renderFullNetwork(G, cid, showMentions) {
  const W = 1120, H = 600;
  const edges = G.edges.filter((e) => showMentions || e.rel !== "MENTIONS");
  const linked = new Set(edges.flatMap((e) => [e.src, e.dst]));
  const nodes = G.nodes.filter((n) => linked.has(n.id)).map((n) => ({ ...n }));
  layoutGraph(nodes, edges, W, H);
  const pos = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const short = (s, n = 26) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  // a node is flagged when a schema risk rule cites it (or it carries a risk property such as a sanctions hit)
  const cited = new Set(G.alerts.flatMap((a) => a.provenance.map((p) => p.replace(/^MOCK_(COMPANY|LAND)_REGISTRY:/, ""))));
  const flagged = (n) => cited.has(n.id) || (n.props.sanctions_hits || []).length || n.props.unexplained
    || (n.props.in_registry === false && (n.type === "property" || n.props.jurisdiction === "HK"))
    || (n.props.filing_anomalies || []).length || /dissolved|struck/i.test(n.props.status || "");
  const svg = `<svg class="kg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Knowledge graph for ${esc(cid)}">
    <defs><marker id="arr" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="kg-arrow"/></marker></defs>
    ${Object.values(edges.reduce((g, e) => { const k = [e.src, e.dst].sort().join("|");
        (g[k] ||= { ...e, rels: [] }).rels.push(e.rel); return g; }, {})).map((e, i) => { const a = pos[e.src], b = pos[e.dst]; if (!a || !b) return "";
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.max(Math.hypot(dx, dy), 1), r = 13;
      return `<g class="kg-edge ${e.rel === "MENTIONS" ? "weak" : ""} ${/ASSERTS/.test(e.rel) ? "claim" : ""}" data-i="${i}" data-src="${esc(e.src)}" data-dst="${esc(e.dst)}">
        <line x1="${a.x + (dx / d) * r}" y1="${a.y + (dy / d) * r}" x2="${b.x - (dx / d) * r}" y2="${b.y - (dy / d) * r}" marker-end="url(#arr)"/>
        ${e.rel !== "MENTIONS" ? `<text x="${(a.x + b.x) / 2}" y="${(a.y + b.y) / 2 - 3}">${esc([...new Set(e.rels)].map((r) => r.replace(/_/g, " ").toLowerCase()).join(" · "))}</text>` : ""}</g>`; }).join("")}
    ${nodes.map((n) => `<g class="kg-node t-${esc(n.type)} ${flagged(n) ? "flag" : ""}" data-id="${esc(n.id)}" tabindex="0" role="button" aria-label="Inspect ${esc(n.label)}" transform="translate(${n.x},${n.y})">
      <circle r="${n.type === "client" ? 16 : n.type === "transaction" || n.type === "person" ? 9 : 12}"/>
      <text y="${n.type === "client" ? 30 : 25}">${esc(short(n.type === "claim" ? n.label.replace(/^DEV_\d+_/, "") : n.label))}</text></g>`).join("")}
  </svg>`;
  return { svg, nodes };
}

ROUTES.graph = async (cid, focus) => {
  const officer = OFFICER();
  const cases = (await getCases()).filter((c) => !officer || !isTwinCase(c.case_id) || c.case_id === cid);
  cid = cid && cases.some((c) => c.case_id === cid) ? cid : cases[0].case_id;
  const [G, { packet }] = await Promise.all([api("/graph/" + encodeURIComponent(cid)), getCase(cid)]);
  const showMentions = S.graphMentions || false;
  const { svg, nodes } = renderFullNetwork(G, cid, showMentions);
  VIEW().innerHTML = `
    <div class="page-heading row"><div><h1>Knowledge graph & search</h1>
      <p>${officer ? "The client's people, companies, properties, accounts and money flows, linked to the document or registry record each link comes from. Use search to find any passage in the client's documents or the AML policy."
        : "What System D's agent can query. The graph is built by Python from the documents and the mock registries, and every edge keeps the span or registry record it came from. Search is the BM25 retriever over the citable passages."}</p></div></div>
    <div class="row"><label class="field" style="min-width:260px">Case<select id="g-case">${cases.map((c) => `<option value="${esc(c.case_id)}" ${c.case_id === cid ? "selected" : ""}>${esc(c.case_id)} · ${esc(c.client_name)}</option>`).join("")}</select></label>
      <span class="spacer"></span><span class="muted small" style="margin-top:22px">${G.stats.nodes} nodes · ${G.stats.edges} edges</span></div>
    ${G.alerts.length ? `<section class="panel"><header><h2>Alerts from the graph</h2><span class="muted small">Computed without a model</span></header>
      <ul class="alerts">${G.alerts.map((a) => `<li><span class="sev ${esc(a.severity || "")}">${esc(a.rule_id || "")} · ${esc(a.severity || "")}</span> <span class="tag">${esc(a.kind.replace(/_/g, " "))}</span> ${esc(a.message)} <span class="muted small">— ${a.provenance.map((x) => idLink(x, cid)).join(", ")}</span>${a.rationale ? `<div class="small muted">Why it matters: ${esc(a.rationale)}</div>` : ""}</li>`).join("")}</ul>
      <p class="small muted research-only">Rules come from the approved schema (<code>data/kg_schema.json</code>, version ${esc(G.stats?.schema_version || "?")}); relations the schema does not allow are refused (${G.stats?.rejected_by_schema ?? 0} refused for this case).</p></section>`
      : `<div class="callout good">No graph alerts were generated for the available data. This does not establish that every item has been verified.</div>`}
    <section class="panel relationship-explorer stack"><header><div><h2>Explore relationships</h2><p class="small muted">Choose an item to see its recorded connections and sources. Select a connected item to follow the trail.</p></div></header>
      <label class="field">Focus on<select id="graph-entity">${G.nodes.map((n) => `<option value="${esc(n.id)}">${esc(n.label)} · ${esc(NODE_TYPE[n.type] || n.type)}</option>`).join("")}</select></label>
      <div id="graph-focus-map"></div></section>
    <details class="panel advanced-network"><summary>Full network (advanced)</summary><p class="small muted">This overview can be crowded for cases with many connections. Choose a node to inspect it above.</p>
      <label class="check"><input type="checkbox" id="g-mentions" ${showMentions ? "checked" : ""}><span>Show document mentions</span></label><div class="kg-wrap">${svg}
        <div class="kg-legend">${Object.entries(NODE_TYPE).filter(([t]) => nodes.some((n) => n.type === t)).map(([t, l]) => `<span><i class="t-${t}"></i>${esc(l)}</span>`).join("")}<span><i class="flag"></i>Flagged</span>
          ${showMentions ? "" : `<span>Documents are hidden; their spans appear as sources below. Tick <b>Show document mentions</b> to draw them.</span>`}</div></div></details>
    <details class="panel graph-details"><summary>Item properties and complete relationship list</summary><div class="stack" id="g-detail"><p class="muted">Select an item to see its properties and relations.</p></div></details>
    <section class="panel stack"><header><div><h2>${officer ? "Search documents and policy" : "Retrieval (RAG) search"}</h2><p class="muted small">${officer ? "Keyword search over this client's documents and the AML / source-of-wealth policy excerpts." : "The same index the agent's <code>search_documents</code> and <code>search_policy</code> tools use."}</p></div></header>
      <form class="row" id="rag-form"><input type="search" name="q" placeholder="e.g. net sale proceeds, 1,500,000, cashier order" style="flex:1;min-width:240px" value="${esc(S.ragQuery || "")}">
        <select name="kind"><option value="all">Documents + policy</option><option value="document">Documents</option><option value="policy">Policy</option></select>
        <button class="primary" type="submit">Search</button></form>
      <div id="rag-out"></div></section>`;
  $("#g-case").onchange = (e) => { location.hash = "graph/" + e.target.value; };
  $("#g-mentions").onchange = (e) => { S.graphMentions = e.target.checked; ROUTES.graph(cid, focus); };
  const select = (id) => {
    const n = G.nodes.find((x) => x.id === id); if (!n) return;
    $("#graph-entity").value = id;
    const connected = G.edges.filter((e) => e.src === id || e.dst === id);
    const byId = Object.fromEntries(G.nodes.map((node) => [node.id, node]));
    const cards = connected.map((e) => {
      const outgoing = e.src === id, otherId = outgoing ? e.dst : e.src, other = byId[otherId];
      const relation = esc(e.rel.replace(/_/g, " ").toLowerCase());
      return `<article class="relationship-card"><div class="relationship-direction">${outgoing ? "From this item" : "To this item"} · ${relation}</div><button type="button" class="relationship-target" data-focus-node="${esc(otherId)}">${esc(other?.label || otherId)} <span aria-hidden="true">→</span></button><div class="small muted">${esc(NODE_TYPE[other?.type] || other?.type || "Item")}</div>${(e.provenance || []).length ? `<div class="small relationship-source">Source: ${e.provenance.map((x) => idLink(x, cid)).join(", ")}</div>` : `<div class="small muted">No source reference recorded</div>`}</article>`;
    });
    $("#graph-focus-map").innerHTML = `<div class="relationship-focus"><span class="tag">${esc(NODE_TYPE[n.type] || n.type)}</span><strong>${esc(n.label)}</strong><span class="small muted">${connected.length} recorded connection${connected.length === 1 ? "" : "s"}</span></div>${cards.length ? `<div class="relationship-grid">${cards.slice(0, 6).join("")}</div>${cards.length > 6 ? `<details class="more-relationships"><summary>Show ${cards.length - 6} more connections</summary><div class="relationship-grid">${cards.slice(6).join("")}</div></details>` : ""}` : `<p class="muted small">No connections recorded for this item.</p>`}`;
    $$("#graph-focus-map [data-focus-node]").forEach((button) => { button.onclick = () => select(button.dataset.focusNode); });
    $$(".kg-node").forEach((g) => g.classList.toggle("sel", g.dataset.id === id));
    $$(".kg-edge").forEach((g) => g.classList.toggle("hi", g.dataset.src === id || g.dataset.dst === id));
    const rels = G.edges.filter((e) => e.src === id || e.dst === id);
    const label = (x) => { const m = G.nodes.find((k) => k.id === x); return m ? m.label : x; };
    const simple = (v) => (Array.isArray(v) ? v.length > 0 && typeof v[0] !== "object" : v != null && v !== "" && typeof v !== "object");
    const props = Object.fromEntries(Object.entries(n.props).filter(([, v]) => simple(v)));
    const balances = n.props.balances || [], notes = n.props.notes || [];
    $("#g-detail").innerHTML = `<div><span class="tag">${esc(NODE_TYPE[n.type] || n.type)}</span> <span class="mono small muted">${esc(n.id)}</span></div>
      <h2>${esc(n.label)}</h2>
      ${n.props.unexplained ? `<div class="callout bad small">Unexplained credit: not linked to any declared source of wealth.</div>` : ""}
      ${n.props.in_registry === false ? `<div class="callout warn small">No match found in the project’s mock registry; check an authoritative source.</div>` : ""}
      ${fieldsKv(props)}
      ${balances.length ? `<div class="small"><b>Balances</b>${balances.map((b) => `<div>${esc(b.date)} · ${esc(b.description)}: ${esc(hkd(b.amount_hkd))} — ${idLink(b.span, cid)}</div>`).join("")}</div>` : ""}
      ${notes.length ? `<div class="small"><b>Statement notes</b>${notes.map((b) => `<div>${esc(b.text)} — ${idLink(b.span, cid)}</div>`).join("")}</div>` : ""}
      <div><b class="small">Relations (${rels.length})</b><ul class="rels">${rels.map((e) => `<li><span class="mono small">${e.src === id ? "→" : "←"}</span> <b class="small">${esc(e.rel.replace(/_/g, " ").toLowerCase())}</b>
        <a href="#" data-go="${esc(e.src === id ? e.dst : e.src)}">${esc(label(e.src === id ? e.dst : e.src))}</a>
        ${e.provenance.length ? `<div class="muted small">source: ${e.provenance.map((x) => idLink(x, cid)).join(", ")}</div>` : ""}</li>`).join("")}</ul></div>`;
    $$("#g-detail [data-go]").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); select(a.dataset.go); }));
  };
  $("#graph-entity").onchange = (e) => select(e.target.value);
  $$(".kg-node").forEach((g) => { g.onclick = () => select(g.dataset.id); g.onkeydown = (e) => { if (e.key === "Enter") select(g.dataset.id); }; });
  select(focus && G.nodes.some((n) => n.id === focus) ? focus : G.client_id);
  const rf = $("#rag-form");
  rf.onsubmit = async (e) => {
    e.preventDefault();
    S.ragQuery = rf.q.value;
    try {
      const r = await post("/search", { case_id: cid, query: rf.q.value, kind: rf.kind.value });
      $("#rag-out").innerHTML = r.hits.length ? `<ol class="hits">${r.hits.map((h) => `<li><div class="small"><b>${h.kind === "document" ? idLink(h.id, cid) : esc(h.id)}</b> · ${esc(h.title)}${h.section ? " · " + esc(h.section) : ""}
          <span class="muted">${officer ? "" : `score ${h.score} · `}matched ${esc(h.matched_terms.join(", "))}</span></div><div class="quote">${esc(h.text)}</div></li>`).join("")}</ol>`
        : `<p class="muted">No passage matched "${esc(r.query)}". BM25 is lexical: try the words the documents use.</p>`;
    } catch (err) { toast(err.message, true); }
  };
  if (S.ragQuery) rf.requestSubmit();
};

/* ------------------------------------------------------------------ Settings */
/* ------------------------------------------------------------------ Ask (MedScout-style case assistant) */
function askSuggestions(claim, row) {
  if (!claim) return ["Summarise the main risks in this case.", "Which claims are not supported, and why?",
    "Trace where the client's money came from.", "What should I ask the client for?"];
  const id = claim.claim_id, st = row?.finding?.status;
  const out = [st === "potential_red_flag" ? `Why is ${id} a red flag?` : st === "unresolved" ? `What document would resolve ${id}?` : `What evidence supports ${id}?`,
    `Check the numbers in ${id} against the documents.`, `Which other claims depend on ${id}?`];
  const ent = (claim.persons_entities || []).find((e) => /limited|ltd|inc|llc|bank|flat|tower/i.test(e));
  if (ent) out.push(`What do the registries and the knowledge graph say about ${ent}?`);
  else out.push(`What should I ask the client about ${id}?`);
  return out;
}

ROUTES.ask = async (cid, claimId = "") => {
  const officer = OFFICER();
  let [cases, status, runs] = await Promise.all([getCases(), getStatus(), allResults()]);
  if (officer) { cases = cases.filter((c) => !isTwinCase(c.case_id) || c.case_id === cid); runs = runs.filter(officerUsable); }
  if (!cid || !cases.some((c) => c.case_id === cid)) cid = cases[0].case_id;
  const { gold } = await getCase(cid);
  const claims = gold.gold_claims.map((g) => g.gold_claim);
  let caseRuns = runs.filter((r) => r.case_id === cid && !r.system.startsWith("C_no"));
  if (officer) caseRuns = onePerSource(caseRuns);
  const key = cid;
  const chat = S.ask.chats[key] = S.ask.chats[key] || { messages: [], run: null, model: null };
  if (chat.run && !caseRuns.some((r) => `${r.sourceId}|${r.system}` === chat.run)) chat.run = null;  // e.g. a simulated run picked in Research mode
  if (chat.run === null) { const b = bestRun(caseRuns); chat.run = b ? `${b.sourceId}|${b.system}` : ""; }
  const models = status.models || {};
  if (!chat.model) chat.model = Object.values(models).find((m) => m.ready)?.key || "offline";
  let rep = null;
  if (chat.run) {
    const [src, sys] = chat.run.split("|");
    try { rep = (await api(`/report/${encodeURIComponent(src)}/${encodeURIComponent(sys)}/${encodeURIComponent(cid)}`)).report; } catch { chat.run = ""; }
  }
  const focusClaim = claims.find((c) => c.claim_id === claimId) || null;
  const row = rep?.claims.find((r) => r.claim.claim_id === claimId);
  const modelOpts = [["offline", "Offline: retrieval only (no AI)", true], ...Object.values(models).map((m) => [m.key, `${m.model_id} · ${m.kind === "local" ? "local" : "API"}${m.ready ? "" : " (not ready)"}`, m.ready])];

  VIEW().innerHTML = `
    <div class="page-heading"><h1>Ask</h1><p>Dig into a case or one specific claim. The assistant looks things up with the ${officer ? "screening agent's" : "same"} tools${officer ? "" : " as the System D agent"}
      (document search, knowledge graph, registries, consistency checks, policy) and every id it cites is checked against what it actually saw.</p></div>
    <div class="ask-layout">
      <aside class="panel stack ask-side">
        <label class="field">Case<select id="ask-case">${cases.map((c) => `<option value="${esc(c.case_id)}" ${c.case_id === cid ? "selected" : ""}>${esc(c.case_id)} · ${esc(c.client_name)}</option>`).join("")}</select></label>
        <label class="field">Claim in focus<select id="ask-claim"><option value="">Whole case</option>${claims.map((c) => `<option value="${esc(c.claim_id)}" ${c.claim_id === claimId ? "selected" : ""}>${esc(c.claim_id)} · ${esc(c.asserted_event.slice(0, 70))}</option>`).join("")}</select></label>
        <label class="field">Findings from<select id="ask-run"><option value="">No run (documents only)</option>${caseRuns.map((r) => { const v = `${r.sourceId}|${r.system}`;
          return `<option value="${esc(v)}" ${v === chat.run ? "selected" : ""}>${officer ? esc(screeningLabel(r)) : `${esc(sysName(r.system))} · ${esc(r.sourceLabel)}`}</option>`; }).join("")}</select>
          <span class="help">The assistant sees this ${officer ? "screening's" : "run's"} verdicts, evidence, linked claims and next actions.</span></label>
        <label class="field">Model<select id="ask-model">${modelOpts.map(([k, l]) => `<option value="${esc(k)}" ${k === chat.model ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
          <span class="help">Local Qwen takes 1-3 minutes per answer. <a href="#connection">Model connection</a></span></label>
        ${focusClaim ? `<div class="ask-focus ${esc(row?.finding?.status || "none")}"><div class="row small"><b class="mono">${esc(focusClaim.claim_id)}</b><span class="spacer"></span>${verdict(row?.finding?.status)}</div>
          <p class="small">${esc(focusClaim.asserted_event)}</p>
          ${rep && row ? `<a class="small" href="#report/${esc(chat.run.split("|")[0])}/${esc(chat.run.split("|")[1])}/${esc(cid)}/findings/${esc(focusClaim.claim_id)}">Open finding →</a>` : ""}</div>` : ""}
        ${chat.messages.length ? `<button type="button" class="small" id="ask-clear">Clear conversation</button>` : ""}
      </aside>
      <section class="panel ask-main">
        <div class="ask-thread" id="ask-thread">${chat.messages.length ? chat.messages.map((m) => askBubble(m, cid)).join("") :
          `<div class="ask-empty"><h2>${focusClaim ? `Ask about ${esc(focusClaim.claim_id)}` : `Ask about ${esc(cid)}`}</h2><p class="muted small">Try one of these:</p></div>`}</div>
        <div class="ask-suggest">${askSuggestions(focusClaim, row).map((q) => `<button type="button" class="small" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>
        <form id="ask-form" class="ask-form"><textarea id="ask-input" rows="2" placeholder="Ask a question about this ${focusClaim ? "claim" : "case"}… (Enter to send, Shift+Enter for a new line)"></textarea>
          <button type="submit" class="primary" id="ask-send" ${S.ask.busy ? "disabled" : ""}>Ask</button></form>
      </section>
    </div>`;

  const go = (c = cid, cl = claimId) => { location.hash = `ask/${c}${cl ? "/" + cl : ""}`; };
  $("#ask-case").onchange = (e) => go(e.target.value, "");
  $("#ask-claim").onchange = (e) => go(cid, e.target.value);
  $("#ask-run").onchange = (e) => { chat.run = e.target.value; route(); };
  $("#ask-model").onchange = (e) => { chat.model = e.target.value; };
  if ($("#ask-clear")) $("#ask-clear").onclick = () => { chat.messages = []; route(); };
  const input = $("#ask-input");
  input.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#ask-form").requestSubmit(); } };
  $$("[data-q]").forEach((b) => b.onclick = () => { input.value = b.dataset.q; $("#ask-form").requestSubmit(); });
  const thread = $("#ask-thread");
  thread.scrollTop = thread.scrollHeight;
  $("#ask-form").onsubmit = async (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q || S.ask.busy) return;
    const history = chat.messages.map((m) => ({ role: m.role, content: m.content }));
    chat.messages.push({ role: "user", content: q, focus: claimId });
    input.value = "";
    S.ask.busy = true;
    $("#ask-send").disabled = true;
    if ($(".ask-empty")) $(".ask-empty").remove();
    thread.insertAdjacentHTML("beforeend", askBubble(chat.messages[chat.messages.length - 1], cid) +
      `<div class="ask-msg assistant pending" id="ask-pending"><span class="ask-spinner"></span> Looking into it… <span id="ask-timer">0s</span></div>`);
    thread.scrollTop = thread.scrollHeight;
    const t0 = Date.now();
    const timer = setInterval(() => { const el = $("#ask-timer"); if (el) el.textContent = Math.round((Date.now() - t0) / 1000) + "s"; }, 1000);
    const [src, sys] = (chat.run || "|").split("|");
    try {
      const r = await post("/ask", { case_id: cid, claim_id: claimId, source: src || null, system: sys || null, model: chat.model, question: q, history });
      chat.messages.push({ role: "assistant", content: r.answer, meta: r });
    } catch (err) {
      chat.messages.push({ role: "assistant", content: "", error: err.message });
    } finally {
      clearInterval(timer);
      S.ask.busy = false;
      if (location.hash.startsWith("#ask")) route();
    }
  };
};

function askBubble(m, cid) {
  if (m.role === "user") return `<div class="ask-msg user">${m.focus ? `<span class="tag">${esc(m.focus)}</span> ` : ""}${esc(m.content)}</div>`;
  if (m.error) return `<div class="ask-msg assistant"><div class="callout bad small"><b>Could not answer.</b> ${esc(m.error)}</div></div>`;
  const r = m.meta || {}, cites = r.citations || [], steps = r.steps || [];
  const bad = cites.filter((c) => !c.verified);
  return `<div class="ask-msg assistant">
    <div class="ask-answer">${briefHtml(m.content, cid)}</div>
    ${bad.length ? `<div class="callout warn small"><b>${bad.length} citation${bad.length > 1 ? "s" : ""} could not be verified:</b> ${bad.map((c) => `<code>${esc(c.id)}</code> (${c.exists ? "not shown to the model in this turn" : "does not exist in this case"})`).join(", ")}</div>` : ""}
    <div class="ask-meta small muted">${cites.length ? `<span>Sources ${cites.filter((c) => c.verified).map((c) => idLink(c.id, cid)).join(" ")} ${cites.length && !bad.length ? '<span class="ok">✓ all verified</span>' : ""}</span>` : "<span>No citations</span>"}
      <span>${esc(r.model || "")}${r.seconds != null ? ` · ${r.seconds}s` : ""}${r.tokens ? ` · ${r.tokens.toLocaleString()} tokens` : ""}</span></div>
    ${steps.length ? `<details class="ask-steps"><summary class="small">${steps.length} tool call${steps.length > 1 ? "s" : ""}</summary>
      <div class="tools-list">${steps.map((s, i) => `<div class="toolcall"><span class="muted mono">#${i + 1}</span><code>${esc(s.tool)}</code>
        <div><div>${esc(s.summary)}</div><div class="muted small mono">${esc(JSON.stringify(s.arguments))}</div></div></div>`).join("")}</div></details>` : ""}
    ${r.note ? `<div class="small muted">${esc(r.note)}</div>` : ""}</div>`;
}

ROUTES.connection = async () => {
  const st = await getStatus(true);
  VIEW().innerHTML = `
    <div class="page-heading"><h1>Model connection</h1><p>Live runs need one of these. Simulated runs, the tools and saved results work without any model.</p></div>
    <div class="grid2">${Object.values(st.models).map((m) => `
      <section class="panel stack"><header><div><h2>${esc(m.key)}</h2><p class="muted small">${esc(m.provider)} · <code>${esc(m.base_url)}</code></p></div>
        <span class="pill ${m.ready ? "ready" : "notready"}">${esc(m.detail)}</span></header>
        ${m.kind === "api" ? `
          <form class="stack" id="key-form">
            <label class="field">DeepSeek API key<input type="password" name="key" autocomplete="off" placeholder="${m.ready ? "Replace the current key" : "sk-…"}"><span class="help">Get one at platform.deepseek.com. Kept in memory only, unless you tick the box.</span></label>
            <label class="check"><input type="checkbox" name="save"><span>Save to <code>.env</code> in the project folder<small>Git-ignored, so it is not committed.</small></span></label>
            <div class="row"><button type="submit" class="primary">Save key</button></div>
          </form>`
        : `<p class="small">Runs on your computer for free. Install <a href="https://ollama.com/download" target="_blank" rel="noopener">Ollama</a>, then in a terminal run:</p>
           <pre class="json">ollama pull ${esc(m.model_id)}</pre><div class="row"><button type="button" id="recheck">Check again</button></div>`}
      </section>`).join("")}</div>`;
  const kf = $("#key-form");
  if (kf) kf.onsubmit = async (e) => {
    e.preventDefault();
    if (!kf.key.value.trim()) { toast("Paste a key first", true); return; }
    try { await post("/settings", { deepseek_api_key: kf.key.value.trim(), save: kf.save.checked }); toast("API key set"); S.status = null; ROUTES.connection(); }
    catch (err) { toast(err.message, true); }
  };
  const rc = $("#recheck");
  if (rc) rc.onclick = () => ROUTES.connection();
};

/* ------------------------------------------------------------------ Evaluation */
const EVAL_SYS = {
  ...SYS_INFO,
  D_no_rag: "Ablation: D without document / policy search", D_no_graph: "Ablation: D without the knowledge graph",
  D_no_gate: "Ablation: D without the grounding gate", D_no_playbooks: "Ablation: D without playbooks",
  C_rev: "C + independent evidence-support review", D_rev: "D + independent evidence-support review",
};
const sysLabel = (s) => {
  const e2e = s.endsWith("_e2e"); const b = e2e ? s.slice(0, -4) : s;
  return `<b class="mono">${esc(s)}</b><br><small class="muted">${esc(EVAL_SYS[b] || "")}${e2e ? " · on claims it extracted itself" : ""}</small>`;
};
const bar = (v, kind = "") => v == null ? "—"
  : `<div class="evbar ${kind}"><i style="width:${Math.max(0, Math.min(100, v))}%"></i><span>${Number(v).toFixed(1)}%</span></div>`;
const ci = (a) => (a && a[0] != null ? `<small class="muted">${a[0]}–${a[1]}</small>` : "");

ROUTES.evaluation = async (runName) => {
  VIEW().innerHTML = `<div class="page-heading"><h1>Evaluation</h1><p>Loading…</p></div>`;
  const ev = await api("/evaluation");
  const fi = ev.fault_injection.summary;
  const rt = ev.retrieval.summary;
  const run = ev.runs.find((r) => r.name === runName) || ev.runs[0];
  const rs = run && run.summary;
  const n = ev.case_counts || {};
  const testWith = rt && rt.results.find((r) => r.split === "test" && r.distractors);
  const testPlain = rt && rt.results.find((r) => r.split === "test" && !r.distractors);
  const off = fi && fi.faults.off_topic_span;
  const lr = ev.llm_reviewer.summary && ev.llm_reviewer.summary.llm_reviewer;
  const ext = rs && rs.extraction || {};
  const extTest = ext["test/rules (no AI)"], extPara = ext["paraphrase/rules (no AI)"];

  const news = [
    ["Scoring matches the proposal", "The main score is now per-case ELVS (the proposal's Eq. 1), plus macro-F1, error counts, cost, confusion matrices and Holm-corrected paired tests.",
      rs && rs.splits.test && rs.splits.test.D ? `Scripted D on test: ${rs.splits.test.D.ELVS_per_case_mean.toFixed(1)} per-case ELVS` : ""],
    ["Claim extraction (Objective 1)", "Before, systems were given the answer-key claims. Now a model can extract the claims from the declaration itself, scored by precision / recall / F1.",
      extTest ? `Rule baseline F1: ${extTest.mean_sd.F1[0]} on test${extPara ? `, ${extPara.mean_sd.F1[0]} on reworded declarations` : ""}` : ""],
    ["Retrieval comparison", "Keyword search (TF-IDF, BM25) vs Sentence-BERT embeddings at finding each claim's evidence, with planted look-alike passages.",
      testWith ? `With look-alikes: BM25 ${testWith.summary.bm25.top1}% vs embeddings ${testWith.summary.embed.top1}% top-1` : ""],
    ["Paraphrase twins", "40 copies of the test cases with the declaration reworded and every fact kept. A good system must give the same verdicts.",
      n.paraphrase ? `${n.paraphrase} twins, frozen` : ""],
    ["Evidence-support check", "A new check that asks whether the cited text is about the claim at all. Both existing gates only check that the cited id exists.",
      off ? `Catches ${Math.round(100 * off.support_caught / off.support_instances)}% of off-topic citations; gates catch ${Math.round(100 * off.D_caught / off.instances)}%` : ""],
    ["Independent LLM reviewer", "The optional reviewer from the proposal: a fresh model call, no tools, judges whether the citations justify the verdict.",
      lr ? `Qwen 9B: caught ${lr.caught}/${lr.n}, ${lr.false_alarms} false alarm(s)` : ""],
  ];

  const faultRows = fi ? Object.entries(fi.faults).map(([k, f]) => {
    const p = (a, b) => (b ? 100 * a / b : null);
    const isNew = k.startsWith("off_topic");
    return `<tr${isNew ? ' class="ev-new"' : ""}><td>${esc(k.replace(/_/g, " "))}${isNew ? ' <span class="pill live">new</span>' : ""}</td><td>${f.instances}</td>
      <td>${bar(p(f.C_caught, f.instances), "c")}</td><td>${bar(p(f.D_caught, f.instances), "d")}</td>
      <td>${f.support_instances ? bar(p(f.support_caught, f.support_instances), "s") : '<small class="muted">not its job</small>'}</td></tr>`;
  }).join("") : "";

  const retrTable = (r, title) => !r ? "" : `<div><h3>${esc(title)}</h3><div class="table-wrap"><table>
    <thead><tr><th>Method</th><th>Top-1 (right passage first)</th><th>MRR</th>${r.distractors ? "<th>Look-alike ranked first</th>" : ""}</tr></thead><tbody>
    ${Object.entries(r.summary).map(([m, v]) => `<tr><td><b>${esc({ tfidf: "TF-IDF", bm25: "BM25 (agent uses this)", embed: "Sentence-BERT", hybrid: "Hybrid BM25 + embeddings" }[m] || m)}</b></td>
      <td>${bar(v.top1, "d")} ${ci(v.top1_CI)}</td><td>${v.MRR.toFixed(1)}</td>${r.distractors ? `<td>${bar(v.distractor_first, "bad")}</td>` : ""}</tr>`).join("")}
    </tbody></table></div></div>`;

  const splitTable = (split, t) => {
    const systems = Object.keys(t).filter((k) => !k.startsWith("_"));
    return `<h3>${esc(split)} <small class="muted">(${t[systems[0]].n_claims} claims)</small></h3><div class="table-wrap"><table>
      <thead><tr><th>System</th><th>Per-case ELVS <small>(primary)</small></th><th>Claim-level ELVS</th><th>Red-flag recall</th><th>False flags</th><th>Macro-F1</th><th>Tokens / case</th></tr></thead><tbody>
      ${systems.map((s) => { const x = t[s]; return `<tr><td>${sysLabel(s)}</td><td><b>${x.ELVS_per_case_mean?.toFixed(1)}</b> ${ci(x.ELVS_per_case_CI95)}</td>
        <td>${x.ELVS_claim_mean?.toFixed(1)}</td><td>${pct(x.red_flag_recall)}</td><td>${pct(x.false_flag_rate)}</td><td>${x.macro_F1 ?? "—"}</td>
        <td>${(x.tokens_per_case || 0).toLocaleString()}</td></tr>`; }).join("")}</tbody></table></div>`;
  };

  VIEW().innerHTML = `
    <div class="page-heading"><h1>Evaluation</h1>
      <p>How we show the harness works when every case is fictional. Everything on this page comes from the evaluation scripts in <code>scripts/</code>; no model is needed unless stated.</p></div>

    <section class="panel stack"><header><h2>What's new</h2><p>Added after comparing the code with the submitted proposal.</p></header>
      <div class="grid3 ev-news">${news.map(([t, d, k]) => `<div class="ev-card"><h3>${esc(t)}</h3><p>${esc(d)}</p>${k ? `<div class="ev-key">${esc(k)}</div>` : ""}</div>`).join("")}</div>
    </section>

    <section class="panel stack"><header><h2>Data sets</h2><p>Test sets are frozen with SHA-256 hashes: nothing may change after results are seen.</p></header>
      <div class="stats">
        <div class="stat"><b>${n.dev ?? 0}</b><span>Dev (used while building)</span></div>
        <div class="stat"><b>${n.demo ?? 0}</b><span>Demo (public APIs)</span></div>
        <div class="stat good"><b>${n.test ?? 0}</b><span>Held-out test</span></div>
        <div class="stat"><b>${n.counterfactual ?? 0}</b><span>Counterfactual twins (1 fact changed)</span></div>
        <div class="stat"><b>${n.paraphrase ?? 0}</b><span>Paraphrase twins (reworded) · new</span></div>
      </div>
      <div class="callout ${/intact/.test(ev.frozen.test) ? "good" : "bad"}">${esc(ev.frozen.test)}</div>
      <div class="callout ${/intact/.test(ev.frozen.paraphrase) ? "good" : "bad"}">${esc(ev.frozen.paraphrase)}</div>
    </section>

    ${fi ? `<section class="panel stack"><header><h2>Do the safety checks catch mistakes?</h2>
      <p>Fault injection on ${fi.cases} cases / ${fi.claims} claims: a correct verdict is built from the answer key, then one known mistake is planted at a time. No model.</p></header>
      <div class="table-wrap"><table class="ev-faults"><thead><tr><th>Planted mistake</th><th>Times</th><th>System C gate</th><th>System D gate</th><th>Support check (new)</th></tr></thead>
      <tbody>${faultRows}</tbody></table></div>
      <div class="callout ${fi.false_alarms.C + fi.false_alarms.D + (fi.false_alarms.support || 0) === 0 ? "good" : "warn"}"><b>False alarms on correct verdicts:</b>
        C ${fi.false_alarms.C}, D ${fi.false_alarms.D}, support check ${fi.false_alarms.support ?? "—"} (out of ${fi.claims}). A check that rejects correct work would be useless.</div>
      <div class="callout info">The two <b>off-topic</b> rows are new: the verdict cites a real passage the agent did retrieve, but it is about something else.
        Both gates only check that an id exists, so they cannot see this; the support check reads the cited text.</div>
      ${lr ? `<div class="callout"><b>Independent LLM reviewer</b> (${esc(lr.model)}, ${lr.n} sampled claims): caught ${lr.caught}/${lr.n} off-topic citations with ${lr.false_alarms} false alarm(s);
        the no-model support check caught ${lr.lexical_caught}/${lr.n} with ${lr.lexical_false_alarms}. A small local model is a weaker judge than the simple check.</div>` : ""}
    </section>` : ""}

    ${rt ? `<section class="panel stack"><header><h2>Finding the evidence: keywords vs embeddings</h2>
      <p>For each test claim, rank every passage in the case and see whether the right one comes first. "With look-alikes" adds copies of the right passage with one fact changed (amount ±8–25%, year shifted, another company).</p></header>
      <div class="grid2">${retrTable(testPlain, "Test · plain")}${retrTable(testWith, "Test · with look-alikes")}</div>
      <div class="callout info"><b>Finding:</b> embeddings largely miss changed amounts and names, and rank a planted look-alike first far more often. Keyword search with amount normalisation (BM25, used by the agent) is the safer choice for source-of-wealth checks.</div>
    </section>` : ""}

    ${rs ? `<section class="panel stack"><header><h2>Benchmark runs</h2>
      <p>${ev.runs.length > 1 ? `<select id="ev-run">${ev.runs.map((r) => `<option ${r === run ? "selected" : ""}>${esc(r.name)}</option>`).join("")}</select> · ` : ""}
      Model: <b>${esc(rs.models.join(", "))}</b> · ${esc(rs.generated)}</p></header>
      ${rs.models.some((m) => /scripted/.test(m)) ? `<div class="callout warn">This run is the <b>scripted baseline</b>: a fixed rule drives the agent, no AI. It tests that the pipeline works and gives a floor to beat; it is not a model result. Live results appear here after running <code>run_eval.py</code> with a model.</div>` : ""}
      ${Object.entries(rs.splits).map(([sp, t]) => splitTable(sp, t)).join("")}
      ${Object.keys(ext).length ? `<h3>Claim extraction</h3><div class="table-wrap"><table><thead><tr><th>Split / extractor</th><th>Precision</th><th>Recall</th><th>F1</th><th>Amount right</th><th>Entity F1</th></tr></thead><tbody>
        ${Object.entries(ext).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${v.mean_sd.precision[0]}</td><td>${v.mean_sd.recall[0]}</td><td><b>${v.mean_sd.F1[0]}</b></td><td>${v.mean_sd.amount_acc[0]}</td><td>${v.mean_sd.entity_F1[0]}</td></tr>`).join("")}
        </tbody></table></div>` : ""}
      ${rs.paraphrase ? `<h3>Paraphrase stability</h3><div class="table-wrap"><table><thead><tr><th>System</th><th>Same verdict on both</th><th>Right on both</th><th>Changed and wrong</th></tr></thead><tbody>
        ${Object.entries(rs.paraphrase).map(([s, v]) => `<tr><td>${sysLabel(s)}</td><td>${bar(v.agreement, "d")}</td><td>${v.right_on_both}%</td><td>${bar(v.changed_and_wrong, "bad")}</td></tr>`).join("")}
        </tbody></table></div>` : ""}
      ${rs.counterfactual ? `<h3>Counterfactual consistency</h3><div class="table-wrap"><table><thead><tr><th>System</th><th>CCR (flips correctly)</th><th>Stability (unchanged claims)</th></tr></thead><tbody>
        ${Object.entries(rs.counterfactual).map(([s, v]) => `<tr><td>${sysLabel(s)}</td><td>${v.CCR ?? "—"}%</td><td>${v.stability ?? "—"}%</td></tr>`).join("")}
        </tbody></table></div>` : ""}
    </section>` : `<section class="panel"><p>No benchmark runs yet. Run <code>scripts/run_eval.py</code>.</p></section>`}

    ${ev.paraphrase_example.original ? `<section class="panel stack"><header><h2>Example: one paraphrase twin</h2><p>Same client, same documents, same answer key; only the wording changes.</p></header>
      <div class="grid2"><div><h3>TEST_001 (original)</h3><p class="quote">${esc(ev.paraphrase_example.original)}</p></div>
      <div><h3>PARA_001 (reworded)</h3><p class="quote">${esc(ev.paraphrase_example.paraphrase)}</p></div></div></section>` : ""}

    <section class="panel stack"><header><h2>Full reports</h2><p>The complete files the scripts wrote.</p></header>
      ${rs ? `<details><summary>Benchmark: <code>results/eval/${esc(run.name)}/summary.md</code></summary>${md(run.markdown)}</details>` : ""}
      ${ev.fault_injection.markdown ? `<details><summary>Fault injection: <code>results/fault_injection/summary.md</code></summary>${md(ev.fault_injection.markdown)}</details>` : ""}
      ${ev.retrieval.markdown ? `<details><summary>Retrieval: <code>results/retrieval/summary.md</code></summary>${md(ev.retrieval.markdown)}</details>` : ""}
    </section>

    <section class="panel stack"><header><h2>Next: live results</h2><p>The numbers above need no model. The headline results need one run with a model (DeepSeek recommended; local Qwen is too slow for the full set).</p></header>
      <pre class="ev-cmd">python scripts/run_eval.py --name main --model deepseek-chat --splits test counterfactual paraphrase --systems A B C D C_rev D_rev --repeats 3 --workers 4
python scripts/run_eval.py --name main --model deepseek-chat --splits test paraphrase --systems C D --claims extracted --repeats 3 --workers 4</pre>
      <p class="muted">Results then appear in this page's run selector.</p>
    </section>`;
  const sel = $("#ev-run");
  if (sel) sel.onchange = () => { location.hash = "#evaluation/" + encodeURIComponent(sel.value); };
};

ROUTES.about = async () => {
  VIEW().innerHTML = `
    <div class="page-heading"><h1>About</h1><p>Evidence-Linked Source-of-Wealth Verification Agent for Hong Kong client onboarding · HKU COMP7607 / COMP7608B.</p></div>
    <section class="panel stack"><h2>What it does</h2>
      <p>A bank must check where a new client's wealth came from (AML/CFT "source of wealth"). The agent splits the client's declaration into atomic claims,
      checks each against the documents and mock HK company and land registries using six deterministic tools, and writes an auditable brief for a human compliance officer.</p>
      <p>Every claim ends as <span class="v supported">Supported</span>, <span class="v unresolved">Unresolved</span> (evidence missing) or <span class="v potential_red_flag">Red flag</span> (evidence conflicts).</p></section>
    <section class="panel"><header><h2>The systems compared</h2></header><div class="table-wrap"><table><tbody>
      ${Object.entries(SYS_INFO).map(([k, v]) => `<tr><td class="mono"><b>${esc(k)}</b></td><td>${esc(v)}</td></tr>`).join("")}</tbody></table></div></section>
    <section class="panel stack"><h2>How scoring works (ELVS)</h2>
      <p>For each claim: <b>S</b> = verdict matches the answer key; <b>E</b> = it cites the right evidence span (or names the missing document);
      <b>A</b> = any arithmetic is within ±5%. A claim counts only if S, E and A are all right. ELVS is the percentage of claims that count.</p></section>
    <div class="callout">Synthetic data for research and teaching only. Not legal advice. The agent never approves or rejects a client.</div>`;
};

/* ------------------------------------------------------------------ boot */
(function theme() {
  const saved = localStorage.getItem("sow-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme-toggle").onclick = (e) => {
    e.preventDefault();
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem("sow-theme", document.documentElement.dataset.theme);
    $("#workspace-menu").open = false;
  };
})();
setMode(S.mode);
$$(".mode-switch button").forEach((b) => b.onclick = () => { if (b.dataset.mode !== S.mode) { setMode(b.dataset.mode); renderRunchip(); route(); } });
document.addEventListener("click", (e) => { const m = $("#workspace-menu"); if (m.open && !m.contains(e.target)) m.open = false; });
syncJobs().catch(() => {}).finally(route);
