"use strict";

(() => {
  const banner = document.querySelector("#connection-banner");
  const bar = document.querySelector("#install-bar");
  const installButton = document.querySelector("#install-app");
  const help = document.querySelector("#install-help");
  const appPath = location.pathname;
  const manager = appPath === "/manager";
  const appTitle = manager ? "Tuljai Manager" : "Tuljai Owner";
  let installPrompt;
  const connectionChanged = () => {
    banner.hidden = navigator.onLine;
  };
  connectionChanged();
  window.addEventListener("online", connectionChanged);
  window.addEventListener("offline", connectionChanged);

  if (!("serviceWorker" in navigator) || !window.isSecureContext || !["/owner", "/manager"].includes(appPath)) return;
  navigator.serviceWorker.register("/sw.js", {scope: appPath, updateViaCache:"none"}).then(async () => {
    bar.hidden = isInstalledApp();
    const previous = await navigator.serviceWorker.getRegistration("/");
    const siteRoot = new URL("/", location.href).href;
    if (previous?.scope === siteRoot) {
      const worker = previous.active ?? previous.waiting ?? previous.installing;
      if (worker?.scriptURL === new URL("/sw.js", location.href).href) await previous.unregister();
    }
  }).catch(() => {
    bar.hidden = true;
  });
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    installPrompt = event;
    bar.hidden = isInstalledApp();
  });
  window.addEventListener("appinstalled", () => {
    installPrompt = null;
    bar.hidden = true;
  });
  window.matchMedia("(display-mode: standalone)").addEventListener("change", () => {
    bar.hidden = isInstalledApp();
  });
  installButton.addEventListener("click", async () => {
    if (installPrompt) {
      const prompt = installPrompt;
      installPrompt = null;
      await prompt.prompt();
      const choice = await prompt.userChoice;
      if (choice.outcome === "accepted") bar.hidden = true;
      return;
    }
    const isAppleMobile = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    document.querySelector("#install-instructions").textContent = isAppleMobile
      ? `Open this page in Safari. Tap Share, then Add to Home Screen, then Add. Open ${appTitle} from its new icon.`
      : `Open your browser menu and tap Install app or Add to Home screen to install ${appTitle}.`;
    help.showModal();
  });
})();
