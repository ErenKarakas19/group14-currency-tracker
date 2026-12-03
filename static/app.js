// Group 14 UI: REST (fetch) + canlı güncelleme (SSE / EventSource)
const $ = (id) => document.getElementById(id);
const state = { base: "USD", rates: {}, selected: null, chart: null };

// ---------- REST yardımcıları ----------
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

// ---------- Para birimleri ----------
async function loadCurrencies() {
  const list = await api("/api/currencies");
  $("base-select").innerHTML = list
    .map((c) => `<option value="${c.code}" ${c.code === state.base ? "selected" : ""}>${c.code} · ${c.name}</option>`)
    .join("");
}

// ---------- Güncel kurlar tablosu ----------
async function loadRates() {
  try {
    const data = await api(`/api/rates?base=${state.base}`);
    state.rates = {};
    data.rates.forEach((r) => (state.rates[r.target] = { ...r, change: null }));
    renderRates();
    const first = data.rates[0];
    if (first && (!state.selected || state.selected.base !== state.base)) selectPair(first.base, first.target);
  } catch (e) {
    $("rates-body").innerHTML = `<tr><td colspan="4" class="msg err">${e.message}</td></tr>`;
  }
}

function renderRates() {
  const rows = Object.values(state.rates).sort((a, b) => a.target.localeCompare(b.target));
  if (!rows.length) {
    $("rates-body").innerHTML = `<tr><td colspan="4" class="muted">No rates for ${state.base} yet.</td></tr>`;
    return;
  }
  $("rates-body").innerHTML = rows.map((r) => {
    const sel = state.selected && state.selected.target === r.target ? "selected" : "";
    let change = "—", cls = "";
    if (r.change !== null) {
      cls = r.change >= 0 ? "up" : "down";
      change = `${r.change >= 0 ? "▲" : "▼"} ${Math.abs(r.change).toFixed(3)}%`;
    }
    return `<tr data-target="${r.target}" class="${sel}">
      <td><strong>${r.base}/${r.target}</strong></td>
      <td class="num">${fmtRate(r.rate)}</td>
      <td class="num ${cls}">${change}</td>
      <td class="muted">${fmtTime(r.timestamp)}</td></tr>`;
  }).join("");
}

$("rates-body").addEventListener("click", (e) => {
  const row = e.target.closest("tr[data-target]");
  if (row) selectPair(state.base, row.dataset.target);
});

$("base-select").addEventListener("change", (e) => {
  state.base = e.target.value;
  state.selected = null;
  loadRates();
});

// ---------- Geçmiş grafiği ----------
function selectPair(base, target) {
  state.selected = { base, target };
  $("history-title").textContent = `${base}/${target}`;
  renderRates();
  loadHistory();
}

async function loadHistory() {
  if (!state.selected) return;
  const { base, target } = state.selected;
  const range = $("range-select").value;
  let qs = "";
  if (range !== "all") {
    const from = new Date(Date.now() - Number(range) * 86400000).toISOString();
    qs = `?from=${encodeURIComponent(from)}`;
  }
  try {
    const data = await api(`/api/rates/${base}/${target}/history${qs}`);
    drawChart(data.history);
  } catch (e) {
    drawChart([]);
    $("history-empty").textContent = e.message;
  }
}

function drawChart(points) {
  $("history-empty").classList.toggle("hidden", points.length > 0);
  $("history-empty").textContent = "No history for this pair yet.";
  const labels = points.map((p) => fmtTime(p.timestamp));
  const values = points.map((p) => p.rate);
  if (!state.chart) {
    state.chart = new Chart($("history-chart"), {
      type: "line",
      data: { labels, datasets: [{ data: values, borderColor: "#2557d6", backgroundColor: "rgba(37,87,214,.08)", fill: true, tension: 0.25, pointRadius: 2 }] },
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

// ---------- Kur ekleme formu (hata gösterimi dahil) ----------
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

// ---------- Canlı güncellemeler (Redis Pub/Sub → SSE) ----------
function logEvent(text) {
  const log = $("event-log");
  if (log.firstElementChild && log.firstElementChild.classList.contains("muted")) log.innerHTML = "";
  const li = document.createElement("li");
  li.textContent = `${new Date().toLocaleTimeString("tr-TR")}  ${text}`;
  log.prepend(li);
  while (log.children.length > 50) log.lastChild.remove();
}

function setLive(on, text) {
  $("live").className = `live ${on ? "on" : "off"}`;
  $("live-text").textContent = text;
}

function connectStream() {
  const es = new EventSource("/api/stream");
  es.addEventListener("ready", () => setLive(true, "Live"));
  es.addEventListener("rate", (e) => {
    const r = JSON.parse(e.data);
    logEvent(`rates.updated  ${r.base}/${r.target} = ${fmtRate(r.rate)}`);
    if (r.base !== state.base) return;
    const prev = state.rates[r.target];
    const change = prev ? ((r.rate - prev.rate) / prev.rate) * 100 : null;
    state.rates[r.target] = { ...r, change };
    renderRates();
    const row = document.querySelector(`tr[data-target="${r.target}"]`);
    if (row) { row.classList.add("flash"); setTimeout(() => row.classList.remove("flash"), 50); }
    if (state.selected && state.selected.base === r.base && state.selected.target === r.target && state.chart) {
      state.chart.data.labels.push(fmtTime(r.timestamp));
      state.chart.data.datasets[0].data.push(r.rate);
      state.chart.update();
      $("history-empty").classList.add("hidden");
    }
  });
  es.addEventListener("error", (e) => {
    if (e.data) logEvent(`stream error: ${JSON.parse(e.data).message}`);
    setLive(false, "Reconnecting…");   // EventSource otomatik yeniden bağlanır
  });
}

// ---------- Başlat ----------
(async function init() {
  try { await loadCurrencies(); } catch (e) { logEvent(`Could not load currencies: ${e.message}`); }
  await loadRates();
  connectStream();
})();
