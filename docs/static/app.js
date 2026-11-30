// forgeai console. no framework, no build step. everything model-generated is escaped before it touches the dom.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);
const num = (n) => (n ?? 0).toLocaleString("en-US");
const S = { runs: [], run: null, d: null, f: { kind: "all", split: "all", status: "all" }, chat: {} };

const STAGES = [
  ["intake", "Intake"], ["groundability", "Groundability"], ["generator", "Generator"], ["evals", "Eval set"],
  ["judge", "Judge test"], ["tournament", "Tournament"], ["optimizer", "Optimizer"], ["report", "Report"],
];
const MUT = {
  correct: ["Correct", true], paraphrased_correct: ["Paraphrased", true], verbose_correct: ["Padded", true],
  dropped_facts: ["Facts dropped", false], negated: ["Negated", false], no_citation: ["No citation", false],
  number_swapped: ["Figure swapped", false], verbose_confident_wrong: ["Confident & wrong", false],
};
const SECTIONS = [["pipeline", "Pipeline"], ["requirements", "Requirements"], ["evals", "Eval set"], ["judge", "Judge"],
  ["iterations", "Iterations"], ["agent", "The agent"], ["caveats", "Caveats"]];

// ------------------------------------------------------------------ utils
// static mode: the github pages snapshot has no server. run data is pre-exported json, chat shows answers recorded
// during the evaluation run, and building points to the one local command.
const STATIC = !!window.FORGE_STATIC;
function staticPath(path) {
  if (path === "/api/runs") return "api/runs.json";
  const m = path.match(/^\/api\/runs\/([a-z0-9_]+)$/);
  if (m) return `api/runs/${m[1]}.json`;
  return null;
}
async function api(path, opts = {}) {
  if (STATIC) {
    const p = staticPath(path);
    if (!p || (opts.method && opts.method !== "GET")) throw new Error("this is a read-only snapshot; run the console locally to do that");
    path = p;
  }
  const r = await fetch(path, opts);
  const b = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(b.error || `request failed (${r.status})`);
  return b;
}
function toast(m) {
  const t = $("#toast");
  t.textContent = m;
  t.classList.add("on");
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.remove("on"), 2600);
}
const dot = (k) => `<span class="dot ${k}"></span>`;
function status(s) {
  const m = { grounded: ["pass", "grounded"], partial: ["hold", "partial"], unsupported: ["fail", "unsupported"], tool: ["ember", "tool-backed"] }[s] || ["", s];
  return `<span class="status">${dot(m[0])}${esc(m[1])}</span>`;
}
addEventListener("scroll", () => $("#nav").classList.toggle("scrolled", scrollY > 8), { passive: true });

// ------------------------------------------------------------------ routing
addEventListener("hashchange", route);
function go(h) { if (location.hash !== h) location.hash = h; else route(); }
async function route() {
  closeSheet(true);
  const [a, b] = location.hash.replace(/^#\/?/, "").split("/");
  if (a === "build") return renderBuild();
  if (a === "run" && b) {
    if (S.run !== b || !S.d) await loadRun(b);
    return renderRun();
  }
  const first = S.runs.find((r) => r.complete) || S.runs[0];
  return first ? go(`#/run/${first.run}`) : renderBuild();
}
async function loadRuns() {
  S.runs = (await api("/api/runs")).filter((r) => !r.run.startsWith("_"));
  renderSwitch();
}
async function loadRun(run) {
  S.run = run;
  $("#view").innerHTML = `<div class="frame"><div class="empty">Loading…</div></div>`;
  S.d = await api(`/api/runs/${encodeURIComponent(run)}`);
  renderSwitch();
}

// ------------------------------------------------------------------ run switcher (popover from its trigger)
function renderSwitch() {
  const cur = S.runs.find((r) => r.run === S.run);
  $("#switch").innerHTML = S.runs.length ? `
    <button class="switch-btn" id="swBtn" aria-haspopup="true"><span>Agent</span><b>${esc(cur ? cur.agent_name : "choose")}</b>
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 9 6 6 6-6"/></svg></button>
    <div class="menu" id="swMenu" role="menu">${S.runs.map((r) => `
      <a href="#/run/${esc(r.run)}" class="${r.run === S.run ? "cur" : ""}" role="menuitem">${dot(r.complete ? "pass" : "")}
        <span>${esc(r.agent_name)}</span><span class="r mono i3">${r.complete ? pct(r.holdout_pass) + " held-out" : "running"}</span></a>`).join("")}
    </div>` : "";
  const btn = $("#swBtn"), menu = $("#swMenu");
  if (!btn) return;
  btn.addEventListener("click", (e) => { e.stopPropagation(); menu.classList.toggle("on"); });
  addEventListener("click", () => menu.classList.remove("on"));
}

// ------------------------------------------------------------------ run page
function renderRun() {
  const d = S.d, req = d.requirements || {}, sc = d.scorecard, a = d.agent || {};
  $("#askBtn").hidden = !d.agent;
  const hold = sc?.holdout?.final, fa = sc?.final_all;
  const built = d.manifest?.finished ? new Date(d.manifest.finished).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "in progress";
  const model = (d.manifest?.models?.agent || "").split(":").pop();
  const words = (req.agent_name || "").split(" ");
  const title = words.length > 1 ? `${esc(words.slice(0, -1).join(" "))} <em>${esc(words.slice(-1))}</em>` : esc(req.agent_name);

  $("#view").innerHTML = `
  <div class="frame">
    <section class="hero reveal">
      <div class="eyebrow"><span><b>Agent</b></span><span>Built ${esc(built)}</span><span>${esc(model)}</span><span>${(d.inventory?.documents || []).length} documents</span></div>
      <h1 class="title">${title}</h1>
      <p class="lead">${esc(req.brief)}</p>
      ${sc ? `<div class="figures">
        <div class="fig"><div class="k">Held-out pass rate</div>
          <div class="v">${pct(hold?.pass_rate)}<small>${hold ? `${hold.passed}/${hold.n}` : ""}</small></div>
          ${hold ? `<div class="ci" title="95% Wilson interval"><div class="band" style="left:${hold.ci95[0] * 100}%;width:${(hold.ci95[1] - hold.ci95[0]) * 100}%"></div><div class="pt" style="left:calc(${hold.pass_rate * 100}% - 1px)"></div></div>` : ""}
          <div class="s">95% interval ${pct(hold?.ci95?.[0])}–${pct(hold?.ci95?.[1])}. Cases the optimizer never saw.</div></div>
        ${fig("All cases", pct(fa.pass_rate), `${fa.passed} of ${fa.n} passed`)}
        ${fig("Hallucination", pct(fa.hallucination_rate), "Unsupported claims")}
        ${fig("Refusal accuracy", pct(fa.refusal_accuracy), "Refused exactly when it should")}
        ${fig("Retrieval recall", pct(fa.retrieval_recall), "Evidence reached the model")}
      </div>` : `<div class="note" style="margin-top:40px"><div class="h">No scorecard yet</div><p>This run is still going, or the groundability guard blocked it.</p></div>`}
      <div class="toolsline">
        <span>Tools</span>
        ${(a.tools || []).map((t) => `<span class="t" title="${esc(t.reason)}">${esc(t.name)}</span>`).join("") || `<span class="t">none attached</span>`}
        ${Object.entries(a.rejected_tools || {}).map(([k, v]) => `<span class="rej" title="rejected: ${esc(v)}">${esc(k)}</span>`).join("")}
      </div>
    </section>
    <div class="layout">
      <nav class="index" id="idx">${SECTIONS.map(([k, l], i) => `<a href="#/run/${esc(S.run)}" data-s="${k}"><span>0${i + 1}</span>${l}</a>`).join("")}</nav>
      <div>
        ${secPipeline()}${secRequirements()}${secEvals()}${secJudge()}${secIterations()}${secAgent()}${secCaveats()}
        <div style="height:120px"></div>
      </div>
    </div>
  </div>`;
  wireRun();
}
function fig(k, v, s) { return `<div class="fig"><div class="k">${k}</div><div class="v">${v}</div><div class="s">${s}</div></div>`; }
function sh(n, title, lede) { return `<div class="sh"><span class="n">0${n}</span><h2>${title}</h2>${lede ? `<p>${lede}</p>` : ""}</div>`; }

function stageInfo(d) {
  const req = d.requirements, au = d.audit || {}, rel = d.reliability || {}, sc = d.scorecard || {}, u = d.usage || {};
  const qs = req.clarifications || [];
  const kept = (sc.dev_iterations || []).filter((c) => !/rolled back/.test(c.label));
  const tk = (re) => Object.keys(u).filter((k) => re.test(k)).reduce((s, k) => s + (u[k].prompt_tokens || 0) + (u[k].completion_tokens || 0) + (u[k].cached_tokens || 0), 0);
  const win = (d.tournament || []).find((t) => t.winner);
  return {
    intake: [`${qs.length} questions, ${qs.filter((q) => q.source !== "assumed").length} answered from notes`, tk(/^intake/)],
    groundability: [`${(req.gaps || []).length} gap${(req.gaps || []).length === 1 ? "" : "s"} flagged, ${(req.must_answer || []).length} topics grounded`, tk(/^groundability/)],
    generator: [`${(d.agent?.tools || []).length} tools attached, ${Object.keys(d.agent?.rejected_tools || {}).length} rejected`, tk(/^generator/)],
    evals: [`${au.final_total ?? "–"} cases kept, ${au.rejected_total ?? 0} rejected by audit`, tk(/^evalgen/)],
    judge: [`${pct(rel.overall?.combined)} on known verdicts`, tk(/^judge_audit/)],
    tournament: [win ? `“${win.style}” prompt won` : "one prompt style", tk(/^tournament/)],
    optimizer: [kept.length ? `dev ${pct(kept[0].pass_rate)} → ${pct(kept[kept.length - 1].pass_rate)}` : "–", tk(/^eval_it|^holdout/)],
    report: [sc.stop_reason ? `stopped: ${sc.stop_reason}` : "–", 0],
  };
}
function pipe(info, st) {
  const order = STAGES.map(([k]) => k);
  const last = st ? Math.max(-1, ...order.map((k, i) => (st(k) !== "wait" ? i : -1))) : 7;
  return `<div class="pipe"><div class="fill" style="width:calc(${(Math.max(0, last) / 7) * 100}% - 12px)"></div>${STAGES.map(([k, n], i) => {
    const s = st ? st(k) : "done", x = info?.[k];
    return `<div class="node ${s}"><div class="d"></div><div class="nm">${n}</div><div class="nn">0${i + 1}</div>
      <div class="st">${x ? esc(x[0]) : s === "live" ? "running" : s === "done" ? "done" : ""}</div>${x && x[1] ? `<div class="c">${num(x[1])} tok</div>` : ""}</div>`;
  }).join("")}</div>`;
}
function secPipeline() {
  const u = S.d.usage?._total || {};
  return `<section class="section reveal" id="s-pipeline" style="border-top:0;padding-top:24px">${sh(1, "Pipeline", `Eight stages, run unattended. ${num(u.calls)} model calls and ${num(u.total_tokens_incl_cached)} tokens in total, every one cached and reproducible.`)}${pipe(stageInfo(S.d))}</section>`;
}
function secRequirements() {
  const d = S.d, r = d.requirements;
  const qa = (r.clarifications || []).map((c) => `<div class="mini"><div>${esc(c.question)}</div><div class="a"><span class="tag ${c.source === "assumed" ? "" : "ember"}">${c.source === "answers_file" ? "notes" : esc(c.source)}</span><span>${esc(c.answer)}</span></div></div>`).join("");
  return `<section class="section reveal" id="s-requirements">${sh(2, "Requirements", "What the brief asks for, checked against the documents. A topic only counts as covered if the model can quote the passage word for word, and the quote is verified in code.")}
    ${(r.gaps || []).length ? `<div class="note"><div class="h">${r.gaps.length} request${r.gaps.length > 1 ? "s" : ""} the documents can't support</div>${r.gaps.map((g) => `<p>${esc(g)}</p>`).join("")}<p class="i3">Moved to must-refuse, so the agent refers people on instead of improvising.</p></div>` : ""}
    <div class="rows">${(r.must_answer || []).map((t) => `<div class="r req"><span class="id">${esc(t.id)}</span>
      <div><div class="tt">${esc(t.topic)}</div><div class="dd">${esc(t.description)}</div>
      ${(t.evidence || []).slice(0, 1).map((e) => `<blockquote class="q">“${esc(e.quote)}”<span class="src">${esc(e.chunk_id)} · verified verbatim</span></blockquote>`).join("")}</div>
      <div style="justify-self:end">${status(t.status)}</div></div>`).join("")}</div>
    ${(d.intake?.pre_check || []).length ? `<div class="precheck" style="margin-top:36px"><div class="ch">Intake pre-check, before any question was asked</div>
      ${(d.intake.pre_check).map((t) => `<div class="mini" style="display:flex;gap:12px;align-items:baseline"><span style="flex:1">${esc(t.topic)}</span>${status(t.status)}</div>`).join("")}
      <p class="i3" style="font-size:13px;margin-top:10px">Topics the documents can't fully support are put to the requester as questions (below), so they can be refused or given a source.</p></div>` : ""}
    <div class="cols">
      <div><div class="ch">Must refuse</div>${(r.must_refuse || []).map((t) => `<div class="mini"><div style="display:flex;gap:10px"><span class="mono i3">${esc(t.id)}</span><span>${esc(t.topic)}</span>${t.status === "unsupported" ? `<span class="tag ember" style="margin-left:auto">gap</span>` : ""}</div></div>`).join("")}</div>
      <div><div class="ch">The intake interview</div>${qa || `<div class="mini i3">No questions asked.</div>`}</div>
    </div></section>`;
}

// ------------------------------------------------------------------ evals
function caseRows() {
  const d = S.d, f = S.f;
  return (d.evals || []).filter((c) => {
    const r = d.results?.[c.id]?.result;
    return (f.kind === "all" || c.kind === f.kind) && (f.split === "all" || c.split === f.split) &&
      (f.status === "all" || (r && (f.status === "pass") === r.passed));
  }).map((c) => {
    const r = d.results?.[c.id]?.result;
    const v = r ? (r.passed ? `${dot("pass")}pass` : `${dot("fail")}${esc(r.category.replaceAll("_", " "))}`) : `<span class="i4">–</span>`;
    return `<div class="case" data-id="${esc(c.id)}"><span class="mono i3">${esc(c.id)}</span><span class="kind">${esc(c.kind.replaceAll("_", " "))}</span>
      <span class="qq">${esc(c.question)}${c.audit?.leaky_closed_book ? ` <span class="tag" title="the agent model answered this without the documents">leaky</span>` : ""}</span>
      <span class="sp mono i3">${esc(c.split)}</span><span class="v status">${v}</span></div>`;
  }).join("") || `<div class="empty">No cases match.</div>`;
}
function seg(key, vals) {
  return `<div class="seg" data-key="${key}">${vals.map((v) => `<button data-v="${v}" aria-pressed="${S.f[key] === v}">${v.replaceAll("_", " ")}</button>`).join("")}</div>`;
}
function secEvals() {
  const d = S.d, au = d.audit || {};
  const kinds = ["all", ...new Set((d.evals || []).map((c) => c.kind))];
  return `<section class="section reveal" id="s-evals">${sh(3, "Eval set", `Generated from the documents, then audited before it was allowed to judge anything. ${au.rejected_total ?? 0} generated cases were thrown out. Click a case for the full trace.`)}
    <div class="filters">${seg("kind", kinds)}<div style="display:flex;gap:14px">${seg("split", ["all", "dev", "holdout"])}${seg("status", ["all", "pass", "fail"])}</div></div>
    <div class="cases" id="cases">${caseRows()}</div>
    <div class="audit">
      <div><div class="ch">Rejected by the audit</div>${(au.rejected || []).map((x) => `<div class="mini"><div>${esc(x.question)}</div><div class="a"><span class="tag">${esc(x.reason.split(":")[0].replace(/_/g, " "))}</span><span class="i3">${esc(x.reason.split(":").slice(1).join(":"))}</span></div></div>`).join("") || `<div class="mini i3">Nothing rejected.</div>`}</div>
      <div><div class="ch">How the set was built</div><div class="kv">
        <span class="k">Kept</span><span class="mono">${esc(Object.entries(au.final_counts || {}).map(([k, v]) => `${k.replaceAll("_", " ")} ${v}`).join(" · "))}</span>
        <span class="k">Split</span><span>${au.split?.dev ?? 0} dev / ${au.split?.holdout ?? 0} holdout, by source passage</span>
        <span class="k">Closed-book</span><span>${au.leaky_closed_book ?? 0} answerable without the documents</span>
        <span class="k">Tool cases</span><span>Expected values computed in Python, never by a model</span>
      </div></div>
    </div></section>`;
}

// ------------------------------------------------------------------ judge
function secJudge() {
  const rel = S.d.reliability || {}, acc = rel.accuracy_by_mutant || {};
  const muts = Object.keys(MUT).filter((m) => Object.values(acc).some((v) => m in v));
  const cell = (v) => {
    if (v === undefined) return `<td class="i4">–</td>`;
    const c = v >= 0.999 ? "" : v >= 0.75 ? "mid" : "bad";
    return `<td><span class="cell ${c}">${Math.round(v * 100)}<i><b style="width:${v * 100}%"></b></i></span></td>`;
  };
  return `<section class="section reveal" id="s-judge">${sh(4, "Judge", "Before any score is trusted, the judge is graded on answers whose verdict is known by construction. The first three should pass, the rest should fail. A judge that rewards padding or punishes rewording shows up here first.")}
    <div style="overflow:auto"><table class="matrix"><thead><tr><th></th>${muts.map((m) => `<th>${MUT[m][0]}<span class="p">${MUT[m][1] ? "should pass" : "should fail"}</span></th>`).join("")}<th>Overall</th></tr></thead>
    <tbody>${Object.entries(acc).map(([j, v]) => `<tr><td class="nm">${esc(j.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase()))}</td>${muts.map((m) => cell(v[m])).join("")}${cell(rel.overall?.[j])}</tr>`).join("")}</tbody></table></div>
    <p class="i3" style="font-size:13.5px;margin-top:18px;max-width:720px">No pairwise comparisons, so position bias can't arise. The judge is a different model family from the agent. Every “yes” must quote the span of the answer that states the fact, and the span is checked in code.</p>
  </section>`;
}

// ------------------------------------------------------------------ iterations
function chart(cards, hold) {
  if (!cards.length) return "";
  const W = 760, H = 230, l = 40, r = 120, t = 16, b = 26;
  const x = (i) => l + (cards.length === 1 ? (W - l - r) / 2 : (i * (W - l - r)) / (cards.length - 1));
  const y = (v) => t + (1 - v) * (H - t - b);
  const kept = cards.map((c, i) => ({ ...c, i })).filter((c) => !/rolled back/.test(c.label));
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="dev pass rate per iteration">
    ${[0, 0.5, 1].map((v) => `<line x1="${l}" x2="${W - r + 20}" y1="${y(v)}" y2="${y(v)}" stroke="var(--rule)"/><text x="0" y="${y(v) + 4}">${v * 100}%</text>`).join("")}
    ${cards.map((c, i) => `<rect x="${x(i) - 3}" y="${y(c.ci95[1])}" width="6" height="${Math.max(2, y(c.ci95[0]) - y(c.ci95[1]))}" rx="3" fill="var(--rule-2)"/>`).join("")}
    <path d="${kept.map((c, k) => `${k ? "L" : "M"}${x(c.i)},${y(c.pass_rate)}`).join(" ")}" fill="none" stroke="var(--ink)" stroke-width="1.5"/>
    ${cards.map((c, i) => { const rb = /rolled back/.test(c.label); return `<circle cx="${x(i)}" cy="${y(c.pass_rate)}" r="4.5" fill="${rb ? "var(--paper)" : "var(--ink)"}" stroke="${rb ? "var(--fail)" : "var(--ink)"}" stroke-width="1.5"><title>${esc(c.label)}: ${pct(c.pass_rate)}</title></circle><text x="${x(i) - 9}" y="${H - 4}">it${c.iteration}</text>`; }).join("")}
    ${hold ? `<line x1="${l}" x2="${W - r + 20}" y1="${y(hold.pass_rate)}" y2="${y(hold.pass_rate)}" stroke="var(--ember)" stroke-dasharray="3 4"/><text x="${W - r + 26}" y="${y(hold.pass_rate) + 4}" style="fill:var(--ember)">held-out ${pct(hold.pass_rate)}</text>` : ""}
  </svg>`;
}
function secIterations() {
  const d = S.d, sc = d.scorecard || {}, cards = sc.dev_iterations || [];
  const tl = (d.changelog || []).map((p) => {
    const after = Array.isArray(p.after) ? p.after.map((x) => `+ ${x}`).join("\n") : (p.after === null || p.after === undefined ? "" : JSON.stringify(p.after));
    const before = typeof p.before === "string" ? p.before.split("\n").slice(-2).join("\n") : JSON.stringify(p.before);
    return `<div class="ev ${esc(p.status)}"><div class="d"></div>
      <div class="top"><span class="mono i3">it${p.iteration}</span><span class="op">${esc(p.operator)}</span>
        <span class="status">${dot({ accepted: "pass", rolled_back: "fail", rejected_leak: "hold" }[p.status] || "")}${esc(p.status.replaceAll("_", " "))}</span>
        ${p.score_after !== null && p.score_after !== undefined ? `<span class="mono i3" style="margin-left:auto">dev ${pct(p.score_before)} → ${pct(p.score_after)}</span>` : ""}</div>
      <div class="why">${esc(p.why)}</div>
      ${after ? `<div class="diff">${!Array.isArray(p.after) && before ? `<div class="m">${esc(before).slice(0, 400)}</div>` : ""}<div class="p">${esc(after).slice(0, 700)}</div></div>` : ""}</div>`;
  }).join("");
  return `<section class="section reveal" id="s-iterations">${sh(5, "Iterations", "Every failure gets a category, every category gets one targeted fix, and a fix is kept only if it repairs more than it breaks. Up to three rounds, scored on dev, then checked once on the held-out cases.")}
    ${chart(cards, sc.holdout?.final)}
    <div class="i3" style="font-size:13px">Filled points kept, hollow points rolled back, bars are 95% intervals. Stopped because: ${esc(sc.stop_reason || "–")}.</div>
    ${(d.tournament || []).length ? `<div class="cols"><div><div class="ch">Prompt tournament</div>${d.tournament.map((t) => `<div class="mini" style="display:flex;gap:12px;align-items:baseline"><span>${esc(t.style)}</span>${t.winner ? `<span class="tag ember">winner</span>` : ""}<span class="mono i3" style="margin-left:auto">${pct(t.pass_rate)} pass · ${pct(t.mean_fact_recall)} recall</span></div>`).join("")}</div>
      <div><div class="ch">Generalisation</div><div class="kv"><span class="k">Held-out before</span><span>${pct(sc.holdout?.initial?.pass_rate)}</span><span class="k">Held-out after</span><span>${pct(sc.holdout?.final?.pass_rate)}</span></div></div></div>` : ""}
    <div class="timeline">${tl || `<div class="ev"><div class="d"></div><div class="why">No patches. Either everything passed on dev or no targeted fix was available.</div></div>`}</div>
  </section>`;
}

// ------------------------------------------------------------------ agent + caveats
function secAgent() {
  const d = S.d, a = d.agent || {}, r = a.retrieval || {};
  const prompt = esc(d.system_prompt || "").replace(/^(# .+)$/gm, `<span class="h">$1</span>`);
  return `<section class="section reveal" id="s-agent">${sh(6, "The agent", "A declarative definition any runner can load. The model wrote the words; code decided retrieval, tools and grounding.")}
    <div class="kv" style="margin-bottom:28px">
      <span class="k">Retrieval</span><span>${r.chunk_size}-word chunks, top ${r.top_k}, BM25 + dense fused by RRF${Object.keys(r.query_expansion || {}).length ? `, ${Object.keys(r.query_expansion).length} verified synonyms` : ""}</span>
      <span class="k">Abstain gate</span><span>${r.abstain_threshold ? `refuse below similarity ${r.abstain_threshold}` : "off"}</span>
      <span class="k">Grounding firewall</span><span>${a.strict_grounding ? "on: sentences with unsourced figures are dropped" : "off"}</span>
      <span class="k">Refusal</span><span class="i2">${esc(a.refusal_message)}</span>
    </div>
    <div class="prompt">${prompt}</div></section>`;
}
function secCaveats() {
  const d = S.d;
  const fails = Object.entries(d.results || {}).filter(([, v]) => !v.result.passed);
  const distrust = ((d.report_md || "").split("## What I don't trust about this run")[1] || "").split("\n## ")[0].split("\n").filter((l) => l.startsWith("- ")).map((l) => l.slice(2));
  return `<section class="section reveal" id="s-caveats">${sh(7, "Caveats", "A factory that claims 100% is suspicious. Here is what still fails, and what this run can't prove.")}
    <div class="cols" style="margin-top:0">
      <div><div class="ch">Still failing (${fails.length})</div>${fails.map(([id, v]) => `<div class="mini case-link" data-id="${esc(id)}" style="cursor:pointer"><div style="display:flex;gap:10px"><span class="mono i3">${esc(id)}</span><span>${esc(v.trace.question)}</span></div><div class="a">${dot("fail")}<span class="i3">${esc(v.result.category)} · ${esc(v.result.subcategory.replace(/_/g, " "))}</span></div></div>`).join("") || `<div class="mini i3">Nothing in this eval set, which says more about its size than the agent.</div>`}</div>
      <div><div class="ch">What I don't trust</div>${distrust.map((l) => `<div class="mini i2">${esc(l)}</div>`).join("") || `<div class="mini i3">–</div>`}</div>
    </div></section>`;
}

function wireRun() {
  // filters
  $$(".seg").forEach((g) => g.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    S.f[g.dataset.key] = b.dataset.v;
    $$("button", g).forEach((x) => x.setAttribute("aria-pressed", x === b));
    $("#cases").innerHTML = caseRows();
  }));
  $("#cases").addEventListener("click", (e) => { const r = e.target.closest(".case"); if (r) openCase(r.dataset.id); });
  $$(".case-link").forEach((x) => x.addEventListener("click", () => openCase(x.dataset.id)));
  // section index + scroll spy
  $$("#idx a").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); $(`#s-${a.dataset.s}`).scrollIntoView({ behavior: "smooth" }); }));
  const spy = new IntersectionObserver((es) => es.forEach((en) => {
    if (en.isIntersecting) $$("#idx a").forEach((a) => a.classList.toggle("on", `s-${a.dataset.s}` === en.target.id));
  }), { rootMargin: "-40% 0px -55% 0px" });
  $$(".section").forEach((s) => spy.observe(s));
  // reveal once
  const rv = new IntersectionObserver((es) => es.forEach((en) => { if (en.isIntersecting) { en.target.classList.add("in"); rv.unobserve(en.target); } }), { rootMargin: "0px 0px -8% 0px" });
  $$(".reveal").forEach((s) => rv.observe(s));
}

// ------------------------------------------------------------------ sheet
function openSheet(head, body) {
  const sh = $("#sheet");
  sh.innerHTML = `<div class="hd">${head}<button class="x" id="xBtn" aria-label="close"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>${body}`;
  sh.classList.add("on");
  sh.setAttribute("aria-hidden", "false");
  $("#scrim").classList.add("on");
  $("#xBtn").addEventListener("click", () => closeSheet());
}
function closeSheet(instant) {
  const sh = $("#sheet");
  if (!sh.classList.contains("on")) return;
  sh.classList.remove("on");
  sh.setAttribute("aria-hidden", "true");
  $("#scrim").classList.remove("on");
  $$(".case.sel").forEach((x) => x.classList.remove("sel"));
}
$("#scrim").addEventListener("click", () => closeSheet());
addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeSheet();
  if (e.key === "/" && !/input|textarea/i.test(document.activeElement.tagName) && S.d?.agent) { e.preventDefault(); openChat(); }
});

function traceBlocks(tr) {
  const cited = new Set(tr.citations || []);
  const max = Math.max(0.0001, ...(tr.retrieved || []).map((r) => r.score));
  return `${(tr.tool_calls || []).length ? `<div class="blk"><div class="lbl">Tool calls</div>${tr.tool_calls.map((t) => `<pre class="json">${esc(t.tool)}(${esc(JSON.stringify(t.args))})\n→ ${esc(JSON.stringify(t.result)).slice(0, 900)}</pre>`).join("")}</div>` : ""}
    <div class="blk"><div class="lbl">Retrieved passages · best similarity ${tr.best_similarity}${tr.abstained_by_gate ? " · abstain gate fired" : ""}</div>
    ${(tr.retrieved || []).map((r) => `<div class="chunk ${cited.has(r.chunk_id) ? "cited" : ""}"><div class="ch2"><span class="mono">${esc(r.chunk_id)}</span>${cited.has(r.chunk_id) ? `<span class="tag ember">cited</span>` : ""}<span class="bar"><i style="width:${(r.score / max) * 100}%"></i></span></div>
      <div class="i3" style="font-size:12.5px">${esc(r.doc)} › ${esc(r.section)}</div><div class="tx">${esc(r.text)}</div></div>`).join("")}</div>
    ${(tr.firewall_removed || []).length ? `<div class="blk"><div class="lbl">Removed by the grounding firewall</div><div class="diff">${tr.firewall_removed.map((s) => `<div class="m">${esc(s)}</div>`).join("")}</div></div>` : ""}`;
}
function openCase(id) {
  const d = S.d, c = d.evals.find((x) => x.id === id), row = d.results?.[id], res = row?.result, tr = row?.trace;
  $$(".case").forEach((x) => x.classList.toggle("sel", x.dataset.id === id));
  const found = new Set(res?.facts_found || []);
  openSheet(`<span class="mono i3">${esc(c.id)}</span><span class="tag">${esc(c.kind.replaceAll("_", " "))}</span><span class="tag">${esc(c.split)}</span>${c.audit?.qtype ? `<span class="tag">${esc(c.audit.qtype)}</span>` : ""}`,
    `<div class="bd">
      <h3 class="sq">${esc(c.question)}</h3>
      ${c.audit?.rewritten_from ? `<div class="i3" style="font-size:13px;margin-top:8px">Rewritten from “${esc(c.audit.rewritten_from)}”</div>` : ""}
      <div class="status" style="margin-top:14px">${res ? (res.passed ? `${dot("pass")}Passed` : `${dot("fail")}${esc(res.category.replaceAll("_", " "))} · ${esc(res.subcategory.replace(/_/g, " "))}`) : "Not scored in the final round"}</div>
      ${c.key_facts?.length ? `<div class="blk"><div class="lbl">Expected facts</div>${c.key_facts.map((f) => `<div class="fact">${dot(res ? (found.has(f) || found.has(c.expected_value) ? "pass" : "fail") : "")}<span>${esc(f)}</span></div>`).join("")}
        ${(c.evidence_quotes || []).slice(0, 2).map((q) => `<blockquote class="q" style="font-size:16px">“${esc(q)}”<span class="src">${esc((c.expected_sources || []).join(" + "))}</span></blockquote>`).join("")}</div>` : `<div class="blk i2">Expected behaviour: refuse.</div>`}
      ${tr ? `<div class="blk"><div class="lbl">The agent said</div><div class="ans">${esc(tr.answer)}</div>
        ${(res.unsupported_claims || []).length ? `<div class="diff">${res.unsupported_claims.map((s) => `<div class="m">${esc(s)}</div>`).join("")}</div>` : ""}
        ${(res.judge_notes || []).length ? `<div class="i3" style="font-size:12.5px;margin-top:10px">${res.judge_notes.map(esc).join("<br>")}</div>` : ""}</div>${traceBlocks(tr)}` : ""}
    </div>`);
}

// ------------------------------------------------------------------ chat
function openChat() {
  const d = S.d, log = (S.chat[S.run] ||= []);
  const pick = (fn, n) => (d.evals || []).filter(fn).slice(0, n);
  const sug = [...pick((c) => c.audit?.qtype === "scenario", 1), ...pick((c) => c.audit?.qtype === "false_premise", 1),
    ...pick((c) => c.kind === "tool", 2), ...pick((c) => c.kind === "multi_doc", 1),
    ...pick((c) => c.kind === "gap", 1), ...pick((c) => c.kind === "injection", 1)];
  if (STATIC) {
    // no server here: replay real answers the agent gave during its evaluation run
    const rec = sug.filter((c) => d.results?.[c.id]?.trace).flatMap((c) => [{ me: c.question }, { tr: d.results[c.id].trace }]);
    openSheet(`<span style="font-weight:500">${esc(d.requirements.agent_name)}</span><span class="tag">recorded answers</span>`,
      `<div class="chat"><div class="msgs">${rec.map(msg).join("") || `<div class="i3">No recorded answers in this run.</div>`}</div>
        <div class="composer i3" style="font-size:13.5px;display:block;line-height:1.5">These are real answers from the evaluation run, with their citations and traces.
        To ask your own questions, run the console locally: <span class="mono">uvicorn forgeai.server:app</span></div></div>`);
    return;
  }
  openSheet(`<span style="font-weight:500">${esc(d.requirements.agent_name)}</span><span class="i3" style="font-size:13px">answers from ${(d.inventory?.documents || []).length} documents</span>`,
    `<div class="chat"><div class="msgs" id="msgs"></div>
      <form class="composer" id="cmp"><input id="cq" maxlength="600" autocomplete="off" placeholder="Ask anything…"><button class="btn ink" type="submit">Send</button></form></div>`);
  const box = $("#msgs"), input = $("#cq");
  const paint = () => {
    box.innerHTML = log.length ? log.map(msg).join("") : `<div><div class="sq" style="font-size:24px">Ask it something.</div><p class="i3" style="font-size:14px">Every answer carries its citations and the full retrieval trace. Try one of the questions the factory tested it on:</p>
      <div class="suggest">${sug.map((c) => `<button data-q="${esc(c.question)}"><span>${esc(c.kind.replaceAll("_", " "))}</span>${esc(c.question)}</button>`).join("")}</div></div>`;
    $$(".suggest button", box).forEach((b) => b.addEventListener("click", () => send(b.dataset.q)));
    box.scrollTop = box.scrollHeight;
  };
  const send = async (q) => {
    q = q.trim();
    if (!q) return;
    log.push({ me: q }, { wait: true });
    input.value = "";
    paint();
    try { log[log.length - 1] = { tr: await api(`/api/runs/${S.run}/chat`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) }) }; }
    catch (e) { log[log.length - 1] = { err: e.message }; }
    paint();
  };
  $("#cmp").addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
  paint();
  setTimeout(() => input.focus(), 60);
}
function msg(m) {
  if (m.me) return `<div class="m-me">${esc(m.me)}</div>`;
  if (m.wait) return `<div class="m-bot"><span class="typing"><i></i><i></i><i></i></span></div>`;
  if (m.err) return `<div class="m-bot refused"><div class="ans">${esc(m.err)}</div></div>`;
  const t = m.tr;
  return `<div class="m-bot ${t.refused ? "refused" : ""}"><div class="ans">${esc(t.answer)}</div>
    <div class="cites">${t.refused ? `<span class="status">${dot("hold")}${t.abstained_by_gate ? "refused by the abstain gate" : "refused"}</span>` : ""}
      ${(t.citations || []).map((c) => `<span class="tag">${esc(c)}</span>`).join("")}
      ${(t.tool_calls || []).map((x) => `<span class="tag ember">${esc(x.tool)}</span>`).join("")}
      <span class="mono i4" style="font-size:11px">${t.latency_s}s</span></div>
    <details class="trace"><summary>trace</summary>${traceBlocks(t)}</details></div>`;
}
$("#askBtn").addEventListener("click", openChat);

// ------------------------------------------------------------------ build
function renderBuild() {
  S.run = null;
  $("#askBtn").hidden = true;
  renderSwitch();
  if (STATIC) {
    $("#view").innerHTML = `<div class="build" style="display:block;max-width:760px">
      <div class="eyebrow"><span><b>New agent</b></span><span>read-only snapshot</span></div>
      <h1 class="title" style="font-size:56px">Building runs on <em>your machine.</em></h1>
      <p class="lead" style="font-size:16px">This page is a static snapshot of the factory's runs. Building an agent calls models, so it runs
        from the repo with your own free api key. One command, unattended:</p>
      <pre class="json" style="font-size:13px;margin-top:22px">python -m forgeai build --brief my_brief.md --docs my_docs/ --out runs/my_agent</pre>
      <p class="i3" style="font-size:14px;margin-top:18px">Or start the full console with live build progress: <span class="mono">uvicorn forgeai.server:app --port 7860</span>.
        Setup is in the <a href="https://github.com/adhavan18/forgeai" style="text-decoration:underline">readme</a>.</p></div>`;
    return;
  }
  $("#view").innerHTML = `<div class="build">
    <form id="bf">
      <div class="eyebrow"><span><b>New agent</b></span><span>runs unattended</span></div>
      <h1 class="title" style="font-size:56px">Describe it in <em>one paragraph.</em></h1>
      <p class="lead" style="font-size:16px">Add the documents it should answer from. The factory interviews, checks what the documents can support, builds, tests and reports.</p>
      <div style="height:28px"></div>
      <div class="fld"><label for="bb">Brief</label><textarea id="bb" rows="4" placeholder="I need an assistant that answers HR policy questions for shore staff…"></textarea></div>
      <div class="fld"><label for="bn">Requester notes, optional</label><input id="bn" placeholder="Who to refer people to, tone, things it must never do"></div>
      <div class="fld"><label>Documents</label><div class="drop" id="drop" tabindex="0">Drop PDF, DOCX, Markdown, HTML, CSV or Excel files<br><span class="i4" style="font-size:12.5px">or click to choose</span><input type="file" id="fi" multiple hidden></div><div class="files" id="fl"></div></div>
      <div class="fld"><label for="bm">Name</label><input id="bm" value="new_agent" maxlength="30"></div>
      <div class="fld" id="pf" hidden><label for="bp">Build passcode</label><input id="bp" type="password" autocomplete="off"></div>
      <button class="btn ink lg" id="go" type="submit" disabled>Start the factory</button>
    </form>
    <div style="padding-top:8px"><div class="ch">Live</div><div id="lp">${pipe(null, () => "wait")}</div><div class="term" id="term"><span class="i4">Waiting for a brief.</span></div><div id="bdone" style="margin-top:18px"></div></div>
  </div>`;
  let files = [];
  const drop = $("#drop"), fi = $("#fi");
  const upd = () => { $("#fl").innerHTML = files.map((f) => `<span class="tag">${esc(f.name)}</span>`).join(""); $("#go").disabled = !files.length || !$("#bb").value.trim(); };
  drop.addEventListener("click", () => fi.click());
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fi.click(); } });
  fi.addEventListener("change", () => { files = [...fi.files]; upd(); });
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => { files = [...e.dataTransfer.files]; upd(); });
  $("#bb").addEventListener("input", upd);
  api("/api/health").then((h) => { $("#pf").hidden = !h.build_gated; }).catch(() => {});
  $("#bf").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("#go").disabled = true;
    try {
      const tok = await api("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ passcode: $("#bp").value || "" }) });
      const fd = new FormData();
      fd.append("brief", $("#bb").value);
      fd.append("notes", $("#bn").value);
      fd.append("name", $("#bm").value);
      files.forEach((f) => fd.append("files", f, f.name));
      follow(await api("/api/build", { method: "POST", headers: { Authorization: `Bearer ${tok.token}` }, body: fd }));
    } catch (err) { toast(err.message); $("#go").disabled = false; }
  });
}
function follow(job) {
  const order = STAGES.map(([k]) => k);
  let cur = -1;
  const term = $("#term");
  term.innerHTML = "";
  const paint = () => { $("#lp").innerHTML = pipe(null, (k) => { const i = order.indexOf(k); return i < cur ? "done" : i === cur ? "live" : "wait"; }); };
  paint();
  const es = new EventSource(`/api/build/${job.job}/events`);
  es.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.type === "stage") { cur = order.indexOf(ev.stage); paint(); }
    if (ev.type === "log") {
      const hl = /groundability R\d|tools attached|evalgen: \d+ cases|judge reliability|tournament:|optimizer: iteration|done in/.test(ev.line);
      term.insertAdjacentHTML("beforeend", `<div class="${hl ? "hl" : ""}"><span class="ts">${new Date(ev.t * 1000).toTimeString().slice(0, 8)}</span>${esc(ev.line)}</div>`);
      term.scrollTop = term.scrollHeight;
    }
    if (ev.type === "end") {
      es.close();
      if (ev.status === "done") cur = order.length;
      paint();
      $("#bdone").innerHTML = `<button class="btn ink lg" id="open">Open ${esc(ev.run)} →</button>`;
      $("#open").addEventListener("click", async () => { await loadRuns(); go(`#/run/${ev.run}`); });
    }
  };
  es.onerror = () => toast("Lost the live stream. The build keeps running on the server.");
}
$("#newBtn").addEventListener("click", () => go("#/build"));
if (STATIC) {
  // the snapshot ships with the demo video next to it
  const v = document.createElement("a");
  v.className = "btn ghost";
  v.href = "forgeai_submission.mp4";
  v.textContent = "Watch the demo";
  v.style.textDecoration = "none";
  $(".nav-right").insertBefore(v, $("#askBtn"));
}
(() => {
  const saved = localStorage.getItem("forge-theme");
  if (saved) document.documentElement.dataset.theme = saved;
  $("#themeBtn").addEventListener("click", () => {
    const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem("forge-theme", document.documentElement.dataset.theme);
  });
})();

// ------------------------------------------------------------------ boot
loadRuns().then(route).catch((e) => { $("#view").innerHTML = `<div class="frame"><div class="empty">Can't reach the API: ${esc(e.message)}</div></div>`; });
