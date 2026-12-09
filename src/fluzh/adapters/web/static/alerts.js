// Alertes sur cet appareil : notifications web (spec 006, WPN-01 à WPN-03).
// Désactivées par défaut : chacun les active lui-même, appareil par appareil (WPN-11).
(async () => {
  const box = document.getElementById("alerts");
  const state = document.getElementById("alerts-state");
  const text = document.getElementById("alerts-text");
  const btn = document.getElementById("alerts-btn");
  if (!box) return;

  let me;
  try {
    const res = await fetch("/api/me", { cache: "no-store" });
    if (!res.ok) return;
    me = await res.json();
  } catch {
    return;
  }
  if (!me.alerts) return; // notifications non configurées sur le Pi

  const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
  const standalone =
    window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  const show = (pill, message, label, primary) => {
    state.textContent = pill;
    text.textContent = message;
    btn.hidden = !label;
    btn.disabled = false;
    if (label) {
      btn.textContent = label;
      btn.className = primary ? "btn btn--primary" : "btn";
    }
    box.hidden = false;
  };

  if (!supported) {
    if (ios && !standalone) {
      show(
        "désactivées",
        "Pour recevoir les alertes sur l'iPhone, ajoutez d'abord Fluzh à l'écran d'accueil " +
          "(bouton Partager, puis « Sur l'écran d'accueil »), puis ouvrez Fluzh depuis son icône.",
        null,
      );
    }
    return; // navigateur sans notifications web : on n'affiche rien d'autre
  }

  const b64ToBytes = (b64) => {
    const pad = "=".repeat((4 - (b64.length % 4)) % 4);
    const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, (c) => c.charCodeAt(0));
  };

  let reg;
  try {
    reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    await navigator.serviceWorker.ready;
  } catch {
    show("indisponibles", "Ce navigateur refuse les notifications de Fluzh.", null);
    return;
  }

  const render = async () => {
    const sub = await reg.pushManager.getSubscription();
    if (Notification.permission === "denied") {
      show(
        "bloquées",
        "Les notifications de Fluzh sont bloquées dans les réglages du téléphone " +
          "(Réglages → Notifications → Fluzh).",
        null,
      );
    } else if (sub) {
      show("activées", "Cet appareil reçoit les alertes de Fluzh.", "Désactiver les alertes", false);
    } else {
      show(
        "désactivées",
        "Recevez sur cet appareil les alertes de Fluzh : surplus solaire, compteur ou onduleur muet, sauvegarde en retard.",
        "Activer les alertes",
        true,
      );
    }
  };

  const enable = async () => {
    // WPN-02 : la demande d'autorisation ne part que d'un toucher sur le bouton.
    const permission = await Notification.requestPermission();
    if (permission !== "granted") return;
    const keyRes = await fetch("/api/push/key", { cache: "no-store" });
    if (!keyRes.ok) throw new Error("clé indisponible");
    const { public_key } = await keyRes.json();
    const sub = await reg.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: b64ToBytes(public_key),
    });
    const res = await fetch("/api/push/subscriptions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(sub.toJSON()),
    });
    if (!res.ok) {
      await sub.unsubscribe();
      throw new Error(`enregistrement refusé (${res.status})`);
    }
  };

  const disable = async () => {
    const sub = await reg.pushManager.getSubscription();
    if (!sub) return;
    await fetch("/api/push/subscriptions", {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ endpoint: sub.endpoint }),
    });
    await sub.unsubscribe();
  };

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      if (await reg.pushManager.getSubscription()) await disable();
      else await enable();
    } catch (err) {
      text.textContent = `Impossible de changer les alertes : ${err.message}`;
      btn.disabled = false;
      return;
    }
    await render();
  });

  await render();
})();
