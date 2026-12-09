"use strict";
// Affichage temps réel : reçoit l'état via WebSocket (/ws/live) et met la page à jour.

const EXPORT_THRESHOLD_VA = 20; // en dessous : bruit de mesure, on ne parle pas d'injection
const SURPLUS_MIN_W = 50; // production minimale pour parler de surplus probable
const $ = (id) => document.getElementById(id);
const nf = (digits) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: digits, minimumFractionDigits: digits });
const fmt = (v, digits = 0) => (v == null ? "—" : nf(digits).format(v));

function get(data, source, metric) {
  return data.values?.[source]?.[metric];
}

function setValue(id, item, digits = 0, transform = (x) => x) {
  const el = $(id);
  el.textContent = item ? fmt(transform(item.value), digits) : "—";
  el.classList.toggle("stale", !item || item.stale);
}

function setPill(el, text, kind) {
  el.textContent = text;
  el.className = `pill pill--${kind}`;
}

function sourcePill(id, status, values) {
  const el = $(id);
  if (!status) return setPill(el, "non configuré", "muted");
  const anyStale = values && Object.values(values).some((v) => v.stale);
  if (status.state === "ok" && anyStale) return setPill(el, "données périmées", "warn");
  if (status.state === "ok") {
    const sim = status.detail.includes("SIMULATEUR");
    return setPill(el, status.detail ? status.detail.toLowerCase() : "ok", sim ? "warn" : "ok");
  }
  setPill(el, `${status.state} — ${status.detail}`, status.state === "veille" ? "muted" : "err");
}

function renderList(id, rows) {
  const dl = $(id);
  dl.replaceChildren();
  for (const [label, item, unit, digits = 0, transform = (x) => x] of rows) {
    if (!item) continue;
    const dt = document.createElement("dt");
    dt.textContent = label;
    const dd = document.createElement("dd");
    dd.textContent = `${fmt(transform(item.value), digits)} ${unit}`;
    dd.classList.toggle("stale", item.stale);
    dl.append(dt, dd);
  }
}

function renderHero(imp, exp, prod) {
  const hero = $("hero");
  const fresh = (x) => x && !x.stale;
  if (!fresh(imp)) {
    hero.className = "hero hero--wait";
    $("hero-title").textContent = imp ? "Données du Linky périmées" : "En attente des données du Linky…";
    $("hero-hint").textContent = "";
  } else if (fresh(exp) && exp.value > EXPORT_THRESHOLD_VA) {
    hero.className = "hero hero--export";
    $("hero-title").textContent = `☀️ Vous injectez ${fmt(exp.value)} VA dans le réseau`;
    $("hero-hint").textContent = "Bon moment pour lancer le lave-linge, le lave-vaisselle ou la charge du VE.";
  } else if (!exp && imp.value === 0 && fresh(prod) && prod.value > SURPLUS_MIN_W) {
    // Injection non transmise par le Linky (mode historique, ou compteur non paramétré
    // en producteur) : un soutirage nul
    // avec de la production signifie que le surplus part dans le réseau.
    hero.className = "hero hero--export";
    $("hero-title").textContent = "☀️ Vous ne tirez rien du réseau";
    $("hero-hint").textContent =
      "Votre surplus solaire part probablement dans le réseau : bon moment pour lancer une machine.";
  } else {
    hero.className = "hero hero--import";
    $("hero-title").textContent = `Vous consommez ${fmt(imp.value)} VA du réseau`;
    $("hero-hint").textContent = "";
  }
}

function render(data) {
  const imp = get(data, "linky", "power_import");
  const exp = get(data, "linky", "power_export");
  const prod = get(data, "deye", "power_ac");
  renderHero(imp, exp, prod);

  setValue("v-import", imp);
  setValue("v-export", exp);
  setValue("v-production", prod);
  const noExport = imp && !exp;
  if (noExport) $("v-export").textContent = "n/d";
  $("n-export").textContent = noExport ? "Non transmise par le Linky (réglage Enedis)" : "";
  const house = $("v-house");
  house.textContent = fmt(data.house_consumption);
  house.classList.toggle("stale", data.house_consumption == null);
  $("n-house").textContent =
    noExport && data.house_consumption == null && imp && imp.value === 0
      ? "Inconnue : le surplus injecté n'est pas mesuré"
      : "";

  const lk = data.values?.linky ?? {};
  renderList("d-linky", [
    ["Tension", lk.voltage, "V"],
    ["Courant", lk.current, "A"],
    ["Index soutirage", lk.energy_import_total, "kWh", 1, (x) => x / 1000],
    ["Index injection", lk.energy_export_total, "kWh", 1, (x) => x / 1000],
  ]);
  const dy = data.values?.deye ?? {};
  const rows = [
    ["Production du jour", dy.energy_today, "kWh", 1],
    ["Production totale", dy.energy_total, "kWh", 1],
    ["Tension réseau", dy.grid_voltage, "V", 1],
    ["Fréquence", dy.grid_frequency, "Hz", 2],
    ["Température", dy.temperature, "°C", 1],
  ];
  for (let n = 1; n <= 4; n++) {
    const v = dy[`pv${n}_voltage`], a = dy[`pv${n}_current`];
    if (v && a) rows.push([`Panneau ${n}`, { value: v.value * a.value, stale: v.stale }, "W"]);
  }
  renderList("d-deye", rows);

  sourcePill("s-linky", data.sources?.linky, data.values?.linky);
  sourcePill("s-deye", data.sources?.deye, data.values?.deye);
  window.renderCovers?.(data.covers); // volets (covers.js, spec 007)
  $("updated").textContent = `Mis à jour à ${new Date(data.ts).toLocaleTimeString("fr-FR")}`;
}

let retryMs = 1000;
function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/live`);
  ws.onopen = () => { retryMs = 1000; setPill($("connection"), "en direct", "ok"); };
  ws.onmessage = (event) => render(JSON.parse(event.data));
  ws.onclose = () => {
    setPill($("connection"), "connexion perdue — nouvel essai…", "err");
    setTimeout(connect, retryMs);
    retryMs = Math.min(retryMs * 2, 30000);
  };
}
connect();
