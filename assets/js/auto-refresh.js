"use strict";

const revision = document.querySelector(
  'meta[name="sap-data-revision"]'
)?.content || "";

const scrollKey = "sap:auto-scroll:" + location.pathname + location.search;
let checking = false;
let reloading = false;

function showNotice(text) {
  let notice = document.getElementById("auto-sync-notice");
  if (!notice) {
    notice = document.createElement("p");
    notice.id = "auto-sync-notice";
    notice.className = "context";
    notice.setAttribute("role", "status");
    document.querySelector(".intro")?.after(notice);
  }
  notice.textContent = text;
  notice.hidden = !text;
}

async function checkForUpdates() {
  if (checking || reloading || document.hidden) return;
  checking = true;

  try {
    const response = await fetch("/__data_status", {
      cache: "no-store"
    });
    if (!response.ok) throw new Error("Sync unavailable");

    const data = await response.json();
    if (data.service !== "sap-auto-sync-v1") {
      throw new Error("Wrong server");
    }

    showNotice(data.error || "");

    if (data.ready && data.revision && data.revision !== revision) {
      if (document.activeElement?.matches(
        "input, textarea, select, [contenteditable=true]"
      )) return;

      try {
        sessionStorage.setItem(scrollKey, String(window.scrollY));
      } catch {}

      reloading = true;
      location.reload();
    }
  } catch {
    showNotice(
      "No se pudo comprobar la sincronización. " +
      "Se volverá a intentar automáticamente."
    );
  } finally {
    checking = false;
  }
}

try {
  const saved = sessionStorage.getItem(scrollKey);
  sessionStorage.removeItem(scrollKey);

  if (saved !== null && Number.isFinite(Number(saved))) {
    const target = Number(saved);
    let timer;

    const observer = new MutationObserver(() => {
      if (
        document.documentElement.scrollHeight - window.innerHeight >= target
      ) {
        window.scrollTo(0, target);
        observer.disconnect();
        clearTimeout(timer);
      }
    });

    observer.observe(document.body, {
      childList: true,
      subtree: true
    });

    timer = setTimeout(() => {
      observer.disconnect();
      window.scrollTo(0, target);
    }, 3000);
  }
} catch {}

checkForUpdates();
setInterval(checkForUpdates, 60000);
document.addEventListener("visibilitychange", checkForUpdates);
window.addEventListener("focus", checkForUpdates);
