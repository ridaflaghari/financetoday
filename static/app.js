const main = document.getElementById("main"), tip = document.getElementById("tip");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const blank = () => ({ company: null, peers: null, tickers: [], open: null, view: "overview", data: {}, ai: {}, tab: "risk", kind: "all", limit: 8, what: null, range: 1, mode: "price" });
const state = { ...blank(), run: 0 };
const VIEWS = { overview: "Overview", about: "Company", stock: "Stock and P/E", years: "5 years", management: "Management", wording: "Wording changes", outlook: "Future outlook" };

const MINUS = "\u2212", SYMBOL = { USD: "$", EUR: "\u20ac", GBP: "\u00a3", JPY: "\u00a5" };
const signed = (n, t) => +t === 0 ? "no change" : `${n > 0 ? "+" : MINUS}${t}`;
const fmt = (v, unit) => v == null ? "n/a" : (v < 0 ? MINUS : "") + (unit === "pct" ? `${Math.abs(v * 100).toFixed(1)}%` : unit === "days" ? Math.abs(v).toFixed(1) : `${Math.abs(v).toFixed(2)}x`);
const delta = (v, unit) => {
  if (v == null) return "n/a";
  const n = unit === "pct" ? v * 100 : v, t = Math.abs(n).toFixed(unit === "x" ? 2 : 1), s = signed(n, t);
  return s === "no change" ? s : s + (unit === "pct" ? " pts" : unit === "x" ? "x" : "");
};
const usd = v => {
  if (v == null) return "n/a";
  const a = Math.abs(v), cur = state.company?.currency || "USD", [size, u] = a >= 1e12 ? [1e12, "T"] : a >= 1e9 ? [1e9, "B"] : [1e6, "M"];
  return `${v < 0 ? MINUS : ""}${SYMBOL[cur] || cur + " "}${(a / size).toLocaleString("en-US", { minimumFractionDigits: u === "M" ? 0 : 2, maximumFractionDigits: u === "M" && a >= 1e7 ? 0 : 2 })}${u}`;
};
const day = s => s ? new Date(s + "T12:00").toLocaleDateString("en-US", { year: "numeric", month: "short", day: "numeric" }) : "";
const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
const have = a => a.filter(v => v != null);

async function api(path, options) {
  let res;
  try { res = await fetch(path, options); } catch { throw new Error("The app's server isn't responding. Check that its window is still open."); }
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong on the server. Check its window for details.");
  return body;
}

/* ---------- start page ---------- */
const recent = {
  get() { try { return JSON.parse(localStorage.getItem("recent")) || []; } catch { return []; } },
  add(c) { try { localStorage.setItem("recent", JSON.stringify([{ t: c.ticker, n: c.name }, ...this.get().filter(x => x.t !== c.ticker)].slice(0, 6))); } catch { /* private window */ } },
};

// lululemon's FY2025 10-K, filed March 17, 2026
const SHEET = [["Net revenue", "11,102,600", "10,588,126", "Up 4.9%, or about 6.9% per day of trading. LY had an extra week."], ["Gross profit", "6,284,132", "6,270,811"], ["Income from operations", "2,210,615", "2,505,697"],
  ["Net income", "1,579,183", "1,814,616"], ["Inventories", "1,700,753", "1,442,081", "Up 17.9% on sales growth of 4.9%. Stock is building up."], ["Cash from operations", "1,602,477", "2,272,713", "Down 29.5%, while net income fell 13.0%."]];

async function home() {
  state.company = null;
  ++state.run;
  document.body.classList.add("at-home");
  document.title = "financetoday: annual reports, read against last year and the industry";
  let n = 0;
  main.innerHTML = `<section class="cover"><div class="pitch"><h1>Every annual report, read against last year and the industry</h1>
    <p>Search a US-listed company to see what changed in its 10-K, how it compares, what management says, and what it expects next.</p>
    <form id="big" role="search"><label class="sr" for="bigt">Company name or ticker</label><input id="bigt" list="hits" autocomplete="off" spellcheck="false" placeholder="Company name or ticker"><button>Search</button></form>
    <p class="tries">${recent.get().length ? "Recently opened" : "Try one"}: ${(recent.get().length ? recent.get() : [{ t: "NVDA", n: "Nvidia" }, { t: "HD", n: "Home Depot" }, { t: "JPM", n: "JPMorgan" }, { t: "KO", n: "Coca-Cola" }]).map(x => `<button data-go="${esc(x.t)}">${esc(x.n)}</button>`).join("")}</p></div>
    <figure class="sheet"><figcaption><b>lululemon athletica inc.</b><span>10-K for the year ended February 1, 2026, in thousands</span></figcaption>
    <table><tr><th></th><th>FY2025</th><th>FY2024</th></tr>${SHEET.map(([l, a, b, note]) => `<tr class="${note ? "hl" : ""}"><td><span>${l}</span></td><td><span>${a}</span></td><td><span>${b}</span></td></tr>${note ? `<tr class="note"><td colspan="3"><b>${++n}</b>${note}</td></tr>` : ""}`).join("")}</table>
    <button class="link" data-go="LULU">Open the full report</button></figure></section>
    <section class="gets"><h2>What you get for each company</h2><dl>${[["Company", "What it does, where it operates, and sales by region and product"], ["Stock and P/E", "Price, valuation, and how the stock reacts to results"], ["5 years", "This year compared with the previous five"], ["Management", "Why the numbers moved, who joined or left, and key announcements"], ["Wording changes", "Risks that are new, dropped or reworded since LY"], ["Future outlook", "Guidance, plans, and a what-if panel"]].map(([a, b]) => `<div><dt>${a}</dt><dd>${b}</dd></div>`).join("")}</dl></section>
    <section id="browse"><h2>Browse by industry</h2><p class="soft">Loading industries.</p></section>
    <footer>Figures come from SEC filings. This is analysis for learning, not investment advice.</footer>`;
  const box = document.getElementById("browse");
  try {
    const all = await api("/api/industries"), by = Object.groupBy ? Object.groupBy(all, x => x.sector) : all.reduce((o, x) => ((o[x.sector] ||= []).push(x), o), {});
    box.innerHTML = `<h2>Browse by industry</h2><p class="soft">${all.reduce((a, x) => a + x.count, 0).toLocaleString("en-US")} companies in ${all.length} industries. Each company is compared with its own industry automatically.</p>
      <div class="sectors">${Object.keys(by).sort().map(s => `<div><h3>${esc(s)}</h3>${by[s].map(x => `<button data-industry="${x.id}">${esc(x.name)} <span>${x.count}</span></button>`).join("")}</div>`).join("")}</div>`;
  } catch (e) { box.innerHTML = `<h2>Browse by industry</h2><p class="soft">${esc(e.message)}</p>`; }
}

const fieldText = f => `<dl class="field"><div><dt>What it is</dt><dd>${esc(f.what)}</dd></div><div><dt>What moves results</dt><dd>${esc(f.drivers)}</dd></div><div><dt>Ratios to watch</dt><dd>${esc(f.watch)}</dd></div></dl>`;

async function openIndustry(id) {
  const run = ++state.run;
  document.body.classList.remove("at-home");
  state.company = null;
  main.innerHTML = '<div class="notice"><p>Loading the industry.</p></div>';
  history.replaceState(null, "", `?i=${id}`);
  try {
    const d = await api(`/api/industry/${encodeURIComponent(id)}`);
    if (run !== state.run) return;
    document.title = `${d.name} | financetoday`;
    main.innerHTML = `<p class="crumb"><a href="/">All industries</a></p><div class="title"><h1>${esc(d.name)}</h1><p>${esc(d.sector)} \u00b7 ${d.count} companies</p></div>${fieldText(d)}
      <section><h2>Companies</h2><p class="soft">${d.companies.length < d.listed ? `The ${d.companies.length} largest groups first. Search to find the others.` : "Largest first."}</p><div class="roster">${d.companies.map(c => `<button data-go="${esc(c.ticker)}"><b>${esc(c.ticker)}</b><span>${esc(c.name)}</span></button>`).join("")}</div></section>`;
    scrollTo(0, 0);
  } catch (e) { if (run === state.run) main.innerHTML = `<div class="notice"><h2>Couldn't open this industry</h2><p>${esc(e.message)}</p></div>`; }
}

async function open(text, view) {
  text = text.trim();
  if (!text) return;
  const run = ++state.run;
  document.body.classList.remove("at-home");
  scrollTo(0, 0);
  main.innerHTML = `<div class="notice"><h2>Reading ${esc(text)}'s filings</h2><p>The first look-up takes a few seconds.</p></div>`;
  try {
    let ticker = text.toUpperCase();
    if (!/^[A-Z0-9.\-]{1,6}$/.test(ticker) || !(await api(`/api/search?q=${encodeURIComponent(ticker)}`)).some(h => h.ticker === ticker)) {
      const hit = (await api(`/api/search?q=${encodeURIComponent(text)}`))[0];
      if (hit) ticker = hit.ticker;
    }
    const c = await api(`/api/company/${encodeURIComponent(ticker)}`);
    if (run !== state.run) return;
    Object.assign(state, blank(), { company: c, view: VIEWS[view] ? view : "overview" });
    document.getElementById("ticker").value = c.ticker;
    document.title = `${c.name} | financetoday`;
    recent.add(c);
    render();
    loadPeers();
    loadStock();
    loadView();
  } catch (e) {
    if (run === state.run) main.innerHTML = `<div class="notice"><h2>Couldn't open ${esc(text)}</h2><p>${esc(e.message)}</p></div>`;
  }
}

// how: {} automatic from the basket, {basket: id}, or {tickers: [...]}
async function loadPeers(how = {}) {
  const run = ++state.run, c = state.company;
  state.peers = { loading: true };
  render();
  const q = how.tickers ? `?tickers=${how.tickers.map(encodeURIComponent).join(",")}` : how.basket != null ? `?basket=${how.basket}` : "";
  let p;
  try { p = await api(`/api/peers/${encodeURIComponent(c.ticker)}${q}`); } catch (e) { p = { error: e.message }; }
  if (run !== state.run) return;
  state.peers = p;
  if (p.used) state.tickers = p.used.map(x => x.ticker);
  state.data.rivals = null;
  render();
  loadRivals();
}

async function loadStock() {
  const c = state.company;
  if (c.demo) { state.data.stock = { error: "Prices are off in demo mode." }; return render(); }
  if (!c.prices) { state.data.stock = { key: true }; return render(); }
  state.data.stock = { loading: true };
  let d;
  try { d = await api(`/api/stock/${encodeURIComponent(c.ticker)}`); } catch (e) { d = { error: e.message, key: /key/i.test(e.message) }; }
  if (state.company !== c) return;
  state.data.stock = d;
  render();
  loadRivals();
}

async function loadRivals() {
  const c = state.company;
  if (state.view !== "stock" || !state.data.stock?.now || !state.peers?.used?.length || state.data.rivals) return;
  const mark = state.data.rivals = { loading: true };
  render();
  let d;
  try { d = await api(`/api/stock-peers/${encodeURIComponent(c.ticker)}?tickers=${state.tickers.slice(0, 8).map(encodeURIComponent).join(",")}`); } catch (e) { d = { error: e.message }; }
  if (state.company !== c || state.data.rivals !== mark) return;
  state.data.rivals = d;
  render();
}

async function loadView() {
  const c = state.company, v = state.view;
  if (v === "stock") return loadRivals();
  if (!["about", "management", "wording", "outlook"].includes(v) || state.data[v]) return;
  state.data[v] = { loading: true };
  render();
  let d;
  try { d = await api(`/api/${v}/${encodeURIComponent(c.ticker)}`); } catch (e) { d = { error: e.message }; }
  if (state.company !== c) return;
  state.data[v] = d;
  if (v === "wording" && d.sections && !d.sections[0].found && d.sections[1].found) state.tab = d.sections[1].key;
  render();
}

async function summarise(part) {
  const c = state.company;
  state.ai[part] = { loading: true };
  render();
  let d;
  try { d = await api(`/api/summary/${part}/${encodeURIComponent(c.ticker)}`, { method: "POST" }); } catch (e) { d = { error: e.message }; }
  if (state.company === c) { state.ai[part] = d; render(); }
}

const tone = (d, better, unit) => !better || d == null || delta(d, unit) === "no change" ? "" : (d > 0) === (better === "high") ? "good" : "bad";

function standing(p, m) {
  if (!p || p.above == null) return p && p.count && p.count < 5 ? `Only ${p.count} peers, too few to rank` : "n/a";
  if (!m.better) return `Higher than ${p.above} of ${p.count}`;
  return `Better than ${p.beats} of ${p.count}`;
}

function strip(p, m, mine) {
  if (!p || p.low == null) return "";
  const W = 190, all = [...p.points.map(x => x.value), ...(mine == null ? [] : [mine])];
  const lo = Math.min(...all), hi = Math.max(...all), x = v => 8 + (hi === lo ? .5 : (v - lo) / (hi - lo)) * (W - 16);
  const text = `${m.label}\nCompany: ${fmt(mine, m.unit)}\nMedian: ${fmt(p.median, m.unit)}\nMiddle half: ${fmt(p.low, m.unit)} to ${fmt(p.high, m.unit)}`;
  return `<svg class="strip" viewBox="0 0 ${W} 26" data-tip="${esc(text)}" role="img" aria-label="${esc(text)}">
    <line x1="4" x2="${W - 4}" y1="13" y2="13" stroke="var(--line)"/>
    <rect x="${x(p.low)}" y="8" width="${Math.max(2, x(p.high) - x(p.low))}" height="10" rx="2" fill="var(--range)"/>
    <line x1="${x(p.median)}" x2="${x(p.median)}" y1="4" y2="22" stroke="var(--mid)" stroke-width="2"/>
    ${mine == null ? "" : `<circle cx="${x(mine)}" cy="13" r="5" fill="var(--company)" stroke="var(--page)" stroke-width="2"/>`}</svg>`;
}

function chart(m, p) {
  const c = state.company, small = innerWidth < 860, W = 560, H = small ? 260 : 210, L = small ? 62 : 46, R = small ? 128 : 96, T = 16, B = 28, n = c.years.length;
  const hist = p?.history || [], all = [...m.values, ...hist].filter(v => v != null);
  if (all.length < 2) return "<p>Not enough data for a trend.</p>";
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo || Math.abs(hi) || 1) * .15; lo -= pad; hi += pad;
  const x = i => L + i * (W - L - R) / Math.max(1, n - 1), y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const path = vs => { let d = "", pen = false; vs.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i)} ${y(v)}`; pen = true; }); return d; };
  const mine = m.values.at(-1), med = hist.at(-1);
  let ya = mine == null ? 0 : y(mine), yb = med == null ? 0 : y(med);
  if (mine != null && med != null && Math.abs(ya - yb) < 20) { const mid = (ya + yb) / 2, s = ya <= yb ? 1 : -1; ya = mid - 10 * s; yb = mid + 10 * s; }
  const grid = [0, .5, 1].map(f => { const v = lo + pad / 2 + f * (hi - lo - pad); return `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${fmt(v, m.unit)}</text>`; }).join("");
  const step = (W - L - R) / Math.max(1, n - 1);
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(m.label)} over ${n} years">${grid}
    ${c.years.map((q, i) => `<text x="${x(i)}" y="${H - 8}" text-anchor="middle">${esc(q.label)}</text>`).join("")}
    <path d="${path(hist)}" fill="none" stroke="var(--mid)" stroke-width="2" stroke-dasharray="5 4"/>
    <path d="${path(m.values)}" fill="none" stroke="var(--company)" stroke-width="2"/>
    ${m.values.map((v, i) => v == null ? "" : `<circle cx="${x(i)}" cy="${y(v)}" r="4" fill="var(--company)"/>`).join("")}
    ${mine == null ? "" : `<text class="strong" x="${W - R + 12}" y="${ya + 4}">${esc(c.ticker)} ${fmt(mine, m.unit)}</text>`}
    ${med == null ? "" : `<text x="${W - R + 12}" y="${yb + 4}">Median ${fmt(med, m.unit)}</text>`}
    ${c.years.map((q, i) => `<rect x="${x(i) - step / 2}" y="0" width="${step}" height="${H}" fill="transparent" data-tip="${esc(`${q.label}\n${c.ticker}: ${fmt(m.values[i], m.unit)}${hist[i] == null ? "" : `\nPeer median: ${fmt(hist[i], m.unit)}`}`)}"/>`).join("")}</svg>`;
}

function detail(m, p) {
  const c = state.company, [ly, cy] = [c.years.at(-2), c.years.at(-1)];
  const cell = (y, k) => { const f = y?.items[k]; return !f ? "n/a" : f.url && !c.demo ? `<a href="${esc(f.url)}" target="_blank" rel="noopener">${usd(f.value)}</a>` : usd(f.value); };
  return `<tr class="detail"><td colspan="8"><div class="detail-in"><div><h3>${esc(m.label)}, ${c.years.length} years</h3>${chart(m, p)}</div>
    <div><h3>How it is calculated</h3><p style="margin:0 0 8px">${esc(m.formula)}</p>
    <table class="calc"><tr><th>From the filing</th><th>${esc(cy.label)}</th><th>${esc(ly?.label || "LY")}</th></tr>
    ${m.inputs.map(k => `<tr><td title="${esc(cy.items[k]?.tag || "")}">${esc(c.labels[k])}${cy.items[k]?.derived ? " (calculated)" : ""}</td><td>${cell(cy, k)}</td><td>${cell(ly, k)}</td></tr>`).join("")}</table>
    ${m.inputs.filter(k => cy.items[k]?.derived).map(k => `<p>${esc(c.labels[k])}: ${esc(cy.items[k].tag.toLowerCase().replace("sg&a", "SG&A"))}.</p>`).join("")}${m.note ? `<p>${esc(m.note)}</p>` : ""}${c.demo ? "" : "<p>Select a figure to open the filing it came from.</p>"}</div></div></td></tr>`;
}

function table() {
  const c = state.company, ps = state.peers?.metrics, cy = c.years.at(-1), ly = c.years.at(-2);
  let group = "", n = 0, rows = "";
  for (const m of c.metrics) {
    if (m.group !== group) { group = m.group; rows += `<tr class="grp"><td colspan="8">${esc(group)}</td></tr>`; n = 0; }
    const now = m.values.at(-1), was = m.values.at(-2) ?? null, d = now == null || was == null ? null : now - was, p = ps?.[m.key], on = state.open === m.key;
    const s = standing(p, m), good = p?.beats != null && m.better ? p.beats / p.count : null;
    rows += `<tr class="row ${n++ % 2 ? "" : "band"}" data-row="${m.key}" id="m-${m.key}">
      <td><button class="open" aria-expanded="${on}">${esc(m.label)}</button></td>
      <td class="now" data-l="${esc(cy.label)}">${fmt(now, m.unit)}</td><td data-l="LY">${fmt(was, m.unit)}</td>
      <td data-l="Change" class="${tone(d, m.better, m.unit)}">${delta(d, m.unit)}</td>
      <td class="ind ind-start" data-l="Median">${ps ? fmt(p.median, m.unit) : "\u00b7"}</td>
      <td class="ind" data-l="Median change">${ps ? delta(p.change, m.unit) : "\u00b7"}</td>
      <td class="ind pos">${strip(p, m, now)}</td>
      <td class="ind stand pos ${good == null ? "" : good >= .75 ? "good" : good <= .25 ? "bad" : ""}">${ps ? esc(s) : ""}</td></tr>${on ? detail(m, p) : ""}`;
  }
  return `<table class="main-table"><thead><tr class="supers"><th colspan="4">${esc(c.ticker)}</th><th class="ind ind-start" colspan="4">Industry${state.peers?.used ? `, ${state.peers.used.length} companies` : ""}</th></tr>
    <tr><th>Ratio</th><th>${esc(cy.label)}</th><th>LY${ly ? ` (${esc(ly.label)})` : ""}</th><th>Change</th><th class="ind ind-start">Median</th><th class="ind">Change from LY</th><th class="ind pos">Where it sits</th><th class="ind pos">Standing</th></tr></thead><tbody>${rows}</tbody></table>`;
}

function peersPanel() {
  const c = state.company, p = state.peers;
  const status = p?.loading ? "Loading the comparison companies. The first time can take up to a minute."
    : p?.error ? p.error
    : p?.used?.length ? `${p.used.length} companies used.${p.skipped.length ? ` Not available: ${p.skipped.map(s => s.ticker).join(", ")}.` : ""} ${c.ticker} is left out of its own benchmark. Each company's fiscal year is matched to the closest year end.`
    : "No companies selected. Pick a basket or add companies below. Rankings need five or more.";
  return `<section class="peers"><h2>Companies in this comparison</h2>
    ${c.basket ? `<p>Industry basket: <b>${esc(c.basket.name)}</b>, ${c.basket.count} companies. The starting selection is the ones closest to ${esc(c.name)} in business and size.</p>` : c.demo ? "" : `<p>${esc(c.name)} isn't in a basket yet, which is common for new listings. Pick the closest one below.</p>`}
    <p role="status">${esc(status)}</p>
    <div class="chips">${(p?.used || state.tickers.map(t => ({ ticker: t }))).map(t => `<span class="chip" title="${esc(t.name || "")}">${esc(t.ticker)}<button data-drop="${esc(t.ticker)}" aria-label="Remove ${esc(t.name || t.ticker)}">\u00d7</button></span>`).join("")}</div>
    <form class="controls" id="add"><label class="sr" for="addt">Add a company</label><input id="addt" list="hits" placeholder="Add by name or ticker" autocomplete="off"><button class="btn">Add</button>
    ${c.baskets.length ? `<label class="sr" for="basket">Use another basket</label><select id="basket"><option value="">Use another basket</option>${c.baskets.map(b => `<option value="${b.id}">${esc(b.name)} (${b.count})</option>`).join("")}</select><button type="button" class="btn" data-reset="1">Reset to automatic</button>` : ""}</form></section>`;
}

function findingsPanel() {
  const c = state.company, icon = { concern: "\u25bc", improvement: "\u25b2", context: "\u25cf" }, word = { concern: "Concern", improvement: "Improvement", context: "Context" };
  return `<section><h2>What changed from last year</h2><div class="findings">${c.findings.map(f => `<article class="finding ${f.kind}"><h3><span class="mark" title="${word[f.kind]}" role="img" aria-label="${word[f.kind]}">${icon[f.kind]}</span>${esc(f.title)}</h3><p>${esc(f.detail)}</p>${f.metric ? `<button class="link" data-show="${f.metric}">See the trend</button>` : ""}</article>`).join("") || '<p class="soft">No large changes from last year.</p>'}</div></section>`;
}

/* ---------- stock ---------- */
const pctMove = v => v == null ? "n/a" : signed(v, `${Math.abs(v * 100).toFixed(1)}%`).replace("no change%", "no change");
const moveTone = v => v == null ? "" : v > 0 ? "good" : "bad";
const share = v => v == null ? "n/a" : `$${v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
let plot = null;

function niceTicks(lo, hi, n = 4) {
  const raw = (hi - lo) / n || 1, mag = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map(x => x * mag).find(x => x >= raw), out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(v);
  return out;
}

function stockChart(h, mode, years, wide) {
  const from = new Date(h.days.at(-1) + "T12:00"); from.setFullYear(from.getFullYear() - years);
  const start = Math.max(0, h.days.findIndex(d => d >= from.toISOString().slice(0, 10))), days = h.days.slice(start), t = state.company.ticker;
  const base = a => { const f = a.slice(start).find(v => v != null); return a.slice(start).map(v => v == null ? null : (v / f - 1) * 100); };
  const one = v => `${v > 0 ? "+" : v < 0 ? MINUS : ""}${Math.abs(v).toFixed(1)}%`;
  const series = mode === "pe" ? [{ name: "P/E", v: h.pe.slice(start), color: "var(--company)" }]
    : mode === "market" && h.market ? [{ name: "S&P 500", v: base(h.market), color: "var(--other)" }, { name: t, v: base(h.adj), color: "var(--company)" }]
    : [{ name: t, v: h.close.slice(start), color: "var(--company)" }];
  const show = mode === "pe" ? v => `${v.toFixed(1)}x` : mode === "market" ? one : share;
  const all = series.flatMap(s => have(s.v));
  if (all.length < 2) return '<p class="soft">There is no P/E for this period, because the company made a loss or lacks quarterly data.</p>';
  const small = innerWidth < 860, W = small ? 420 : wide ? 1240 : 820, H = small ? 280 : wide ? 360 : 300, L = small ? 58 : 50, R = small ? 92 : 78, T = 12, B = 26;
  let lo = Math.min(...all), hi = Math.max(...all); const pad = (hi - lo || 1) * .06; lo -= pad; hi += pad;
  const x = i => L + i / (days.length - 1) * (W - L - R), y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const path = v => { let d = "", pen = false; v.forEach((p, i) => { if (p == null) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(p).toFixed(1)}`; pen = true; }); return d; };
  const marks = days.map((d, i) => { const q = years <= 1 ? Math.floor((+d.slice(5, 7) - 1) / 3) : 0, p = i ? days[i - 1] : d, pq = years <= 1 ? Math.floor((+p.slice(5, 7) - 1) / 3) : 0; return i && (d.slice(0, 4) !== p.slice(0, 4) || q !== pq) ? i : -1; }).filter(i => i > 0 && x(i) < W - R - 14 && x(i) > L + 14);
  const name = d => years <= 1 ? new Date(d + "T12:00").toLocaleDateString("en-US", { month: "short", year: "2-digit" }) : d.slice(0, 4);
  const results = mode === "price" ? h.results.map(d => days.findIndex(q => q >= d)).filter(i => i > 0) : [];
  const med = mode === "pe" && h.pe_median ? h.pe_median : null, ends = series.map(s => { const i = s.v.findLastIndex(v => v != null); return { ...s, y: y(s.v[i]), last: s.v[i] }; }).sort((a, b) => a.y - b.y);
  if (ends.length > 1 && ends[1].y - ends[0].y < 40) { const m = (ends[0].y + ends[1].y) / 2; ends[0].y = m - 20; ends[1].y = m + 20; }
  plot = { days, series, show, x, W, results: new Set(results), pe: mode === "price" ? h.pe.slice(start) : null };
  return `<svg class="chart big" data-plot="1" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`${series.map(s => s.name).join(" and ")}, ${day(days[0])} to ${day(days.at(-1))}`)}">
    ${niceTicks(lo, hi).map(v => `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${mode === "price" ? `$${v.toLocaleString("en-US")}` : mode === "pe" ? `${+v.toFixed(1)}x` : `${v < 0 ? MINUS : ""}${Math.abs(v)}%`}</text>`).join("")}
    ${marks.map(i => `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${name(days[i])}</text>`).join("")}
    ${mode === "price" ? `<path d="${path(series[0].v)}L${x(days.length - 1)} ${H - B}L${x(0)} ${H - B}Z" fill="var(--company)" opacity=".08"/>` : ""}
    ${med && med > lo && med < hi ? `<line x1="${L}" x2="${W - R}" y1="${y(med)}" y2="${y(med)}" stroke="var(--mid)" stroke-dasharray="5 4"/>` : ""}
    ${series.map(s => `<path d="${path(s.v)}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round"/>`).join("")}
    ${results.map(i => `<circle cx="${x(i)}" cy="${y(series[0].v[i])}" r="4" fill="var(--page)" stroke="var(--company)" stroke-width="2"/>`).join("")}
    ${ends.map(s => `<text class="strong" x="${W - R + 8}" y="${s.y}">${esc(s.name)}</text><text x="${W - R + 8}" y="${s.y + (small ? 19 : 15)}">${show(s.last)}</text>`).join("")}
    <line class="hair" y1="${T}" y2="${H - B}" stroke="var(--mid)" visibility="hidden"/></svg>`;
}

const RANGES = [[0.5, "6 months"], [1, "1 year"], [3, "3 years"], [5, "5 years"]];
function chartPanel(modes) {
  const h = state.data.stock.history, mode = modes ? state.mode : "price";
  const note = { price: "Circles mark results announcements. Hover for the P/E that day.", market: "Change since the start of the period, with dividends. The S&P 500 is shown through the SPY fund.", pe: `Uses only the earnings investors knew on each date.${h.pe_median ? ` The dashed line is the five-year median, ${h.pe_median.toFixed(1)}x.` : ""}` }[mode];
  return `<div class="chartbar">${modes ? `<div class="pills" role="group" aria-label="Chart">${[["price", "Price"], ["market", "Against the S&P 500"], ["pe", "P/E over time"]].filter(([k]) => k !== "market" || h.market).map(([k, l]) => `<button data-mode="${k}" aria-pressed="${mode === k}">${l}</button>`).join("")}</div>` : ""}
    <div class="pills" role="group" aria-label="Period">${RANGES.map(([k, l]) => `<button data-range="${k}" aria-pressed="${state.range === k}">${l}</button>`).join("")}</div></div>${stockChart(h, mode, state.range, modes)}<p class="soft small">${note}</p>`;
}

function keyForm() {
  return `<form id="pricekey" class="keybox"><h3>Turn on stock prices and P/E</h3>
    <p>SEC filings don't include prices, so this needs a free key from Tiingo. It takes about two minutes.</p>
    <ol><li><a href="https://www.tiingo.com/" target="_blank" rel="noopener">Create a free Tiingo account</a>.</li><li>Open your <a href="https://www.tiingo.com/account/api/token" target="_blank" rel="noopener">token page</a> and copy the token.</li><li>Paste it here.</li></ol>
    <div class="controls"><label class="sr" for="pk">Tiingo token</label><input id="pk" type="password" autocomplete="off" placeholder="Paste your token"><button class="btn">Turn on prices</button></div>
    <p class="soft small" id="pkmsg" role="status">${state.data.stock.error ? esc(state.data.stock.error) : "The key is saved only on this computer."}</p></form>`;
}

function stockState() {
  const d = state.data.stock;
  if (!d || d.loading) return '<p class="soft">Loading prices.</p>';
  if (d.key) return keyForm();
  return d.error ? `<p class="soft">${esc(d.error)}</p>` : "";
}

function keyFigures() {
  const c = state.company, cy = c.years.at(-1), ly = c.years.at(-2), d = state.data.stock, n = d?.now, h = d?.history;
  const yoy = k => { const a = figure(cy, k), b = ly ? figure(ly, k) : null; return a != null && b > 0 ? a / b - 1 : null; };
  const rows = [];
  if (n) {
    rows.push(["P/E", n.ratios.pe != null ? fmt(n.ratios.pe, "x").replace(/\.(\d)\dx/, ".$1x") : n.loss ? "Loss" : "n/a", h.pe_median && n.ratios.pe ? `5-year median ${h.pe_median.toFixed(1)}x` : ""]);
    rows.push(["Market value", usd(n.cap), ""], ["52-week range", `${share(h.low)} to ${share(h.high)}`, ""]);
  }
  for (const k of ["revenue", "net_income", "fcf"]) if (figure(cy, k) != null && !(k === "fcf" && c.bank)) rows.push([`${figureName(k)}, ${cy.label}`, usd(figure(cy, k)), yoy(k) == null ? "" : `${pctMove(yoy(k))} on LY`, moveTone(yoy(k))]);
  if (n?.ratios.dividend_yield) rows.push(["Dividend yield", fmt(n.ratios.dividend_yield, "pct"), ""]);
  return `<dl class="keyfig">${rows.map(([l, v, s, t]) => `<div><dt>${esc(l)}</dt><dd>${esc(v)}${s ? `<small class="${t || ""}">${esc(s)}</small>` : ""}</dd></div>`).join("")}</dl>`;
}

function hero() {
  const d = state.data.stock, n = d?.now, year = d?.history?.returns.find(r => r.label === "1 year")?.stock;
  return `<section class="hero"><div>${n ? `<p class="price">${share(n.price)} <span class="${moveTone(year)}">${year == null ? "" : `${pctMove(year)} in a year, with dividends`}</span></p><p class="soft small">Close on ${day(n.date)}</p>${chartPanel(false)}` : stockState()}</div>${keyFigures()}</section>`;
}

function scorecard() {
  const c = state.company, ps = state.peers?.metrics;
  if (!ps || !state.peers.used?.length) return "";
  const by = {};
  for (const m of c.metrics) { const p = ps[m.key]; if (m.better && p?.beats != null) (by[m.group] ||= []).push([m.label, p.beats / p.count]); }
  const rows = Object.entries(by).map(([g, v]) => [g, mean(v.map(x => x[1])), v]);
  if (!rows.length) return "";
  const word = v => v >= .75 ? "Strong" : v >= .55 ? "Above the middle" : v > .45 ? "In the middle" : v > .25 ? "Below the middle" : "Weak";
  return `<section><h2>Scorecard against ${c.basket ? esc(c.basket.name.toLowerCase()) : "peers"}</h2><p class="soft">Share of the ${state.peers.used.length} comparison companies it beats, averaged across the ratios in each area.</p>
    <div class="score">${rows.map(([g, v, parts]) => `<div data-tip="${esc(parts.map(([l, x]) => `${l}: beats ${Math.round(x * 100)}%`).join("\n"))}"><span>${esc(g)}</span><div class="track"><i style="width:${v * 100}%"></i><b></b></div><span class="pc">${Math.round(v * 100)}%</span><span class="${v >= .75 ? "good" : v <= .25 ? "bad" : "soft0"}">${word(v)}</span></div>`).join("")}</div></section>`;
}

function stockView() {
  const d = state.data.stock, c = state.company;
  if (!d?.now) return `<section>${stockState()}</section>`;
  const n = d.now, h = d.history, r = state.data.rivals, pe = n.ratios.pe, med = h.pe_median, cy = c.years.at(-1), fy = c.metrics.find(m => m.key === "net_margin");
  const vals = d.values.filter(m => (!c.bank || m.bank !== false) && (n.ratios[m.key] != null || r?.metrics?.[m.key]?.median != null));
  const peer = r?.metrics?.pe?.median, says = [];
  if (pe != null) {
    says.push(`At ${share(n.price)}, the stock costs ${pe.toFixed(1)} times its earnings of ${share(n.eps)} a share over the four quarters to ${day(n.asof)}.`);
    if (med) says.push(`That is ${Math.abs(pe / med - 1) < .05 ? "close to" : `${Math.round(Math.abs(pe / med - 1) * 100)}% ${pe > med ? "above" : "below"}`} its own five-year median of ${med.toFixed(1)}x.`);
    if (peer) says.push(`The comparison companies' median is ${peer.toFixed(1)}x.`);
    says.push("A low P/E can mean a cheap stock, or that investors expect earnings to fall.");
  } else says.push(n.loss ? "There is no P/E because the company lost money over the last four quarters. Price to sales is the usual stand-in." : "A reliable P/E can't be calculated from the filings, often because the company has several share classes or hasn't filed recent quarters.");
  return `<section><h2>${share(n.price)} on ${day(n.date)}</h2><p class="lead">${esc(says.join(" "))}</p>${chartPanel(true)}</section>
    <section class="cols"><div><h2>Return, with dividends</h2><table class="calc"><tr><th>Period</th><th>${esc(c.ticker)}</th><th>S&amp;P 500</th><th>Difference</th></tr>${h.returns.filter(x => x.stock != null).map(x => { const g = x.market == null ? null : x.stock - x.market; return `<tr><td>${x.label}</td><td class="now">${pctMove(x.stock)}</td><td>${pctMove(x.market)}</td><td class="${moveTone(g)}">${g == null ? "n/a" : delta(g, "pct")}</td></tr>`; }).join("")}</table>
    <p class="soft small">${h.peak.fall < -.005 ? `The price is ${Math.abs(h.peak.fall * 100).toFixed(0)}% below its five-year high of ${day(h.peak.date)}.` : "The price is at its five-year high."}</p></div>
    <div><h2>How the stock reacted to results</h2>${h.moves.length ? `<table class="calc"><tr><th>Results filed</th><th>${esc(c.ticker)}</th><th>S&amp;P 500</th></tr>${h.moves.slice(0, 8).map(m => `<tr><td>${day(m.date)}</td><td class="now ${moveTone(m.move)}">${pctMove(m.move)}</td><td>${pctMove(m.market)}</td></tr>`).join("")}</table><p class="soft small">From the close before the filing date to the close after it, so it covers results released before or after trading hours.</p>` : '<p class="soft">No results announcements were found in this period.</p>'}</div></section>
    <section><h2>Valuation against the industry</h2><p class="soft">${r?.loading ? "Loading prices for the comparison companies." : r?.error ? esc(r.error) : r?.used?.length ? `Compared with ${esc(r.used.join(", "))}.${r.note ? " " + esc(r.note) : ""} These ratios have no good or bad direction. A high P/E means investors pay more for each dollar of earnings. Yields work the other way.` : r?.note ? esc(r.note) : "Waiting for the comparison companies."}</p>
    <div class="scroll"><table class="wide"><thead><tr><th>Ratio</th><th>${esc(c.ticker)}</th><th class="ind ind-start">Industry median</th><th class="ind pos">Where it sits</th><th class="ind pos">Standing</th></tr></thead><tbody>
    ${vals.map((m, i) => { const p = r?.metrics?.[m.key], v = n.ratios[m.key]; return `<tr class="${i % 2 ? "" : "band"}"><td title="${esc(m.formula)}">${esc(m.label)}<small class="formula">${esc(m.formula)}</small></td><td class="now">${fmt(v, m.unit)}</td><td class="ind ind-start">${p ? fmt(p.median, m.unit) : "\u00b7"}</td><td class="ind pos">${strip(p, m, v)}</td><td class="ind pos stand">${p && p.above != null ? `Higher than ${p.above} of ${p.count}` : p ? "n/a" : ""}</td></tr>`; }).join("")}</tbody></table></div></section>`;
}

const overview = () => `${hero()}
  ${scorecard()}
  ${findingsPanel()}
  <section><div class="tablehead"><h2>Ratios against the industry</h2><div class="key"><span><i class="k-co"></i>${esc(state.company.ticker)}</span><span><i class="k-mid"></i>Industry median</span><span><i class="k-range"></i>Middle half of peers</span></div></div>${table()}</section>
  ${peersPanel()}`;

/* ---------- company ---------- */
function mixChart(title, rows, small) {
  const top = rows.slice(0, 7), rest = rows.slice(7), big = Math.max(...rows.map(r => r.share));
  if (rest.length) top.push({ name: `${rest.length} others`, value: rest.reduce((a, r) => a + r.value, 0), share: rest.reduce((a, r) => a + r.share, 0), change: null });
  return `<div class="mix"><h3>${title}</h3>${top.map(r => `<div data-tip="${esc(`${r.name}\n${usd(r.value)}${r.change == null ? "" : `\n${pctMove(r.change)} on LY`}`)}"><span>${esc(r.name)}</span><div class="track"><i style="width:${r.share / big * 100}%"></i></div><b>${r.share < .005 ? "<1" : Math.round(r.share * 100)}%</b><small class="${moveTone(r.change)}">${r.change == null ? "" : pctMove(r.change)}</small></div>`).join("")}</div>`;
}

function aboutView() {
  const c = state.company, d = state.data.about, f = c.field;
  const intro = `<section class="company"><div><h2>What ${esc(c.name)} does</h2>${d?.about?.length ? `<p class="lead">${d.about.map(a => esc(a.text)).join(" ")}</p><p>${src(d.about[0].url, "From the annual report")}</p>` : c.summary ? `<p class="lead">${esc(c.summary)}</p>` : '<p class="soft">No description was found.</p>'}</div>`;
  const facts = d && !d.loading && !d.error ? [...d.facts.map(x => [x.label === "Locations" ? x.what.replace(/^./, m => m.toUpperCase()) : x.label === "Countries" ? "Countries served or present in" : x.label === "Founded" ? x.what.replace(/^./, m => m.toUpperCase()) + " in" : "Employees", x.value, x.text, x.url]),
    ...(d.hq ? [["Head office", d.hq]] : []), ...(d.exchange ? [["Listed on", d.exchange]] : [])] : [];
  const side = `<aside>${d?.loading || !d ? '<p class="soft">Reading the annual report for locations, countries and sales by region.</p>' : d.error ? `<p class="soft">${esc(d.error)}</p>` : `<dl class="keyfig">${facts.map(([l, v, t, u]) => `<div ${t ? `data-tip="${esc(t)}"` : ""}><dt>${esc(l)}</dt><dd>${u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(v)}</a>` : esc(v)}</dd></div>`).join("")}</dl>${d.facts.length ? '<p class="soft small">Numbers link to the sentence in the filing. Hover to read it.</p>' : ""}`}</aside></section>`;
  const mixes = d?.mix ? [["region", "By region"], ["product", "By product"], ["segment", "By business segment"]].filter(([k]) => d.mix[k]?.length > 1) : [];
  return intro + side + (mixes.length ? `<section><h2>Where sales come from</h2><p class="soft">Share of sales in the year ended ${day(d.mix.end)}, with the change on LY.</p><div class="mixes">${mixes.map(([k, t]) => mixChart(t, d.mix[k])).join("")}</div></section>` : d && !d.loading && !d.error ? '<section><h2>Where sales come from</h2><p class="soft">The filing doesn\'t give a split by region or product that adds up to total sales, so none is shown.</p></section>' : "")
    + (d?.footprint?.length ? `<section><h2>Market position and big customers</h2><ul>${d.footprint.map(x => `<li>${esc(x.text)}${src(x.url)}</li>`).join("")}</ul><p class="soft small">These are the company's own statements.</p></section>` : "")
    + (f ? `<section><h2>The industry: ${esc(f.name)}</h2><p class="soft">${esc(f.sector)} sector \u00b7 ${c.basket.count} companies. <button class="link in" data-industry="${f.id}">See them all</button></p>${fieldText(f)}</section>` : "");
}

/* ---------- 5 years ---------- */
const FIGURES = ["revenue", "gross_profit", "sga", "operating_income", "net_income", "cfo", "capex", "fcf", "net_interest_income", "noninterest_expense", "inventory", "loans", "deposits", "assets", "equity"];
function figure(y, k) {
  if (k === "fcf") { const a = y.items.cfo?.value, b = y.items.capex?.value; return a == null || b == null ? null : a - b; }
  return y.items[k]?.value ?? null;
}
const figureName = k => k === "fcf" ? "Free cash flow" : state.company.labels[k];

function mini(label, vals, show, bars) {
  const c = state.company, W = 300, H = 130, B = 20, T = 22, n = vals.length, ok = have(vals);
  if (ok.length < 2) return "";
  let lo = Math.min(...ok), hi = Math.max(...ok);
  if (bars) { lo = Math.min(0, lo); hi = Math.max(0, hi); } else { const p = (hi - lo || Math.abs(hi) || 1) * .15; lo -= p; hi += p; }
  const step = W / n, x = i => step * (i + .5), y = v => T + (hi - v) / (hi - lo || 1) * (H - T - B), prior = have(vals.slice(0, -1)), avg = prior.length ? mean(prior) : null;
  const last = vals.at(-1), bw = Math.min(30, step * .6);
  const body = bars
    ? vals.map((v, i) => v == null ? "" : `<rect x="${x(i) - bw / 2}" y="${Math.min(y(v), y(0))}" width="${bw}" height="${Math.max(1, Math.abs(y(v) - y(0)))}" rx="3" fill="${i === n - 1 ? "var(--company)" : "var(--range)"}"/>`).join("") + `<line x1="0" x2="${W}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line)"/>`
    : `<line x1="0" x2="${W}" y1="${y(avg)}" y2="${y(avg)}" stroke="var(--mid)" stroke-dasharray="5 4"/><path d="${vals.reduce((d, v, i) => v == null ? d : d + (d && vals[i - 1] != null ? "L" : "M") + x(i) + " " + y(v), "")}" fill="none" stroke="var(--company)" stroke-width="2"/>` + vals.map((v, i) => v == null ? "" : `<circle cx="${x(i)}" cy="${y(v)}" r="4" fill="var(--company)"/>`).join("");
  return `<figure class="mini"><figcaption><b>${esc(label)}</b><span>${show(last)}</span></figcaption><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)} by year: ${esc(vals.map((v, i) => `${c.years[i].label} ${show(v)}`).join(", "))}">${body}
    ${c.years.map((q, i) => `<text x="${x(i)}" y="${H - 4}" text-anchor="middle">${esc(q.label.replace("FY20", "FY"))}</text><rect x="${step * i}" y="0" width="${step}" height="${H}" fill="transparent" data-tip="${esc(`${q.label}: ${show(vals[i])}${!bars && avg != null ? `\nAverage of earlier years: ${show(avg)}` : ""}`)}"/>`).join("")}</svg></figure>`;
}

function yearsView() {
  const c = state.company, ys = c.years, n = ys.length;
  if (n < 3) return '<section><p class="soft">This company has fewer than three years of annual figures, so there is no trend to show yet.</p></section>';
  const cy = ys.at(-1), figs = FIGURES.map(k => [k, ys.map(y => figure(y, k))]).filter(([, v]) => have(v).length > 1), byKey = Object.fromEntries(c.metrics.map(m => [m.key, m]));
  const good = [], bad = [];
  for (const m of c.metrics) {
    const now = m.values.at(-1), prior = have(m.values.slice(0, -1));
    if (now == null || prior.length < 3 || !m.better) continue;
    const top = now > Math.max(...prior), low = now < Math.min(...prior);
    if (top || low) (top === (m.better === "high") ? good : bad).push(`<li><b>${esc(m.label)}</b> is ${fmt(now, m.unit)}, the ${top ? "highest" : "lowest"} in the ${prior.length + 1} years shown. The earlier average is ${fmt(mean(prior), m.unit)}.</li>`);
  }
  const lines = (c.bank ? ["nii_growth", "efficiency", "roe", "equity_to_assets"] : ["gross_margin", "operating_margin", "inventory_days", "roe", "fcf_margin"]).map(k => byKey[k]).filter(Boolean);
  const bars = (c.bank ? ["revenue", "net_income"] : ["revenue", "net_income", "fcf"]).map(k => figs.find(f => f[0] === k)).filter(Boolean);
  const heads = ys.map(y => `<th>${esc(y.label)}</th>`).join("");
  const cagr = v => { const f = v.findIndex(x => x != null), a = v[f], b = v.at(-1), t = n - 1 - f; return a > 0 && b > 0 && t > 0 ? (b / a) ** (1 / t) - 1 : null; };
  let k1 = 0, k2 = 0;
  return `<section><h2>${esc(cy.label)} compared with the previous ${n - 1} years</h2>
    ${good.length || bad.length ? `<div class="two">${bad.length ? `<div><h3 class="bad">Weakest in this period</h3><ul>${bad.join("")}</ul></div>` : ""}${good.length ? `<div><h3 class="good">Strongest in this period</h3><ul>${good.join("")}</ul></div>` : ""}</div>` : `<p class="soft">No ratio is at a high or low for this period.</p>`}</section>
    <section><div class="minis">${bars.map(([k, v]) => mini(figureName(k), v, usd, true)).join("")}${lines.map(m => mini(m.label, m.values, v => fmt(v, m.unit), false)).join("")}</div><p class="soft small">In the line charts, the dashed line is the average of the earlier years.</p></section>
    <section><h2>Ratios</h2><div class="scroll"><table class="wide"><thead><tr><th>Ratio</th>${heads}<th class="ind ind-start">Earlier average</th><th class="ind">${esc(cy.label)} against it</th></tr></thead><tbody>
    ${c.metrics.map(m => { const p = have(m.values.slice(0, -1)), avg = p.length ? mean(p) : null, now = m.values.at(-1), d = avg == null || now == null ? null : now - avg; return `<tr class="${k1++ % 2 ? "" : "band"}"><td>${esc(m.label)}</td>${m.values.map((v, i) => `<td class="${i === n - 1 ? "now" : ""}">${fmt(v, m.unit)}</td>`).join("")}<td class="ind ind-start">${fmt(avg, m.unit)}</td><td class="ind ${tone(d, m.better, m.unit)}">${delta(d, m.unit)}</td></tr>`; }).join("")}</tbody></table></div></section>
    <section><h2>Figures</h2><div class="scroll"><table class="wide"><thead><tr><th>${esc(c.currency)}</th>${heads}<th class="ind ind-start">Growth a year</th></tr></thead><tbody>
    ${figs.map(([k, v]) => { const g = cagr(v); return `<tr class="${k2++ % 2 ? "" : "band"}"><td>${esc(figureName(k))}</td>${v.map((x, i) => `<td class="${i === n - 1 ? "now" : ""}">${usd(x)}</td>`).join("")}<td class="ind ind-start">${g == null ? "n/a" : fmt(g, "pct")}</td></tr>`; }).join("")}</tbody></table></div>
    <p class="soft small">Growth a year is the compound rate from the first year shown. It is left out when either end is a loss.</p></section>`;
}

/* ---------- management and outlook ---------- */
const waiting = (t, what) => `<section><h2>${t}</h2><p class="soft">${what}</p></section>`;
const src = (url, text = "Source") => url ? ` <a class="src" href="${esc(url)}" target="_blank" rel="noopener">${text}</a>` : "";
const groups = gs => `<div class="groups">${gs.map(g => `<div><h3>${esc(g.theme)}</h3><ul>${g.points.map((p, i) => `<li>${p.heading && p.heading !== g.points[i - 1]?.heading && p.heading.toLowerCase() !== g.theme.toLowerCase() ? `<span class="ctx">${esc(p.heading)}</span>` : ""}${esc(p.text)}${src(p.url)}</li>`).join("")}</ul></div>`).join("")}</div>`;

function aiPanel(part) {
  const a = state.ai[part];
  if (!state.company.ai) return '<p class="soft small">These are the company\'s own sentences. For a short written summary, add an AI key. The README explains how.</p>';
  if (!a) return `<p><button class="btn" data-ai="${part}">Write a short summary</button></p>`;
  if (a.loading) return '<p class="soft">Writing the summary.</p>';
  if (a.error) return `<p class="soft">${esc(a.error)} <button class="btn" data-ai="${part}">Try again</button></p>`;
  return `<div class="summary"><h3>Summary</h3><ul>${a.points.map(p => `<li>${esc(p.text)}${src(p.url)}</li>`).join("")}</ul><p class="soft small">Written by AI from the passages on this page. Each point is tied to an exact quote, but check the source before relying on it.</p></div>`;
}

function managementView() {
  const d = state.data.management, c = state.company;
  if (!d || d.loading) return waiting("What management says", "Reading the annual report and the last two years of announcements. This can take up to 30 seconds the first time.");
  if (d.error) return waiting("What management says", esc(d.error));
  const none = c.filing?.form && !c.filing.form.startsWith("10-K") ? "This company files a foreign annual report, which this tab can't read yet." : "The management discussion wasn't found in the main filing. Some companies put it in a separate exhibit.";
  return `<section><h2>Why the numbers moved, in management's words</h2>${d.explanations.length ? `<p class="soft">From the annual report for the year ended ${day(d.period)}.</p>${aiPanel("management")}${groups(d.explanations)}` : `<p class="soft">${none}</p>`}</section>
    ${d.quotes.length ? `<section><h2>From the latest results release</h2><p class="soft">Released ${day(d.release.date)}.</p>${d.quotes.map(q => `<blockquote><p>${esc(q.text)}</p><footer>${esc(q.who)}${src(q.url)}</footer></blockquote>`).join("")}</section>` : ""}
    <section><h2>Leadership changes</h2><p class="soft">Officers and directors who joined or left in the last two years.</p>
    ${d.people.length ? `<ol class="feed">${d.people.map(e => `<li><time>${day(e.date)}</time><div><h3>${esc(e.kinds.join(" and "))}${e.roles.length ? `: ${esc(e.roles.join(", "))}` : ""}</h3><p>${esc(e.text)}${src(e.url, "Read the filing")}</p></div></li>`).join("")}</ol>` : `<p class="soft">${d.domestic ? "None reported in the last two years." : "Foreign companies don't file these announcements in a form this app can read."}</p>`}</section>
    <section><h2>Key announcements</h2>${d.announcements.length ? `<ol class="feed">${d.announcements.map(e => `<li><time>${day(e.date)}</time><div><h3 class="${e.serious ? "bad" : ""}">${esc(e.label)}</h3><p>${esc(e.text)}${src(e.url, "Read the filing")}</p></div></li>`).join("")}</ol>` : '<p class="soft">None in the last two years.</p>'}</section>`;
}

function scenario() {
  const c = state.company, get = k => c.metrics.find(m => m.key === k)?.values || [], y = c.years.at(-1).items, rev = y.revenue?.value;
  const g = get("revenue_growth"), gm = get("gross_margin"), sg = get("sga_ratio"), om = get("operating_margin"), nm = get("net_margin");
  if (rev == null || g.at(-1) == null) return null;
  const full = [gm, sg, om].every(v => v.at(-1) != null), rows = [["growth", "Revenue growth", g, "high"]];
  if (full) rows.push(["gm", "Gross margin", gm, "high"], ["sga", "SG&A share of revenue", sg, "low"]);
  else if (om.at(-1) != null) rows.push(["om", "Operating margin", om, "high"]);
  else if (nm.at(-1) != null) rows.push(["nm", "Net margin", nm, "high"]);
  else return null;
  const other = full ? gm.at(-1) - sg.at(-1) - om.at(-1) : 0, op = y.operating_income?.value, ni = y.net_income?.value, keep = op > 0 && ni > 0 && ni / op < 1.5 ? ni / op : null;
  return { rev, rows, full, other, keep, op, ni, calc(v) {
    const r = rev * (1 + v.growth), o = full ? r * (v.gm - v.sga - other) : v.om != null ? r * v.om : null;
    return { Revenue: [r, rev], ...(full ? { "Gross profit": [r * v.gm, rev * gm.at(-1)] } : {}), ...(o != null ? { "Operating income": [o, op] } : {}),
      ...(v.nm != null ? { "Net income": [r * v.nm, ni] } : keep && o > 0 ? { "Net income": [o * keep, ni] } : {}) };
  } };
}
const pick = { last: v => v.at(-1), avg: v => mean(have(v)), weak: (v, b) => b === "high" ? Math.min(...have(v)) : Math.max(...have(v)), strong: (v, b) => b === "high" ? Math.max(...have(v)) : Math.min(...have(v)) };
const preset = (s, how) => Object.fromEntries(s.rows.map(([k, , v, b]) => [k, pick[how](v, b)]));

function whatResult(s) {
  return Object.entries(s.calc(state.what)).map(([k, [v, was]]) => `<tr><td>${k}</td><td>${usd(was)}</td><td class="now">${usd(v)}</td><td>${was > 0 && v != null ? signed(v - was, Math.abs((v / was - 1) * 100).toFixed(1)).replace(/\d$/, "$&%") : "n/a"}</td></tr>`).join("");
}

function whatIf() {
  const s = scenario(), c = state.company;
  if (!s) return "";
  state.what ||= preset(s, "last");
  return `<section class="what"><h2>What if next year looks different?</h2>
    <p class="soft">This is arithmetic on ${esc(c.years.at(-1).label)}'s figures, not a forecast. Move a slider, or start from the company's own history.</p>
    <div class="filters">${[["last", `Repeat ${c.years.at(-1).label}`], ["weak", "Weakest of these years"], ["avg", "Average of these years"], ["strong", "Strongest of these years"]].map(([k, l]) => `<button class="btn" data-preset="${k}">${esc(l)}</button>`).join("")}</div>
    <div class="what-in"><div>${s.rows.map(([k, l, v]) => { const h = have(v), lo = Math.min(...h) - .1, hi = Math.max(...h) + .1; return `<label class="slider"><span>${esc(l)}<output id="o-${k}">${fmt(state.what[k], "pct")}</output></span><input type="range" data-what="${k}" min="${lo.toFixed(3)}" max="${hi.toFixed(3)}" step="0.001" value="${state.what[k]}"><small>${esc(c.years[0].label)} to ${esc(c.years.at(-1).label)}: ${fmt(Math.min(...h), "pct")} to ${fmt(Math.max(...h), "pct")}</small></label>`; }).join("")}</div>
    <div><table class="calc"><thead><tr><th></th><th>${esc(c.years.at(-1).label)}</th><th>Next year</th><th>Change</th></tr></thead><tbody id="what-out">${whatResult(s)}</tbody></table>
    <p class="soft small">${s.full ? "Other operating costs keep the same share of revenue. " : ""}${s.keep ? `Net income keeps the same share of operating income as ${esc(c.years.at(-1).label)}.` : ""}</p></div></div></section>`;
}

function outlookView() {
  const d = state.data.outlook, head = "What the company says about its future";
  const top = !d || d.loading ? waiting(head, "Reading the latest results release and annual report.") : d.error ? waiting(head, esc(d.error)) : `<section><h2>${head}</h2>
    ${d.guidance.length || d.statements.length ? aiPanel("outlook") : ""}
    ${d.guidance.length ? `<h3 class="sub">Guidance in the latest results release, ${day(d.release.date)}</h3><ul class="plain">${d.guidance.map(p => `<li>${esc(p.text)}</li>`).join("")}</ul><p>${src(d.release.url, "Open the release")}</p>` : d.release.date ? `<p class="soft">No guidance section was found in the results release of ${day(d.release.date)}. Some companies give it only on the call.${src(d.release.url, "Open the release")}</p>` : ""}
    ${d.statements.length ? `<h3 class="sub">Forward-looking statements in the annual report</h3><p class="soft">Written for the year ended ${day(d.period)}, so newer guidance may replace them.</p>${groups(d.statements)}` : '<p class="soft">No forward-looking statements were found in the annual report.</p>'}</section>`;
  return top + whatIf();
}

/* ---------- wording ---------- */
const KINDS = { new: "New", removed: "Removed", reworded: "Reworded", figures: "Figures updated" };

function shorten(text, first, last) {
  const w = text.split(" ");
  if (w.length <= 34) return esc(text);
  const head = w.slice(0, 14).join(" "), tail = w.slice(-14).join(" ");
  return first ? `\u2026 ${esc(tail)}` : last ? `${esc(head)} \u2026` : `${esc(head)} \u2026 ${esc(tail)}`;
}

function passage(it) {
  const body = it.diff
    ? it.diff.map(([k, t], i) => k === "same" ? shorten(t, i === 0, i === it.diff.length - 1) : k === "add" ? `<ins>${esc(t)}</ins>` : `<del>${esc(t)}</del>`).join(" ")
    : esc(it.text);
  const long = body.length > 900;
  return `<article class="passage"><div class="meta"><b class="k-${it.kind}">${KINDS[it.kind]}</b>${it.topics.map(t => `<span>${esc(t)}</span>`).join("")}</div>
    ${it.heading ? `<h3>${esc(it.heading)}</h3>` : ""}
    ${long ? `<details><summary><p class="clip">${body}</p></summary></details>` : `<p>${body}</p>`}
    <a href="${esc(it.url)}" target="_blank" rel="noopener">Open in the ${it.kind === "removed" ? "LY" : "latest"} filing</a></article>`;
}

function wordsPanel() {
  const w = state.data.wording;
  const head = "<h2>What changed in the wording</h2>";
  if (!w || w.loading) return `<section class="words">${head}<p class="soft">Reading both filings. This can take up to 20 seconds the first time.</p></section>`;
  if (w.error) return `<section class="words">${head}<p class="soft">${esc(w.error)}</p></section>`;
  const s = w.sections.find(x => x.key === state.tab), n = s.counts;
  const moved = w.topics.filter(t => t.now !== t.ly).slice(0, 8), big = Math.max(...moved.flatMap(t => [t.now, t.ly]), 1);
  const items = s.found ? s.items.filter(i => state.kind === "all" ? i.kind !== "figures" : i.kind === state.kind) : [];
  return `<section class="words">${head}
    <p class="soft">The year ended ${day(w.now.end)} against the year ended ${day(w.ly.end)}. Every passage is text from the filings.</p>
    <div class="words-in"><div>
      <div class="tabs" role="group" aria-label="Section">${w.sections.map(x => `<button data-tab="${x.key}" aria-pressed="${x.key === s.key}">${esc(x.title)}</button>`).join("")}</div>
      ${!s.found ? `<p class="soft">${esc(s.title)} wasn't found in one of the two main documents. Some companies put it in a separate exhibit.</p>` : `
      <p class="soft">${Math.round(s.same * 100)}% of the wording is the same as LY. The section went from ${s.words_ly.toLocaleString("en-US")} to ${s.words.toLocaleString("en-US")} words.</p>
      <div class="filters" role="group" aria-label="Type of change">${[["all", "Main changes", null], ...Object.entries(KINDS).map(([k, l]) => [k, l, n[k]])].map(([k, l, c]) => `<button class="btn" data-kind="${k}" aria-pressed="${state.kind === k}">${l}${c == null ? "" : ` (${c})`}</button>`).join("")}</div>
      ${items.slice(0, state.limit).map(passage).join("") || '<p class="soft">Nothing of this type.</p>'}
      ${items.length > state.limit ? `<button class="btn" data-more="1">Show more (${items.length - state.limit} left)</button>` : ""}`}</div>
    <aside><h3>Topics mentioned more or less</h3>${moved.length ? `<table class="topics"><tr><th>Topic</th><th>LY</th><th>Now</th><th><span class="sr">Comparison</span></th></tr>
      ${moved.map(t => `<tr><td>${esc(t.topic)}</td><td>${t.ly}</td><td class="now">${t.now}</td><td class="bars"><i style="width:${t.ly / big * 100}%"></i><i class="b-now" style="width:${t.now / big * 100}%"></i></td></tr>`).join("")}</table>` : '<p class="soft">No topic changed.</p>'}
      <p class="soft small">Mentions across Risk Factors and MD&amp;A. A mention isn't proof of a problem: many filings name risks that haven't happened.</p></aside></div></section>`;
}

/* ---------- page ---------- */
const firstTwo = t => { const p = t.split(/(?<=[a-z\d)][.!?])\s+(?=[A-Z])/); return p[0].length > 170 ? p[0] : p.slice(0, 2).join(" "); };
function render() {
  const c = state.company, cy = c.years.at(-1), form = c.filing?.form || "10-K";
  const view = { overview, about: aboutView, stock: stockView, years: yearsView, management: managementView, wording: wordsPanel, outlook: outlookView }[state.view];
  history.replaceState(null, "", `?t=${encodeURIComponent(c.ticker)}&v=${state.view}`);
  main.innerHTML = `${c.demo ? `<p class="demo">Demo data. The ${esc(c.ticker)} figures are real, from its SEC filings. The nine peer companies are invented.</p>` : ""}
    <div class="title"><h1>${esc(c.name)}</h1><p>${esc(cy.label)}, year ended ${day(cy.end)}${c.field ? ` \u00b7 ${esc(c.field.sector)}, ${esc(c.field.name)}` : ""}${c.currency !== "USD" ? ` \u00b7 Reports in ${esc(c.currency)}` : ""}${c.filing?.url && !c.demo ? ` \u00b7 <a href="${esc(c.filing.url)}" target="_blank" rel="noopener">Open the ${esc(form)}</a> (filed ${day(c.filing.filed)})` : ""}</p>${c.summary && state.view === "overview" ? `<p class="blurb">${esc(firstTwo(c.summary))} <button class="link in" data-view="about">More about the company</button></p>` : ""}</div>
    <nav class="tabs views" aria-label="Sections">${Object.entries(VIEWS).map(([k, l]) => `<button data-view="${k}" ${k === state.view ? 'aria-current="page"' : ""}>${l}</button>`).join("")}</nav>
    ${view()}
    <footer>Figures come from the XBRL data in each company's annual report. When a company later revises a number, the newest version is used. Passages are picked by code, which can miss or mislabel some. ${state.data.stock?.now ? "Prices from Tiingo, for personal use. " : ""}This is analysis for learning, not investment advice.</footer>`;
}

function toggle(key, force) { state.open = !force && state.open === key ? null : key; render(); }

document.getElementById("search").addEventListener("submit", e => { e.preventDefault(); open(document.getElementById("ticker").value, state.view); });

let typing;
document.addEventListener("input", e => {
  const el = e.target;
  if (el.dataset.what) {
    state.what[el.dataset.what] = +el.value;
    document.getElementById(`o-${el.dataset.what}`).textContent = fmt(+el.value, "pct");
    document.getElementById("what-out").innerHTML = whatResult(scenario());
  } else if (el.getAttribute("list") === "hits") {
    clearTimeout(typing);
    typing = setTimeout(async () => {
      const hits = await api(`/api/search?q=${encodeURIComponent(el.value)}`).catch(() => []);
      document.getElementById("hits").innerHTML = hits.map(h => `<option value="${esc(h.ticker)}">${esc(h.name)}</option>`).join("");
    }, 150);
  }
});
main.addEventListener("change", e => { if (e.target.id === "basket" && e.target.value !== "") loadPeers({ basket: +e.target.value }); });
main.addEventListener("click", e => {
  const t = e.target, hit = a => t.closest(`[data-${a}]`)?.dataset[a];
  if (t.closest("a")) return;
  const again = (sel, change) => { change(); render(); document.querySelector(sel)?.focus({ preventScroll: true }); };
  if (hit("go")) return open(hit("go"));
  if (hit("industry")) return openIndustry(hit("industry"));
  if (hit("mode")) { const k = hit("mode"); return again(`[data-mode="${k}"]`, () => { state.mode = k; }); }
  if (hit("range")) { const k = hit("range"); return again(`[data-range="${k}"]`, () => { state.range = +k; }); }
  if (hit("view")) { const k = hit("view"); again(`[data-view="${k}"]`, () => { state.view = k; }); return loadView(); }
  if (hit("drop")) return loadPeers({ tickers: state.tickers.filter(x => x !== hit("drop")) });
  if (hit("reset")) return loadPeers();
  if (hit("ai")) return summarise(hit("ai"));
  if (hit("preset")) { const k = hit("preset"); return again(`[data-preset="${k}"]`, () => { state.what = preset(scenario(), k); }); }
  if (hit("tab")) { const k = hit("tab"); return again(`[data-tab="${k}"]`, () => Object.assign(state, { tab: k, kind: "all", limit: 8 })); }
  if (hit("kind")) { const k = hit("kind"); return again(`[data-kind="${k}"]`, () => Object.assign(state, { kind: k, limit: 8 })); }
  if (hit("more")) return again("[data-more]", () => { state.limit += 12; });
  if (hit("show")) { const k = hit("show"); toggle(k, true); const r = document.getElementById(`m-${k}`); r.scrollIntoView({ block: "center" }); r.querySelector("button").focus({ preventScroll: true }); return; }
  if (hit("row")) { const k = hit("row"); toggle(k); document.querySelector(`#m-${k} button`).focus({ preventScroll: true }); }
});
main.addEventListener("submit", async e => {
  if (e.target.id === "big") { e.preventDefault(); return open(document.getElementById("bigt").value); }
  if (e.target.id === "pricekey") {
    e.preventDefault();
    const key = document.getElementById("pk").value.trim(), msg = document.getElementById("pkmsg");
    if (!key) return;
    msg.textContent = "Checking the key.";
    try {
      await api("/api/price-key", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) });
      state.company.prices = true;
      loadStock();
      render();
    } catch (err) { msg.textContent = err.message; }
    return;
  }
  if (e.target.id !== "add") return;
  e.preventDefault();
  const text = document.getElementById("addt").value.trim();
  if (!text) return;
  const known = await api(`/api/search?q=${encodeURIComponent(text)}`).catch(() => []), exact = known.find(h => h.ticker === text.toUpperCase());
  const add = exact || !known.length ? text.toUpperCase().split(/[\s,]+/) : [known[0].ticker];
  loadPeers({ tickers: [...new Set([...state.tickers, ...add])].filter(t => t && t !== state.company.ticker).slice(0, 40) });
});
document.addEventListener("pointermove", e => {
  const svg = e.target.closest?.("[data-plot]"), hair = document.querySelector("[data-plot] .hair");
  hair?.setAttribute("visibility", "hidden");
  if (svg && plot) {
    const box = svg.getBoundingClientRect(), at = (e.clientX - box.left) / box.width * plot.W, n = plot.days.length;
    const i = Math.max(0, Math.min(n - 1, Math.round((at - plot.x(0)) / (plot.x(n - 1) - plot.x(0)) * (n - 1))));
    hair.setAttribute("x1", plot.x(i)); hair.setAttribute("x2", plot.x(i)); hair.setAttribute("visibility", "visible");
    tip.textContent = [day(plot.days[i]), ...plot.series.map(s => `${s.name}: ${s.v[i] == null ? "n/a" : plot.show(s.v[i])}`), ...(plot.pe?.[i] ? [`P/E: ${plot.pe[i].toFixed(1)}x`] : []), ...(plot.results.has(i) ? ["Results announced"] : [])].join("\n");
    tip.hidden = false;
    return place(e);
  }
  const el = e.target.closest?.("[data-tip]");
  tip.hidden = !el;
  if (!el) return;
  tip.textContent = el.dataset.tip;
  place(e);
});
function place(e) {
  tip.style.left = `${Math.max(8, Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8))}px`;
  tip.style.top = `${Math.max(8, Math.min(e.clientY + 16, innerHeight - tip.offsetHeight - 8))}px`;
}

const at = new URLSearchParams(location.search);
if (at.get("t")) open(at.get("t"), at.get("v")); else if (at.get("i")) openIndustry(at.get("i")); else home();
