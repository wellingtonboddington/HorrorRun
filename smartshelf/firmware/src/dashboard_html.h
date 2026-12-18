// Generated from dashboard/index.html by tools/embed_dashboard.py - do not edit.
#pragma once
static const char DASHBOARD_HTML[] PROGMEM = R"SSHTML(
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smart Shelf - live</title>
<style>
  :root {
    color-scheme: light;
    --page: #f9f9f9; --surface: #ffffff; --ink: #191919; --ink-2: #666666;
    --grid: #e7e7e7; --axis: #c2c2c2; --ring: rgba(11,11,11,0.10);
    --series-1: #257de0; --series-2: #f47230;
    --good: #0aac23; --good-text: #006c10; --warning: #fbb315; --serious: #f18a59; --critical: #dc3c3d;
    --truth-bg: #f1f1f1;
    --btn: #f1f1f1; --btn-hover: #e6e6e6;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      color-scheme: dark;
      --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink-2: #9c9c9c;
      --grid: #303030; --axis: #474747; --ring: rgba(255,255,255,0.10);
      --series-1: #338ced; --series-2: #e76624; --good-text: #53c556;
      --truth-bg: #222222; --btn: #262626; --btn-hover: #303030;
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--page); color: var(--ink);
         font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
  header { display: flex; align-items: baseline; gap: 16px; padding: 18px 24px 8px; flex-wrap: wrap; }
  header h1 { font-size: 20px; margin: 0; font-weight: 650; }
  .muted { color: var(--ink-2); }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: var(--good); margin-right: 6px; }
  .dot.off { background: var(--critical); }
  main { padding: 0 24px 32px; max-width: 1400px; }
  .bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; padding: 10px 0 14px; }
  .seg { display: inline-flex; border-radius: 8px; overflow: hidden; box-shadow: 0 0 0 1px var(--ring); }
  .seg button { border: 0; border-radius: 0; }
  .seg button.on { background: var(--ink); color: var(--surface); }
  button { font: inherit; color: var(--ink); background: var(--btn); border: 0; border-radius: 7px;
           padding: 5px 10px; cursor: pointer; }
  button:hover { background: var(--btn-hover); }
  button:focus-visible { outline: 2px solid var(--series-1); outline-offset: 2px; }
  .simnote { background: var(--truth-bg); border-radius: 8px; padding: 8px 12px; color: var(--ink-2); font-size: 13px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
  .card { background: var(--surface); border-radius: 12px; box-shadow: 0 0 0 1px var(--ring); padding: 16px 18px; }
  .card h2 { margin: 0; font-size: 15px; font-weight: 600; }
  .row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .qty { font-size: 52px; font-weight: 650; line-height: 1.05; margin: 8px 0 2px; }
  .chip { font-size: 12px; padding: 2px 8px; border-radius: 999px; background: var(--btn); color: var(--ink-2); }
  .badge { font-size: 12px; padding: 2px 8px; border-radius: 999px; display: inline-flex; gap: 4px; align-items: center; font-weight: 600; }
  .b-warning { background: var(--warning); color: #0b0b0b; }
  .b-serious { background: var(--serious); color: #0b0b0b; }
  .b-critical { background: var(--critical); color: #fff; }
  .b-good { background: transparent; color: var(--good-text); box-shadow: inset 0 0 0 1px var(--good); }
  .truth { margin-top: 8px; background: var(--truth-bg); border-radius: 8px; padding: 6px 10px; font-size: 13px; }
  .legend { display: flex; gap: 14px; font-size: 12px; color: var(--ink-2); margin: 10px 0 2px; }
  .key { display: inline-block; width: 14px; height: 2px; vertical-align: middle; margin-right: 5px; border-radius: 1px; }
  svg.chart { width: 100%; height: 150px; display: block; overflow: visible; }
  svg.chart text { fill: var(--ink-2); font-size: 11px; font-variant-numeric: tabular-nums; }
  .tip { position: fixed; pointer-events: none; background: var(--surface); color: var(--ink); border-radius: 8px;
         box-shadow: 0 0 0 1px var(--ring), 0 4px 14px rgba(0,0,0,.12); padding: 6px 9px; font-size: 12px; display: none; z-index: 9; }
  .tip b { font-weight: 650; }
  .actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
  .actions button { font-size: 12px; padding: 4px 8px; }
  .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); gap: 16px; margin-top: 16px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 5px 6px; border-bottom: 1px solid var(--grid); }
  th { color: var(--ink-2); font-weight: 500; }
  td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
  .list { max-height: 360px; overflow: auto; }
  .alert { display: flex; gap: 10px; padding: 7px 0; border-bottom: 1px solid var(--grid); align-items: flex-start; }
  .alert .t { color: var(--ink-2); font-variant-numeric: tabular-nums; min-width: 64px; }
  details summary { cursor: pointer; color: var(--ink-2); font-size: 12px; margin-top: 6px; }
  .hidden { display: none !important; }
</style>
</head>
<body>
<header>
  <h1>Smart Shelf</h1>
  <span class="muted" id="device">connecting...</span>
  <span class="muted"><span class="dot off" id="conn"></span><span id="clock">--:--:--</span></span>
</header>
<main>
  <div class="bar">
    <span class="muted">Chart window</span>
    <div class="seg" id="win">
      <button data-w="120" class="on">2 min</button><button data-w="600">10 min</button><button data-w="3600">1 h</button>
    </div>
    <span id="simctl" class="row hidden">
      <span class="muted" style="margin-left:12px">Simulation speed</span>
      <div class="seg" id="speed">
        <button data-s="1">1x</button><button data-s="10">10x</button><button data-s="60">60x</button><button data-s="300">300x</button>
      </div>
      <button id="pause">Pause</button>
    </span>
  </div>
  <div class="simnote hidden" id="simnote">
    Simulator mode. Grey "simulator truth" boxes show what is really on the plate. The kit never sees them:
    it only sees raw load-cell readings, like the real ESP32. Use the buttons to act on a slot.
  </div>
  <div class="grid" id="slots" style="margin-top:12px"></div>
  <div class="cols">
    <section class="card">
      <h2>Alerts</h2>
      <div class="list" id="alerts"><p class="muted">No alerts yet.</p></div>
    </section>
    <section class="card">
      <h2>Event history</h2>
      <div class="list">
        <table><thead><tr><th>Time</th><th>Slot</th><th class="num">Change (g)</th><th class="num">k</th><th>Status</th><th class="num">Count</th></tr></thead>
        <tbody id="events"></tbody></table>
      </div>
    </section>
    <section class="card hidden" id="truthcard">
      <h2>Simulator truth: what really happened</h2>
      <div class="list">
        <table><thead><tr><th>Time</th><th>Slot</th><th>Action</th><th class="num">Items</th><th class="num">Mass (g)</th></tr></thead>
        <tbody id="truthev"></tbody></table>
      </div>
    </section>
  </div>
</main>
<div class="tip" id="tip"></div>
<script>
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const c of kids) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return n;
};
const SVGNS = "http://www.w3.org/2000/svg";
const sv = (tag, attrs = {}) => { const n = document.createElementNS(SVGNS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };

let isSim = false, windowS = 120, lastState = null, lastSim = null, hist = null;
const STATE_LABEL = { WARMUP: "Starting", STABLE: "Stable", ACTIVE: "Measuring", SETTLING: "Settling", FAULT: "Sensor fault" };
const ALERT_STATUS = { LOW_STOCK: ["warning", "!"], UNKNOWN_CHANGE: ["serious", "?"], POSSIBLE_MISPLACE: ["serious", "?"],
                       RECOUNT_NEEDED: ["serious", "#"], SENSOR_FAULT: ["critical", "x"], OVERLOAD: ["critical", "x"],
                       SLOT_BUSY: ["warning", "~"] };
const ACTIONS = [["take1", "Take 1"], ["take3", "Take 3"], ["return1", "Return 1"], ["press", "Press hand"],
                 ["bump", "Bump shelf"], ["misplace", "Move 1 to next slot"], ["restock", "Restock"], ["disconnect", "Unplug 10 s"]];

async function api(path, body) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(path + " " + r.status);
  return r.json();
}

function buildCards(state) {
  const box = $("#slots"); box.textContent = "";
  for (const s of state.slots) {
    const actions = el("div", { class: "actions" + (isSim ? "" : " hidden") });
    for (const [a, label] of ACTIONS) actions.append(el("button", { onclick: () => api("/api/sim/action", { slot: s.id, action: a }) }, label));
    const kit = el("div", { class: "actions" },
      el("button", { onclick: () => { const n = prompt("Counted by hand: how many boxes are in slot " + s.id + "?"); if (n !== null && n !== "") api(`/api/slot/${s.id}/recount`, { n: parseInt(n, 10) }); } }, "Enter recount"),
      el("button", { onclick: () => api(`/api/slot/${s.id}/empty`, {}) }, "Confirm empty"),
      el("button", { onclick: () => { const cur = lastState ? lastState.slots.find(x => x.id === s.id).name : s.name;
        const n = prompt("Product in slot " + s.id + " (name as on the box):", cur);
        if (n !== null && n.trim() !== "") api(`/api/slot/${s.id}/name`, { name: n.trim() }).then(poll); } }, "Rename"));
    const card = el("section", { class: "card", id: "slot" + s.id },
      el("div", { class: "row" }, el("h2", {}, `Slot ${s.id} · `, el("span", { "data-f": "name" }, s.name)), el("span", { class: "chip", "data-f": "state" }, "")),
      el("div", { class: "qty", "data-f": "qty" }, "-"),
      el("div", { class: "row" }, el("span", { class: "muted", "data-f": "sub" }, ""), el("span", { "data-f": "badges", class: "row" })),
      el("div", { class: "truth" + (isSim ? "" : " hidden"), "data-f": "truth" }, ""),
      el("div", { class: "legend" },
        el("span", {}, el("span", { class: "key", style: "background:var(--series-1)" }), "Measured"),
        el("span", {}, el("span", { class: "key", style: "background:var(--series-2)" }), "Count shown × box weight")),
      chartSvg(s.id),
      el("details", {}, el("summary", {}, "Table view of this chart"), el("div", { "data-f": "table", class: "list", style: "max-height:160px" })),
      actions, kit);
    box.append(card);
  }
}

function chartSvg(id) {
  const svg = sv("svg", { class: "chart", id: "chart" + id, viewBox: "0 0 400 150", preserveAspectRatio: "none" });
  svg.addEventListener("pointermove", (ev) => hover(ev, id));
  svg.addEventListener("pointerleave", () => { $("#tip").style.display = "none"; const c = svg.querySelector(".cross"); if (c) c.setAttribute("visibility", "hidden"); });
  return svg;
}

const PAD = { l: 58, r: 8, t: 8, b: 20 };
function niceTicks(lo, hi, n = 4) {
  const span = Math.max(hi - lo, 1e-9), step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 5, 10].map(m => m * mag).find(s => span / s <= n) || 10 * mag;
  const out = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6));
  return out;
}
function drawChart(h) {
  const svg = $("#chart" + h.id); if (!svg) return;
  svg.textContent = "";
  const W = svg.clientWidth || 400, H = 150;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  if (!h.t.length) return;
  const t1 = hist.time_s, t0 = t1 - hist.window_s;
  const cw = h.count.map(c => c * h.mu_hat_g);
  const ws = h.w.filter(v => v !== null && isFinite(v));
  let lo = Math.min(...ws, ...cw), hi = Math.max(...ws, ...cw);
  if (hi - lo < 40) { const m = (hi + lo) / 2; lo = m - 20; hi = m + 20; }
  const padv = (hi - lo) * 0.08; lo -= padv; hi += padv;
  const X = t => PAD.l + (t - t0) / (t1 - t0) * (W - PAD.l - PAD.r);
  const Y = v => H - PAD.b - (v - lo) / (hi - lo) * (H - PAD.t - PAD.b);
  for (const v of niceTicks(lo, hi)) {
    svg.append(sv("line", { x1: PAD.l, x2: W - PAD.r, y1: Y(v), y2: Y(v), stroke: "var(--grid)", "stroke-width": 1 }));
    const tx = sv("text", { x: PAD.l - 6, y: Y(v) + 4, "text-anchor": "end" }); tx.textContent = v.toLocaleString("en-US") + " g"; svg.append(tx);
  }
  svg.append(sv("line", { x1: PAD.l, x2: W - PAD.r, y1: H - PAD.b, y2: H - PAD.b, stroke: "var(--axis)", "stroke-width": 1 }));
  for (const f of [0, 0.5, 1]) {
    const tt = t0 + f * (t1 - t0), tx = sv("text", { x: X(tt), y: H - 5, "text-anchor": f === 0 ? "start" : f === 1 ? "end" : "middle" });
    const ago = Math.round(t1 - tt); tx.textContent = ago === 0 ? "now" : (ago >= 120 ? Math.round(ago / 60) + " min ago" : ago + " s ago"); svg.append(tx);
  }
  let d = "", d2 = "";
  h.t.forEach((t, i) => {
    if (h.w[i] !== null && isFinite(h.w[i])) d += (d ? "L" : "M") + X(t).toFixed(1) + "," + Y(h.w[i]).toFixed(1);
    const y = Y(cw[i]).toFixed(1);
    d2 += (i ? `L${X(t).toFixed(1)},${Y(cw[i - 1]).toFixed(1)}L${X(t).toFixed(1)},${y}` : `M${X(t).toFixed(1)},${y}`);
  });
  svg.append(sv("path", { d: d2, fill: "none", stroke: "var(--series-2)", "stroke-width": 2, "stroke-linejoin": "round" }));
  svg.append(sv("path", { d, fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round" }));
  svg.append(sv("line", { class: "cross", x1: 0, x2: 0, y1: PAD.t, y2: H - PAD.b, stroke: "var(--axis)", visibility: "hidden" }));
  svg._geom = { X, t0, t1, W };
}
function hover(ev, id) {
  if (!hist) return;
  const h = hist.slots.find(s => s.id === id), svg = $("#chart" + id), g = svg._geom; if (!h || !g || !h.t.length) return;
  const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) / r.width * g.W;
  const tt = g.t0 + (px - PAD.l) / (g.W - PAD.l - PAD.r) * (g.t1 - g.t0);
  let best = 0; h.t.forEach((t, i) => { if (Math.abs(t - tt) < Math.abs(h.t[best] - tt)) best = i; });
  const cross = svg.querySelector(".cross"); const x = g.X(h.t[best]);
  cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
  const tip = $("#tip"); tip.textContent = "";
  tip.append(el("div", {}, el("b", {}, (h.w[best] ?? NaN).toFixed(1) + " g"), " measured"),
             el("div", {}, el("b", {}, String(h.count[best])), " boxes shown"),
             el("div", { class: "muted" }, Math.round(g.t1 - h.t[best]) + " s ago"));
  tip.style.display = "block"; tip.style.left = (ev.clientX + 14) + "px"; tip.style.top = (ev.clientY + 10) + "px";
}

function badge(kind, icon, label) { return el("span", { class: "badge b-" + kind }, el("span", { "aria-hidden": "true" }, icon), label); }

function renderState(st) {
  lastState = st;
  $("#device").textContent = st.device === "simulator" ? "Simulated shelf (4 slots)" : "ESP32 shelf";
  $("#clock").textContent = st.clock;
  if (!$("#slot1")) buildCards(st);
  for (const s of st.slots) {
    const c = $("#slot" + s.id); if (!c) continue;
    $("[data-f=name]", c).textContent = s.name;
    $("[data-f=qty]", c).textContent = s.count;
    $("[data-f=state]", c).textContent = STATE_LABEL[s.state] || s.state;
    $("[data-f=sub]", c).textContent = `boxes · ${s.weight_g.toFixed(0)} g on plate · item ≈ ${s.mu_hat_g} g`;
    const b = $("[data-f=badges]", c); b.textContent = "";
    if (s.fault) b.append(badge("critical", "x", "Sensor fault"));
    if (s.uncertain) b.append(badge("serious", "?", "Count uncertain"));
    if (s.low) b.append(badge("warning", "!", "Low stock"));
  }
  const al = $("#alerts"); al.textContent = "";
  if (!st.alerts.length) al.append(el("p", { class: "muted" }, "No alerts yet."));
  for (const a of st.alerts) {
    const [kind, icon] = ALERT_STATUS[a.type] || ["serious", "!"];
    al.append(el("div", { class: "alert" }, el("span", { class: "t" }, a.clock), badge(kind, icon, a.type.replace(/_/g, " ").toLowerCase()),
      el("span", {}, `Slot ${a.slot}: ${a.detail}`)));
  }
  const tb = $("#events"); tb.textContent = "";
  for (const e of st.events) tb.append(el("tr", {}, el("td", {}, e.clock), el("td", {}, e.slot), el("td", { class: "num" }, (e.delta_g > 0 ? "+" : "") + e.delta_g.toFixed(1)),
    el("td", { class: "num" }, (e.k > 0 ? "+" : "") + e.k), el("td", {}, e.status), el("td", { class: "num" }, e.count)));
}
function renderSim(sim) {
  lastSim = sim;
  for (const b of document.querySelectorAll("#speed button")) b.classList.toggle("on", +b.dataset.s === sim.speed);
  $("#pause").textContent = sim.paused ? "Resume" : "Pause";
  if (!lastState) return;
  for (const tr of sim.truth) {
    const c = $("#slot" + tr.id); if (!c) continue;
    const shown = lastState.slots.find(s => s.id === tr.id).count;
    const box = $("[data-f=truth]", c); box.textContent = "";
    box.append(el("span", { class: "muted" }, "Simulator truth: "), el("b", {}, `${tr.true_count} boxes`),
      tr.foreign_items > 0 ? ` + ${tr.foreign_items} wrong item(s)` : "", "  ",
      shown === tr.true_count ? badge("good", "✓", "kit agrees") : badge("serious", "≠", "kit differs"));
  }
  const tb = $("#truthev"); tb.textContent = "";
  for (const e of sim.truth_events) tb.append(el("tr", {}, el("td", {}, e.clock), el("td", {}, e.slot), el("td", {}, e.kind),
    el("td", { class: "num" }, (e.k > 0 ? "+" : "") + e.k), el("td", { class: "num" }, e.mass_g.toFixed(1))));
}
function renderTables() {
  for (const h of hist.slots) {
    const box = $(`#slot${h.id} [data-f=table]`); if (!box || !box.closest("details").open) continue;
    box.textContent = "";
    const t = el("table", {}, el("thead", {}, el("tr", {}, el("th", {}, "Seconds ago"), el("th", { class: "num" }, "Measured (g)"), el("th", { class: "num" }, "Shown count"))));
    const tb = el("tbody");
    const n = h.t.length, step = Math.max(1, Math.floor(n / 30));
    for (let i = n - 1; i >= 0; i -= step) tb.append(el("tr", {}, el("td", {}, Math.round(hist.time_s - h.t[i])), el("td", { class: "num" }, (h.w[i] ?? NaN).toFixed(1)), el("td", { class: "num" }, h.count[i])));
    t.append(tb); box.append(t);
  }
}

async function poll() {
  try {
    const st = await api("/api/state");
    if (st.error) { $("#device").textContent = st.error; throw new Error(st.error); }
    renderState(st);
    if (isSim) renderSim(await api("/api/sim"));
    // the full window once, then only the new points (the ESP32 serves small replies faster)
    const lastT = hist && hist.window_s === windowS ? Math.max(...hist.slots.map(h => h.t.length ? h.t[h.t.length - 1] : -1)) : null;
    if (lastT === null || lastT < 0) {
      hist = await api("/api/history?window=" + windowS);
    } else {
      const inc = await api("/api/history?window=" + windowS + "&since=" + lastT);
      if (inc.time_s < hist.time_s) {  // device restarted: start over
        hist = await api("/api/history?window=" + windowS);
      } else {
        for (const h of hist.slots) {
          const n = inc.slots.find(x => x.id === h.id);
          h.t.push(...n.t); h.w.push(...n.w); h.count.push(...n.count); h.mu_hat_g = n.mu_hat_g;
          let k = 0;
          while (k < h.t.length && h.t[k] < inc.time_s - windowS) k++;
          h.t.splice(0, k); h.w.splice(0, k); h.count.splice(0, k);
        }
        hist.time_s = inc.time_s;
      }
    }
    for (const h of hist.slots) drawChart(h);
    renderTables();
    $("#conn").classList.remove("off");
  } catch (e) { $("#conn").classList.add("off"); }
}

async function init() {
  try { await api("/api/sim"); isSim = true; } catch (e) { isSim = false; }
  for (const id of ["#simctl", "#simnote", "#truthcard"]) $(id).classList.toggle("hidden", !isSim);
  for (const b of document.querySelectorAll("#win button")) b.addEventListener("click", () => {
    windowS = +b.dataset.w; for (const o of document.querySelectorAll("#win button")) o.classList.toggle("on", o === b); poll(); });
  for (const b of document.querySelectorAll("#speed button")) b.addEventListener("click", () => api("/api/sim/speed", { speed: +b.dataset.s }));
  $("#pause").addEventListener("click", () => api("/api/sim/pause", {}));
  await poll();
  setInterval(poll, 700);
}
init();
</script>
</body>
</html>

)SSHTML";
