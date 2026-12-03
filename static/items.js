"use strict";

const itemDateLabels = {expires_on: "Expiry date", maintenance_due_on: "Maintenance due"};
const itemAlertInterval = 60_000;
let itemAlerts;
let itemAlertError = "";
let itemAlertChecked = 0;
let itemAlertRequest = 0;

function openStationItems() {
  return loadOwnerView("/items", showStationItems);
}

function itemStatusText(kind, status) {
  if (status === "today") return kind === "expires_on" ? "Expires today" : "Due today";
  if (status === "overdue") return kind === "expires_on" ? "Expired" : "Overdue";
  return "Due soon";
}

function itemStatusLabel(kind, status) {
  return `<span class="item-date-status" data-status="${status}">${itemStatusText(kind, status)}</span>`;
}

function showStationItems(data) {
  shell(`<div class="money-heading">
    ${heading("", "Station items", `Track expiry dates and plan maintenance. Both apps show reminders ${data.reminder_days} days in advance.`)}
    <div class="money-heading-actions"><button id="add-station-item" class="primary" type="button">+ Add item</button></div>
  </div>
  ${data.items.length ? `<ul class="station-item-list" aria-label="Tracked items">
    ${data.items.map(item => `<li class="card station-item">
      <div class="station-item-heading"><h2>${safe(item.name)}</h2>
        <button id="edit-item-${item.id}" class="secondary" type="button" aria-label="Edit ${safe(item.name)}">Edit</button></div>
      <dl class="station-item-dates">${Object.entries(itemDateLabels).map(([kind, label]) => {
        const date = item[kind];
        const status = date < data.today ? "overdue" : date === data.today ? "today" : "upcoming";
        return `<div><dt>${label}</dt><dd>
          ${date ? `<time datetime="${safe(date)}">${businessDay(date, "medium")}</time>` : '<span class="quiet">No date set</span>'}
          ${date && date <= data.remind_through ? itemStatusLabel(kind, status) : ""}
        </dd></div>`;
      }).join("")}</dl></li>`).join("")}</ul>`
    : `<div class="card card-flow"><h2>No items added yet</h2><p class="quiet">Add equipment or another item with a date to track.</p></div>`}`, "items");
  listen("add-station-item", () => openStationItemForm(data));
  for (const item of data.items) listen("edit-item-" + item.id, () => openStationItemForm(data, item));
}

function openStationItemForm(data, item) {
  moneyDialog(item ? "Edit item" : "Add item", `<form id="station-item-form" class="money-form">
    <label>Item name<input name="name" required maxlength="120" value="${safe(item?.name)}" placeholder="Example: Fire extinguisher"></label>
    <p class="quiet">Enter either date or both.</p>
    ${Object.entries(itemDateLabels).map(([kind, label]) => `<label>${label}<input name="${kind}" type="date" value="${safe(item?.[kind])}"></label>`).join("")}
    ${errorbox}
    <button class="primary">Save item</button>
    ${item ? '<button id="archive-station-item" class="text-button" type="button">Archive item</button>' : ""}
  </form>`);
  bindForm("station-item-form", async form => {
    const body = fields(form);
    if (item) body.version = item.version;
    const result = await api(item ? "/items/" + item.id : "/items", body);
    finishStationItemChange(form, data, result, item ? "Item updated." : "Item added.");
  });
  if (item) listen("archive-station-item", () => confirmStationItemArchive(data, item));
}

function confirmStationItemArchive(data, item) {
  moneyDialog("Archive item", `<form id="archive-item-form" class="money-form">
    <p>Archive <strong>${safe(item.name)}</strong> and stop its reminders in both apps?</p>
    ${errorbox}
    <button class="primary">Confirm archive</button>
    <button id="cancel-item-archive" class="secondary" type="button">Back to item</button>
  </form>`);
  listen("cancel-item-archive", () => openStationItemForm(data, item));
  bindForm("archive-item-form", async form => {
    const result = await api("/items/" + item.id + "/archive", {version: item.version});
    finishStationItemChange(form, data, result, "Item archived.");
  });
}

function finishStationItemChange(form, data, result, message) {
  if (form.isConnected) {
    const id = result.item?.id ?? result.archived_id;
    const items = data.items.filter(item => item.id !== id);
    if (result.item) items.push(result.item);
    items.sort((a, b) => a.name.localeCompare(b.name) || a.id - b.id);
    showStationItems({...data, items});
    showBusinessNotice(message);
    document.getElementById(result.item ? "edit-item-" + id : "add-station-item")?.focus({preventScroll: true});
  }
  void refreshItemAlerts();
}

function resetItemAlerts() {
  itemAlertRequest++;
  itemAlerts = undefined;
  itemAlertError = "";
  itemAlertChecked = 0;
}

function renderItemAlerts() {
  const button = document.getElementById("station-notifications");
  if (!button) return;
  const count = itemAlerts?.length ?? 0;
  const badge = document.getElementById("item-alert-count");
  badge.hidden = count === 0;
  badge.textContent = count > 99 ? "99+" : String(count);
  button.setAttribute("aria-label", count ? `Notifications (${count} ${count === 1 ? "reminder" : "reminders"})` : "Notifications");
  const status = document.getElementById("item-alert-message");
  const list = document.getElementById("item-alert-list");
  if (!status || !list || !status.closest("dialog").open) return;
  status.textContent = itemAlertError || (!itemAlerts ? "Checking reminders…" : count ? "" : "Nothing is due right now.");
  list.innerHTML = (itemAlerts || []).map(alert => `<li>
    <div><strong translate="no">${safe(alert.name)}</strong><small><span>${itemDateLabels[alert.kind]}</span> <time datetime="${safe(alert.due_on)}">${businessDay(alert.due_on, "medium")}</time></small></div>
    ${itemStatusLabel(alert.kind, alert.status)}
  </li>`).join("");
}

async function refreshItemAlerts() {
  if (!document.getElementById("station-notifications")) return;
  const request = ++itemAlertRequest;
  itemAlertChecked = Date.now();
  try {
    const data = await api("/notifications");
    if (request !== itemAlertRequest) return;
    itemAlerts = data.alerts;
    itemAlertError = "";
  } catch {
    if (request !== itemAlertRequest) return;
    itemAlertError = "Could not check reminders. Reopen Notifications to try again.";
  }
  renderItemAlerts();
}

function bindItemNotifications() {
  renderItemAlerts();
  if (Date.now() - itemAlertChecked >= itemAlertInterval) void refreshItemAlerts();
  listen("station-notifications", () => {
    const dialog = moneyDialog("Notifications", `<div class="item-notifications">
      ${role === "manager" ? '<p class="quiet">Check what needs maintenance or is due to expire.</p>' : ""}<p id="item-alert-message" class="quiet" role="status"></p>
      <ul id="item-alert-list" aria-label="Station item reminders"></ul>
      ${role === "owner" ? '<button id="manage-notified-items" class="secondary" type="button">Manage station items</button>' : ""}
    </div>`);
    if (role === "owner") listen("manage-notified-items", async () => {
      dialog.close();
      await openStationItems();
    });
    itemAlertError = "";
    renderItemAlerts();
    void refreshItemAlerts();
  });
}

function checkVisibleItemAlerts() {
  if (!document.hidden && Date.now() - itemAlertChecked >= itemAlertInterval) void refreshItemAlerts();
}

window.setInterval(checkVisibleItemAlerts, itemAlertInterval);
document.addEventListener("visibilitychange", checkVisibleItemAlerts);
window.addEventListener("online", refreshItemAlerts);
