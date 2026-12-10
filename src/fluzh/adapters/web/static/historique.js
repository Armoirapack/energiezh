"use strict";
// Page historique (spec 002, PAG) : bilan de la période (/api/stats) et graphique
// (courbes /api/history pour un jour ; colonnes /api/stats pour un mois ou une année).
// Les dates sont celles du navigateur, supposé à l'heure de la maison (Europe/Paris).

const SVGNS = "http://www.w3.org/2000/svg";
const $ = (id) => document.getElementById(id);
const DAY_STEP_S = 300; // pas des courbes du jour (5 min)
const VIEWS = ["jour", "mois", "annee"];
const PERIOD_OF_VIEW = { jour: "day", mois: "month", annee: "year" };

// Ordre et couleur fixes : la couleur suit la grandeur, jamais son rang.
const SERIES = [
  { key: "import", label: "Soutirage", stat: "import_kwh", source: "linky", metric: "power_import", unit: "VA" },
  { key: "production", label: "Production", stat: "production_kwh", source: "deye", metric: "power_ac", unit: "W" },
  { key: "export", label: "Injection", stat: "export_kwh", source: "linky", metric: "power_export", unit: "VA" },
];

// Mode euros (spec 010, EUR-06) : achat au prix du jour, économie grâce aux panneaux.
const MONEY_SERIES = [
  { key: "import", label: "Achat", stat: "cost_eur" },
  { key: "production", label: "Économie", stat: "savings_eur" },
];
const UNIT_KEY = "fluzh.historique.unite";

// ---- formats ----------------------------------------------------------------
const nf = (max, min = 0) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: max, minimumFractionDigits: min });
const fmtInt = (v) => nf(0).format(v);
const fmtTick = (v) => nf(1).format(v);
function fmtKwh(v) {
  if (v == null) return "—";
  const digits = Math.abs(v) < 10 ? 2 : Math.abs(v) < 100 ? 1 : 0;
  return nf(digits, digits).format(v);
}
const EUR = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
const fmtEur = (v) => (v == null ? "—" : EUR.format(v));
// Économie : exacte, ou fourchette tant que l'injection n'est pas mesurée (EUR-04).
const savingsLow = (b) => b.savings_eur ?? b.savings_min_eur;
const savingsHigh = (b) => b.savings_eur ?? b.savings_max_eur;
function fmtSavings(b) {
  if (b.savings_eur != null) return fmtEur(b.savings_eur);
  if (b.savings_min_eur == null) return "—";
  if (b.savings_max_eur == null || Math.abs(b.savings_max_eur - b.savings_min_eur) < 0.005) return fmtEur(b.savings_min_eur);
  return `${fmtEur(b.savings_min_eur)} à ${fmtEur(b.savings_max_eur)}`;
}
const euros = () => state.unit === "eur";
const fmtPct = (v) => (v == null ? "—" : nf(0).format(v * 100));
const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const dateFmt = (opts) => new Intl.DateTimeFormat("fr-FR", opts);
const LONG_DAY = dateFmt({ weekday: "long", day: "numeric", month: "long", year: "numeric" });
const DAY_IN_MONTH = dateFmt({ weekday: "long", day: "numeric", month: "long" });
const MONTH_YEAR = dateFmt({ month: "long", year: "numeric" });
const SHORT_MONTH = dateFmt({ month: "short" });
const TIME = dateFmt({ hour: "2-digit", minute: "2-digit" });

// ---- dates (calendrier local) ----------------------------------------------
const pad = (n) => String(n).padStart(2, "0");
const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
function parseIso(s) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s ?? "");
  return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null;
}
function today() {
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate());
}
function align(view, d) {
  if (view === "mois") return new Date(d.getFullYear(), d.getMonth(), 1);
  if (view === "annee") return new Date(d.getFullYear(), 0, 1);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate());
}
function shift(view, d, n) {
  if (view === "mois") return new Date(d.getFullYear(), d.getMonth() + n, 1);
  if (view === "annee") return new Date(d.getFullYear() + n, 0, 1);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
}
function lastDay(view, d) {
  const next = shift(view, d, 1);
  return new Date(next.getFullYear(), next.getMonth(), next.getDate() - 1);
}
function periodLabel(view, d) {
  if (view === "mois") return capitalize(MONTH_YEAR.format(d));
  if (view === "annee") return String(d.getFullYear());
  return capitalize(LONG_DAY.format(d));
}

// ---- état et adresse (PAG-02) -----------------------------------------------
const state = { view: "jour", date: today(), unit: localStorage.getItem(UNIT_KEY) === "eur" ? "eur" : "kwh" };

function readUrl() {
  const p = new URLSearchParams(location.search);
  state.view = VIEWS.includes(p.get("vue")) ? p.get("vue") : "jour";
  const d = parseIso(p.get("date"));
  state.date = align(state.view, d && d <= today() ? d : today());
}

function go(view, date, push = true) {
  state.view = view;
  state.date = align(view, date);
  const url = `?vue=${view}&date=${iso(state.date)}`;
  if (push) history.pushState(null, "", url);
  else history.replaceState(null, "", url);
  load();
}

// ---- données ---------------------------------------------------------------
async function getJson(url) {
  const r = await fetch(url);
  if (!r.ok) {
    const body = await r.json().catch(() => ({}));
    const err = new Error(typeof body.detail === "string" ? body.detail : `Erreur ${r.status}`);
    err.status = r.status;
    throw err;
  }
  return r.json();
}

function stats(period, start, end) {
  return getJson(`/api/stats?period=${period}&start=${iso(start)}&end=${iso(end)}`);
}

function curves(day) {
  const start = `${iso(day)}T00:00:00`;
  const end = `${iso(shift("jour", day, 1))}T00:00:00`;
  return Promise.all(
    SERIES.map((s) =>
      getJson(`/api/history?source=${s.source}&metric=${s.metric}&start=${start}&end=${end}&step=${DAY_STEP_S}`),
    ),
  );
}

let loadToken = 0;
let current = null; // dernières données affichées (redessin au redimensionnement)

async function load() {
  const { view, date } = state;
  renderControls();
  const token = ++loadToken;
  $("chart-card").classList.add("loading"); // PAG-07 : on garde l'affichage précédent
  try {
    const summaryReq = stats(PERIOD_OF_VIEW[view], date, date);
    const detailReq =
      view === "jour"
        ? curves(date)
        : stats(view === "mois" ? "day" : "month", date, lastDay(view, date));
    const [[summary], detail] = await Promise.all([summaryReq, detailReq]);
    if (token !== loadToken) return;
    current = { view, date, summary, detail };
    renderKpis(summary);
    renderChart();
  } catch (err) {
    if (token !== loadToken) return;
    $("notice").textContent =
      err.status === 503
        ? "L'historique est désactivé dans la configuration (storage.enabled)."
        : `Impossible de charger l'historique : ${err.message}`;
  } finally {
    if (token === loadToken) $("chart-card").classList.remove("loading");
  }
}

// ---- en-tête : vue, période ------------------------------------------------
function renderControls() {
  const { view, date } = state;
  for (const b of document.querySelectorAll(".seg button[data-view]")) {
    b.setAttribute("aria-pressed", String(b.dataset.view === view));
  }
  for (const b of document.querySelectorAll(".seg button[data-unit]")) {
    b.setAttribute("aria-pressed", String(b.dataset.unit === state.unit));
  }
  $("period-label").textContent = periodLabel(view, date);
  $("next").disabled = shift(view, date, 1) > today();
  $("today").disabled = iso(align(view, today())) === iso(date);
  document.title = `Fluzh — historique — ${periodLabel(view, date)}`;
}

// ---- chiffres de la période (PAG-03) ---------------------------------------
function key(seriesKey, line = false) {
  const k = document.createElement("span");
  k.className = `key key--${seriesKey}${line ? " key--line" : ""}`;
  k.setAttribute("aria-hidden", "true");
  return k;
}

function moneyTiles(b) {
  const range = b.savings_eur == null && b.savings_min_eur != null;
  return [
    { label: "Électricité achetée", series: "import", value: fmtEur(b.cost_eur), unit: "" },
    {
      label: "Économie grâce aux panneaux",
      series: "production",
      value: fmtSavings(b),
      unit: "",
      note: range ? "Estimation : l'injection n'est pas encore mesurée" : "",
    },
    { label: "Production", value: fmtKwh(b.production_kwh), unit: "kWh" },
    { label: "Soutirage", value: fmtKwh(b.import_kwh), unit: "kWh" },
  ];
}

function renderKpis(b) {
  const noData = b.import_kwh == null && b.production_kwh == null && b.export_kwh == null;
  const exportMissing = b.export_kwh == null && b.import_kwh != null;
  const money = euros() && b.priced;
  const tiles = money ? moneyTiles(b) : [
    { label: "Production", series: "production", value: fmtKwh(b.production_kwh), unit: "kWh" },
    { label: "Soutirage", series: "import", value: fmtKwh(b.import_kwh), unit: "kWh" },
    {
      label: "Injection",
      series: "export",
      value: fmtKwh(b.export_kwh),
      unit: "kWh",
      note: exportMissing ? "Non transmise par le Linky (réglage Enedis)" : "",
    },
    {
      label: "Consommation maison",
      value: fmtKwh(b.house_kwh),
      unit: "kWh",
      note: b.house_kwh == null && exportMissing ? "Inconnue tant que l'injection n'est pas mesurée" : "",
    },
    {
      label: "Autoproduction",
      value: fmtPct(b.self_sufficiency_rate),
      unit: "%",
      note: b.self_sufficiency_rate == null ? "" : "de la consommation couverte par le solaire",
    },
  ];
  const nodes = tiles.map((t) => {
    const art = document.createElement("article");
    art.className = "kpi";
    const h = document.createElement("h3");
    if (t.series) h.append(key(t.series));
    h.append(t.label);
    const p = document.createElement("p");
    p.className = "kpi__value";
    p.append(t.value);
    if (t.value !== "—" && t.unit) {
      const small = document.createElement("small");
      small.textContent = ` ${t.unit}`;
      p.append(small);
    }
    const note = document.createElement("p");
    note.className = "kpi__note";
    note.textContent = t.note ?? "";
    art.append(h, p, note);
    return art;
  });
  $("kpis").replaceChildren(...nodes);

  const notes = [];
  if (noData) notes.push("Aucune donnée enregistrée pour cette période.");
  else if (b.partial) notes.push("Période incomplète : l'historique commence en cours de période.");
  const now = Date.now();
  if (!noData && Date.parse(b.start) <= now && now < Date.parse(b.end)) {
    notes.push("Période en cours : chiffres à cet instant.");
  }
  if (euros() && !b.priced && !noData) {
    notes.push("Pas de tarif pour toute cette période : affichage en kWh (tarifs dans la page Réglages).");
  }
  if (euros() && state.view === "jour") notes.push("Les courbes restent en puissance.");
  $("notice").textContent = notes.join(" ");
}

// ---- outils SVG --------------------------------------------------------------
function svgEl(name, attrs = {}, parent = null) {
  const n = document.createElementNS(SVGNS, name);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.append(n);
  return n;
}

function niceScale(maxValue, minTop) {
  const top = Math.max(maxValue, minTop);
  const raw = top / 4;
  const p = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * p).find((s) => s >= raw);
  const max = Math.ceil(top / step - 1e-9) * step;
  const ticks = [];
  for (let i = 0; i * step <= max + 1e-9; i++) ticks.push(i * step);
  return { max, ticks };
}

function frame(width, height, margin, yScale) {
  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, tabindex: "0", role: "img" });
  const plotW = width - margin.left - margin.right;
  const plotH = height - margin.top - margin.bottom;
  const y = (v) => margin.top + plotH - (v / yScale.max) * plotH;
  for (const t of yScale.ticks) {
    const yy = Math.round(y(t)) + 0.5;
    svgEl("line", { class: t === 0 ? "baseline" : "grid", x1: margin.left, x2: margin.left + plotW, y1: yy, y2: yy }, svg);
    const label = svgEl("text", { class: "tick", x: margin.left - 6, y: yy + 4, "text-anchor": "end" }, svg);
    label.textContent = fmtTick(t);
  }
  return { svg, plotW, plotH, y };
}

function emptyState(svg, width, height, text) {
  const t = svgEl("text", { class: "empty", x: width / 2, y: height / 2 - 10, "text-anchor": "middle" }, svg);
  t.textContent = text;
}

function legend(items, line) {
  $("legend").replaceChildren(
    ...items.map((s) => {
      const li = document.createElement("li");
      li.append(key(s.key, line), line ? `${s.label} (${s.unit})` : s.label);
      return li;
    }),
  );
}

function pointerX(svg, event) {
  const r = svg.getBoundingClientRect();
  return ((event.clientX - r.left) * svg.viewBox.baseVal.width) / r.width;
}

// Infobulle : la valeur d'abord, le nom ensuite ; une ligne par grandeur.
function showTooltip(x, title, rows, hint = "") {
  const tip = $("tooltip");
  const head = document.createElement("p");
  head.className = "tooltip__title";
  head.textContent = title;
  const lines = rows.map(([s, value, unit]) => {
    const row = document.createElement("div");
    row.className = "tooltip__row";
    const strong = document.createElement("strong");
    strong.textContent = `${value} ${value === "—" ? "" : unit}`.trim();
    const name = document.createElement("span");
    name.textContent = s.label;
    row.append(key(s.key, true), strong, name);
    return row;
  });
  tip.replaceChildren(head, ...lines);
  if (hint) {
    const h = document.createElement("p");
    h.className = "tooltip__hint";
    h.textContent = hint;
    tip.append(h);
  }
  tip.hidden = false;
  const width = $("chart").clientWidth;
  const tw = tip.offsetWidth;
  tip.style.left = `${x + 14 + tw > width ? Math.max(0, x - 14 - tw) : x + 14}px`;
  tip.style.top = "8px";
}

const hideTooltip = () => { $("tooltip").hidden = true; };

// Survol, doigt et clavier (flèches) : même affichage.
function bindHover(svg, count, indexAt, show, hide, activate = null) {
  let index = null;
  let lastPointer = "mouse";
  const set = (i) => {
    index = Math.max(0, Math.min(count - 1, i));
    show(index);
  };
  svg.addEventListener("pointermove", (e) => { lastPointer = e.pointerType; const i = indexAt(pointerX(svg, e)); if (i != null) set(i); });
  svg.addEventListener("pointerdown", (e) => { lastPointer = e.pointerType; });
  svg.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") { index = null; hide(); } });
  // Focus au clavier seulement (un clic donne aussi le focus).
  svg.addEventListener("focus", () => { if (svg.matches(":focus-visible")) set(index ?? count - 1); });
  svg.addEventListener("blur", () => { index = null; hide(); });
  svg.addEventListener("keydown", (e) => {
    const moves = { ArrowLeft: -1, ArrowRight: 1 };
    if (e.key in moves) set((index ?? count - 1) + moves[e.key]);
    else if (e.key === "Home") set(0);
    else if (e.key === "End") set(count - 1);
    else if (e.key === "Enter" && activate && index != null) activate(index);
    else return;
    e.preventDefault();
  });
  if (activate) {
    svg.addEventListener("click", (e) => {
      const i = indexAt(pointerX(svg, e));
      if (i == null) return;
      // Au doigt, un premier appui montre les valeurs, un second ouvre le détail.
      if (lastPointer === "touch" && index !== i) return set(i);
      activate(i);
    });
  }
}

// ---- vue Jour : courbes de puissance (PAG-04) -------------------------------
function renderDay(chart, width, data) {
  const t0 = state.date.getTime();
  const t1 = shift("jour", state.date, 1).getTime();
  const series = SERIES.map((s, i) => ({
    ...s,
    points: data[i].map((p) => ({ t: Date.parse(p.ts), v: p.avg })),
  })).filter((s) => s.points.length);
  const exportMissing = series.length > 0 && !series.some((s) => s.key === "export");
  $("chart-title").textContent = "Puissance au fil de la journée";
  $("chart-sub").textContent =
    `Moyenne sur 5 minutes, en W ou VA${exportMissing ? " · injection non transmise par le Linky" : ""}`;
  legend(series, true);

  const height = 300;
  const margin = { top: 10, right: 12, bottom: 26, left: 46 };
  const yScale = niceScale(Math.max(0, ...series.flatMap((s) => s.points.map((p) => p.v))), 100);
  const { svg, plotW, plotH, y } = frame(width, height, margin, yScale);
  const x = (t) => margin.left + ((t - t0) / (t1 - t0)) * plotW;
  svg.setAttribute("aria-label", `Courbes de puissance du ${LONG_DAY.format(state.date)}`);

  const hours = width < 480 ? 6 : 3;
  for (let h = 0; h <= 24; h += hours) {
    const t = new Date(state.date.getFullYear(), state.date.getMonth(), state.date.getDate(), h).getTime();
    const label = svgEl("text", { class: "tick", x: x(t), y: margin.top + plotH + 18, "text-anchor": "middle" }, svg);
    label.textContent = `${h} h`;
  }
  if (!series.length) {
    emptyState(svg, width, height, "Pas de mesures enregistrées ce jour-là");
    chart.append(svg);
    renderTable([], []);
    return;
  }

  const maxGap = 2.5 * DAY_STEP_S * 1000; // au-delà : trou dans les données, on coupe la ligne
  for (const s of series) {
    let d = "";
    let prev = null;
    for (const p of s.points) {
      d += `${prev && p.t - prev.t <= maxGap ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`;
      prev = p;
    }
    svgEl("path", { class: `line s-${s.key}`, d }, svg);
  }

  // Ligne verticale : se cale sur l'instant mesuré le plus proche.
  const times = [...new Set(series.flatMap((s) => s.points.map((p) => p.t)))].sort((a, b) => a - b);
  const byTime = series.map((s) => new Map(s.points.map((p) => [p.t, p.v])));
  const hover = svgEl("g", { visibility: "hidden" }, svg);
  const cross = svgEl("line", { class: "crosshair", y1: margin.top, y2: margin.top + plotH }, hover);
  const dots = series.map((s) => svgEl("circle", { class: `dot s-${s.key}`, r: 4 }, hover));
  const indexAt = (px) => {
    const t = t0 + ((px - margin.left) / plotW) * (t1 - t0);
    let lo = 0, hi = times.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (times[mid] < t) lo = mid + 1; else hi = mid;
    }
    return lo > 0 && t - times[lo - 1] < times[lo] - t ? lo - 1 : lo;
  };
  bindHover(
    svg,
    times.length,
    indexAt,
    (i) => {
      const t = times[i];
      const xx = Math.round(x(t)) + 0.5;
      cross.setAttribute("x1", xx);
      cross.setAttribute("x2", xx);
      series.forEach((s, k) => {
        const v = byTime[k].get(t);
        dots[k].setAttribute("visibility", v == null ? "hidden" : "visible");
        if (v != null) { dots[k].setAttribute("cx", x(t)); dots[k].setAttribute("cy", y(v)); }
      });
      hover.setAttribute("visibility", "visible");
      const rows = series.map((s, k) => {
        const v = byTime[k].get(t);
        return [s, v == null ? "—" : fmtInt(v), s.unit];
      });
      showTooltip(xx, TIME.format(t), rows);
    },
    () => { hover.setAttribute("visibility", "hidden"); hideTooltip(); },
  );
  chart.append(svg);

  renderTable(
    ["Heure", ...series.map((s) => `${s.label} (${s.unit})`)],
    times.map((t) => [TIME.format(t), ...byTime.map((m) => (m.has(t) ? fmtInt(m.get(t)) : "—"))]),
  );
}

// ---- vues Mois et Année : colonnes d'énergie (PAG-05) -----------------------
function barPath(x, base, w, h) {
  const r = Math.min(4, w / 2, h);
  const top = base - h;
  return `M${x},${base}V${top + r}A${r},${r} 0 0 1 ${x + r},${top}H${x + w - r}A${r},${r} 0 0 1 ${x + w},${top + r}V${base}Z`;
}

function renderColumns(chart, width, balances) {
  const monthly = state.view === "annee";
  const money = euros() && balances.some((b) => b.priced);
  const valueOf = (b, s) => (money ? (b.priced ? (s.stat === "savings_eur" ? savingsHigh(b) : b[s.stat]) : null) : b[s.stat]);
  const fmtValue = (b, s) => (money ? (b.priced ? (s.stat === "savings_eur" ? fmtSavings(b) : fmtEur(b[s.stat])) : "sans tarif") : fmtKwh(b[s.stat]));
  const unitOf = money ? "" : "kWh";
  const series = (money ? MONEY_SERIES : SERIES).filter((s) => balances.some((b) => valueOf(b, s) != null));
  const exportMissing = !money && !series.some((s) => s.key === "export") && series.length > 0;
  const ranged = money && balances.some((b) => b.priced && b.savings_eur == null && b.savings_min_eur != null);
  const unpriced = money && balances.some((b) => !b.priced && parseIso(b.period) <= today() && b.import_kwh != null);
  const what = money ? "Euros" : "Énergie";
  $("chart-title").textContent = monthly ? `${what} par mois` : `${what} par jour`;
  $("chart-sub").textContent = money
    ? ["En euros TTC, au prix de chaque jour",
      ranged ? "économie estimée (partie claire : incertaine tant que l'injection n'est pas mesurée)" : "",
      unpriced ? "jours sans tarif : voir le tableau, en kWh" : ""].filter(Boolean).join(" · ")
    : `En kWh${exportMissing ? " · injection non transmise par le Linky" : ""}`;
  legend(series, false);

  const height = 300;
  const margin = { top: 10, right: 8, bottom: 26, left: 46 };
  const values = balances.flatMap((b) => series.map((s) => valueOf(b, s) ?? 0));
  const yScale = niceScale(Math.max(0, ...values), money ? 0.5 : 1);
  // Colonnes trop fines (téléphone) : largeur minimale et défilement horizontal,
  // l'échelle restant visible à gauche.
  const minBand = 8 + 5 * Math.max(series.length, 1);
  const fullWidth = Math.max(width, margin.left + margin.right + balances.length * minBand);
  const { svg, plotW, plotH, y } = frame(fullWidth, height, margin, yScale);
  let scroller = null;
  if (fullWidth > width) {
    scroller = document.createElement("div");
    scroller.className = "chart-scroll";
    svg.style.width = `${fullWidth}px`;
    scroller.append(svg);
    const axis = frame(margin.left, height, { ...margin, right: 0 }, yScale).svg;
    axis.querySelectorAll("line").forEach((l) => l.remove());
    axis.prepend(svgEl("rect", { width: margin.left, height, class: "axis-bg" }));
    axis.removeAttribute("tabindex");
    axis.setAttribute("aria-hidden", "true");
    axis.classList.add("axis-overlay");
    axis.style.width = `${margin.left}px`;
    chart.append(axis);
  }
  svg.setAttribute("aria-label", `${what} par ${monthly ? "mois" : "jour"}, ${periodLabel(state.view, state.date)}`);
  const base = margin.top + plotH;
  const n = balances.length;
  const band = plotW / n;
  const gap = 2; // espace entre colonnes voisines
  const k = Math.max(series.length, 1);
  const barW = Math.max(1, Math.min(24, (band * 0.8 - gap * (k - 1)) / k));
  const groupW = k * barW + gap * (k - 1);

  const labelEvery = monthly ? (band < 30 ? 2 : 1) : band < 14 ? 5 : band < 22 ? 2 : 1;
  balances.forEach((b, i) => {
    const d = parseIso(b.period);
    const num = monthly ? d.getMonth() + 1 : d.getDate();
    if ((num - 1) % labelEvery === 0 || (!monthly && labelEvery === 5 && num === 1)) {
      const label = svgEl("text", { class: "tick", x: margin.left + band * (i + 0.5), y: base + 18, "text-anchor": "middle" }, svg);
      label.textContent = monthly ? SHORT_MONTH.format(d).replace(".", "") : String(num);
    }
  });
  if (!series.length) {
    emptyState(svg, width, height, "Pas encore de données pour cette période");
    chart.append(scroller ?? svg);
    renderTable([], []);
    return;
  }

  const bands = balances.map((_, i) =>
    svgEl("rect", { class: "band", x: margin.left + band * i, y: margin.top, width: band, height: plotH }, svg),
  );
  balances.forEach((b, i) => {
    const x0 = margin.left + band * i + (band - groupW) / 2;
    series.forEach((s, j) => {
      const v = valueOf(b, s);
      if (v == null || v <= 0) return;
      const h = Math.max(1, base - y(v));
      const bx = x0 + j * (barW + gap);
      const low = money && s.stat === "savings_eur" ? savingsLow(b) : v;
      if (low != null && low < v - 1e-9) {
        // Fourchette : partie sûre pleine, partie incertaine claire (EUR-04).
        svgEl("path", { class: `bar bar--range s-${s.key}`, d: barPath(bx, base, barW, h), "pointer-events": "none" }, svg);
        if (low > 0) svgEl("rect", { class: `bar s-${s.key}`, x: bx, y: y(low), width: barW, height: Math.max(1, base - y(low)), "pointer-events": "none" }, svg);
        return;
      }
      svgEl("path", { class: `bar s-${s.key}`, d: barPath(bx, base, barW, h), "pointer-events": "none" }, svg);
    });
  });

  const future = (i) => parseIso(balances[i].period) > today();
  const title = (i) => {
    const d = parseIso(balances[i].period);
    return capitalize(monthly ? MONTH_YEAR.format(d) : DAY_IN_MONTH.format(d));
  };
  bindHover(
    svg,
    n,
    (px) => {
      const i = Math.floor((px - margin.left) / band);
      return i >= 0 && i < n ? i : null;
    },
    (i) => {
      bands.forEach((r, j) => r.classList.toggle("hover", j === i));
      const b = balances[i];
      const rows = series.map((s) => [s, fmtValue(b, s), unitOf]);
      const status = future(i) ? " (à venir)" : b.partial ? " (incomplet)" : "";
      const x = margin.left + band * (i + 0.5) - (scroller?.scrollLeft ?? 0);
      showTooltip(x, title(i) + status, rows, future(i) ? "" : "Cliquer pour le détail");
    },
    () => { bands.forEach((r) => r.classList.remove("hover")); hideTooltip(); },
    (i) => { if (!future(i)) go(monthly ? "mois" : "jour", parseIso(balances[i].period)); },
  );
  if (scroller) {
    chart.append(scroller);
    // Période en cours : on montre les derniers jours.
    const last = balances.findLastIndex((b) => parseIso(b.period) <= today());
    scroller.scrollLeft = Math.max(0, margin.left + band * (last + 1) + margin.right - width);
    scroller.addEventListener("scroll", hideTooltip);
  } else {
    chart.append(svg);
  }

  if (money) {
    renderTable(
      [monthly ? "Mois" : "Jour", "Achat (€)", "Économie (€)", "Production (kWh)", "Soutirage (kWh)"],
      balances.map((b, i) => [
        title(i),
        b.priced ? fmtEur(b.cost_eur) : "sans tarif",
        b.priced ? fmtSavings(b) : "sans tarif",
        fmtKwh(b.production_kwh),
        fmtKwh(b.import_kwh),
      ]),
    );
    return;
  }
  renderTable(
    [monthly ? "Mois" : "Jour", ...series.map((s) => `${s.label} (kWh)`), "Maison (kWh)", "Autoproduction (%)"],
    balances.map((b, i) => [
      title(i),
      ...series.map((s) => fmtKwh(b[s.stat])),
      fmtKwh(b.house_kwh),
      fmtPct(b.self_sufficiency_rate),
    ]),
  );
}

// ---- tableau (équivalent accessible du graphique, PAG-06) -------------------
function renderTable(headers, rows) {
  const table = $("table");
  if (!headers.length) return table.replaceChildren();
  const thead = document.createElement("thead");
  const tr = document.createElement("tr");
  for (const h of headers) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = h;
    tr.append(th);
  }
  thead.append(tr);
  const tbody = document.createElement("tbody");
  for (const r of rows) {
    const row = document.createElement("tr");
    r.forEach((cell, i) => {
      const c = document.createElement(i === 0 ? "th" : "td");
      if (i === 0) c.scope = "row";
      c.textContent = cell;
      row.append(c);
    });
    tbody.append(row);
  }
  table.replaceChildren(thead, tbody);
}

function renderChart() {
  if (!current) return;
  const chart = $("chart");
  for (const child of [...chart.children]) if (child.id !== "tooltip") child.remove();
  hideTooltip();
  const width = Math.max(280, chart.clientWidth);
  if (current.view === "jour") renderDay(chart, width, current.detail);
  else renderColumns(chart, width, current.detail);
}

// ---- démarrage --------------------------------------------------------------
for (const b of document.querySelectorAll(".seg button[data-unit]")) {
  b.addEventListener("click", () => {
    if (b.dataset.unit === state.unit) return;
    state.unit = b.dataset.unit;
    localStorage.setItem(UNIT_KEY, state.unit);
    renderControls();
    if (current) { renderKpis(current.summary); renderChart(); }
  });
}
for (const b of document.querySelectorAll(".seg button[data-view]")) {
  b.addEventListener("click", () => {
    // Changer de vue garde la période en cours de lecture (ex. jour → son mois).
    if (b.dataset.view !== state.view) go(b.dataset.view, state.date);
  });
}
$("prev").addEventListener("click", () => go(state.view, shift(state.view, state.date, -1)));
$("next").addEventListener("click", () => go(state.view, shift(state.view, state.date, 1)));
$("today").addEventListener("click", () => go(state.view, today()));
window.addEventListener("popstate", () => { readUrl(); load(); });
let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(renderChart, 150);
});

readUrl();
go(state.view, state.date, false);
