"use strict";
// Page « Prévisions » (spec 010, PRD-08, PRD-11) : 4 jours, courbe heure par heure,
// comparaison prévu / produit, production de chaque panneau.
// Tout texte venant du Pi est inséré avec textContent, jamais comme du HTML.
(() => {
  const SVGNS = "http://www.w3.org/2000/svg";
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const svgEl = (name, attrs = {}, parent = null) => {
    const n = document.createElementNS(SVGNS, name);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (parent) parent.append(n);
    return n;
  };
  const nf = (max, min = 0) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: max, minimumFractionDigits: min });
  const kwh = (v) => (v == null ? "—" : `${nf(1, 1).format(v)} kWh`);
  const eur = (v) => (v == null ? "" : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(v));
  const watts = (v) => (v == null ? "—" : `${nf(0).format(v)} W`);
  const DAY = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  const pad = (n) => String(n).padStart(2, "0");
  const iso = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const parseIso = (s) => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
  const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1);
  const hourOf = (ts) => new Date(ts).getHours();

  async function getJson(url) {
    const r = await fetch(url, { cache: "no-store" });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(typeof body.detail === "string" ? body.detail : `erreur ${r.status}`);
    }
    return r.json();
  }

  // ---- graphique de courbes sur une journée (axe unique, en W) -----------------
  // series : [{ key, label, cls, dashed, points: [{ t, v }] }]
  function lineChart(box, day, series, { min = 500 } = {}) {
    box.replaceChildren();
    const tip = el("div", "tooltip");
    tip.hidden = true;
    box.append(tip);
    const width = Math.max(280, box.clientWidth);
    const height = 240;
    const m = { top: 10, right: 12, bottom: 26, left: 50 };
    const t0 = day.getTime();
    const t1 = addDays(day, 1).getTime();
    const plotW = width - m.left - m.right;
    const plotH = height - m.top - m.bottom;
    const top = Math.max(min, ...series.flatMap((s) => s.points.map((p) => p.v)));
    const raw = top / 4;
    const p10 = 10 ** Math.floor(Math.log10(raw));
    const step = [1, 2, 2.5, 5, 10].map((f) => f * p10).find((s) => s >= raw);
    const max = Math.ceil(top / step - 1e-9) * step;
    const x = (t) => m.left + ((t - t0) / (t1 - t0)) * plotW;
    const y = (v) => m.top + plotH - (v / max) * plotH;
    const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, tabindex: "0", role: "img" });
    for (let v = 0; v <= max + 1e-9; v += step) {
      const yy = Math.round(y(v)) + 0.5;
      svgEl("line", { class: v === 0 ? "baseline" : "grid", x1: m.left, x2: m.left + plotW, y1: yy, y2: yy }, svg);
      svgEl("text", { class: "tick", x: m.left - 6, y: yy + 4, "text-anchor": "end" }, svg).textContent = nf(0).format(v);
    }
    for (let h = 0; h <= 24; h += width < 480 ? 6 : 3) {
      const t = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h).getTime();
      svgEl("text", { class: "tick", x: x(t), y: m.top + plotH + 18, "text-anchor": "middle" }, svg).textContent = `${h} h`;
    }
    const live = series.filter((s) => s.points.length);
    if (!live.length) {
      svgEl("text", { class: "empty", x: width / 2, y: height / 2 - 10, "text-anchor": "middle" }, svg).textContent = "Pas de données pour ce jour";
      box.append(svg);
      return;
    }
    for (const s of live) {
      let d = "";
      let prev = null;
      for (const p of s.points) {
        d += `${prev && p.t - prev.t <= 2 * 3600e3 ? "L" : "M"}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`;
        prev = p;
      }
      svgEl("path", { class: `line ${s.cls}${s.dashed ? " line--dashed" : ""}`, d }, svg);
    }
    // Survol : ligne verticale et valeurs de chaque courbe à l'instant le plus proche.
    const times = [...new Set(live.flatMap((s) => s.points.map((p) => p.t)))].sort((a, b) => a - b);
    const maps = live.map((s) => new Map(s.points.map((p) => [p.t, p.v])));
    const hover = svgEl("g", { visibility: "hidden" }, svg);
    const cross = svgEl("line", { class: "crosshair", y1: m.top, y2: m.top + plotH }, hover);
    const dots = live.map((s) => svgEl("circle", { class: `dot ${s.cls}`, r: 4 }, hover));
    const TIME = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
    let index = null;
    const show = (i) => {
      index = Math.max(0, Math.min(times.length - 1, i));
      const t = times[index];
      const xx = Math.round(x(t)) + 0.5;
      cross.setAttribute("x1", xx);
      cross.setAttribute("x2", xx);
      live.forEach((s, k) => {
        const v = maps[k].get(t);
        dots[k].setAttribute("visibility", v == null ? "hidden" : "visible");
        if (v != null) { dots[k].setAttribute("cx", x(t)); dots[k].setAttribute("cy", y(v)); }
      });
      hover.setAttribute("visibility", "visible");
      const head = el("p", "tooltip__title", TIME.format(t));
      tip.replaceChildren(head, ...live.map((s, k) => {
        const row = el("div", "tooltip__row");
        const keyEl = el("span", `key key--line ${s.keyCls}`);
        row.append(keyEl, el("strong", null, watts(maps[k].get(t))), el("span", null, s.label));
        return row;
      }));
      tip.hidden = false;
      const tw = tip.offsetWidth;
      tip.style.left = `${xx + 14 + tw > box.clientWidth ? Math.max(0, xx - 14 - tw) : xx + 14}px`;
      tip.style.top = "8px";
    };
    const hide = () => { index = null; hover.setAttribute("visibility", "hidden"); tip.hidden = true; };
    const indexAt = (ev) => {
      const r = svg.getBoundingClientRect();
      const px = ((ev.clientX - r.left) * width) / r.width;
      const t = t0 + ((px - m.left) / plotW) * (t1 - t0);
      let best = 0;
      times.forEach((tt, i) => { if (Math.abs(tt - t) < Math.abs(times[best] - t)) best = i; });
      return best;
    };
    svg.addEventListener("pointermove", (e) => show(indexAt(e)));
    svg.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hide(); });
    svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", (e) => {
      const moves = { ArrowLeft: -1, ArrowRight: 1 };
      if (!(e.key in moves)) return;
      show((index ?? times.length - 1) + moves[e.key]);
      e.preventDefault();
    });
    box.append(svg);
  }

  function legend(id, series) {
    $(id).replaceChildren(...series.map((s) => {
      const li = el("li");
      li.append(el("span", `key key--line ${s.keyCls}${s.dashed ? " key--dashed" : ""}`), s.label);
      return li;
    }));
  }

  function table(id, headers, rows) {
    const t = $(id);
    const thead = el("thead");
    const tr = el("tr");
    for (const h of headers) tr.append(el("th", null, h));
    thead.append(tr);
    const tbody = el("tbody");
    for (const r of rows) {
      const row = el("tr");
      r.forEach((c, i) => row.append(el(i === 0 ? "th" : "td", null, c)));
      tbody.append(row);
    }
    t.replaceChildren(thead, tbody);
  }

  // ---- 4 jours et courbe du jour choisi ----------------------------------------
  let forecast = null;
  let chosen = null;

  function renderDays() {
    const box = $("days");
    box.replaceChildren(...forecast.days.map((d) => {
      const b = el("button", "forecast-day");
      b.type = "button";
      b.setAttribute("aria-pressed", String(d.day === chosen));
      b.append(el("span", "forecast-day__name", capitalize(DAY.format(parseIso(d.day)))));
      const v = el("span", "forecast-day__kwh", kwh(d.kwh));
      b.append(v);
      if (d.euros != null) b.append(el("span", "forecast-day__eur", eur(d.euros)));
      if (d.best_start && d.best_kwh > 0.05) {
        const h = hourOf(d.best_start);
        b.append(el("span", "forecast-day__best", `surtout de ${h} h à ${h + 3} h`));
      }
      b.addEventListener("click", () => { chosen = d.day; renderDays(); renderHours(); });
      return b;
    }));
  }

  function renderHours() {
    const day = parseIso(chosen);
    const hours = forecast.hours.filter((h) => iso(new Date(h.start)) === chosen);
    // Une valeur par heure : moyenne de l'heure, posée en son milieu.
    const points = hours.map((h) => ({ t: Date.parse(h.start) + 1800e3, v: h.watts }));
    $("hours-title").textContent = `Production prévue, ${DAY.format(day)}`;
    const err = forecast.mean_error_pct;
    $("hours-sub").textContent = [
      "Moyenne de chaque heure, en W",
      err == null ? "" : `écart moyen des 30 derniers jours : ${nf(0).format(err)} %`,
    ].filter(Boolean).join(" · ");
    lineChart($("hours-chart"), day, [{ key: "f", label: "Prévue", cls: "s-production", keyCls: "key--production", points }]);
    table("hours-table", ["Heure", "Prévue (W)"], hours.map((h) => [`${hourOf(h.start)} h`, nf(0).format(h.watts)]));
  }

  async function loadForecast() {
    forecast = await getJson("/api/forecast/production");
    if (!forecast.enabled) {
      $("off").textContent = forecast.message;
      for (const s of document.querySelectorAll("main > article, #days")) s.hidden = true;
      return false;
    }
    $("off").textContent = forecast.message ?? "";
    if (forecast.days.length) {
      chosen = forecast.days[0].day;
      renderDays();
      renderHours();
    }
    return true;
  }

  // ---- comparaison (PRD-06) ----------------------------------------------------
  async function loadComparison() {
    const day = $("cmp-day").value;
    const c = await getJson(`/api/forecast/comparison?date=${day}`);
    const label = capitalize(DAY.format(parseIso(c.day)));
    let text = `${label} : prévu ${kwh(c.forecast_kwh)}, produit ${kwh(c.actual_kwh)}`;
    if (c.error_pct != null) text += ` (${c.error_pct > 0 ? "+" : ""}${nf(0).format(c.error_pct)} %)`;
    $("cmp-text").textContent = text;
    $("cmp-notes").replaceChildren(...c.notes.map((n) => el("li", null, n)));
    $("cmp-sub").textContent = "Moyenne de chaque heure, en W";
    const mid = (h) => Date.parse(h.start) + 1800e3;
    const series = [
      { label: "Prévu la veille", cls: "s-production", keyCls: "key--production", dashed: true,
        points: c.hours.map((h) => ({ t: mid(h), v: h.forecast_w })) },
      { label: "Produit", cls: "s-import", keyCls: "key--import",
        points: c.hours.filter((h) => h.actual_w != null).map((h) => ({ t: mid(h), v: h.actual_w })) },
    ];
    legend("cmp-legend", series);
    lineChart($("cmp-chart"), parseIso(c.day), series);
    table("cmp-table", ["Heure", "Prévu (W)", "Produit (W)"], c.hours.map((h) => [
      `${hourOf(h.start)} h`, nf(0).format(h.forecast_w), h.actual_w == null ? "—" : nf(0).format(h.actual_w),
    ]));
  }

  // ---- production de chaque panneau (PRD-11) -----------------------------------
  const PANEL_CLASSES = ["s-import", "s-production", "s-export", "s-house"];
  const PANEL_KEYS = ["key--import", "key--production", "key--export", "key--house"];

  async function loadPanels() {
    const day = $("pv-day").value;
    const curves = await getJson(`/api/forecast/panels?date=${day}`);
    const series = curves.map((c) => ({
      label: `Panneau ${c.panel}`,
      cls: PANEL_CLASSES[(c.panel - 1) % 4],
      keyCls: PANEL_KEYS[(c.panel - 1) % 4],
      points: c.points.map((p) => ({ t: Date.parse(p.ts), v: p.watts })),
    }));
    legend("pv-legend", series);
    lineChart($("pv-chart"), parseIso(day), series, { min: 100 });
    const times = [...new Set(series.flatMap((s) => s.points.map((p) => p.t)))].sort((a, b) => a - b);
    const maps = series.map((s) => new Map(s.points.map((p) => [p.t, p.v])));
    const TIME = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
    table("pv-table", ["Heure", ...series.map((s) => `${s.label} (W)`)],
      times.map((t) => [TIME.format(t), ...maps.map((mp) => (mp.has(t) ? nf(0).format(mp.get(t)) : "—"))]));
  }

  const guard = (fn) => () => fn().catch((err) => { $("error").textContent = `Erreur : ${err.message}`; });

  (async () => {
    const now = new Date();
    $("cmp-day").value = iso(addDays(now, -1));
    $("cmp-day").max = iso(addDays(now, -1));
    $("pv-day").value = iso(now);
    $("pv-day").max = iso(now);
    $("cmp-day").addEventListener("change", guard(loadComparison));
    $("pv-day").addEventListener("change", guard(loadPanels));
    let enabled = false;
    try {
      enabled = await loadForecast();
    } catch (err) {
      $("error").textContent = `Prévisions indisponibles : ${err.message}`;
    }
    if (enabled) guard(loadComparison)();
    guard(loadPanels)();
    let timer;
    window.addEventListener("resize", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (chosen) renderHours();
        if (enabled) guard(loadComparison)();
        guard(loadPanels)();
      }, 200);
    });
  })();
})();
