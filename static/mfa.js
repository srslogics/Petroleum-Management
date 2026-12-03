"use strict";

function openAccountSecurity() {
  return role === "owner" ? loadOwnerView("/mfa", showAccountSecurity) : api("/mfa").then(showAccountSecurity);
}

function showAccountSecurity(state) {
  shell(`${heading("", "Account security", "Use an app like Google Authenticator to get a code when you sign in.")}
    <section class="card card-flow security-card">
      <header class="section-head">
        <div><h2>Two-step verification</h2><p>Enter your password to set up or turn off sign-in codes.</p></div>
        ${moneyBadge(state.enabled ? "On" : "Off", state.enabled ? "positive" : "neutral")}
      </header>
      ${state.configured
        ? `<form id="mfa-settings" class="business-form"><label>Current password<input name="password" type="password" autocomplete="current-password" required maxlength="200"></label>
            ${state.enabled ? '<label>Authenticator or recovery code<input name="code" autocomplete="one-time-code" required maxlength="40"></label>' : ""}
            ${errorbox}<button class="primary">${state.enabled ? "Turn off verification" : "Set up authenticator"}</button></form>`
        : `<div class="inline-warning">${icon("warning")}<div><strong>Authenticator setup is unavailable</strong><p>Ask the owner to help set this up.</p></div></div>`}
    </section>`, "security");

  if (!state.configured) return;
  bindForm("mfa-settings", async form => {
    if (state.enabled) {
      await api("/mfa/disable", fields(form));
      session = null;
      showLogin("Verification turned off. Sign in again.");
      return;
    }
    const setup = await api("/mfa/setup", fields(form));
    showAuthenticatorSetup(setup);
  });
}

function authenticatorQrImage(modules) {
  const size = modules.length;
  const path = modules.flatMap((row, y) => Array.from(row, (module, x) => module === "1" ? `M${x} ${y}h1v1h-1z` : "")).join("");
  return `<svg class="authenticator-qr" width="228" height="228" viewBox="0 0 ${size} ${size}"
    role="img" aria-label="Authenticator setup QR code" shape-rendering="crispEdges">
    <rect width="${size}" height="${size}" fill="#fff"/><path d="${path}" fill="#000"/>
  </svg>`;
}

function showAuthenticatorSetup({setup_key: key, qr_modules: modules}) {
  shell(`${heading("", "Set up authenticator")}
    <section class="card card-flow security-card">
      <header class="section-head"><div><h2>Scan the QR code</h2><p>Open Google Authenticator on your phone, tap + and choose <strong>Scan a QR code</strong>. Keep this code private.</p></div></header>
      ${authenticatorQrImage(modules)}
      <details class="business-record authenticator-manual">
        <summary>Use a setup key</summary>
        <div class="record-body">
          <p class="quiet">On the same phone, tap Copy key. In Google Authenticator, tap +, then Enter a setup key. Paste it and name the account Tuljai Petroleum. Choose Time based if asked.</p>
          <div class="setup-key">
            <label>Setup key<input id="mfa-key" readonly value="${safe(key)}" autocomplete="off" spellcheck="false"></label>
            <button id="mfa-copy-key" class="secondary" type="button">Copy key</button>
          </div>
        </div>
      </details>
      <form id="mfa-enable" class="business-form record-actions"><h3>Enter the 6-digit code you see in the app</h3>
        <label>Six-digit code<input name="code" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6" required></label>
        ${errorbox}<button class="primary">Turn on verification</button>
      </form>
    </section>`, "security");
  listen("mfa-copy-key", async event => {
    const input = document.querySelector("#mfa-key");
    try {
      await navigator.clipboard.writeText(input.value);
      event.target.textContent = "Copied";
    } catch {
      input.select();
    }
  });
  bindForm("mfa-enable", async form => {
    const result = await api("/mfa/enable", fields(form));
    showRecoveryCodes(result.recovery_codes);
  });
}

function showRecoveryCodes(codes) {
  session = null;
  mountAuth(`<main class="auth-form-panel">
    <header class="auth-heading"><p class="eyebrow">Account security</p><h1>Save your recovery codes</h1>
    <p>Keep these somewhere private. If you lose access to Google Authenticator, use one of these codes to sign in. Each code works once.</p></header>
    <div class="auth-form">
      <label>Recovery codes<textarea class="auth-recovery-codes" rows="8" readonly spellcheck="false">${safe(codes.join("\n"))}</textarea></label>
      <p>Wait for your authenticator to show a new code before signing in again.</p>
      <button id="mfa-sign-in" class="primary auth-primary" type="button">I saved my codes. Sign in ${icon("arrow")}</button>
    </div>
  </main>`);
  listen("mfa-sign-in", () => showLogin());
  root.querySelector("h1").setAttribute("tabindex", "-1");
  root.querySelector("h1").focus();
}
