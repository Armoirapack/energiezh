// Personne connectée et lien de déconnexion (spec 005, FAM-05).
// Sans contrôle d'accès (développement), /api/me renvoie email: null et rien n'est affiché.
(async () => {
  const box = document.getElementById("session");
  if (!box) return;
  try {
    const res = await fetch("/api/me", { cache: "no-store" });
    if (!res.ok) return;
    const me = await res.json();
    if (!me.email) return;
    const who = document.createElement("span");
    who.className = "session__who";
    who.textContent = me.email;
    box.append(who);
    if (me.logout_url) {
      const out = document.createElement("a");
      out.href = me.logout_url;
      out.textContent = "Se déconnecter";
      box.append(out);
    }
    box.hidden = false;
  } catch {
    // Pas d'affichage de session : la page reste utilisable.
  }
})();
