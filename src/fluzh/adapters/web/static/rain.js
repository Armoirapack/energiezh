"use strict";
// Pluie dans l'heure (spec 011, PLU-06) : phrase, frise de 12 cases de 5 minutes, source.
// Tout texte venant du Pi est inséré avec textContent, jamais comme du HTML.
(() => {
  const $ = (id) => document.getElementById(id);
  const LEVELS = { sec: "dry", "pluie faible": "light", "pluie modérée": "moderate", "pluie forte": "heavy" };
  const TIME = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });

  function render(r) {
    const box = $("rain");
    if (!r.enabled) { box.hidden = true; return; }
    box.hidden = false;
    $("rain-summary").textContent = r.summary ?? "";
    $("rain-source").textContent = r.radar
      ? `Source : Météo-France, prévision de ${TIME.format(new Date(r.run))}`
      : r.source ? `Source : ${r.source}` : "";
    $("rain-msg").textContent = r.message ?? "";
    const strip = $("rain-strip");
    strip.setAttribute("aria-label", "Pluie par tranches de 5 minutes");
    strip.replaceChildren(...r.steps.map((s) => {
      const li = document.createElement("li");
      li.className = `rain__step rain__step--${LEVELS[s.level] ?? "dry"}`;
      const label = `${TIME.format(new Date(s.start))} : ${s.level}${s.level === "sec" ? "" : ` (${s.mm_h.toLocaleString("fr-FR")} mm/h)`}`;
      li.title = label;
      li.setAttribute("aria-label", label);
      return li;
    }));
  }

  async function load() {
    try {
      const res = await fetch("/api/rain/nowcast", { cache: "no-store" });
      if (res.ok) render(await res.json());
    } catch { /* hors ligne : on garde l'affichage précédent */ }
  }

  load();
  setInterval(load, 60_000);
})();
