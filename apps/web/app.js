// Evidence Platform demo UI - no build step. Talks only to the public /v1 API.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const state = { token: null, user: null, docs: [] };

const EXAMPLES = [
  "How often are privileged permissions re-certified?",
  "Compare the security policy 2025 vs 2026 regarding MFA",
  "Does the Nimbus SLA incident notification period conflict with the MSA contract?",
  "What MFA methods are currently accepted?",
  "How long must visitor logs be retained?",
  "What was APAC revenue in Q2 2026?",
  "What trend does the active users chart show?",
  "What does SLA-NIM-2025-07 commit to for availability?",
  "What is Project Neptune?",
  "What is the capital of Australia?",
];
// Real public-document corpus (python -m scripts.seed_demo --real): [question, title of the document it needs].
// Shown only when the signed-in user can read that document.
const EXAMPLES_REAL = [
  ["What is the minimum length for passwords used as a single-factor authenticator under NIST SP 800-63B?", "NIST SP 800-63B"],
  ["Compare the AAL2 reauthentication time limits in revision 3 and revision 4 of NIST SP 800-63B.", "NIST SP 800-63B"],
  ["Can syncable authenticators be used at AAL3?", "NIST SP 800-63B"],
  ["Which state's law governs the Inktomi and Microsoft software hosting agreement?", "Inktomi"],
  ["How much notice is required to terminate the NETGEAR distributor agreement without cause?", "NETGEAR"],
  ["What was the largest liability in American Express's Balance Sheet in 2022?", "American Express"],
  ["What is the amount of the cash proceeds that JnJ realised from the separation of Kenvue?", "Johnson & Johnson"],
  ["Who is the principal investigator on the application for research contract?", "Application for Research Contract"],
  ["Which account tweets content tagged #WednesdayWisdom?", "Measuring Success"],
  ["Where are the two plants of GODFREY PHILLIPS INDIA LIMITED located?", "Godfrey Phillips"],
];

function store(k, v) { try { v === null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch (_) {} }
function load(k) { try { return sessionStorage.getItem(k); } catch (_) { return null; } }

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const res = await fetch(path, { ...opts, headers });
  const body = res.headers.get("content-type")?.includes("json") ? await res.json() : await res.text();
  if (res.status === 401) { logout(); throw new Error("Session expired - sign in again."); }
  if (!res.ok) throw Object.assign(new Error(body?.message || res.statusText), { status: res.status, body });
  return body;
}

// ------------------------------------------------------------------ auth
async function showLogin() {
  show("login");
  try {
    const { users } = await api("/v1/auth/dev-users");
    $("#dev-users").innerHTML = users.map((u) => `<button data-email="${esc(u.email)}"><b>${esc(u.display_name)}</b>
      <small>${esc(u.tenant)} · ${esc(u.roles.join(", ") || "-")}${u.groups.length ? " · " + esc(u.groups.join(", ")) : ""}</small></button>`).join("");
    $$("#dev-users button").forEach((b) => b.onclick = () => login(b.dataset.email));
  } catch (e) {
    $("#login-error").hidden = false;
    $("#login-error").textContent = `Dev login unavailable (${e.message}). Seed the demo: python -m scripts.seed_demo`;
  }
}
async function login(email) {
  const r = await api("/v1/auth/dev-login", { method: "POST", json: { email } });
  state.token = r.access_token; store("edi-token", r.access_token);
  await boot();
}
function logout() { state.token = null; store("edi-token", null); $("#nav").hidden = true; $("#who").innerHTML = ""; showLogin(); }

async function boot() {
  state.user = await api("/v1/auth/me");
  $("#nav").hidden = false;
  $("#who").innerHTML = `${esc(state.user.email)} · ${esc(state.user.roles.join(", "))} <button id="logout">Sign out</button>`;
  $("#logout").onclick = logout;
  $("#nav-admin").hidden = !(state.user.roles.includes("admin") || state.user.roles.includes("auditor"));
  await refreshDocs();
  show("ask");
}

function show(view) {
  $$(".view").forEach((v) => v.hidden = v.id !== `view-${view}`);
  $$("#nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  ({ library: renderDocs, benchmarks: renderBench, admin: renderAdmin })[view]?.();
}

// ------------------------------------------------------------------ library
async function refreshDocs() {
  state.docs = (await api("/v1/documents")).documents;
  const opts = state.docs.map((d) => `<option value="${d.document_id}" data-family="${d.family_id}">${esc(d.title)}</option>`).join("");
  $("#scope").innerHTML = `<option value="">All accessible documents</option>${opts}`;
  $("#family").innerHTML = `<option value="">New document</option>` + state.docs.map((d) => `<option value="${d.family_id}">New version of: ${esc(d.title)}</option>`).join("");
  $("#cmp-family").innerHTML = `<option value="">— versions of one document —</option>` + state.docs.filter((d) => d.versions.length > 1)
    .map((d) => `<option value="${d.family_id}">${esc(d.title)} (${d.versions.length} versions)</option>`).join("");
  $("#cmp-docs").innerHTML = opts;
  $("#acl-doc").innerHTML = opts;
  renderExamples();
}

function renderExamples() {
  const titles = state.docs.map((d) => d.title);
  const real = EXAMPLES_REAL.filter(([, need]) => titles.some((t) => t.includes(need))).map(([q]) => q);
  const list = real.length ? [...real, "What is the capital of Australia?"] : EXAMPLES;
  $("#examples").innerHTML = list.map((q) => `<button type="button">${esc(q)}</button>`).join("");
  $$("#examples button").forEach((b) => b.onclick = () => { $("#q").value = b.textContent; $("#ask-form").requestSubmit(); });
}

function renderDocs() {
  $("#docs").innerHTML = state.docs.length ? `<table><thead><tr><th>Title</th><th>Status</th><th>Access</th><th>Versions (effective)</th></tr></thead><tbody>${
    state.docs.map((d) => `<tr><td><b>${esc(d.title)}</b><br><span class="muted">${esc((d.versions.at(-1)?.filename || "").split(".").pop().toUpperCase())}</span></td>
      <td class="status-${d.status}">${d.status}</td>
      <td><span class="badge ${d.acl_badge === "restricted" ? "warn" : ""}">${d.acl_badge}</span>${d.acl_subjects ? `<br><span class="muted">${esc(d.acl_subjects.join(", "))}</span>` : ""}</td>
      <td>${d.versions.map((v) => `v${v.version_no} <span class="muted">${v.effective_from} → ${v.effective_to || "current"}</span>
        <span class="status-${v.status}">${v.status}</span> <span class="badge">${esc(v.parser_route || "")}</span>${v.page_count ? ` ${v.page_count} p.` : ""}`).join("<br>")}</td></tr>`).join("")
  }</tbody></table>` : `<p class="muted">No documents you can access yet.</p>`;
}

$("#upload-form").onsubmit = async (e) => {
  e.preventDefault();
  const fd = new FormData();
  fd.append("file", $("#file").files[0]);
  if ($("#title").value) fd.append("title", $("#title").value);
  if ($("#family").value) fd.append("document_family_id", $("#family").value);
  if ($("#effective").value) fd.append("effective_from", $("#effective").value);
  if ($("#acl").value) fd.append("acl", $("#acl").value);
  const out = $("#upload-status");
  out.textContent = "Uploading…";
  try {
    const r = await api("/v1/documents", { method: "POST", body: fd });
    out.textContent = r.duplicate ? "Identical file already uploaded - existing version returned." : `Accepted: job ${r.job_id}`;
    if (r.job_id) await pollJob(r.job_id, out);
    await refreshDocs(); renderDocs();
  } catch (err) { out.innerHTML = `<span class="error">${esc(err.message)}</span>`; }
};

async function pollJob(id, out) {
  for (let i = 0; i < 300; i++) {
    const j = await api(`/v1/jobs/${id}`);
    out.innerHTML = `Job <code>${id.slice(0, 8)}</code>: <b class="status-${j.state}">${j.state}</b> ${Math.round(j.progress * 100)}%
      ${j.retry_count ? ` · retries ${j.retry_count}` : ""}${j.error ? ` · <span class="error">${esc(j.error)}</span>` : ""}`;
    if (["READY", "DEAD_LETTER"].includes(j.state)) return j;
    await new Promise((r) => setTimeout(r, 1000));
  }
}

// ------------------------------------------------------------------ ask

$("#ask-form").onsubmit = async (e) => {
  e.preventDefault();
  const btn = $("#ask-form button[type=submit]"); btn.disabled = true;
  const scopeDoc = $("#scope").value;
  const body = { question: $("#q").value, top_k: 8, options: { rerank: $("#rerank").checked } };
  if ($("#as-of").value) body.as_of = $("#as-of").value;
  if (scopeDoc) body.scope = { document_ids: [scopeDoc] };
  if ($("#mode").value) body.options.retrieval_mode = $("#mode").value;
  $("#answer").innerHTML = `<div class="card muted">Retrieving evidence…</div>`;
  try { renderAnswer(await api("/v1/query", { method: "POST", json: body }), $("#answer")); }
  catch (err) { $("#answer").innerHTML = `<div class="card denied">${esc(err.message)}</div>`; }
  finally { btn.disabled = false; }
};

function citeHtml(text) { return esc(text).replace(/\[(S\d+)\]/g, `<span class="cite" data-ev="$1">$1</span>`); }

// claims whose numbers were computed from cited values, or read from a chart or figure image, are not quoted text
function derivedBadges(r) {
  const claims = (r.citation_report?.claims || []).filter((c) => c.supported);
  const n = (kind) => claims.filter((c) => c.verification === kind).length;
  return (n("computed") ? `<span class="badge" title="Numbers derived (difference or percentage) from values stated in the cited evidence">${n("computed")} computed</span>` : "")
    + (n("chart_reading") ? `<span class="badge" title="Supported by a vision model's reading of a chart, made when the document was indexed, not by printed text">${n("chart_reading")} read from chart</span>` : "")
    + (n("visual") ? `<span class="badge" title="Read from a figure image, not verified against text">${n("visual")} read from figure</span>` : "");
}

function renderAnswer(r, target) {
  const plan = r.query_plan || {};
  const ev = r.evidence || [];
  let html = `<div class="card"><div class="row" style="margin:0 0 10px;justify-content:space-between">
      <div><span class="badge">${esc(plan.query_type)}</span><span class="badge">${esc(plan.temporal_label || "")}</span>
      ${r.abstained ? `<span class="badge warn">abstained: ${esc(r.abstain_reason)}</span>` : `<span class="badge ok">${(r.citation_report?.claims || []).filter((c) => c.supported).length} supported claims</span>${derivedBadges(r)}`}</div>
      <span class="muted" style="font-size:12px">trace ${esc((r.trace_id || "").slice(0, 16))} · ${r.latency_ms} ms${r.cost_usd ? ` · $${r.cost_usd}` : ""} · ${esc(r.model || "")}</span></div>`;
  if (r.citation_report?.generator_fallback) html += `<div class="abstain" style="margin-bottom:10px"><b>Answered without the LLM.</b> ${esc(r.citation_report.generator_fallback)}<br><span class="muted">This answer was copied from the evidence by the offline generator.</span></div>`;
  html += r.abstained ? `<div class="abstain"><b>Insufficient evidence.</b> ${esc(r.answer)}<br><span class="muted">The system refuses to guess rather than answer without support.</span></div>`
    : `<div class="answer">${citeHtml(r.answer)}</div>`;
  if (r.comparison?.status) {
    const c = r.comparison;
    html += `<div class="conflict"><b>${c.status === "potential_conflict" ? "⚠ Potential conflict" : c.status}</b> - ${esc(c.topic)}<br>${
      Object.entries(c.sources).map(([src, cell]) => `${esc(src)}: <b>${esc(cell.value || "n/a")}</b> ${cell.evidence ? `<span class="cite" data-ev="${cell.evidence}">${cell.evidence}</span>` : ""}`).join("<br>")
    }${c.note ? `<br><span class="muted">${esc(c.note)}</span>` : ""}</div>`;
  }
  if (r.changes?.length) html += `<h3>What changed</h3>${renderChanges(r.changes)}`;
  html += `</div>`;
  if (ev.length) {
    html += `<div class="card"><h2>Evidence</h2><div class="evidence">${ev.map((e) => `<div class="ev" data-chunk="${e.chunk_id}" data-ev="${e.evidence_id}">
      <div class="head"><b>${e.evidence_id} · ${esc(e.document)} v${e.version_no}</b><span class="badge">${e.support_type}</span>${e.locator?.read_by ? `<span class="badge warn" title="This text is a vision model's reading of the chart, made at indexing time">chart read by ${esc(e.locator.read_by)}</span>` : ""}</div>
      <div class="loc">${esc(e.filename)} · page ${e.page ?? "-"}${e.section ? " · " + esc(e.section) : ""}${e.scope ? " · " + esc(e.scope) : ""}</div>
      <div class="txt">${esc(e.text)}</div>
      ${e.locator?.cells ? `<div class="scores">cells: ${e.locator.cells.map((c) => `${esc(c.row_label)} × ${esc(c.header)} = <b>${esc(c.value)}</b>`).join("; ")}</div>` : ""}
      <div class="scores">dense ${fmt(e.scores.dense)} · bm25 ${fmt(e.scores.sparse)} · rrf ${fmt(e.scores.fusion)} · rerank ${fmt(e.scores.rerank)}</div></div>`).join("")}</div></div>`;
  }
  const lb = r.latency_breakdown || {};
  const max = Math.max(1, ...Object.values(lb));
  if (Object.keys(lb).length) {
    html += `<div class="card"><h2>Latency breakdown <span class="muted" style="font-weight:400">(OpenTelemetry trace ${esc(r.trace_id)})</span></h2><div class="bars">${
      Object.entries(lb).map(([k, v]) => `<span>${esc(k)}</span><div class="bar" style="width:${(v / max) * 100}%"></div><span class="muted">${v} ms</span>`).join("")}</div>
      <h3>Query plan</h3><pre>${esc(JSON.stringify(plan, null, 2))}</pre></div>`;
  }
  target.innerHTML = html;
  $$(".ev", target).forEach((el) => el.onclick = () => openViewer(el.dataset.chunk, ev.find((x) => x.chunk_id === el.dataset.chunk)));
  $$(".cite", target).forEach((el) => el.onclick = () => { const e = ev.find((x) => x.evidence_id === el.dataset.ev); if (e) openViewer(e.chunk_id, e); });
}
const fmt = (v) => (v === null || v === undefined ? "-" : Number(v).toFixed(3));

function renderChanges(changes) {
  return changes.map((c) => `<div class="chg ${c.type}"><span class="badge">${c.type}</span> <span class="muted">${esc(c.section)}</span><br>
    ${c.before ? `<del>${esc(c.before)}</del>${c.page_a ? ` <span class="muted">(A p.${c.page_a})</span>` : ""}<br>` : ""}
    ${c.after ? `<ins>${esc(c.after)}</ins>${c.page_b ? ` <span class="muted">(B p.${c.page_b})</span>` : ""}` : ""}</div>`).join("");
}

// ------------------------------------------------------------------ viewer
async function openViewer(chunkId, ev) {
  const dlg = $("#viewer");
  $("#page").innerHTML = `<div class="blank">Loading…</div>`;
  $("#viewer-side").innerHTML = "";
  dlg.showModal();
  try {
    const d = await api(`/v1/evidence/${chunkId}`);
    $("#viewer-title").innerHTML = `<b>${esc(d.document)}</b> v${d.version_no} · ${esc(d.filename)} · page ${d.page.page_no}${d.page.ocr_used ? ' <span class="badge warn">OCR</span>' : ""}`;
    const page = $("#page");
    const ratio = d.page.width && d.page.height ? d.page.height / d.page.width : 1.3;
    page.style.width = "min(760px, 100%)";
    page.innerHTML = d.page_image_url ? `<img src="${d.page_image_url}" alt="page ${d.page.page_no}">`
      : `<div class="blank" style="aspect-ratio:${1 / ratio}">No page rendering for this format; boxes show the element position on the page/slide.</div>`;
    const bbox = d.locator.bbox;
    if (bbox) {
      const hl = document.createElement("div");
      hl.className = "hl";
      Object.assign(hl.style, { left: `${bbox[0] * 100}%`, top: `${bbox[1] * 100}%`, width: `${(bbox[2] - bbox[0]) * 100}%`, height: `${(bbox[3] - bbox[1]) * 100}%` });
      page.appendChild(hl);
      setTimeout(() => hl.scrollIntoView({ block: "center", behavior: "smooth" }), 250);
    }
    const loc = d.locator;
    $("#viewer-side").innerHTML = `<h3>Locator</h3><pre>${esc(JSON.stringify({ page: loc.page, section_path: loc.section_path, element_type: loc.element_type,
        bbox: loc.bbox, table_id: loc.table_id, figure_id: loc.figure_id }, null, 1))}</pre>
      ${ev?.locator?.cells ? `<h3>Cells used</h3><table>${ev.locator.cells.map((c) => `<tr><td>${esc(c.row_label)}</td><td>${esc(c.header)}</td><td class="num"><b>${esc(c.value)}</b></td></tr>`).join("")}</table>` : ""}
      ${d.figure_url ? `<h3>Figure crop</h3><img src="${d.figure_url}" alt="figure">` : ""}
      <h3>Passage</h3><pre>${esc(d.text)}</pre>
      <p><a href="${d.original_url}" target="_blank" rel="noopener">Open original</a> <span class="muted">(signed link, ${d.url_ttl_seconds}s)</span></p>`;
  } catch (err) {
    $("#page").innerHTML = `<div class="denied">${err.status === 404 ? "Not found or not permitted." : esc(err.message)}</div>`;
  }
}
$("#viewer-close").onclick = () => $("#viewer").close();

// ------------------------------------------------------------------ compare
$("#compare-form").onsubmit = async (e) => {
  e.preventDefault();
  const docs = $$("#cmp-docs option").filter((o) => o.selected).map((o) => o.value);
  const body = { topic: $("#cmp-topic").value };
  if (docs.length >= 2) body.document_ids = docs;
  else {
    body.family_id = $("#cmp-family").value || null;
    if ($("#cmp-a").value) body.as_of_a = $("#cmp-a").value;
    if ($("#cmp-b").value) body.as_of_b = $("#cmp-b").value;
  }
  $("#compare-out").innerHTML = `<div class="card muted">Comparing…</div>`;
  try {
    const r = await api("/v1/compare", { method: "POST", json: body });
    const groups = {};
    (r.evidence || []).forEach((ev) => (groups[ev.scope || ev.document] ||= []).push(ev));
    const wrap = document.createElement("div");
    renderAnswer(r, wrap);
    $("#compare-out").innerHTML = `<div class="card"><h2>Side by side</h2><div class="side-by-side">${Object.entries(groups).map(([scope, evs]) =>
      `<div><h3>${esc(scope)}</h3>${evs.map((ev) => `<div class="ev" style="margin-bottom:8px"><div class="loc">${ev.evidence_id} · page ${ev.page} · ${esc(ev.section)}</div><div class="txt">${esc(ev.text)}</div></div>`).join("")}</div>`).join("")}</div>
      ${r.comparison?.counts ? `<p class="muted">Diff: ${r.comparison.counts.added} added · ${r.comparison.counts.removed} removed · ${r.comparison.counts.modified} modified (${r.comparison.sections_aligned} sections aligned)</p>` : ""}
      ${r.changes?.length ? `<h3>All changes</h3>${renderChanges(r.changes)}` : ""}</div>`;
    $("#compare-out").appendChild(wrap);
  } catch (err) { $("#compare-out").innerHTML = `<div class="card denied">${esc(err.message)}</div>`; }
};

// ------------------------------------------------------------------ benchmarks
const BENCH_COLS = ["recall@1", "recall@5", "mrr", "ndcg@10", "answer_correct", "citation_precision", "page_accuracy", "abstention_f1", "acl_leaks", "latency_p95_ms"];
async function renderBench() {
  try {
    const { reports, baselines = [], load_tests = [] } = await api("/v1/benchmarks");
    const baseHtml = baselines.length ? `<h3>Regression baselines</h3><table><thead><tr><th>baseline</th>${BENCH_COLS.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${
      baselines.map((b) => `<tr><td>${esc(b.embedder || b.file)}</td>${BENCH_COLS.map((c) => `<td class="num">${b.overall?.[c] ?? "-"}</td>`).join("")}</tr>`).join("")}</tbody></table>` : "";
    const loadHtml = load_tests.length ? `<h3>Load tests</h3><table><thead><tr><th>run</th><th>mode</th><th>concurrency</th><th>queries</th><th>errors</th><th>QPS</th><th>p50 ms</th><th>p95 ms</th><th>p99 ms</th><th>docs ingested meanwhile</th></tr></thead><tbody>${
      load_tests.map((l) => `<tr><td>${esc(l.file)}</td><td>${esc(l.mode)}</td><td class="num">${l.concurrency}</td><td class="num">${l.queries}</td><td class="num">${l.errors}</td><td class="num">${l.throughput_qps}</td><td class="num">${l.latency_ms?.p50}</td><td class="num">${l.latency_ms?.p95}</td><td class="num">${l.latency_ms?.p99}</td><td class="num">${l.concurrent_ingestion?.documents ?? 0}</td></tr>`).join("")}</tbody></table>` : "";
    $("#bench").innerHTML = baseHtml + loadHtml + (reports.length ? reports.map((rep) => `<h3>${esc(rep.file)} <span class="muted">git ${esc(rep.git_sha || "-")} · ${esc(rep.dataset)} · ${esc(rep.embedder || "")}</span></h3>
      <table><thead><tr><th>config</th>${BENCH_COLS.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${
      Object.entries(rep.configs || {}).map(([name, m]) => `<tr><td>${esc(name)}</td>${BENCH_COLS.map((c) => `<td class="num">${m[c] ?? "-"}</td>`).join("")}</tr>`).join("")}</tbody></table>`).join("")
      : `<p class="muted">No reports yet. Run: python -m benchmarks.runners.run_benchmark</p>`);
  } catch (err) { $("#bench").innerHTML = `<p class="error">${esc(err.message)}</p>`; }
}

// ------------------------------------------------------------------ admin
async function renderAdmin() {
  if (state.user.roles.includes("admin")) {
    try {
      const u = await api("/v1/admin/users");
      $("#users").innerHTML = `<table><thead><tr><th>User</th><th>Roles</th><th>Groups</th></tr></thead><tbody>${
        u.users.map((x) => `<tr><td>${esc(x.email)}</td><td>${x.roles.map((r) => `<span class="badge">${esc(r)}</span>`).join("")}</td><td>${esc(x.groups.join(", "))}</td></tr>`).join("")}</tbody></table>`;
    } catch (err) { $("#users").innerHTML = `<p class="error">${esc(err.message)}</p>`; }
  } else { $("#users").innerHTML = `<p class="muted">Admins only.</p>`; }
  try {
    const a = await api("/v1/audit?limit=60");
    $("#audit").innerHTML = `<table><thead><tr><th>When</th><th>Action</th><th>Resource</th><th>Outcome</th><th>Details</th></tr></thead><tbody>${
      a.events.map((e) => `<tr><td class="muted">${esc(e.created_at.replace("T", " ").slice(0, 19))}</td><td>${esc(e.action)}</td><td>${esc(e.resource)}</td>
        <td><span class="badge ${e.outcome === "denied" ? "bad" : "ok"}">${esc(e.outcome)}</span></td><td class="muted">${esc(JSON.stringify(e.metadata)).slice(0, 140)}</td></tr>`).join("")}</tbody></table>`;
  } catch (err) { $("#audit").innerHTML = `<p class="muted">${esc(err.message)}</p>`; }
}
$("#acl-form").onsubmit = async (e) => {
  e.preventDefault();
  try {
    const r = await api("/v1/admin/acl", { method: "POST", json: { document_id: $("#acl-doc").value, subject: $("#acl-subject").value,
      permission: $("#acl-perm").value, action: $("#acl-action").value } });
    $("#acl-out").textContent = `Applied. Index payload now: ${JSON.stringify(r.acl_subjects_by_version)}`;
    renderAdmin();
  } catch (err) { $("#acl-out").innerHTML = `<span class="error">${esc(err.message)}</span>`; }
};

$$("#nav button").forEach((b) => b.onclick = () => show(b.dataset.view));
(async () => {
  state.token = load("edi-token");
  if (state.token) { try { await boot(); return; } catch (_) { /* fall through to login */ } }
  showLogin();
})();
