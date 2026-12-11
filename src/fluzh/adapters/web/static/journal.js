"use strict";
// Journal des volets (spec 009, CSL-13). Texte du Pi inséré avec textContent uniquement.
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  const RULES = {
    C1: "gel ou neige", C2: "orage", C3: "pluie", C4: "chaleur",
    T1: "réglé à la main", T2: "quota du jour",
    P1: "ouverture du matin", P2: "ouverture des chambres", P3: "fermeture du soir",
  };
  const ACTIONS = {
    ouvrir: "Ouvrir", fermer: "Fermer", position: "Position", attendre: "Attendre", info: "Note",
  };
  const iso = (d) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const params = new URLSearchParams(location.search);
  $("day").value = params.get("date") || iso(new Date());

  async function loadCovers() {
    const res = await fetch("/api/covers", { cache: "no-store" });
    if (!res.ok) return;
    for (const c of await res.json()) {
      const o = el("option", "", c.name);
      o.value = c.id;
      $("cover").append(o);
    }
    $("cover").value = params.get("cover") || "";
  }

  function line(d) {
    const li = el("li", "journal__item");
    const time = new Date(d.ts).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
    let what;
    if (d.rule === "main") {
      li.classList.add("journal__item--main");
      const where = d.position === 0 ? "fermé" : d.position === 100 ? "ouvert" : `${d.position} %`;
      what = `${d.cover_name} : à la main, ${where}`;
    } else if (d.action === "info") {
      li.classList.add("journal__item--info");
      what = "Tous les volets : note";
    } else {
      const act = ACTIONS[d.action] || d.action;
      const pos = d.action === "position" ? ` ${d.position} %` : "";
      const rule = RULES[d.rule] ? `${d.rule}, ${RULES[d.rule]}` : d.rule;
      what = `${d.cover_name} : ${act}${pos} (${rule})${d.applied ? " · fait par Fluzh" : " · conseil"}`;
    }
    li.append(el("span", "journal__time", time), el("span", "journal__what", what));
    li.append(el("span", "journal__reason", d.reason));
    return li;
  }

  async function load() {
    $("error").textContent = "";
    const q = new URLSearchParams({ date: $("day").value });
    if ($("cover").value) q.set("cover", $("cover").value);
    history.replaceState(null, "", `?${q}`);
    try {
      const res = await fetch(`/api/covers/decisions?${q}`, { cache: "no-store" });
      if (!res.ok) throw new Error(`erreur ${res.status}`);
      const data = await res.json();
      const parts = [];
      if (!data.enabled) parts.push(data.message);
      else {
        if (data.weather_updated) {
          const t = new Date(data.weather_updated).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
          parts.push(`Météo lue à ${t}`);
        } else parts.push("Météo pas encore lue");
        if (data.calendar_until) parts.push(`calendrier scolaire connu jusqu'au ${new Date(data.calendar_until).toLocaleDateString("fr-FR")}`);
        if (data.message) parts.push(data.message);
      }
      $("status").textContent = parts.join(" · ");
      const list = $("list");
      list.replaceChildren(...data.decisions.slice().reverse().map(line));
      if (!data.decisions.length) list.append(el("li", "journal__item", "Aucune décision ce jour-là."));
    } catch (err) {
      $("error").textContent = `Journal illisible : ${err.message}`;
    }
  }

  const shift = (days) => {
    const d = new Date(`${$("day").value}T12:00:00`);
    d.setDate(d.getDate() + days);
    $("day").value = iso(d);
    load();
  };
  $("prev").addEventListener("click", () => shift(-1));
  $("next").addEventListener("click", () => shift(1));
  $("day").addEventListener("change", load);
  $("cover").addEventListener("change", load);
  loadCovers().finally(load);
  setInterval(() => { if ($("day").value === iso(new Date())) load(); }, 60000);
})();
