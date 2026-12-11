"use strict";
// Volets Velux (spec 007, VLX-06) : état en direct (reçu par app.js) et commandes.
(() => {
  const box = document.getElementById("covers");
  const list = document.getElementById("covers-list");
  const msg = document.getElementById("covers-msg");
  const closeAll = document.getElementById("covers-close-all");
  const rows = new Map(); // id -> { li, state, range, label, status, busy, dragging }

  const describe = (c) => {
    if (!c.available) return "Injoignable";
    if (c.motion !== "arret") {
      const goal = c.target == null ? "" : ` (vers ${c.target === 0 ? "fermé" : `${c.target} %`})`;
      return `En mouvement…${goal}`;
    }
    if (c.position == null) return "Position inconnue";
    if (c.position === 0) return "Fermé";
    if (c.position === 100) return "Ouvert";
    return `Ouvert à ${c.position} %`;
  };

  const say = (text) => { msg.textContent = text; };

  // Mode conseil (spec 009, CSL-13) : prochaine action prévue et dernière décision.
  const VERBS = { ouvrir: "ouverture", fermer: "fermeture" };
  const DONE = { ouvrir: "Ouvert", fermer: "Fermé", position: "Réglé" }; // mode actif (spec 012)
  const clock = (iso) => {
    const d = new Date(iso);
    const time = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
    const today = new Date();
    const tomorrow = new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1);
    if (d.toDateString() === today.toDateString()) return `à ${time}`;
    if (d.toDateString() === tomorrow.toDateString()) return `demain à ${time}`;
    return `le ${d.toLocaleDateString("fr-FR")} à ${time}`;
  };
  const adviceText = (c) => {
    const parts = [];
    const done = c.done;
    if (done) {
      const what = DONE[done.action] || done.action;
      parts.push(`${what} par Fluzh ${clock(done.at)} (${done.reason})`);
    }
    const a = c.advice;
    if (a && a.action !== "rien") {
      const what = a.action === "position" ? `position ${a.position} %` : a.action;
      parts.push(`${c.active ? "Décision" : "Conseil"} : ${what} (${a.rule} : ${a.reason})`);
    }
    const p = c.planned;
    if (p) parts.push(`Prévu : ${VERBS[p.action] || p.action} ${clock(p.at)} (${p.reason})`);
    return parts.join(" · ");
  };

  const modeText = (c) => {
    if (c.profile == null) return "";
    const parts = [];
    if (c.active) parts.push("auto");
    if (c.profile === "chambre") parts.push("chambre");
    if (!c.programme && !c.climate) parts.push("manuel complet");
    else if (!c.programme) parts.push("protection seule");
    else if (!c.climate) parts.push("horaires seuls");
    return parts.length ? `· ${parts.join(" · ")}` : "";
  };

  async function send(url, method, body) {
    const res = await fetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      let detail = `erreur ${res.status}`;
      try { detail = (await res.json()).detail || detail; } catch { /* réponse sans JSON */ }
      throw new Error(detail);
    }
  }

  async function command(row, position) {
    row.busy = true;
    update(row);
    say("");
    try {
      await send(`/api/covers/${encodeURIComponent(row.state.id)}`, "PUT", { position });
    } catch (err) {
      say(`« ${row.state.name} » : ${err.message}`);
    } finally {
      row.busy = false;
      update(row);
    }
  }

  function button(text, onClick) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "btn";
    b.textContent = text;
    b.addEventListener("click", onClick);
    return b;
  }

  function createRow(state) {
    const li = document.createElement("li");
    li.className = "cover";
    const label = document.createElement("span");
    label.className = "cover__name";
    const mode = document.createElement("span");
    mode.className = "cover__mode";
    const status = document.createElement("span");
    status.className = "cover__status";
    const head = document.createElement("div");
    head.className = "cover__head";
    const title = document.createElement("span");
    title.append(label, mode);
    head.append(title, status);
    const advice = document.createElement("p");
    advice.className = "cover__advice";

    const range = document.createElement("input");
    range.type = "range";
    range.min = "0";
    range.max = "100";
    range.step = "10";
    range.className = "cover__range";
    const row = { li, state, range, label, mode, status, advice, busy: false, dragging: false };
    range.setAttribute("aria-label", `Position de ${state.name} (0 = fermé, 100 = ouvert)`);
    range.addEventListener("input", () => {
      row.dragging = true;
      status.textContent = `→ ${range.value === "0" ? "Fermé" : `${range.value} %`}`;
    });
    // La commande ne part qu'au relâchement du réglage (VLX-06).
    range.addEventListener("change", () => {
      row.dragging = false;
      command(row, Number(range.value));
    });

    const close = button("Fermer", () => command(row, 0));
    const open = button("Ouvrir", () => command(row, 100));
    const controls = document.createElement("div");
    controls.className = "cover__controls";
    controls.append(close, range, open);
    row.buttons = [close, open];
    li.append(head, controls, advice);
    return row;
  }

  function update(row) {
    const c = row.state;
    row.label.textContent = c.name;
    row.mode.textContent = modeText(c); // réglages du volet (spec 008, REG-09)
    row.advice.textContent = adviceText(c);
    row.li.classList.toggle("cover--off", !c.available);
    const disabled = row.busy || !c.available;
    for (const b of row.buttons) b.disabled = disabled;
    row.range.disabled = disabled;
    if (!row.dragging) {
      row.status.textContent = row.busy ? "Commande envoyée…" : describe(c);
      const shown = c.target ?? c.position;
      if (shown != null) row.range.value = String(Math.round(shown / 10) * 10);
    }
  }

  window.renderCovers = (covers) => {
    if (!covers) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const seen = new Set();
    for (const c of covers) {
      seen.add(c.id);
      let row = rows.get(c.id);
      if (!row) {
        row = createRow(c);
        rows.set(c.id, row);
      }
      row.state = c;
      list.append(row.li); // garde l'ordre donné par le Pi
      update(row);
    }
    for (const [id, row] of rows) {
      if (!seen.has(id)) {
        row.li.remove();
        rows.delete(id);
      }
    }
    if (covers.length === 0) say("En attente du hub Velux…");
    else if (msg.textContent === "En attente du hub Velux…") say("");
  };

  closeAll.addEventListener("click", async () => {
    closeAll.disabled = true;
    say("Fermeture de tous les volets…");
    try {
      await send("/api/covers/close-all", "POST");
      say("");
    } catch (err) {
      say(err.message);
    } finally {
      closeAll.disabled = false;
    }
  });
})();
