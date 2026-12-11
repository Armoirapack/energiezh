"use strict";
// Page « Réglages » (spec 008, REG-08) : construite à partir du catalogue donné par le Pi.
// Tout texte venant du Pi est inséré avec textContent, jamais comme du HTML (REG-10).
(() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  };
  let defs = [];
  let values = {};

  async function call(url, method, body) {
    const res = await fetch(url, {
      method,
      cache: "no-store",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!res.ok) {
      let detail = `erreur ${res.status}`;
      try { detail = (await res.json()).detail || detail; } catch { /* sans JSON */ }
      throw new Error(typeof detail === "string" ? detail : "valeur refusée");
    }
    return res.status === 204 ? null : res.json();
  }

  const status = (box, text, ok) => {
    box.textContent = text;
    box.className = `settings__status ${ok ? "is-ok" : "is-err"}`;
    if (ok) setTimeout(() => { if (box.textContent === text) box.textContent = ""; }, 2500);
  };

  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  function show(value) {
    if (value === null || value === undefined) return "défaut";
    if (value === true) return "oui";
    if (value === false) return "non";
    if (Array.isArray(value)) {
      if (!value.length) return "aucun";
      if (typeof value[0] === "object") return value.map(tariffText).join(" ; ");
      return value.join(", ");
    }
    return String(value);
  }

  // Tarif daté (spec 010, EUR-01) : « dès le 01/04/2026 : 0,25 €/kWh (offre) »
  function tariffText(t) {
    const day = new Date(`${t.start}T12:00:00`).toLocaleDateString("fr-FR");
    const price = Number(t.price).toLocaleString("fr-FR", { maximumFractionDigits: 4 });
    return `dès le ${day} : ${price} €/kWh${t.label ? ` (${t.label})` : ""}`;
  }

  // Liste de tarifs : une ligne par période, enregistrée d'un coup par le bouton.
  function tariffsInput(value) {
    const box = el("div", "tariffs");
    const table = el("table", "tariffs__table");
    const head = el("tr");
    for (const t of ["Début", "Prix TTC (€/kWh)", "Fournisseur, offre", ""]) head.append(el("th", null, t));
    const thead = el("thead");
    thead.append(head);
    const body = el("tbody");
    table.append(thead, body);
    const add = el("button", "btn btn--small", "Ajouter un tarif");
    add.type = "button";
    const saveBtn = el("button", "btn btn--small btn--primary", "Enregistrer les tarifs");
    saveBtn.type = "button";
    const actions = el("div", "tariffs__actions");
    actions.append(add, saveBtn);
    box.append(table, actions);

    function row(t) {
      const tr = el("tr");
      const start = el("input");
      start.type = "date";
      start.required = true;
      start.value = t.start || "";
      start.setAttribute("aria-label", "Date de début");
      const price = el("input");
      price.type = "number";
      price.inputMode = "decimal";
      price.min = "0.0001";
      price.max = "2";
      price.step = "0.0001";
      price.value = t.price ?? "";
      price.setAttribute("aria-label", "Prix du kWh TTC en euros");
      const label = el("input");
      label.type = "text";
      label.maxLength = 60;
      label.value = t.label || "";
      label.setAttribute("aria-label", "Fournisseur ou offre");
      const del = el("button", "btn btn--small", "Retirer");
      del.type = "button";
      del.addEventListener("click", () => tr.remove());
      for (const n of [start, price, label, del]) {
        const td = el("td");
        td.append(n);
        tr.append(td);
      }
      tr.read = () => ({ start: start.value, price: Number(price.value), label: label.value.trim() });
      return tr;
    }
    const write = (v) => body.replaceChildren(...(v || []).map(row));
    add.addEventListener("click", () => {
      const tr = row({ start: new Date().toLocaleDateString("sv-SE") });
      body.append(tr);
      tr.querySelector("input[type=number]").focus();
    });
    write(value);
    return { node: box, read: () => [...body.children].map((tr) => tr.read()), write, saveBtn };
  }

  // ---- réglages généraux ---------------------------------------------------------

  function input(def, value) {
    if (def.kind === "tariffs") return tariffsInput(value);
    if (def.kind === "bool") {
      const i = el("input");
      i.type = "checkbox";
      i.checked = Boolean(value);
      return { node: i, read: () => i.checked, write: (v) => { i.checked = Boolean(v); } };
    }
    if (def.kind === "choice") {
      const s = el("select");
      for (const [k, label] of def.options) {
        const o = el("option", null, label);
        o.value = k;
        o.disabled = def.disabled.includes(k);
        s.append(o);
      }
      s.value = value;
      return { node: s, read: () => s.value, write: (v) => { s.value = v; } };
    }
    if (def.kind === "days") {
      const box = el("span", "settings__days");
      const boxes = def.options.map(([k, label]) => {
        const l = el("label");
        const c = el("input");
        c.type = "checkbox";
        c.value = k;
        l.append(c, ` ${label}`);
        box.append(l);
        return c;
      });
      const write = (v) => { for (const c of boxes) c.checked = v.includes(c.value); };
      write(value);
      return { node: box, read: () => boxes.filter((c) => c.checked).map((c) => c.value), write };
    }
    const i = el("input");
    if (def.kind === "time") {
      i.type = "time";
      i.step = 300;
      if (def.min != null) i.min = `${String(Math.floor(def.min / 60)).padStart(2, "0")}:${String(def.min % 60).padStart(2, "0")}`;
      if (def.max != null) i.max = `${String(Math.floor(def.max / 60)).padStart(2, "0")}:${String(def.max % 60).padStart(2, "0")}`;
      i.value = value;
      return { node: i, read: () => i.value, write: (v) => { i.value = v; } };
    }
    i.type = "number";
    i.inputMode = def.kind === "int" ? "numeric" : "decimal";
    if (def.min != null) i.min = def.min;
    if (def.max != null) i.max = def.max;
    i.step = def.step ?? (def.kind === "int" ? 1 : 0.1);
    i.value = value;
    return { node: i, read: () => Number(i.value), write: (v) => { i.value = v; } };
  }

  function bounds(def) {
    if (def.kind === "int" || def.kind === "float") return `${def.min} à ${def.max} ${def.unit}`.trim();
    if (def.kind === "time" && def.min != null) {
      const hm = (m) => `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
      return `${hm(def.min)} à ${hm(def.max)}`;
    }
    return "";
  }

  function settingRow(def) {
    const li = el("li", "setting");
    const head = el("div", "setting__head");
    const label = el("label", "setting__label", def.label);
    const field = input(def, values[def.key]);
    field.node.id = `s-${def.key}`;
    label.htmlFor = field.node.id;
    head.append(label);
    const controls = el("div", "setting__controls");
    controls.append(field.node);
    if (def.unit && (def.kind === "int" || def.kind === "float")) controls.append(el("span", "setting__unit", def.unit));
    const reset = el("button", "btn btn--small", "Valeur par défaut");
    reset.type = "button";
    const state = el("span", "settings__status");
    controls.append(reset, state);
    const info = [def.help, bounds(def) && `Bornes : ${bounds(def)}.`, `Défaut : ${show(def.default)}.`]
      .filter(Boolean).join(" ");
    li.append(head, controls, el("p", "setting__help", info));

    const refresh = () => { reset.hidden = def.kind === "tariffs" || same(values[def.key], def.default); };
    async function save(value) {
      try {
        const out = await call("/api/settings", "PUT", { [def.key]: value });
        values = out.values;
        field.write(values[def.key]);
        status(state, "Enregistré", true);
        loadHistory();
      } catch (err) {
        field.write(values[def.key]);
        status(state, err.message, false);
      }
      refresh();
    }
    if (field.saveBtn) field.saveBtn.addEventListener("click", () => save(field.read()));
    else field.node.addEventListener("change", () => save(field.read()));
    reset.addEventListener("click", () => save(def.default));
    refresh();
    return li;
  }

  function renderGroups() {
    const root = $("groups");
    root.replaceChildren();
    const groups = [...new Set(defs.map((d) => d.group))];
    for (const g of groups) {
      const sec = el("section", "panel");
      const head = el("header", "panel__head");
      head.append(el("h2", null, g));
      const list = el("ul", "settings__list");
      for (const d of defs.filter((x) => x.group === g)) list.append(settingRow(d));
      sec.append(head, list);
      root.append(sec);
    }
  }

  // ---- volets ------------------------------------------------------------------------

  function coverRow(c) {
    const li = el("li", "setting cover-setting");
    const name = el("input", "cover-setting__name");
    name.value = c.name;
    name.maxLength = 40;
    name.setAttribute("aria-label", `Nom du volet ${c.name}`);
    const profile = el("select");
    for (const [k, label] of [["normal", "Normal"], ["chambre", "Chambre"]]) {
      const o = el("option", null, label);
      o.value = k;
      profile.append(o);
    }
    profile.value = c.profile;
    profile.setAttribute("aria-label", `Profil de ${c.name}`);
    const toggle = (text, checked) => {
      const l = el("label", "toggle");
      const i = el("input");
      i.type = "checkbox";
      i.checked = checked;
      l.append(i, ` ${text}`);
      return { l, i };
    };
    const prog = toggle("Programme", c.programme);
    const clim = toggle("Climat", c.climate);
    const auto = toggle("Automatique", c.auto);
    auto.l.title = "En mode actif, ce volet bouge seul ; la décision du moment s'applique dans la minute.";
    const mode = el("span", "pill pill--muted");
    const state = el("span", "settings__status");
    const paint = (cv) => {
      const manual = !cv.programme && !cv.climate;
      mode.textContent = manual ? "manuel complet" : cv.programme && cv.climate ? "programme et climat" : cv.programme ? "horaires seuls" : "protection seule";
      mode.className = `pill ${manual ? "pill--warn" : "pill--muted"}`;
    };
    paint(c);

    async function save(change) {
      try {
        const out = await call(`/api/covers/${encodeURIComponent(c.id)}/settings`, "PUT", change);
        Object.assign(c, out);
        status(state, "Enregistré", true);
        loadHistory();
      } catch (err) {
        status(state, err.message, false);
      }
      name.value = c.name;
      profile.value = c.profile;
      prog.i.checked = c.programme;
      clim.i.checked = c.climate;
      auto.i.checked = c.auto;
      paint(c);
    }
    name.addEventListener("change", () => save({ name: name.value }));
    profile.addEventListener("change", () => save({ profile: profile.value }));
    prog.i.addEventListener("change", () => save({ programme: prog.i.checked }));
    clim.i.addEventListener("change", () => save({ climate: clim.i.checked }));
    auto.i.addEventListener("change", () => save({ auto: auto.i.checked }));

    const controls = el("div", "setting__controls");
    controls.append(profile, prog.l, clim.l, auto.l, mode, state);
    const hint = el("p", "setting__help", "Automatique : en mode actif, ce volet bouge seul, et la décision du moment s'applique dans la minute.");
    li.append(name, controls, hint);
    return li;
  }

  async function loadCovers() {
    let covers;
    try {
      covers = await call("/api/covers", "GET");
    } catch {
      return; // volets non configurés
    }
    const list = $("covers-settings-list");
    list.replaceChildren(...covers.filter((c) => c.profile != null).map(coverRow));
    $("covers-settings").hidden = covers.length === 0;
  }

  // ---- historique ------------------------------------------------------------------

  async function loadHistory() {
    let rows;
    try {
      rows = await call("/api/settings/history", "GET");
    } catch {
      return;
    }
    const body = $("history");
    body.replaceChildren(...rows.map((h) => {
      const tr = el("tr");
      const when = new Date(h.ts).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
      for (const text of [when, h.label, show(h.old), show(h.new), h.email]) tr.append(el("td", null, text));
      return tr;
    }));
    if (rows.length === 0) {
      const tr = el("tr");
      const td = el("td", null, "Aucun changement pour l'instant.");
      td.colSpan = 5;
      tr.append(td);
      body.append(tr);
    }
  }

  (async () => {
    try {
      const out = await call("/api/settings", "GET");
      defs = out.defs;
      values = out.values;
    } catch (err) {
      $("load-error").textContent = `Réglages indisponibles : ${err.message}`;
      return;
    }
    renderGroups();
    await Promise.all([loadCovers(), loadHistory()]);
  })();
})();
