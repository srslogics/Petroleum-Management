"use strict";

let stopManagerDraft = null;
let saveBeforeShiftNavigation = null;

function updateShiftProgress(meter, step, total) {
  meter.max = total;
  meter.value = step;
  meter.previousElementSibling.textContent = `Step ${step} of ${total}`;
}

let saveManagerDraftBeforeLogout = null;
const managerMethods = {cash:'Cash',upi:'UPI',card:'Card'};
const fleetMethods = {hp_pay:"HP Pay", dt_plus:"DT Plus"};
const sharedPaymentMethods = ['upi', 'card'];
const shiftWindows = ["8 am to 2 pm", "2 pm to 8 pm", "8 pm to 8 am"];

function managerShiftLabel(slot) {
  return slot ? `Shift ${slot} · ${shiftWindows[slot - 1]}` : "";
}

function managerFuelName(fuel) {
  return fuel === "Petrol" ? "MS (Petrol)" : "HSD (Diesel)";
}

function managerFuelTag(fuel) {
  return `<span class="fuel-tag ${fuel.toLowerCase()}">${managerFuelName(fuel)}</span>`;
}

function nozzlesByMachine(nozzles) {
  const machines = new Map();
  const other = [];
  for (const nozzle of nozzles) {
    const legacy = Object.hasOwn(nozzle, "machine_id") ? null : /^M([1-9]\d*)(?=$|[\s_.-]|[A-Z])/i.exec(nozzle.code)?.[1];
    const name = nozzle.machine_name || (legacy ? "M" + legacy : "");
    if (!name) {
      other.push(nozzle);
      continue;
    }
    const key = /^M[1-9]\d*$/i.test(name) ? name.toUpperCase() : name;
    if (!machines.has(key)) machines.set(key, {name, legacy, rows: []});
    const group = machines.get(key);
    if (nozzle.machine_name) Object.assign(group, {name, legacy: null});
    group.rows.push(nozzle);
  }
  const groups = [...machines.values()];
  if (other.length) groups.push({name: "", rows: other});
  return groups;
}

function managerMachineSections(nozzles, render) {
  return nozzlesByMachine(nozzles).map(({name, legacy, rows}) =>
    `<section class="manager-machine" data-machine-nozzles>
      ${legacy ? `<h3>M${legacy} · Machine ${legacy}</h3>` : name ? `<h3 translate="no">${safe(name)}</h3>` : "<h3>Other nozzles</h3>"}
      ${rows.map(render).join("")}
    </section>`).join("");
}
const managerDenominations = [500,200,100,50,20,10,5,2,1];
const managerDraftKey = active => `tuljai-draft:${session.id}:${session.station_id}:${active.id}`;

function clearManagerDrafts(account) {
  const suffix = `:${account.id}:${account.station_id}:`;
  const prefixes = ["tuljai-draft", "tuljai-till-draft"].map(type => type + suffix);
  try {
    for (const key of Object.keys(sessionStorage)) {
      if (prefixes.some(prefix => key.startsWith(prefix))) sessionStorage.removeItem(key);
    }
  } catch {
    // Some browsers disable session storage.
  }
}

function managerPayload(form,active) {
  const values=fields(form),byFuel=prefix=>Object.fromEntries(fuelNames.map(fuel=>[fuel,values[prefix+fuel]]));
  return {closings:Object.fromEntries(active.nozzles.map(n=>[n.id,values['closing_'+n.id]])),deliveries:byFuel('delivery_'),physical:byFuel('physical_'),
    testing_fuel:byFuel('testing_'),
    collections:Object.fromEntries(Object.keys(managerMethods).map(key=>[key,values[key]])),
    fleet_payments:Object.fromEntries(Object.keys(fleetMethods).map(key=>[key,values[key]])),expenses:values.expenses,counted:values.counted,
    expense_note:values.expense_note,shift_note:values.shift_note,entries:collectEntries(form)};
}
function managerDraftData(form){return {values:fields(form),entries:collectEntries(form)};}
function sameDraftEntries(a, b) {
  return a.length === b.length && a.every((entry, i) =>
    Object.keys(entry).length === Object.keys(b[i]).length &&
    Object.keys(entry).every(key => entry[key] === b[i][key]));
}

// A detailed list and the totals it controls are saved together.
function mergeManagerDraft(base, local, remote) {
  const merged = {values: {...remote.values}, entries: {...remote.entries}};
  const remaining = new Set(Object.keys(base.values));
  const groups = [
    {names: ["upi", "card"], category: "payments"},
    {names: [], category: "credits"},
    {names: ["expenses"], category: "expenses"},
    {names: ["delivery_Petrol", "delivery_Diesel"], category: "deliveries"},
  ].filter(({category}) => [base, local, remote].some(data => data.entries[category]?.length));
  groups.forEach(({names}) => names.forEach(name => remaining.delete(name)));
  for (const name of remaining) groups.push({names: [name]});
  for (const {names, category} of groups) {
    const equal = (first, second) => names.every(name => first.values[name] === second.values[name])
      && (!category || sameDraftEntries(first.entries[category], second.entries[category]));
    if (equal(local, base)) continue;
    if (!equal(remote, base) && !equal(local, remote)) return null;
    for (const name of names) merged.values[name] = local.values[name];
    if (category) merged.entries[category] = local.entries[category];
  }
  return merged;
}

function restoreManagerDraft(form, data) {
  if (!data) return;
  const current = collectEntries(form);
  for (const [name, value] of Object.entries(data.values)) {
    if (form.elements[name] && form.elements[name].value !== value) form.elements[name].value = value;
  }
  for (const category of Object.keys(current)) {
    const list = form.querySelector(`[data-entry-list="${category}"]`);
    const rows = data.entries?.[category] || [];
    if (!list || sameDraftEntries(rows, current[category])) continue;
    form.resetEntryTotals(category);
    list.innerHTML = "";
    for (const row of rows) {
      list.insertAdjacentHTML("beforeend", entryRow(category, form.elements.cash ? undefined : sharedPaymentMethods));
      for (const input of list.lastElementChild.querySelectorAll("[data-field]")) input.value = row[input.dataset.field] || "";
    }
    if (rows.length) list.closest("details")?.setAttribute("open", "");
  }
  form.syncEntries();
}

function managerMeterRow(nozzle, rates) {
  const {id, code, fuel, opening} = nozzle;
  const pending = opening === null;
  return `<div class="nozzle-row" data-meter-row="${id}">
    <div><strong translate="no">${safe(code)}</strong> ${managerFuelTag(fuel)}
      <small>${pending ? "Enter the meter reading before selling fuel" : `Opening ${volume(opening)} · ${money(rates[fuel])} / L`}</small>
      ${pending ? "" : `<small id="sold-${id}">Sold —</small>`}</div>
    <div class="card-flow">
      ${pending ? `<input type="hidden" name="closing_${id}"><button type="button" class="secondary" data-opening-nozzle="${id}" aria-label="Add ${safe(code)} opening reading">Add opening reading</button>`
        : numberField(code + " closing reading (L)", "closing_" + id, {step:"0.001", min:decimal(opening, 1000), required:true})}
    </div>
  </div>`;
}

const activeOpeningsPath = active => "/shifts/" + active.id + "/opening-readings";

function managerVisibleNozzles(active) {
  return active.my_nozzle_ids === undefined ? active.nozzles
    : active.nozzles.filter(nozzle => active.my_nozzle_ids.includes(nozzle.id));
}

function showManagerNozzleSelection(form, active) {
  const selected = new Set(managerVisibleNozzles(active).map(nozzle => nozzle.id));
  for (const nozzle of active.nozzles) {
    const visible = selected.has(nozzle.id);
    form.querySelector(`[data-meter-row="${nozzle.id}"]`).hidden = !visible;
    // Keep the shared draft values while hiding other nozzles from this manager.
    const closing = form.elements["closing_" + nozzle.id];
    closing.type = visible && nozzle.opening !== null ? "number" : "hidden";
    closing.required = visible && nozzle.opening !== null;
  }
  for (const group of form.querySelectorAll("[data-machine-nozzles]")) {
    group.hidden = !group.querySelector("[data-meter-row]:not([hidden])");
  }
  form.querySelector("#manager-nozzles-empty").hidden = selected.size > 0;
  form.querySelector("#manager-nozzle-count").textContent = active.my_nozzle_ids === undefined
    ? "All nozzles shown" : selected.size + " selected";
}

function chooseManagerNozzles(form, active) {
  const current = new Set(managerVisibleNozzles(active).map(nozzle => nozzle.id));
  const dialog = moneyDialog("My nozzles", `<form id="manager-nozzle-picker" class="money-form">
    <p class="money-form-hint">Choose the nozzles you’re working on for this shift.</p>
    <div class="auto-import-choices">${managerMachineSections(active.nozzles, nozzle => `<label>
      <input type="checkbox" name="nozzle" value="${nozzle.id}" ${current.has(nozzle.id) ? "checked" : ""}>
      <span><span translate="no">${safe(nozzle.code)}</span> · ${managerFuelName(nozzle.fuel)}</span>
    </label>`)}</div>
    ${errorbox}<button class="primary">Save my nozzles</button>
  </form>`);
  bindForm("manager-nozzle-picker", async picker => {
    const nozzle_ids = new FormData(picker).getAll("nozzle").map(Number);
    const saved = await api("/shifts/" + active.id + "/my-nozzles", {nozzle_ids});
    if (!form.isConnected) return;
    active.my_nozzle_ids = saved.my_nozzle_ids;
    showManagerNozzleSelection(form, active);
    dialog.close();
  });
}

function showSavedOpenings(form, active, saved) {
  if (!form.isConnected) return;
  for (const nozzle of active.nozzles) {
    if (nozzle.opening !== null) continue;
    const latest = saved.nozzles.find(item => item.id === nozzle.id);
    if (latest?.opening == null) continue;
    const closingName = "closing_" + nozzle.id;
    const closing = form.elements[closingName].value;
    Object.assign(nozzle, latest);
    form.querySelector(`[data-meter-row="${nozzle.id}"]`).outerHTML = managerMeterRow(nozzle, active.rates);
    form.elements[closingName].value = closing;
  }
  showManagerNozzleSelection(form, active);
  updatePreview(form, active);
}

async function refreshManagerOpenings(form, active) {
  if (active.nozzles.some(nozzle => nozzle.opening === null)) {
    showSavedOpenings(form, active, await api(activeOpeningsPath(active)));
  }
}

function openActiveNozzle(form, active, nozzle) {
  const dialog = moneyDialog(nozzle.code + " opening reading", `<form id="active-opening-form" class="money-form">
    <p class="money-form-hint">Read the meter now and enter the number before you sell fuel from this nozzle.</p>
    ${numberField("Opening reading (L)", "reading", {required:true, step:"0.001", placeholder:"Enter meter reading"})}
    ${errorbox}<button class="primary">Save opening reading</button>
  </form>`);
  bindForm("active-opening-form", async editor => {
    const saved = await api(activeOpeningsPath(active), {readings:{[nozzle.id]:fields(editor).reading}});
    if (!form.isConnected) return;
    showSavedOpenings(form, active, saved);
    dialog.close();
    showBusinessNotice(nozzle.code + " opening reading saved.");
  });
}

function managerOpeningStockCard() {
  return `<section id="manager-opening-stock" class="card manager-opening-stock" aria-labelledby="manager-opening-stock-title">
    <div class="manager-stock-summary">
      <h2 id="manager-opening-stock-title">Daily opening stock</h2>
      <div id="manager-opening-stock-body"><p class="quiet">Loading opening stock…</p></div>
    </div>
    <div id="manager-opening-stock-action" class="manager-stock-action"></div>
  </section>`;
}

function bindManagerOpeningStock(day) {
  const body = document.getElementById("manager-opening-stock-body");
  const action = document.getElementById("manager-opening-stock-action");
  const path = "/daily-opening-stock";
  const load = () => api(day ? path + "?date=" + encodeURIComponent(day) : path);
  const display = stock => {
    if (!body.isConnected) return;
    const values = stock.amounts;
    body.innerHTML = `<p class="quiet manager-stock-date"><time datetime="${safe(stock.date)}">${businessDay(stock.date)}</time>
      ${values ? "" : '<span>Not entered yet</span>'}</p>
      ${values ? `<dl class="manager-stock-volumes">${fuelNames.map(fuel =>
        `<div><dt>${managerFuelName(fuel)}</dt><dd>${volume(values[fuel])}</dd></div>`).join("")}</dl>` : ""}`;
    action.innerHTML = stock.locked
      ? (values ? '<small>Opening stock is locked.</small>' : "")
      : `<button id="edit-manager-opening-stock" type="button" class="secondary">${values ? "Edit opening stock" : "Enter opening stock"}</button>
        ${values ? `<small>${3 - stock.version} edits left</small>` : ""}`;
    if (stock.locked) return;
    listen("edit-manager-opening-stock", async () => {
      const latest = await load();
      if (!body.isConnected) return;
      display(latest);
      if (latest.locked) return;
      const dialog = moneyDialog("Daily opening stock", `<form id="manager-opening-stock-form" class="money-form">
        <p class="quiet">${businessDay(latest.date)}</p>
        <p>Enter the litres in the tanks at the start of the day. This stock is shared by all shifts.</p>
        ${fuelNames.map(fuel => numberField(fuel === "Petrol" ? "Petrol opening stock (L)" : "Diesel opening stock (L)", fuel, {
          required: true, step: "0.001", value: latest.amounts ? decimal(latest.amounts[fuel], 1000) : undefined,
        })).join("")}
        ${errorbox}<button class="primary">Save daily opening stock</button>
      </form>`);
      bindForm("manager-opening-stock-form", async form => {
        const saved = await api(path, {...fields(form), date: latest.date, version: latest.version});
        if (!body.isConnected) return;
        dialog.close();
        display(saved);
        showBusinessNotice("Daily opening stock saved.");
      });
    });
  };
  load().then(display).catch(() => {
    if (!body.isConnected) return;
    body.innerHTML = "";
    action.innerHTML = '<button id="retry-manager-opening-stock" type="button" class="secondary">Reload opening stock</button>';
    listen("retry-manager-opening-stock", () => load().then(display));
  });
}

const testingFuelLabel = fuel => fuel === "Petrol" ? "Testing petrol (L)" : "Testing diesel (L)";

function managerTestingSummary(form) {
  return fuelNames.map(fuel => `<div><dt>${testingFuelLabel(fuel)}</dt><dd>${volume(inputAmount(form, "testing_" + fuel, 1000))}</dd></div>`).join("");
}

function personalPayments() {
  return `<section id="manager-panel-collections" class="card card-flow manager-panel" hidden>
    <h2>Payments received</h2>
    <div class="field-grid">
      ${numberField("Cash counted at the end (₹)", "counted", {required:true})}
      ${numberField("Till expenses (₹)", "expenses")}
      ${Object.entries({...managerMethods, ...fleetMethods}).filter(([key]) => key !== "cash")
        .map(([key,label]) => numberField(label + " collected (₹)",key)).join("")}
    </div>
    <div>
      <button type="button" class="secondary" data-add-entry="credits">Add credit sale</button>
      <div data-entry-list="credits"></div>
    </div>
    <button id="manager-count-cash" type="button" class="text-button">Count notes and coins</button>
    <details class="business-record manager-optional"><summary>Payment references (optional)</summary>
      <div class="record-body">${entrySection("payments","Payments","Add UPI or card payments here.")}</div>
    </details>
    <details class="business-record manager-optional"><summary>Expense details (optional)</summary>
      <div class="record-body"><label>Expense note (optional)<textarea name="expense_note" maxlength="250" rows="2"></textarea></label>
      ${entrySection("expenses","Till expense entries","Detailed entries replace the expense total.")}</div>
    </details>
    <details class="business-record manager-optional"><summary>Shift note (optional)</summary>
      <div class="record-body"><label>Shift note<textarea name="shift_note" maxlength="1000" rows="2"></textarea></label></div>
    </details>
  </section>
  <section id="manager-panel-review" class="card card-flow manager-panel" hidden>
    <h2>Review and submit</h2>
    <div id="personal-summary"></div>
    <button id="manager-review" class="primary" type="submit">Submit shift</button>
  </section>`;
}

function personalSummary(form, active) {
  const rows = active.nozzles.map(n => `<div><dt>${safe(n.code)}</dt>
    <dd>${volume(n.opening)} → ${volume(inputAmount(form,"closing_"+n.id,1000))}</dd></div>`).join("");
  const methods = {counted:"Cash counted at the end", expenses:"Till expenses", upi:"UPI", card:"Card", ...fleetMethods};
  return `<dl class="key-values">${rows}${managerTestingSummary(form)}
    ${collectEntries(form).credits.map(sale => `<div><dt><span>Credit</span> · <span translate="no">${safe(sale.party)}</span></dt>
      <dd>${money(Math.round(Number(sale.amount) * 100))}</dd></div>`).join("")}
    ${Object.entries(methods).map(([key,label]) => `<div><dt>${label}</dt><dd>${money(inputAmount(form,key,100))}</dd></div>`).join("")}
    </dl>${form.elements.shift_note.value ? `<p translate="no">${safe(form.elements.shift_note.value)}</p>` : ""}`;
}

function cancelShiftButton() {
  return '<button id="cancel-personal-shift" class="text-button discrepancy" type="button">Cancel shift</button>';
}

function bindCancelShift(active, draft) {
  listen("cancel-personal-shift", () => {
    const dialog = moneyDialog("Cancel shift", `
      <p class="money-dialog-intro">${managerShiftLabel(active.shift_slot)} · ${businessDay(active.business_date)}</p>
      <p>Only cancel an unused shift. The nozzles will be released and the owner will see your reason.</p>
      <form id="cancel-shift-form" class="money-form">
        <label>Reason for cancellation<textarea name="reason" rows="3" maxlength="500" required></textarea></label>
        <div id="cancel-draft-warning" hidden>
          <p class="discrepancy">The owner will see these draft entries. They will be excluded from sales and payments.</p>
          <div class="auto-import-choices"><label><input type="checkbox" name="mistake">
            <span>I entered these details by mistake. No fuel was sold and no payments were taken.</span>
          </label></div>
        </div>
        ${errorbox}
        <div class="manager-page-actions">
          <button type="button" class="secondary" id="keep-shift">Keep shift</button>
          <button type="submit" class="primary">Confirm cancellation</button>
        </div>
      </form>`);
    listen("keep-shift", () => dialog.close());
    let reviewedVersion;
    bindForm("cancel-shift-form", async form => {
      const reason = form.elements.reason.value.trim();
      if (!reason) throw Error("Enter a reason for cancelling the shift.");
      if (draft) {
        await draft.save();
        if (draft.isDirty() || draft.conflicted()) throw Error("Save your entries online before finishing.");
      }
      const key = managerDraftKey(active);
      if (!draft) {
        let local;
        try { local = sessionStorage.getItem(key); } catch {}
        if (local || readTillDraft(active)) throw Error("Resume the shift to check unsaved entries first.");
      }
      if (!form.isConnected || !dialog.open) return;
      const version = draft ? draft.version() : active.draft?.version ?? 0;
      const mistake = form.elements.mistake;
      const result = await api("/shifts/" + active.id + "/cancel", {
        reason, draft_version: version, check_draft: true,
        confirm_mistake: mistake.checked && reviewedVersion === version,
      });
      if (result.needs_confirmation) {
        reviewedVersion = version;
        form.querySelector("#cancel-draft-warning").hidden = false;
        mistake.checked = false;
        mistake.required = true;
        mistake.focus();
        return;
      }
      if (!result.cancelled) throw Error("Refresh the shift and try again.");
      draft?.finish();
      clearTillDraft(active);
      try { sessionStorage.removeItem(key + ":step"); } catch {}
      dialog.close();
      await showHome();
      showBusinessNotice("Shift cancelled. The nozzles are available again.");
    });
  });
}

async function showManagerEntry(active) {
  const personal = active.independent;
  if (personal) {
    const page = document.querySelector("main");
    active.tillState = await api(tillPath(active));
    if (page && !page.isConnected) return;
  }
  const perTill = active.per_till;
  const cashStep = perTill ? "till" : "expenses";
  const steps = personal ? ["meters","collections","review"] : ["meters", "testing", "collections", cashStep, "notes", "review"];
  const stepKey = managerDraftKey(active) + ":step";
  let current = 0;
  try {
    const savedStep = sessionStorage.getItem(stepKey);
    const resumeStep = ["stock", "deliveries"].includes(savedStep) ? cashStep : savedStep;
    current = Math.max(0, steps.indexOf(resumeStep));
    if (personal && ["notes","till","review"].includes(savedStep)) current = 1;
  } catch {}

  shell(`<div class="manager-entry-pages">
    ${heading((managerShiftLabel(active.shift_slot) || "Shift #" + active.id) + " · " + businessDay(active.business_date), "Shift entries")}
    <div class="opening-reading-actions">
      <button id="manager-choose-shift" type="button" class="secondary">Choose your shift</button>
      ${personal ? cancelShiftButton() : ""}
    </div>

    <form id="close-shift" class="manager-entry-form" novalidate>
      <div class="step-meter"><span id="manager-step-progress"></span><progress aria-labelledby="manager-step-progress"></progress></div>
    <section id="manager-panel-meters" class="card card-flow manager-panel"><header class="section-head"><div><h2>Closing readings</h2><p>Enter the meter reading for each nozzle when you finish selling fuel.</p></div>${active.independent ? "" : '<button id="manager-choose-nozzles" type="button" class="secondary">My nozzles</button>'}</header>
    <p id="manager-nozzle-count" class="quiet" role="status"></p><p id="manager-nozzles-empty" hidden>Choose My nozzles to show the meters you’re working on.</p><div class="nozzle-list">${managerMachineSections(active.nozzles, nozzle => managerMeterRow(nozzle, active.rates))}</div>

    ${personal ? "" : '</section><section id="manager-panel-testing" class="card card-flow manager-panel" hidden>'}
      <h2>Testing fuel</h2>
      <p>Enter the total litres used for testing during this shift. Leave blank if none.</p>
      <div class="fuel-grid">${fuelNames.map(fuel => numberField(testingFuelLabel(fuel), "testing_" + fuel, {
        step: "0.001", placeholder: "Leave blank if none",
      })).join("")}</div>
    </section>
    ${personal ? personalPayments() : `<section id="manager-panel-collections" class="card card-flow manager-panel" hidden><header class="section-head"><div><h2>${perTill ? "UPI, card, HP Pay and DT Plus" : "Payments received"}</h2><p>${perTill ? "Enter the totals for these payments." : "Enter the total for each way customers paid during this shift."}</p></div></header><div class="field-grid">${Object.entries({...managerMethods, ...fleetMethods}).filter(([key])=>!perTill||key !== 'cash').map(([key,label])=>numberField(label+' collected (₹)',key)).join('')}${perTill ? "" : numberField('Actual cash counted (₹)','counted',{required:true})}</div>${perTill ? "" : '<button id="manager-count-cash" type="button" class="secondary">Count notes and coins</button>'}
    <details class="manager-optional business-record"><summary><span>Payment references (optional)</span></summary><div class="record-body"><p class="quiet">You can enter the totals above or list the payments below. If you list payments, the app adds them up for you.</p>${entrySection('payments','Payments',perTill?'Add UPI or card payments here.':'Add cash, UPI or card payments here.')}</div></details></section>
    ${perTill ? `<section id="manager-panel-till" class="card card-flow manager-panel" hidden>
      <h2>Close your till</h2>
      <p>Enter any cash expenses, then count the cash in your till.</p>
      <p id="manager-till-status" class="quiet" role="status">Checking tills…</p>
      <button id="manager-my-till" type="button" class="primary">My till</button>
    </section>` : `<section id="manager-panel-expenses" class="card card-flow manager-panel" hidden>
      <h2>Till expenses</h2><p>Record only expenses paid from this shift’s cash.</p>
      ${numberField("Till expenses (₹)", "expenses")}<label>Expense note (optional)<textarea name="expense_note" maxlength="250" rows="2"></textarea></label>
      <details class="manager-optional business-record"><summary>Individual expenses (optional)</summary>
        <div class="record-body">${entrySection("expenses", "Expense entries", "Detailed entries replace the expense total.")}</div></details>
    </section>`}
    <section id="manager-panel-notes" class="card card-flow manager-panel" hidden>
      <h2>Shift note</h2><p>Leave this blank if there is nothing to tell the owner.</p>
      <label>Shift note (optional)<textarea name="shift_note" maxlength="1000" rows="3" placeholder="Tell the owner about anything that needs attention"></textarea></label>
    </section>
    <section id="manager-panel-review" class="card card-flow manager-panel" hidden>
      <h2>Review and finish</h2><p>Check your entries before finishing the shift.</p>
      <details class="manager-optional business-record"><summary>Station totals</summary><div class="record-body">
<dl class="key-values"><div><dt>Sales from the meters</dt><dd id="metered">—</dd></div>${fuelNames.map(fuel => `<div><dt>${managerFuelName(fuel)} sold</dt><dd id="manager-litres-${fuel}">—</dd></div>`).join('')}<div><dt>Total payments received</dt><dd id="collections-total">—</dd></div><div><dt>Payments minus sales</dt><dd id="collections-diff">—</dd></div></dl><p class="form-help">The owner records fuel given on credit and checks any difference.</p><dl class="key-values"><div><dt>Cash from customers</dt><dd id="cash">—</dd></div><div><dt>Till expenses</dt><dd id="expenses">—</dd></div><div><dt>Cash counted at the end</dt><dd id="counted">—</dd></div></dl></div></details>
      <button id="manager-review" class="primary" type="submit">${perTill ? "Review my work" : "Review entries"}</button>
    </section>`}
    ${errorbox}
    <div class="manager-page-actions">
      <button id="manager-step-next" type="button" class="primary">Save and next</button>
      <button id="manager-step-back" type="button" class="secondary">Back</button>
    </div>
    ${perTill && !personal ? "" : managerCashCounter()}
    <p id="manager-save-status" class="quiet" role="status" aria-live="polite">Loading your saved entries…</p>
    <button id="manager-next-after-submission" type="button" class="primary" hidden>Choose your shift</button>
    <button id="manager-load-draft" type="button" class="secondary" hidden>Load saved entries</button>
    <details id="manager-entry-tools" class="business-record">
      <summary>More actions</summary><div class="record-body card-flow">
        <div class="workspace-actions">
          <button id="manager-import-figures" type="button" class="text-button">Load readings or payments</button>
          <button id="manager-read-document" type="button" class="text-button">Read a receipt or delivery slip</button>
          <button id="manager-save-now" type="button" class="text-button">Save now</button>
          <button id="manager-refresh-shift" type="button" class="text-button">Refresh shift</button>
        </div>
        <details id="manager-stock-tools" class="manager-optional business-record">
          <summary>Stock and delivery details (optional)</summary>
          <div class="record-body card-flow">
            <h3>Fuel left in the tanks</h3>
            <div class="fuel-grid">${fuelNames.map(fuel => numberField(fuel + ' left in tank (litres)', 'physical_' + fuel, {
              step: '0.001', placeholder: 'Optional',
            })).join('')}</div>
            <h3>Fuel deliveries</h3>
            <p class="quiet">Enter each delivery once for the station.</p>
            <div class="fuel-grid">${fuelNames.map(fuel => numberField(fuel + ' received (litres)', 'delivery_' + fuel, {
              step: '0.001', placeholder: 'Leave blank if none',
            })).join('')}</div>
            <details class="manager-optional business-record">
              <summary>Add supplier or delivery slip details (optional)</summary>
              <div class="record-body card-flow">
                <p class="quiet">If you add delivery details here, the app adds the litres for you.</p>
                <button class="secondary" type="button" data-add-entry="deliveries">Add tanker delivery</button>
                <div data-entry-list="deliveries"></div>
              </div>
            </details>
          </div>
        </details>
      </div>
    </details>
    </form>
    </div>`);
  const form=document.querySelector('#close-shift');

  showManagerNozzleSelection(form, active);
  if (!active.independent) listen("manager-choose-nozzles", () => chooseManagerNozzles(form, active));
  form.addEventListener("click", event => {
    const button = event.target.closest("[data-opening-nozzle]");
    if (button) openActiveNozzle(form, active, active.nozzles.find(nozzle => nozzle.id === Number(button.dataset.openingNozzle)));
  });
  bindManagerEntries(form,active,{paymentMethods: perTill ? sharedPaymentMethods : undefined});
  const panels = [...form.querySelectorAll(".manager-panel")];
  const progress = document.getElementById("manager-step-progress");
  const next = document.getElementById("manager-step-next");
  const back = document.getElementById("manager-step-back");
  const select = (id, focus = true) => {
    const index = steps.indexOf(id);
    if (index < 0) return;
    current = index;
    for (const panel of panels) panel.hidden = panel.id !== "manager-panel-" + id;
    form.dataset.step = id;
    updateShiftProgress(progress.nextElementSibling, index + 1, steps.length);
    next.hidden = current === steps.length - 1;
    back.hidden = current === 0;
    try { sessionStorage.setItem(stepKey, id); } catch {}
    if (focus) {
      document.getElementById("manager-entry-tools").open = false;
      form.querySelector(".manager-panel:not([hidden]) h2").focus({preventScroll:true});
      form.scrollIntoView({block:"start"});
    }
  };
  for (const panel of panels) panel.querySelector("h2").tabIndex = -1;
  form.showStep = select;
  form.showStockTools = () => {
    document.getElementById("manager-entry-tools").open = true;
    document.getElementById("manager-stock-tools").open = true;
  };
  select(steps[current], false);
  let handlingInvalid = false;
  form.addEventListener("invalid", event => {
    if (handlingInvalid) { event.preventDefault(); return; }
    handlingInvalid = true;
    setTimeout(() => handlingInvalid = false, 0);
    const panel = event.target.closest(".manager-panel");
    const cash = event.target.closest("#manager-cash-dialog");
    if (cash && !cash.open) cash.showModal();
    if (panel) select(panel.id.replace("manager-panel-", ""), false);
    for (let details = event.target.closest("details"); details; details = details.parentElement.closest("details")) {
      details.open = true;
    }
  }, true);
  if (personal) {
    const till = active.tillState.mine;
    const local = readTillDraft(active);
    const previous = local?.version === till.version ? local : null;
    const values = previous?.values || {counted:till.counted == null ? "" : String(till.counted/100),
      expenses:till.expenses ? String(till.expenses/100) : "", expense_note:till.expense_note || ""};
    const expenses = previous?.entries.expenses || till.entries.expenses.map(row => ({...row,amount:String(row.amount/100)}));
    restoreManagerDraft(form, {values,entries:{expenses}});
  }
  const draft = bindShiftDraft(form, active);
  if (personal) bindCancelShift(active, draft);
  // Carry a saved count from the old till screen into the first unified draft.
  if (personal && active.draft?.data?.values?.counted === undefined &&
      (form.elements.counted.value || form.elements.expenses.value || form.elements.expense_note.value)) {
    form.dispatchEvent(new Event("input", {bubbles:true}));
  }
  let reviewedVersion;
  if (personal) {
    form.addEventListener("input", () => {
      if (form.dataset.step === "review") select("collections");
    });
  }
  const stepFormError = form.querySelector(":scope > .form-error");
  listen(back.id, () => {
    stepFormError.textContent = "";
    select(steps[current - 1]);
  });
  listen(next.id, async () => {
    if (next.disabled) return;
    const panel = form.querySelector(".manager-panel:not([hidden])");
    for (const input of panel.querySelectorAll("input:not([type=hidden]), select, textarea")) {
      if ((personal || input.value) && !input.reportValidity()) return;
    }
    if (personal && current === 0) {
      for (const fuel of fuelNames) {
        const movement = active.nozzles.filter(n => n.fuel === fuel)
          .reduce((sum, n) => sum + inputAmount(form, "closing_" + n.id, 1000) - n.opening, 0);
        const field = form.elements["testing_" + fuel];
        if (inputAmount(form, field.name, 1000) > movement) {
          field.focus();
          stepFormError.textContent = "Testing fuel cannot exceed the meter litres.";
          return;
        }
      }
    }
    next.disabled = true;
    const from = current;
    try {
      if (personal && from === 1) {
        if (!form.reportValidity()) return;
        if (!await draft.refresh()) {
          stepFormError.textContent = "Save your entries online before finishing.";
          return;
        }
        if (!form.isConnected || current !== from || !form.reportValidity()) return;
        document.getElementById("personal-summary").innerHTML = personalSummary(form, active);
        reviewedVersion = draft.version();
      } else await draft.save();
      if (form.isConnected && current === from) {
        stepFormError.textContent = "";
        select(steps[current + 1]);
      }
    } finally { next.disabled = false; }
  });
  if (perTill && !personal) {
    listen("manager-my-till", () => openManagerTill(active, form));
    refreshManagerTills(active, form).catch(() => {
      if (form.isConnected) document.getElementById("manager-till-status").textContent = "Open My till to check till status.";
    });
  } else bindManagerCash(form);
  listen("manager-import-figures",()=>openShiftImports(active,form,draft));
  listen("manager-read-document",async()=>{automationData=await api("/automation");openDocumentReader({active,form,draft});});
  bindForm("close-shift", async () => {
    if (form.dataset.step !== "review") return;
    if (personal) {
      if (draft.isDirty() || draft.conflicted() || reviewedVersion !== draft.version()) {
        select("collections");
        throw Error("Check your entries before finishing the shift.");
      }
      await api("/shifts/" + active.id + "/finish-work", {action:"finish", personal:true,
        draft_version:reviewedVersion, till_version:active.tillState.mine.version});
      draft.finish();
      if (active.history_entry) return openManagerPastShifts(active.business_date, "Shift sent to the owner for review.");
      await showHome();
      showBusinessNotice("Shift sent to the owner for review.");
      return;
    }
    return perTill ? reviewManagerWork(form, active, draft) : showManagerReview(form, active, draft);
  });
}
function bindShiftDraft(form, active) {
  const saved = active.draft || {version: 0, data: null};
  const path = "/shifts/" + active.id + "/draft";
  const status = document.getElementById("manager-save-status");
  const loadButton = document.getElementById("manager-load-draft");
  const key = managerDraftKey(active);
  const empty = managerDraftData(form);
  const normalized = data => {
    const values = {...data?.values};
    // Move testing fuel from older drafts into the two fuel totals.
    for (const fuel of fuelNames) {
      const key = "testing_" + fuel;
      let litres = 0;
      for (const nozzle of active.nozzles.filter(nozzle => nozzle.fuel === fuel)) {
        const legacy = "testing_" + nozzle.id;
        const amount = Number(values[legacy]);
        if (Number.isFinite(amount) && amount >= 0) litres += Math.round(amount * 1000);
        delete values[legacy];
      }
      if (!(key in values) && litres) values[key] = String(decimal(litres, 1000));
    }
    return {values: {...empty.values, ...values}, entries: {...empty.entries, ...data?.entries}};
  };
  let version = saved.version;
  let base = normalized(saved.data);
  let dirty = false, stopped = false, conflict = false, canMirror = true;
  let timer, inFlight;
  let checking = false, closed = false;
  let closureMessage;
  let local;
  try { local = JSON.parse(sessionStorage.getItem(key)); } catch {}
  const message = text => {
    if (stopped) return;
    status.textContent = text;
    status.classList.toggle("needs-save", conflict || (dirty && text !== "Saving…"));
  };
  const mirror = () => {
    try {
      if (dirty) sessionStorage.setItem(key, JSON.stringify({version, base, data: managerDraftData(form), dirty, conflict}));
      else sessionStorage.removeItem(key);
    } catch { canMirror = false; }
  };

  const markConflict = () => {
    conflict = true;
    loadButton.hidden = false;
    mirror();
    message("Someone else changed these entries. Note your numbers before loading the saved entries.");
  };
  const mergeLatest = latest => {
    if (stopped) return false;
    const remote = normalized(latest.data);
    const merged = dirty ? mergeManagerDraft(base, managerDraftData(form), remote) : remote;
    if (!merged) {
      markConflict();
      return false;
    }
    base = remote;
    version = latest.version;
    restoreManagerDraft(form, merged);
    if (active.independent && form.dataset.step === "review") form.showStep("collections");
    mirror();
    return true;
  };

  if (local?.dirty) {
    dirty = true;
    conflict = local.conflict || local.version !== version;
    if (local.base && !local.conflict && active.per_till && local.version !== version) {
      const merged = mergeManagerDraft(normalized(local.base), normalized(local.data), base);
      if (merged) {
        local.data = merged;
        conflict = false;
      }
    }
  }
  restoreManagerDraft(form, local?.dirty ? normalized(local.data) : base);

  const save = async () => {
    clearTimeout(timer);
    if (closed) return;
    if (inFlight) {
      await inFlight;
      if (dirty && !stopped && !conflict) return save();
      return;
    }
    if (!dirty || stopped || conflict) return;
    let failed = false;
    inFlight = (async () => {
      message("Saving…");
      try {
        for (let attempt = 0; attempt < 3 && !stopped; attempt++) {
          const data = managerDraftData(form);
          try {
            const result = await api(path, {version, data});
            version = result.version;
            base = data;
            dirty = JSON.stringify(managerDraftData(form)) !== JSON.stringify(data);
            if (!stopped) mirror();
            message(dirty ? "Unsaved changes" : "Saved " + timestamp(result.saved_at));
            return;
          } catch (error) {
            if (error.status !== 409) throw error;
            if (!active.per_till) {
              markConflict();
              return;
            }
            if (!mergeLatest(await api(path))) return;
          }
        }
        throw Error("Shift entries are being updated.");
      } catch (error) {
        failed = true;
        if (error.status === 409) {
          message("This shift may have been submitted. Use Refresh shift to check.");
        } else {
          message(canMirror ? "Saved only on this screen. Keep it open and tap Save now when your internet is back." : "Not saved. Keep this page open and retry.");
        }
      }
    })();
    try { await inFlight; } finally { inFlight = null; }
    if (dirty && !failed && !conflict && !stopped) timer = setTimeout(save, 1500);
  };

  const refresh = async () => {
    await save();
    if (stopped || conflict) return false;
    try {
      const latest = await api(path);
      if (stopped) return false;
      if (latest.version > version) {
        if (!mergeLatest(latest)) return false;
        await save();
      }
      if (!dirty) message("Saved entries are up to date.");
      return !dirty;
    } catch (error) {
      if (error.status !== 409) throw error;
      await checkSubmission();
      return false;
    }
  };

  const chooseNext = async () => {
    const current = await api("/shift?mode=personal");
    if (!stopped && form.isConnected && current.active?.id !== active.id) {
      showManager(current);
      showBusinessNotice(closureMessage);
    }
  };
  const checkSubmission = async () => {
    if (checking || stopped || !form.isConnected) return false;
    checking = true;
    try {
      if (!closed) {
        const shift = await api("/shifts/" + active.id + "/status");
        closed = shift.submitted || shift.finished || shift.cancelled;
        closureMessage = shift.cancelled ? "This shift was cancelled."
          : shift.submitted ? "The previous shift has already been submitted."
          : "Your work is finished. You can choose your next shift.";
      }
      if (!closed || stopped || !form.isConnected) return false;
      if (dirty || conflict || readTillDraft(active)) {
        message("Check any unsaved figures before choosing the next shift.");
        document.getElementById("manager-next-after-submission").hidden = false;
      } else if (!document.querySelector("dialog[open]")) {
        await chooseNext();
      }
      return true;
    } finally {
      checking = false;
    }
  };
  const checkVisibleShift = () => {
    if (document.visibilityState === "visible" && !document.querySelector("dialog[open]")) {
      checkSubmission().catch(() => {});
    }
  };
  const statusTimer = setInterval(checkVisibleShift, 15000);
  document.addEventListener("visibilitychange", checkVisibleShift);
  window.addEventListener("focus", checkVisibleShift);

  const edited = () => {
    dirty = true;
    mirror();
    if (conflict) return;
    message("Unsaved changes");
    clearTimeout(timer);
    timer = setTimeout(save, 500);
  };
  form.addEventListener("input", edited);
  form.addEventListener("change", edited);
  listen("manager-save-now", save);
  saveBeforeShiftNavigation = async () => {
    await save();
    if (dirty || conflict) {
      status.scrollIntoView({block:"center"});
      return false;
    }
    return form.isConnected;
  };
  listen("manager-choose-shift", async () => {
    if (await saveBeforeShiftNavigation()) await showHome();
  });
  listen("manager-next-after-submission", chooseNext);
  listen("manager-refresh-shift", async () => {
    if (await checkSubmission()) return;
    if (!await refresh() || !form.isConnected) return;
    await refreshManagerOpenings(form, active);
    if (active.per_till && !active.independent) await refreshManagerTills(active, form);
  });
  listen("manager-load-draft", () => {
    moneyDialog("Load saved entries?", '<p class="money-dialog-intro">Check or write down your unsaved figures first. Loading the saved entries replaces the edits on this page.</p><button id="manager-confirm-load" type="button" class="primary">Load saved entries</button>');
    listen("manager-confirm-load", async () => {
      const latest = await api(path);
      stopManagerDraft();
      try { sessionStorage.removeItem(key); } catch {}
      active.draft = latest;
      await showManagerEntry(active);
    });
  });
  const unload = event => { if (dirty) { mirror(); event.preventDefault(); event.returnValue = ""; } };
  window.addEventListener("beforeunload", unload);
  window.addEventListener("online", save);
  saveManagerDraftBeforeLogout = async () => { await save(); return !dirty && !readTillDraft(active); };
  stopManagerDraft = () => {
    if (stopped) return;
    mirror();
    stopped = true;
    saveBeforeShiftNavigation = null;
    saveManagerDraftBeforeLogout = null;
    clearTimeout(timer);
    clearInterval(statusTimer);
    document.removeEventListener("visibilitychange", checkVisibleShift);
    window.removeEventListener("focus", checkVisibleShift);
    window.removeEventListener("beforeunload", unload);
    window.removeEventListener("online", save);
  };
  message(dirty ? "Restored unsaved entries from this tab" : saved.data ? "Saved entries loaded · " + timestamp(saved.saved_at) : "Nothing entered yet");
  if (conflict) markConflict();
  else if (dirty) timer = setTimeout(save, 500);
  return {save, refresh, version: () => version, isDirty: () => dirty, conflicted: () => conflict,
    finish: () => { dirty = false; clearTillDraft(active); stopManagerDraft(); }};
}

function managerCashCounter() {
  return `<dialog id="manager-cash-dialog" aria-labelledby="manager-cash-title"><header class="money-dialog-header"><h2 id="manager-cash-title">Count cash</h2><button id="manager-cash-close" class="text-button" type="button" aria-label="Close cash counter">✕</button></header><div class="money-dialog-body"><p class="money-form-hint">Enter how many notes or coins you have of each value. The app adds them up.</p><div class="manager-cash-grid">${managerDenominations.map(value=>`<label>₹${value} × quantity<input name="cash_count_${value}" type="number" inputmode="numeric" step="1" min="0" max="1000000" placeholder="0"></label>`).join('')}</div>${numberField('Other cash (₹)','cash_count_other')}<div class="outgoing-net" id="manager-cash-total">₹0.00</div><button id="manager-cash-apply" type="button" class="primary">Use counted total</button><p class="form-error" role="alert" id="manager-cash-error"></p></div></dialog>`;
}

function bindManagerCash(form){
  const dialog=document.querySelector('#manager-cash-dialog');
  const total=()=>managerDenominations.reduce((sum,value)=>sum+Math.round(Number(form.elements['cash_count_'+value].value||0))*value*100,0)+Math.round(Number(form.elements.cash_count_other.value||0)*100);
  const update=()=>document.querySelector('#manager-cash-total').textContent=money(total());
  listen('manager-count-cash',()=>{update();dialog.showModal();dialog.querySelector('input').focus();});listen('manager-cash-close',()=>dialog.close());
  dialog.addEventListener('input',update);
  listen('manager-cash-apply',()=>{for(const input of dialog.querySelectorAll('input'))if(!input.checkValidity()){input.reportValidity();return;}form.elements.counted.value=(total()/100).toFixed(2);dialog.close();form.elements.counted.dispatchEvent(new Event('input',{bubbles:true}));});
}
async function reviewManagerWork(form, active, draft) {
  await refreshManagerOpenings(form, active);
  const till = (await refreshManagerTills(active, form))?.mine;
  if (!form.isConnected) return;
  if (!till?.closed_at || readTillDraft(active)) {
    form.showStep("till");
    throw Error("Open My till and close your till before finishing.");
  }
  if (!await draft.refresh() || !form.isConnected) {
    if (form.isConnected) throw Error("Save your entries online before finishing.");
    return;
  }
  const nozzles = managerVisibleNozzles(active);
  if (nozzles.some(nozzle => nozzle.opening === null)) {
    form.showStep("meters");
    throw Error("Add the opening readings for your nozzles.");
  }
  if (!form.reportValidity()) return;
  const rows = nozzles.map(nozzle => `<tr><th scope="row">${safe(nozzle.code)}</th><td>${volume(nozzle.opening)}</td>
    <td>${volume(inputAmount(form, "closing_" + nozzle.id, 1000, true))}</td></tr>`).join("");
  const dialog = moneyDialog("Review my work", `
    <p class="money-dialog-intro">Check your meter readings and cash count, then tap Finish my work.</p>
    ${rows ? `<div class="table-scroll"><table class="manager-review-table"><thead><tr><th>Nozzle</th><th>Opening</th><th>Closing</th></tr></thead><tbody>${rows}</tbody></table></div>` : ""}
    <dl class="money-entry-details">${managerTestingSummary(form)}<div><dt>Cash counted at the end</dt><dd>${money(till.counted)}</dd></div></dl>
    <form id="manager-finish-work" class="money-form">${errorbox}<button class="primary">Finish my work</button></form>`, true);
  bindForm("manager-finish-work", async () => {
    await draft.save();
    if (draft.isDirty() || draft.conflicted()) throw Error("Save your entries online before finishing.");
    const result = await api("/shifts/" + active.id + "/finish-work", {action: "finish", personal: true, draft_version: draft.version()});
    dialog.close();
    draft.finish();
    await showHome();
    if (result.closed) showBusinessNotice("Your shift is closed. Choose your next shift.");
  });
}

async function showManagerReview(form,active,draft){
  await refreshManagerOpenings(form, active);
  if (!form.isConnected) return;
  const pending = active.nozzles.filter(nozzle => nozzle.opening === null);
  if (pending.length) {
    const visible = new Set(managerVisibleNozzles(active).map(nozzle => nozzle.id));
    const yours = pending.filter(nozzle => visible.has(nozzle.id));
    throw Error(yours.length ? "Add your opening readings before submitting: " + yours.map(nozzle => nozzle.code).join(", ") + "."
      : "Other nozzles still need opening readings before the station shift can be submitted.");
  }
  if (!form.reportValidity()) return;
  const payload=managerPayload(form,active);
  const otherIncomplete = active.nozzles.some(nozzle => {
    const input = form.elements["closing_" + nozzle.id];
    const value = Number(input.value);
    return input.type === "hidden" && (!input.value.trim() || !Number.isFinite(value) ||
      value > 1000000000 || Math.round(value * 1000) < nozzle.opening);
  });
  if (otherIncomplete) throw Error("Other nozzles still need valid closing readings before the station shift can be submitted.");
  const amounts=Object.fromEntries(Object.entries({...payload.collections, ...payload.fleet_payments}).map(([key,value])=>[key,Math.round(Number(value||0)*100)]));
  const expenses = Math.round(Number(payload.expenses || 0) * 100);
  const counted = Math.round(Number(payload.counted) * 100);
  const reviewRows=managerVisibleNozzles(active).map(n=>`<tr><th scope="row">${safe(n.code)}</th><td>${volume(n.opening)}</td><td>${volume(Math.round(Number(payload.closings[n.id])*1000))}</td></tr>`).join('');
  const entries=Object.fromEntries(Object.entries(payload.entries).map(([category,rows])=>[category,rows.map(r=>({...r,...(category==='deliveries'?{quantity:Math.round(Number(r.quantity)*1000)}:{amount:Math.round(Number(r.amount)*100)})}))]));
  moneyDialog('Review shift entries',`<p class="money-dialog-intro">Shift #${active.id} · ${safe(businessDay(active.business_date))}. Check these numbers. If something is wrong, tap Back to entries.</p><div class="table-scroll"><table class="manager-review-table"><thead><tr><th>Nozzle</th><th>Opening</th><th>Closing</th></tr></thead><tbody>${reviewRows}</tbody></table></div><dl class="money-entry-details">${managerTestingSummary(form)}${Object.entries({...managerMethods, ...fleetMethods}).map(([key,label])=>`<div><dt>${label} collected</dt><dd>${money(amounts[key])}</dd></div>`).join('')}<div><dt>Till expenses</dt><dd>${money(expenses)}</dd></div><div><dt>Counted cash</dt><dd>${money(counted)}</dd></div>${fuelNames.map(f=>`<div><dt>${f} delivered</dt><dd>${volume(Math.round(Number(payload.deliveries[f]||0)*1000))}</dd></div><div><dt>${f} physical stock</dt><dd>${payload.physical[f]===''?'Not entered':volume(Math.round(Number(payload.physical[f])*1000))}</dd></div>`).join('')}</dl>${payload.expense_note?`<h3>Expense note</h3><p>${safe(payload.expense_note)}</p>`:''}${recordedEntries(entries,payload.shift_note)}<form id="manager-final-submit" class="money-form"><p class="money-form-hint">Tap Submit shift closing when the numbers are right. This sends the shift to the owner and closes it.</p>${errorbox}<button class="primary">Submit shift closing</button><button id="manager-edit-entries" type="button" class="secondary">Back to entries</button></form>`,true);
  listen('manager-edit-entries', () => { document.querySelector('#money-dialog').close(); form.showStep('notes'); });
  bindForm('manager-final-submit',async()=>{
    if(draft.conflicted())throw Error('This draft changed elsewhere. Go back and load the saved draft before submitting.');
    await draft.save();
    if (draft.conflicted()) throw Error("This draft changed elsewhere. Go back and load the saved draft before submitting.");
    if (draft.isDirty()) throw Error("Go back and save your entries online before submitting.");
    lastSubmission=await api('/shifts/'+active.id+'/submit',{...payload,draft_version:draft.version()});draft.finish();await showHome();
  });
}
