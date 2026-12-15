/* Signal North: one integrated front end over the published data snapshots. */
(() => {
"use strict";
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const get = f => fetch("./data/" + f + "?v=" + (window.SN_V || Date.now()), {cache: "no-store"}).then(r => r.ok ? r.json() : null).catch(() => null);
const money = (v, cur) => {
  if (v == null || isNaN(v)) return "—";
  const s = cur && cur !== "CAD" ? ({USD: "US$", GBP: "£", EUR: "€", SGD: "S$", HKD: "HK$", AUD: "A$", NZD: "NZ$"}[cur] || cur + " ") : "$";
  const a = Math.abs(v);
  return s + (a >= 1e9 ? (v / 1e9).toFixed(1) + "B" : a >= 1e6 ? (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + "M" : a >= 1e3 ? Math.round(v / 1e3) + "K" : Math.round(v));
};
const num = v => v == null ? "—" : Number(v).toLocaleString("en-CA");
const chg = (v, opts = {}) => {
  if (v == null) return '<span class="mute">—</span>';
  const cls = Math.abs(v) < (opts.flat ?? 5) ? "" : v > 0 ? "up" : "dn";
  return `<span class="${cls}">${v > 0 ? "▲ +" : v < 0 ? "▼ " : ""}${Math.round(v)}%</span>`;
};
const date = d => d ? new Date(d.length === 10 ? d + "T12:00:00" : d).toLocaleDateString("en-CA", {year: "numeric", month: "short", day: "numeric"}) : "";
const stat = s => `<span class="st ${esc((s || "").split(" ")[0])}">${s === "Rising" ? "▲ " : s === "Easing" ? "▼ " : s === "Mixed" ? "◆ " : ""}${esc(s)}</span>`;
const PROV_ORDER = ["BC","AB","SK","MB","ON","QC","NB","NS","PE","NL","YT","NT","NU"];
const TILE_POS = {YT:[0,0],NT:[1,0],NU:[2,0],BC:[0,1],AB:[1,1],SK:[2,1],MB:[3,1],ON:[4,1],QC:[5,1],NL:[7,1],NB:[5,2],PE:[6,2],NS:[7,2]};
let D = {}, ENF = [], ORGS = null, R = {pat: "", m: "per100k", prov: "ON"}, E = {page: 1};

/* ---------- tooltip ---------- */
const tip = $("#tip");
document.addEventListener("mousemove", e => {
  const t = e.target.closest("[data-tip]");
  if (!t) { tip.style.display = "none"; return; }
  tip.innerHTML = t.dataset.tip; tip.style.display = "block";
  const x = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8);
  tip.style.left = x + "px"; tip.style.top = (e.clientY + 16) + "px";
});

/* ---------- CSV ---------- */
function csv(name, rows) {
  const body = rows.map(r => r.map(v => `"${String(v ?? "").replace(/"/g, '""')}"`).join(",")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["﻿" + body], {type: "text/csv"}));
  a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/* ---------- routing ---------- */
function route() {
  const [v, arg] = (location.hash.slice(1) || "brief").split("/");
  const view = ["brief","patterns","regions","enforcement","organizations","sources"].includes(v) ? v : "brief";
  $$(".view").forEach(el => el.hidden = el.id !== "v-" + view);
  $$("nav.top a").forEach(a => a.dataset.v === view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (!D.ins) return;
  if (view === "patterns") renderPattern(arg || D.ins.patterns[0].id);
  if (view === "regions") { if (arg) { R.prov = arg; } renderRegions(); }
  if (view === "organizations") loadOrgs();
  if (arg === undefined || view !== "patterns") scrollTo(0, 0);
}
addEventListener("hashchange", route);

/* ---------- boot ---------- */
Promise.all([get("insights.json"), get("enforcement_unified.json"), get("fraud_stats.json"), get("status.json"),
  get("news_status.json"), get("canadian_source_registry.json"), get("research_library.json"), get("cafc_source_status.json")])
.then(([ins, enf, fs, st, ns, reg, lib, cst]) => {
  if (!ins) { $("#main").insertAdjacentHTML("afterbegin", '<div class="wrap hero"><p>Data could not be loaded. Please refresh.</p></div>'); return; }
  D = {ins, fs, st, ns, reg, lib, cst, P: Object.fromEntries(ins.patterns.map(p => [p.id, p]))};
  ENF = (enf && enf.actions) || [];
  renderBrief(); buildPatternNav(); initRegions(); initEnforcement(); renderSources();
  route();
});

/* ---------- BRIEF ---------- */
function renderBrief() {
  const I = D.ins, P = D.P;
  $("#bDate").textContent = `Canadian financial crime intelligence · data through ${date(I.reference_date)}`;
  const m = (D.fs && D.fs.metrics) || [];
  const y25 = m.find(x => x.id === "cafc-2025"), h26 = m.find(x => x.id === "cafc-h1-2026");
  $("#bStats").innerHTML = [
    y25 && `<div class="stat"><b>${money(y25.amount_cad)}+</b><span>fraud losses reported to the Canadian Anti-Fraud Centre in 2025</span><a href="${esc(y25.source_url)}" target="_blank" rel="noopener">CAFC ↗</a></div>`,
    h26 && `<div class="stat"><b>${money(h26.amount_cad)}</b><span>reported in the first half of 2026 alone</span><a href="${esc(h26.source_url)}" target="_blank" rel="noopener">CAFC ↗</a></div>`,
    `<div class="stat"><b>${num(ENF.filter(e => e.country === "CA" && e.date >= iso(-365)).length)}</b><span>Canadian regulator actions in the last 12 months</span></div>`,
    `<div class="stat"><b>${num(I.totals.headlines_last_90d)}</b><span>Canadian fraud news reports in the last 90 days</span></div>`
  ].filter(Boolean).join("");
  const rising = I.patterns.filter(p => p.signal.status === "Rising");
  const pick = [...rising, ...I.patterns.filter(p => p.signal.status === "Mixed")].slice(0, 3);
  $("#bRising").innerHTML = pick.map(p => `<a class="card pcard" href="#patterns/${p.id}">
    <div class="phead">${stat(p.signal.status)}<span class="conf">${esc(p.signal.confidence)} confidence</span></div>
    <h3>${esc(p.name)}</h3>
    <p class="exp">${esc(p.analysis.expect[0])}</p>
    <p class="mute small">${esc(p.analysis.happening[0])}</p>
    <div><b style="font-weight:500;font-size:15px">Do first</b><ul>${p.actions.controls.slice(0, 2).map(a => `<li>${esc(a)}</li>`).join("")}</ul></div>
    <span class="go">Evidence &amp; full playbook →</span></a>`).join("");
  const shared = I.regions.shared_rising.slice().sort((a, b) => b.provinces.length - a.provinces.length);
  $("#bRepeat").innerHTML = shared.length ? shared.map(s => {
    const p = P[s.id];
    return `<div class="repeat"><div><a href="#patterns/${s.id}"><b style="font-weight:500">${esc(s.name)}</b></a><br><span class="conf">growing in ${s.provinces.length} of 13 · ${stat(p.signal.status)}</span></div>
    <div class="pchips">${s.provinces.map(c => { const v = p.provinces[c]; return `<span data-tip="${esc(I.provinces[c])}: ${v.change_pct > 0 ? "+" : ""}${Math.round(v.change_pct)}% (${esc(v.change_basis)}), ${v.per100k ?? "—"} reports per 100k">${c} <b>+${Math.round(v.change_pct)}%</b></span>`; }).join("")}</div></div>`;
  }).join("") : '<p class="mute">No pattern is growing in three or more provinces in the latest data.</p>';
  renderBoard();
  const ca = mixAgencies(ENF.filter(e => e.country === "CA"), 6);
  $("#bEnf").innerHTML = ca.map(enfLi).join("");
  const ex = I.patterns.flatMap(p => p.examples.map(e => ({...e, pat: p.name}))).sort((a, b) => b.date.localeCompare(a.date));
  const seen = new Set();
  $("#bNews").innerHTML = ex.filter(e => !seen.has(e.title) && seen.add(e.title)).slice(0, 6).map(e => `<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a><small>${date(e.date)} · ${esc(e.pat)}${e.province ? " · mentions " + e.province : ""}</small></li>`).join("");
}
const iso = days => new Date(Date.now() + days * 864e5).toISOString().slice(0, 10);
const enfLi = e => `<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.entity || e.title)}</a> ${e.amount ? `<b style="font-weight:600">${money(e.amount, e.currency)}</b>` : ""}<small>${date(e.date)} · ${esc(e.agency)}${e.sector ? " · " + esc(e.sector) : ""}${e.province ? " · " + e.province : ""}${e.entity && e.title && !e.title.includes(e.entity) ? " · " + esc(e.title) : ""}</small></li>`;
const mixAgencies = (list, n) => { const out = [], per = {}; for (const e of list) { per[e.agency] = (per[e.agency] || 0) + 1; if (per[e.agency] <= 2 || e.amount) out.push(e); if (out.length >= n) break; } return out; };

function boardRows() {
  return D.ins.patterns.map(p => {
    const c = p.cafc || {};
    const lastLoss = c.years && c.last_year ? c.years[c.last_year].loss : null;
    return {p, c, lastLoss};
  });
}
function renderBoard() {
  const rows = boardRows();
  const ly = (rows.find(r => r.c.last_year) || {}).c?.last_year;
  $("#bBoard").innerHTML = `<thead><tr><th>Pattern</th><th>Signal</th><th class="n">Fraud-centre losses ${ly ? ly + " (to date)" : ""}</th><th class="n">Loss change</th><th class="n">Share of reports</th><th class="n">News share, 12 mo</th><th class="n">Provinces growing</th><th class="n">Regulator actions</th><th>News, last 24 months</th></tr></thead><tbody>` +
    rows.map(({p, c, lastLoss}) => `<tr><td><a href="#patterns/${p.id}">${esc(p.name)}</a></td><td>${stat(p.signal.status)}<br><span class="conf">${esc(p.signal.confidence)}</span></td>
    <td class="n">${c.years && lastLoss ? money(lastLoss) : '<span class="mute">n/a</span>'}</td><td class="n">${chg(c.loss_change_pct)}</td><td class="n">${chg(c.share_of_reports_change_pct)}</td>
    <td class="n">${chg(p.news.share_change_pct)}</td><td class="n">${p.provinces ? p.rising_in.length + " of 13" : '<span class="mute">n/a</span>'}</td><td class="n">${num(p.enforcement.count)}</td>
    <td>${spark(Object.values(p.news.by_month))}</td></tr>`).join("") + "</tbody>";
  $("#dlBoard").onclick = () => csv("signal-north-pattern-board.csv", [["Pattern","Signal","Confidence","Expectation","CAFC losses latest year","Loss change %","Share of reports change %","News share change 12m %","Provinces growing","Regulator actions"],
    ...rows.map(({p, c, lastLoss}) => [p.name, p.signal.status, p.signal.confidence, p.analysis.expect.join(" "), lastLoss ?? "", c.loss_change_pct ?? "", c.share_of_reports_change_pct ?? "", p.news.share_change_pct ?? "", p.rising_in.length, p.enforcement.count])]);
}
function spark(vals) {
  const W = 120, H = 26, mx = Math.max(1, ...vals), bw = W / Math.max(vals.length, 1);
  return `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true" style="width:${W}px">${vals.map((v, i) => `<rect x="${(i * bw + .5).toFixed(1)}" y="${(H - v / mx * H).toFixed(1)}" width="${Math.max(bw - 1, 1).toFixed(1)}" height="${(v / mx * H).toFixed(1)}" rx="1" fill="currentColor" opacity="${i >= vals.length - 3 ? .9 : .45}"/>`).join("")}</svg>`;
}

/* ---------- PATTERNS ---------- */
function buildPatternNav() {
  $("#pList").innerHTML = D.ins.patterns.map(p => `<button data-p="${p.id}"><span>${esc(p.name)}</span><i class="dot ${esc(p.signal.status.split(" ")[0])}" title="${esc(p.signal.status)}"></i></button>`).join("");
  $("#pList").onclick = e => { const b = e.target.closest("button"); if (b) location.hash = "patterns/" + b.dataset.p; };
}
function renderPattern(id) {
  const p = D.P[id] || D.ins.patterns[0], I = D.ins;
  $$("#pList button").forEach(b => b.setAttribute("aria-current", b.dataset.p === p.id));
  const c = p.cafc, a = p.analysis;
  const enf = p.enforcement.recent;
  $("#pDetail").innerHTML = `
  <div class="kicker">Pattern</div>
  <h1 class="h1s">${esc(p.name)}</h1>
  <div class="phead">${stat(p.signal.status)}<span class="conf">${esc(a.confidence_note)}</span></div>
  <p class="lede">${esc(p.short)}</p>

  <div class="lyr"><div class="kicker"><b>1</b> What the data shows</div>
   <div class="charts">
    ${c ? `<div class="card chart"><h4>Losses reported to the Canadian Anti-Fraud Centre</h4><p>${esc(p.cafc_categories.join(", "))} · ${c.last_year}: first ${c.months_in_last_year} months</p>${cafcChart(c)}</div>` : `<div class="card chart"><h4>No fraud-centre category</h4><p>The CAFC doesn’t track this pattern as a category, so it is measured through news and regulator actions.</p></div>`}
    <div class="card chart"><h4>Canadian news reports per month</h4><p>${p.news.last_12m} in the last 12 months · share of all fraud coverage ${p.news.share_change_pct == null ? "—" : (p.news.share_change_pct > 0 ? "up " : "down ") + Math.abs(Math.round(p.news.share_change_pct)) + "%"}</p>${newsChart(p.news.by_month)}</div>
   </div>
   ${p.provinces ? `<div class="card chart" style="margin-top:16px"><h4>By province</h4><p>Reports per 100,000 residents in ${c.last_year} (full-year pace). Colour shows the change from ${+c.last_year - 1}.</p>${miniTiles(p)}</div>` : ""}
  </div>

  <div class="lyr"><div class="kicker"><b>2</b> The analysis</div>
   <div class="ana">
    <div><h4>What’s happening</h4><ul>${a.happening.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    <div><h4>Where it repeats</h4><ul>${(a.where.length ? a.where : ["No regional breakdown for this pattern."]).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
     ${p.world.top.length ? `<div class="pchips" style="margin-top:8px">${p.world.top.slice(0, 8).map(w => `<span>${esc(w.name)} <b>${w.headlines}</b></span>`).join("")}</div><p class="note">Other countries named in recent English headlines (last 90 days).</p>` : ""}</div>
    <div><h4>What to expect</h4><ul>${a.expect.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
   </div>
  </div>

  <div class="lyr"><div class="kicker"><b>3</b> What to do</div>
   <div class="act">
    <div><h4>Red flags to watch</h4><ul>${p.actions.red_flags.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    <div><h4>Controls to put in place</h4><ul>${p.actions.controls.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
    <div><h4>Report and escalate</h4><ul>${p.actions.report.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>
   </div>
   <div class="row-actions"><button class="pill dark" id="cpy">Copy as team checklist</button><button class="pill" id="dlp">Download pattern brief (CSV)</button><span class="copied" id="cpyok" hidden>Copied</span></div>
   <p class="note">General guidance drawn from public sources, not legal advice. Check your obligations with FINTRAC guidance and your regulator.</p>
  </div>

  <div class="lyr"><div class="kicker">Evidence</div>
   <div class="two">
    <div><h3 class="h3s">Related regulator actions (${p.enforcement.count})</h3>${enf.length ? `<ul class="list">${enf.map(enfLi).join("")}</ul><a class="more" href="#enforcement" data-pat="${p.id}">All ${p.enforcement.count} actions →</a>` : '<p class="mute">No linked regulator actions yet.</p>'}</div>
    <div><h3 class="h3s">Recent reporting</h3><ul class="list">${p.examples.map(e => `<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a><small>${date(e.date)}${e.province ? " · mentions " + e.province : ""} · unverified lead</small></li>`).join("") || '<li class="mute">No recent headlines.</li>'}</ul></div>
   </div>
  </div>`;
  const more = $("#pDetail .more[data-pat]");
  if (more) more.onclick = () => { $("#eP").value = p.id; $("#eC").value = ""; E.page = 1; renderEnfTable(); };
  const text = () => [`${p.name} · Signal North (${I.reference_date})`, `Signal: ${p.signal.status} (${p.signal.confidence} confidence)`, "",
    "What's happening:", ...a.happening.map(x => "- " + x), "", "What to expect:", ...a.expect.map(x => "- " + x), "",
    "Red flags:", ...p.actions.red_flags.map(x => "[ ] " + x), "", "Controls:", ...p.actions.controls.map(x => "[ ] " + x), "",
    "Report and escalate:", ...p.actions.report.map(x => "[ ] " + x), "", location.href].join("\n");
  $("#cpy").onclick = () => navigator.clipboard.writeText(text()).then(() => { $("#cpyok").hidden = false; setTimeout(() => $("#cpyok").hidden = true, 2000); });
  $("#dlp").onclick = () => csv(`signal-north-${p.id}.csv`, [["Section","Item"], ["Pattern", p.name], ["Signal", p.signal.status + " · " + p.signal.confidence],
    ...a.happening.map(x => ["What's happening", x]), ...a.where.map(x => ["Where", x]), ...a.expect.map(x => ["Expect", x]),
    ...p.actions.red_flags.map(x => ["Red flag", x]), ...p.actions.controls.map(x => ["Control", x]), ...p.actions.report.map(x => ["Report", x]),
    ...enf.map(e => ["Regulator action", `${e.date} ${e.agency} ${e.entity || ""} ${e.amount ? money(e.amount, e.currency) : ""} ${e.url}`])]);
}
function cafcChart(c) {
  const ys = Object.keys(c.years), useLoss = ys.some(y => c.years[y].loss > 0);
  const val = y => useLoss ? c.years[y].loss : c.years[y].reports;
  const W = 460, H = 190, L = 50, B = 24, T = 14, mx = Math.max(1, ...ys.map(val)), bw = (W - L) / ys.length;
  const ticks = [0, mx / 2, mx];
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${useLoss ? "Reported losses" : "Reports"} by year">`;
  ticks.forEach(t => { const y = T + (H - B - T) * (1 - t / mx); s += `<line x1="${L}" x2="${W}" y1="${y}" y2="${y}" stroke="var(--rule)"/><text x="${L - 6}" y="${y + 4}" text-anchor="end">${useLoss ? money(t) : num(Math.round(t))}</text>`; });
  ys.forEach((y, i) => {
    const v = val(y), h = (H - B - T) * v / mx, x = L + i * bw + bw * .18, w = bw * .64, partial = y === c.last_year && c.months_in_last_year < 12;
    const lpv = c.loss_per_victim[y];
    s += `<rect x="${x}" y="${H - B - h}" width="${w}" height="${h}" rx="4" fill="var(--ink)" opacity="${partial ? .45 : .85}" data-tip="<b>${y}${partial ? " (Jan–" + ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"][c.months_in_last_year] + ")" : ""}</b><br>${money(c.years[y].loss)} reported losses<br>${num(c.years[y].reports)} reports · ${num(c.years[y].victims)} victims${lpv ? "<br>" + money(lpv) + " per victim" : ""}"/>`;
    s += `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${y}${partial ? "*" : ""}</text>`;
  });
  return s + `</svg><p class="note">* Partial year. ${useLoss ? "" : "No loss amounts recorded for this category; bars show reports. "}Self-reported to the CAFC; only a fraction of fraud is ever reported.</p>`;
}
function newsChart(bm) {
  const ks = Object.keys(bm), vals = Object.values(bm), W = 460, H = 190, L = 30, B = 24, T = 14, mx = Math.max(1, ...vals), bw = (W - L) / Math.max(ks.length, 1);
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="News reports per month">`;
  [0, mx].forEach(t => { const y = T + (H - B - T) * (1 - t / mx); s += `<line x1="${L}" x2="${W}" y1="${y}" y2="${y}" stroke="var(--rule)"/><text x="${L - 6}" y="${y + 4}" text-anchor="end">${t}</text>`; });
  ks.forEach((k, i) => {
    const h = (H - B - T) * vals[i] / mx, x = L + i * bw + 1;
    s += `<rect x="${x}" y="${H - B - h}" width="${Math.max(bw - 2, 1)}" height="${Math.max(h, 0)}" rx="2" fill="var(--up)" opacity=".8"/><rect x="${x}" y="${T}" width="${bw}" height="${H - B - T}" fill="transparent" data-tip="<b>${k}</b><br>${vals[i]} report${vals[i] === 1 ? "" : "s"}"/>`;
    if (k.endsWith("-01") || (i === 0 && !ks.slice(1, 4).some(z => z.endsWith("-01")))) s += `<text x="${x}" y="${H - 6}">${k.slice(0, 4)}</text>`;
  });
  return s + `</svg><p class="note">Headlines found by our news collection; collection grew over time, so compare shares, not raw counts.</p>`;
}
function tileColor(v, m) {
  if (v == null) return "var(--panel)";
  if (m === "change_pct") { const a = Math.min(Math.abs(v), 60) / 60 * 70 + 12; return v >= 5 ? `color-mix(in srgb,var(--up) ${a}%,var(--panel))` : v <= -5 ? `color-mix(in srgb,var(--down) ${a}%,var(--panel))` : "var(--soft)"; }
  return `color-mix(in srgb,var(--ink) ${Math.round(8 + v * 62)}%,var(--panel))`;
}
const ink = (v, m) => (m === "change_pct" ? Math.min(Math.abs(v || 0), 60) / 60 * 70 + 12 > 55 : (v || 0) > .55) ? "color:var(--bg)" : "";
function miniTiles(p) {
  const vals = PROV_ORDER.map(c => p.provinces[c].per100k || 0), mx = Math.max(...vals, 1);
  return `<div class="tiles" style="max-width:560px">${PROV_ORDER.map(c => {
    const v = p.provinces[c], [x, y] = TILE_POS[c];
    return `<a class="tile" href="#regions/${c}" onclick="window.SN_setPat&&SN_setPat('${p.id}')" style="grid-column:${x + 1};grid-row:${y + 1};background:${tileColor(v.change_pct, "change_pct")};${ink(v.change_pct, "change_pct")};text-decoration:none" data-tip="<b>${esc(D.ins.provinces[c])}</b><br>${v.per100k ?? "—"} reports per 100k<br>${money(v.loss_pace)} losses (full-year pace)<br>Change: ${v.change_pct == null ? "too few reports" : (v.change_pct > 0 ? "+" : "") + Math.round(v.change_pct) + "% (" + v.change_basis + ")"}"><b>${c}</b><span>${v.per100k ?? "—"}</span></a>`;
  }).join("")}</div><div class="legend"><i style="background:color-mix(in srgb,var(--down) 60%,var(--panel))"></i>easing <i style="background:var(--soft)"></i>flat <i style="background:color-mix(in srgb,var(--up) 60%,var(--panel))"></i>growing · numbers are reports per 100k</div>`;
}

/* ---------- REGIONS ---------- */
window.SN_setPat = id => { R.pat = id; const s = $("#rPat"); if (s) s.value = id; };
function initRegions() {
  const ps = D.ins.patterns.filter(p => p.provinces);
  $("#rPat").innerHTML = `<option value="">All fraud-centre categories</option>` + ps.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
  $("#rPat").onchange = e => { R.pat = e.target.value; renderRegions(); };
  $$("#v-regions .seg button").forEach(b => b.onclick = () => { R.m = b.dataset.m; $$("#v-regions .seg button").forEach(x => x.setAttribute("aria-pressed", x === b)); renderRegions(); });
  $("#rTiles").onclick = e => { const t = e.target.closest(".tile"); if (t) { R.prov = t.dataset.c; renderRegions(); } };
  const W = D.ins.world;
  $("#wNote").textContent = W.note;
  $("#wTable").innerHTML = `<thead><tr><th>Country</th><th class="n">Matching headlines, 90 days</th><th class="n">Regulator actions on file</th><th>Main patterns</th></tr></thead><tbody>` +
    W.countries.slice(0, 40).map(c => `<tr><td>${esc(c.name)}</td><td class="n">${num(c.headlines_90d)}</td><td class="n">${num(c.enforcement)}</td><td>${c.top_patterns.map(t => `<a href="#patterns/${t.id}">${esc(t.name)}</a> (${t.headlines})`).join(" · ")}</td></tr>`).join("") + "</tbody>";
}
function provValues() {
  const out = {}, ps = D.ins.patterns.filter(p => p.provinces);
  const pop = c => (D.ins.regions.provinces[c] || {}).population;
  for (const c of PROV_ORDER) {
    if (R.pat) { out[c] = D.P[R.pat].provinces[c]; continue; }
    let rp = 0, lp = 0, prevL = 0;
    for (const p of ps) { const v = p.provinces[c]; rp += v.reports_pace; lp += v.loss_pace; const ys = Object.keys(v.series); prevL += v.series[ys[ys.length - 2]][2]; }
    out[c] = {reports_pace: rp, loss_pace: lp, per100k: +(rp / pop(c) * 1e5).toFixed(1), loss_per100k: Math.round(lp / pop(c) * 1e5),
      change_pct: prevL > 1e5 ? +((lp - prevL) / prevL * 100).toFixed(1) : null, change_basis: "reported losses"};
  }
  return out;
}
function renderRegions() {
  const V = provValues(), m = R.m, vals = PROV_ORDER.map(c => V[c][m]).filter(v => v != null), mx = Math.max(...vals.map(Math.abs), 1);
  $("#rPat").value = R.pat;
  const fmt = v => v == null ? "—" : m === "change_pct" ? (v > 0 ? "+" : "") + Math.round(v) + "%" : m === "loss_per100k" ? money(v) : (v >= 100 ? Math.round(v) : v);
  $("#rTiles").innerHTML = PROV_ORDER.map(c => {
    const v = V[c], [x, y] = TILE_POS[c], norm = m === "change_pct" ? v[m] : (v[m] || 0) / mx;
    return `<button class="tile" role="listitem" data-c="${c}" aria-pressed="${c === R.prov}" style="grid-column:${x + 1};grid-row:${y + 1};background:${tileColor(norm, m)};${ink(norm, m)}" data-tip="<b>${esc(D.ins.provinces[c])}</b><br>${v.per100k ?? "—"} reports per 100k · ${money(v.loss_per100k)} lost per 100k<br>Change: ${v.change_pct == null ? "too few reports" : (v.change_pct > 0 ? "+" : "") + Math.round(v.change_pct) + "%"}"><b>${c}</b><span>${fmt(v[m])}</span></button>`;
  }).join("");
  $("#rLegend").innerHTML = m === "change_pct" ? `<i style="background:color-mix(in srgb,var(--down) 70%,var(--panel))"></i>falling <i style="background:var(--soft)"></i>within ±5% <i style="background:color-mix(in srgb,var(--up) 70%,var(--panel))"></i>rising`
    : `<i style="background:color-mix(in srgb,var(--ink) 10%,var(--panel))"></i>lower <i style="background:color-mix(in srgb,var(--ink) 40%,var(--panel))"></i> <i style="background:color-mix(in srgb,var(--ink) 70%,var(--panel))"></i>higher`;
  const p0 = D.ins.patterns.find(p => p.cafc);
  $("#rNote").textContent = `CAFC data ${D.ins.cafc_coverage}; the latest year is scaled to a full-year pace. Province = where the person reporting lives, not where the crime happened. Territories have very small populations, so rates there swing widely.`;
  const reg = D.ins.regions.provinces[R.prov], v = V[R.prov];
  $("#rProfile").innerHTML = `<div class="kicker">Province profile</div><h2>${esc(reg.name)}</h2>
   <p class="mute small">${num(reg.population)} residents (approx.)${R.pat ? " · " + esc(D.P[R.pat].name) : ""}: ${v.per100k ?? "—"} reports per 100k, ${money(v.loss_pace)} reported losses at full-year pace, change ${v.change_pct == null ? "—" : (v.change_pct > 0 ? "+" : "") + Math.round(v.change_pct) + "%"}.</p>
   <h3 class="h3s">Biggest patterns here</h3>
   ${reg.top_patterns.map(t => `<div class="hbar"><a href="#patterns/${t.id}">${esc(t.name)}</a><i style="width:${Math.max(2, t.per100k / Math.max(...reg.top_patterns.map(x => x.per100k), 1) * 100)}%"></i><span>${t.per100k}</span></div>`).join("")}
   <p class="note">Reports per 100,000 residents.</p>
   ${reg.rising.length ? `<h3 class="h3s">Growing here</h3><div class="pchips">${reg.rising.map(r => `<span><a href="#patterns/${r.id}" style="text-decoration:none">${esc(r.name)}</a> <b>+${Math.round(r.change_pct)}%</b></span>`).join("")}</div>` : ""}
   ${reg.enforcement.length ? `<h3 class="h3s" style="margin-top:14px">Regulator actions against firms based here</h3><ul class="list">${reg.enforcement.slice(0, 4).map(enfLi).join("")}</ul>` : ""}
   ${reg.headlines.length ? `<h3 class="h3s" style="margin-top:14px">Recent headlines naming ${esc(reg.name)}</h3><ul class="list">${reg.headlines.slice(0, 4).map(e => `<li><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title)}</a><small>${date(e.date)} · unverified lead</small></li>`).join("")}</ul>` : ""}`;
}

/* ---------- ENFORCEMENT ---------- */
function initEnforcement() {
  const ca = ENF.filter(e => e.country === "CA"), cut = iso(-730);
  const last12 = ca.filter(e => e.date >= iso(-365));
  const pen = ca.filter(e => e.amount && e.date >= cut);
  $("#eStats").innerHTML = `<div class="stat"><b>${num(ENF.length)}</b><span>actions on file across ${new Set(ENF.map(e => e.agency)).size} regulators</span></div>
   <div class="stat"><b>${num(last12.length)}</b><span>Canadian actions in the last 12 months</span></div>
   <div class="stat"><b>${money(pen.reduce((s, e) => s + e.amount, 0))}</b><span>Canadian penalties in the last 24 months</span></div>
   <div class="stat"><b>${money(Math.max(0, ...pen.map(e => e.amount)))}</b><span>largest single Canadian penalty (24 months)</span></div>`;
  const fin = ca.filter(e => e.agency === "FINTRAC" && e.date >= cut), bySec = {};
  fin.forEach(e => { const k = e.sector || "Other / not stated"; (bySec[k] = bySec[k] || {n: 0, amt: 0}).n++; bySec[k].amt += e.amount || 0; });
  const secs = Object.entries(bySec).sort((a, b) => b[1].n - a[1].n), smx = Math.max(1, ...secs.map(s => s[1].n));
  $("#eSector").innerHTML = secs.map(([k, v]) => `<div class="hbar" data-tip="${esc(k)}: ${v.n} penalties, ${money(v.amt)} total"><span>${esc(k)}</span><i style="width:${v.n / smx * 100}%"></i><span>${v.n}</span></div>`).join("") + `<p class="note">${fin.length} FINTRAC penalties since ${date(cut)}.</p>`;
  const byY = {};
  ca.forEach(e => { const y = (e.date || "").slice(0, 4); if (y >= "2019") byY[y] = (byY[y] || 0) + 1; });
  const ys = Object.keys(byY).sort(), ymx = Math.max(1, ...Object.values(byY));
  $("#eYears").innerHTML = ys.map(y => `<div class="hbar"><span>${y}${y === String(new Date().getFullYear()) ? " (to date)" : ""}</span><i style="width:${byY[y] / ymx * 100}%"></i><span>${byY[y]}</span></div>`).join("") + `<p class="note">Counts reflect what each regulator publishes and what we collect.</p>`;
  const top = secs.slice(0, 2).map(s => s[0].toLowerCase());
  const big = pen.slice().sort((a, b) => b.amount - a.amount)[0];
  const fc = ca.filter(e => e.agency === "FCAC");
  $("#eLesson").innerHTML = `<h3 class="h3s">The takeaway for compliance teams</h3><ul>
   <li>FINTRAC’s penalties are not limited to big banks: ${top.length ? `${esc(top.join(" and "))} firms received the most penalties` : "smaller reporting entities are penalized most often"} in the last two years. If you are a smaller reporting entity, the same reporting, risk-assessment and compliance-program basics apply.</li>
   ${big ? `<li>The largest recent penalty, ${money(big.amount)} against ${esc(big.entity)}${big.sector ? " (" + esc(big.sector.toLowerCase()) + ")" : ""}, shows how large penalties can get when reporting obligations are missed at scale.</li>` : ""}
   ${fc.length ? `<li>FCAC decisions (${fc.length} on file) focus on how banks treat customers, including how fraud reports and card replacements are handled: check that your fraud-claim process matches what you tell customers.</li>` : ""}
   <li>Each pattern page links the actions that relate to it, next to the red flags and controls.</li></ul>`;
  const ags = [...new Set(ENF.map(e => e.agency))].sort();
  $("#eA").innerHTML = `<option value="">All</option>` + ags.map(a => `<option>${esc(a)}</option>`).join("");
  $("#eP").innerHTML = `<option value="">All</option>` + D.ins.patterns.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
  ["#eQ", "#eC", "#eA", "#eP"].forEach(s => $(s).addEventListener("input", () => { E.page = 1; renderEnfTable(); }));
  $("#eMore").onclick = () => { E.page++; renderEnfTable(); };
  $("#dlEnf").onclick = () => csv("signal-north-enforcement.csv", [["Date","Regulator","Country","Entity","Amount","Currency","Sector","Province","Details","Patterns","Source"], ...enfFiltered().map(e => [e.date, e.agency, e.country, e.entity, e.amount, e.currency, e.sector, e.province, e.title, e.patterns.join(" "), e.url])]);
  renderEnfTable();
}
function enfFiltered() {
  const q = $("#eQ").value.trim().toLowerCase(), c = $("#eC").value, a = $("#eA").value, p = $("#eP").value;
  return ENF.filter(e => (!c || (c === "other" ? !["CA", "US", "GB"].includes(e.country) : e.country === c)) && (!a || e.agency === a) && (!p || e.patterns.includes(p))
    && (!q || [e.entity, e.title, e.sector, e.agency].join(" ").toLowerCase().includes(q)));
}
function renderEnfTable() {
  const rows = enfFiltered(), show = rows.slice(0, E.page * 60), pn = Object.fromEntries(D.ins.patterns.map(p => [p.id, p.name]));
  $("#eCount").textContent = `${num(rows.length)} action${rows.length === 1 ? "" : "s"}`;
  $("#eTable").innerHTML = `<thead><tr><th>Date</th><th>Regulator</th><th>Who</th><th class="n">Amount</th><th>Details</th><th>Pattern</th></tr></thead><tbody>` +
    show.map(e => `<tr><td style="white-space:nowrap">${date(e.date)}</td><td>${esc(e.agency)}<br><span class="conf">${esc(e.country || "")}${e.province ? " · " + e.province : ""}</span></td>
    <td><a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.entity || "Publication")}</a>${e.sector ? `<br><span class="conf">${esc(e.sector)}</span>` : ""}</td>
    <td class="n">${e.amount ? money(e.amount, e.currency) : '<span class="mute">—</span>'}</td><td class="small">${esc(e.title && e.entity && e.title.includes(e.entity) ? e.kind + (/hearing/i.test(e.title) ? " (allegation, not a finding)" : "") : e.title)}</td>
    <td class="small">${e.patterns.map(id => `<a href="#patterns/${id}">${esc(pn[id] || id)}</a>`).join(", ")}</td></tr>`).join("") + "</tbody>";
  $("#eMore").hidden = show.length >= rows.length;
}

/* ---------- ORGANIZATIONS ---------- */
function loadOrgs() {
  if (ORGS) return;
  ORGS = [];
  get("orgs_index.json").then(d => {
    ORGS = (d && d.orgs) || [];
    ["#oQ", "#oC"].forEach(s => $(s).addEventListener("input", renderOrgs));
    renderOrgs();
  });
}
function renderOrgs() {
  const q = $("#oQ").value.trim().toLowerCase(), c = $("#oC").value;
  const hit = ORGS.filter(o => (!c || o.country === c) && (!q || o.name.toLowerCase().includes(q) || o.aliases.some(a => a.toLowerCase().includes(q))));
  $("#oCount").textContent = `${num(hit.length)} organization${hit.length === 1 ? "" : "s"}${q ? "" : ", most evidence first"}`;
  const lbl = {enforcement: "regulator actions", incidents: "reviewed cases", headlines: "news mentions"};
  $("#oList").innerHTML = hit.slice(0, 40).map(o => `<div class="card org"><h3>${esc(o.name)}</h3>
    <div class="cts">${Object.entries(o.counts).filter(([, v]) => v).slice(0, 6).map(([k, v]) => `<span>${num(v)} ${esc((lbl[k] || k.replace(/_/g, " ")).replace(/s$/, v === 1 ? "" : "s"))}</span>`).join("") || '<span>Registry entry</span>'}<span>${esc(o.country || "")}</span></div>
    ${o.evidence.length ? `<ul>${o.evidence.slice(0, 4).map(e => `<li>${e.url ? `<a href="${esc(e.url)}" target="_blank" rel="noopener">${esc(e.title || e.kind)}</a>` : esc(e.title || e.kind)} <span class="conf">${date(e.date)}${e.kind === "headline" ? " · news lead" : e.kind ? " · " + esc(e.kind) : ""}</span></li>`).join("")}</ul>` : ""}</div>`).join("");
}

/* ---------- SOURCES ---------- */
function renderSources() {
  const I = D.ins;
  $("#sMethod").innerHTML = `<p><b>How sources are joined.</b> ${esc(I.method)}</p>
   <p><b>Signal and confidence.</b> Each pattern gets up to three votes: the fraud-centre trend (losses, or share of reports), the 12-month change in its share of news, and the latest 90-day change. “Rising” means the votes point up with none pointing down. Confidence is high when all available votes agree.</p>
   <p><b>What it can’t tell you.</b> Only a small share of fraud is reported to the CAFC. Headlines are discovery leads; an institution named in a headline may be a victim, an impersonated brand or simply the customer’s bank. Regulator penalties are for compliance failures and are not fraud losses.</p>`;
  const fresh = [["Regulator notices (FINTRAC, FCAC)", D.st && D.st.last_completed_at], ["Canadian news", D.ns && D.ns.last_completed_at], ["Fraud-centre open data", D.cst && (D.cst.last_success_at || D.cst.last_attempt_at)], ["This analysis", I.generated_at]];
  $("#sFresh").innerHTML = fresh.map(([k, v]) => `<li>${esc(k)}<small>${v ? "updated " + date(v) : "not available"}</small></li>`).join("") + `<li>Fraud-centre data coverage<small>${esc(I.cafc_coverage || "")}</small></li>`;
  const srcs = (D.reg && D.reg.sources) || [];
  $("#sTable").innerHTML = `<thead><tr><th>Agency</th><th>Dataset</th><th>Type</th><th>Status</th></tr></thead><tbody>` + srcs.map(s => `<tr><td>${esc(s.agency)}</td><td><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.dataset)}</a></td><td>${esc(s.type)}</td><td class="small">${esc((s.status || "").replace(/_/g, " "))}</td></tr>`).join("") + "</tbody>";
  const lib = (D.lib && D.lib.reports) || [];
  $("#sLib").innerHTML = lib.map(r => `<div class="card pad"><div class="conf">${esc(r.publisher)} · ${esc(r.year)} · ${esc(r.type)}</div><h3 style="font-size:19px;margin:4px 0"><a href="${esc(r.url)}" target="_blank" rel="noopener" style="text-decoration:none">${esc(r.title)} ↗</a></h3><p class="small mute">${esc(r.why || r.topic || "")}</p></div>`).join("");
}
})();
