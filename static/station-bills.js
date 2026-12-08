"use strict";

const billMaxBytes = 4 * 1024 * 1024;

function readBill(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(Error("Could not read this bill. Choose the file again."));
    reader.readAsDataURL(file);
  });
}

function billRow(bill) {
  const file = "/api/" + role + "/bills/" + bill.id + "/file";
  return `<li class="station-bill">
    <div><strong class="station-bill-name" translate="no">${safe(bill.filename)}</strong>
      <small class="quiet">${role === "owner" ? `<span translate="no">${safe(bill.manager)}</span> · ` : ""}
        <time datetime="${safe(bill.uploaded_at)}">${timestamp(bill.uploaded_at)}</time></small>
    </div>
    <a class="station-bill-open" href="${file}" target="_blank" rel="noopener">View bill</a>
  </li>`;
}

async function openStationBills() {
  const manager = role === "manager";
  shell(`<div class="station-bills-page card-flow">
    ${heading("", "Bills")}
    ${manager ? `<form id="send-station-bill" class="card card-flow business-form">
      <h2>Send a bill to the owner</h2>
      <label>Choose a bill<input type="file" name="bill" aria-describedby="station-bill-hint"
        accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp" required></label>
      <p id="station-bill-hint" class="quiet">Choose a PDF or a photo, up to 4 MB.</p>
      ${errorbox}
      <button class="primary">Send bill</button>
    </form>` : ""}
    <section class="card card-flow" aria-labelledby="station-bills-heading">
      <div class="section-head"><h2 id="station-bills-heading">${manager ? "Bills you sent" : "Bills from managers"}</h2>
        <button id="refresh-station-bills" type="button" class="secondary">Refresh</button></div>
      <p id="station-bills-status" class="quiet" role="status">Loading bills…</p>
      <ul id="station-bills-list" class="station-bills-list"></ul>
      <button id="older-station-bills" type="button" class="secondary" hidden>Show older bills</button>
    </section>
  </div>`, "bills");

  const list = document.getElementById("station-bills-list");
  const status = document.getElementById("station-bills-status");
  const older = document.getElementById("older-station-bills");
  const refresh = document.getElementById("refresh-station-bills");
  let loading = false, before;
  const load = async (append = false) => {
    if (loading) return;
    loading = true;
    older.disabled = refresh.disabled = true;
    try {
      const result = await api(append ? "/bills?before=" + before : "/bills");
      if (!list.isConnected) return;
      if (!append) list.replaceChildren();
      list.insertAdjacentHTML("beforeend", result.bills.map(billRow).join(""));
      status.textContent = list.children.length ? "" : (manager ? "You haven’t sent any bills yet." : "No bills from managers yet.");
      before = result.before;
      older.hidden = !before;
    } finally {
      loading = false;
      older.disabled = refresh.disabled = false;
    }
  };
  listen(refresh.id, () => load());
  listen(older.id, () => load(true));

  if (manager) bindForm("send-station-bill", async form => {
    const file = form.elements.bill.files[0];
    if (!file || !file.size) throw Error("Choose a bill to upload.");
    if (file.size > billMaxBytes) throw Error("Choose a bill that is 4 MB or smaller.");
    const result = await api("/bills", {filename: file.name, file: await readBill(file)});
    if (!form.isConnected) return;
    form.reset();
    showBusinessNotice(result.already_sent ? "You already sent this bill." : "Bill sent to the owner.");
    const existing = [...list.children].some(row => row.querySelector("a").pathname.endsWith("/" + result.bill.id + "/file"));
    if (!existing && !result.already_sent) {
      list.insertAdjacentHTML("afterbegin", billRow(result.bill));
      status.textContent = "";
    }
  });
  try {
    await load();
  } catch (error) {
    if (list.isConnected) {
      status.textContent = "Could not load bills. Tap Refresh to try again.";
      throw error;
    }
  }
}
