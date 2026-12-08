// Group 14 UI: REST (fetch) + live updates (SSE / EventSource)
// Note: no text from the server or the user is ever inserted with innerHTML;
// all content is built with DOM nodes + textContent (XSS protection).
const $ = (id) => document.getElementById(id);
const state = { base: "USD", rates: {}, selected: null, chart: null };

// ---------- DOM helper ----------
function el(tag, { cls, text, attrs } = {}, children = []) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  if (attrs) Object.entries(attrs).forEach(([k, v]) => node.setAttribute(k, v));
  children.forEach((c) => node.append(c));
  return node;
}

function messageRow(text, cls = "muted") {
  return el("tr", {}, [el("td", { cls, text, attrs: { colspan: "4" } })]);
}

// ---------- REST helpers ----------
async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = body.error || {};
    throw new Error(err.message || `Request failed (${res.status})`);
  }
  return body;
}

const fmtRate = (r) => Number(r).toLocaleString("en-US", { maximumFractionDigits: 6 });
const fmtTime = (ts) => new Date(ts).toLocaleString("tr-TR");

// ---------- Currencies ----------
async function loadCurrencies() {
  const list = await api("/api/currencies");
  const select = $("base-select");
  select.replaceChildren(...list.map((c) => {
    const opt = el("option", { text: `${c.code} · ${c.name}` });
    opt.value = c.code;
    opt.selected = c.code === state.base;
    return opt;
  }));
}

// ---------- Latest rates table ----------
async function loadRates() {
  try {
    const data = await api(`/api/rates?base=${encodeURIComponent(state.base)}`);
    state.rates = {};
    data.rates.forEach((r) => (state.rates[r.target] = { ...r, change: null }));
    renderRates();
    const first = data.rates[0];
    if (first && (!state.selected || state.selected.base !== state.base)) selectPair(first.base, first.target);
  } catch (e) {
    $("rates-body").replaceChildren(messageRow(e.message, "msg err"));
  }
}

function fillRow(tr, r) {
  let change = "—", cls = "num";
  if (r.change !== null) {
    cls += r.change >= 0 ? " up" : " down";
    change = `${r.change >= 0 ? "▲" : "▼"} ${Math.abs(r.change).toFixed(3)}%`;
  }
  tr.replaceChildren(
    el("td", {}, [el("strong", { text: `${r.base}/${r.target}` })]),
    el("td", { cls: "num", text: fmtRate(r.rate) }),
    el("td", { cls, text: change }),
    el("td", { cls: "muted", text: fmtTime(r.timestamp) }),
  );
}

function renderRates() {
  const rows = Object.values(state.rates).sort((a, b) => a.target.localeCompare(b.target));
  if (!rows.length) {
    $("rates-body").replaceChildren(messageRow(`No rates for ${state.base} yet.`));
    return;
  }
  $("rates-body").replaceChildren(...rows.map((r) => {
    const tr = el("tr");
    tr.dataset.target = r.target;
    if (state.selected && state.selected.target === r.target) tr.classList.add("selected");
    fillRow(tr, r);
    return tr;
  }));
}

function findRow(target) {
  return [...$("rates-body").querySelectorAll("tr")].find((tr) => tr.dataset.target === target);
}

function flash(tr) {
  tr.classList.remove("flash");
  void tr.offsetWidth;            // force a reflow to restart the animation
  tr.classList.add("flash");
}

$("rates-body").addEventListener("click", (e) => {
  const row = e.target.closest("tr");
  if (row && row.dataset.target) selectPair(state.base, row.dataset.target);
});

$("base-select").addEventListener("change", (e) => {
  state.base = e.target.value;
  state.selected = null;
  loadRates();
});

// ---------- History chart ----------
function selectPair(base, target) {
  state.selected = { base, target };
  $("history-title").textContent = `${base}/${target}`;
  $("rates-body").querySelectorAll("tr").forEach((tr) =>
    tr.classList.toggle("selected", tr.dataset.target === target));
  loadHistory();
}

async function loadHistory() {
  if (!state.selected) return;
  const { base, target } = state.selected;
  const range = $("range-select").value;
  // Only the most recent points: the worker adds a rate every 45 s,
  // so a long history would turn the chart into noise.
  const params = new URLSearchParams({ limit: "60" });
  if (range !== "all") {
    params.set("from", new Date(Date.now() - Number(range) * 86400000).toISOString());
  }
  const qs = `?${params}`;
  try {
    const data = await api(`/api/rates/${encodeURIComponent(base)}/${encodeURIComponent(target)}/history${qs}`);
    drawChart(data.history);
  } catch (e) {
    drawChart([], e.message);
  }
}

function drawChart(points, emptyText = "No history for this pair yet.") {
  $("history-empty").textContent = emptyText;
  $("history-empty").classList.toggle("hidden", points.length > 0);
  if (typeof Chart === "undefined") {          // keep the page working if the CDN fails to load
    $("history-empty").textContent = "Chart library could not be loaded.";
    $("history-empty").classList.remove("hidden");
    return;
  }
  const labels = points.map((p) => fmtTime(p.timestamp));
  const values = points.map((p) => p.rate);
  if (!state.chart) {
    state.chart = new Chart($("history-chart"), {
      type: "line",
      data: { labels, datasets: [{ data: values, borderColor: "#2557d6", backgroundColor: "rgba(37,87,214,.08)", fill: true, tension: 0.25, pointRadius: 0, pointHoverRadius: 4 }] },
      options: { maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } },
                 scales: { x: { ticks: { maxTicksLimit: 6 } } } },
    });
  } else {
    state.chart.data.labels = labels;
    state.chart.data.datasets[0].data = values;
    state.chart.update();
  }
}

$("range-select").addEventListener("change", loadHistory);

// ---------- Add-rate form (with error display) ----------
$("rate-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = $("form-msg");
  const raw = $("f-rate").value.trim();
  const payload = {
    base: $("f-base").value.trim().toUpperCase(),
    target: $("f-target").value.trim().toUpperCase(),
    rate: raw === "" ? null : Number(raw),
  };
  try {
    const saved = await api("/api/rates", { method: "POST", body: JSON.stringify(payload) });
    msg.className = "msg ok";
    msg.textContent = `Saved ${saved.base}/${saved.target} = ${fmtRate(saved.rate)} (broadcast via Redis)`;
  } catch (err) {
    msg.className = "msg err";
    msg.textContent = `Error: ${err.message}`;
  }
});

// ---------- Add-currency form ----------
$("currency-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = $("currency-msg");
  const payload = {
    code: $("c-code").value.trim().toUpperCase(),
    name: $("c-name").value.trim(),
  };
  try {
    const created = await api("/api/currencies", { method: "POST", body: JSON.stringify(payload) });
    msg.className = "msg ok";
    msg.textContent = `Added ${created.code} · ${created.name}`;
    $("currency-form").reset();
    await loadCurrencies();            // new code appears in the Base list
  } catch (err) {
    msg.className = "msg err";
    msg.textContent = `Error: ${err.message}`;
  }
});

// ---------- Live updates (Redis Pub/Sub → SSE) ----------
function logEvent(text) {
  const log = $("event-log");
  if (log.firstElementChild && log.firstElementChild.classList.contains("muted")) log.replaceChildren();
  log.prepend(el("li", { text: `${new Date().toLocaleTimeString("tr-TR")}  ${text}` }));
  while (log.children.length > 50) log.lastChild.remove();
}

function setLive(on, text) {
  $("live").className = `live ${on ? "on" : "off"}`;
  $("live-text").textContent = text;
}

function applyLiveRate(r) {
  const prev = state.rates[r.target];
  const change = prev ? ((r.rate - prev.rate) / prev.rate) * 100 : null;
  state.rates[r.target] = { ...r, change };

  // Update the row in place: re-rendering the whole table would
  // cut off the flash animation of the other rows.
  let row = findRow(r.target);
  if (row) fillRow(row, state.rates[r.target]);
  else { renderRates(); row = findRow(r.target); }
  if (row) flash(row);

  if (state.selected && state.selected.base === r.base && state.selected.target === r.target && state.chart) {
    state.chart.data.labels.push(fmtTime(r.timestamp));
    state.chart.data.datasets[0].data.push(r.rate);
    state.chart.update();
    $("history-empty").classList.add("hidden");
  }
}

function connectStream() {
  const es = new EventSource("/api/stream");
  es.addEventListener("ready", () => setLive(true, "Live"));
  es.addEventListener("rate", (e) => {
    const r = JSON.parse(e.data);
    logEvent(`rates.updated  ${r.base}/${r.target} = ${fmtRate(r.rate)}`);
    if (r.base === state.base) applyLiveRate(r);
  });
  es.addEventListener("error", (e) => {
    if (e.data) {
      try { logEvent(`stream error: ${JSON.parse(e.data).message}`); } catch { /* ignore */ }
    }
    setLive(false, "Reconnecting…");   // EventSource reconnects automatically
  });
}

// ---------- Init ----------
(async function init() {
  try { await loadCurrencies(); } catch (e) { logEvent(`Could not load currencies: ${e.message}`); }
  await loadRates();
  connectStream();
})();
