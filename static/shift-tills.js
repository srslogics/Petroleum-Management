"use strict";

const tillPath = active => "/shifts/" + active.id + "/tills";
const tillMoneyFields = [
  ["opening_cash", "Opening cash"], ["cash", "Cash collected"], ["expenses", "Till expenses"],
  ["expected", "Expected cash"], ["counted", "Closing cash count"], ["cash_difference", "Difference"],
];

const tillDraftKey = active => `tuljai-till-draft:${session.id}:${session.station_id}:${active.id}`;

function readTillDraft(active) {
  if (!active.per_till) return null;
  try { return JSON.parse(sessionStorage.getItem(tillDraftKey(active))); } catch { return null; }
}

function clearTillDraft(active) {
  if (!active.per_till) return;
  try { sessionStorage.removeItem(tillDraftKey(active)); } catch {}
}

function showManagerTillStatus(active, form) {
  if (!form.isConnected) return;
  const status = document.getElementById("manager-till-status");
  const info = active.tillState;
  if (info) {
    const mine = info.mine ? (info.mine.closed_at ? "Your till is closed." : "Your till is open.") : "Open your till when you start handling cash.";
    status.textContent = readTillDraft(active) ? mine + " This tab has unsaved till entries." : mine;
    updatePreview(form, active);
  }
}

async function refreshManagerTills(active, form) {
  const info = await api(tillPath(active));
  active.tillState = info;
  showManagerTillStatus(active, form);
  return info;
}

async function openManagerTill(active, sharedForm, {expense, openingCash} = {}) {
  const info = await refreshManagerTills(active, sharedForm);
  if (expense) {
    if (!info.mine || info.mine.closed_at) throw Error("Open My till before adding a till expense.");
    const draft = readTillDraft(active);
    const expenses = draft?.version === info.mine.version ? draft.entries.expenses : info.mine.entries.expenses;
    if (expenses.length >= 100) throw Error("Your till already has 100 expense entries.");
    const reference = expense.reference.trim().toLowerCase();
    if (reference && expenses.some(entry => entry.reference.trim().toLowerCase() === reference)) {
      throw Error("This expense reference is already in your till.");
    }
  }
  if (sharedForm.isConnected) showManagerTill(active, sharedForm, info.mine, {expense, openingCash});
}

function showManagerTill(active, sharedForm, till, {expense, openingCash}) {
  const title = till ? "My till" : "Open your till";
  const closed = Boolean(till?.closed_at);
  const local = readTillDraft(active);
  const sameVersion = Boolean(till && local && local.version === till.version);
  const amount = name => till?.[name] == null ? (name === "opening_cash" ? openingCash ?? "" : "") : till[name] / 100;
  const field = (key, label, required = false) => numberField(label + " (₹)", key, {
    value: amount(key), required,
  });
  const pages = till && !closed;
  const cashLabel = "Cash from customers";
  const countLabel = "Cash counted at the end";
  const managerLabels = {cash: cashLabel, counted: countLabel};
  const dataFields = closed ? `<dl class="money-entry-details">${tillMoneyFields.map(([key, label]) =>
    `<div><dt>${managerLabels[key] ?? label}</dt><dd>${money(till[key])}</dd></div>`).join("")}</dl>` : !till ?
    field("opening_cash", "Opening cash", true) : `
    <section data-till-step="cash">
      <h3 tabindex="-1">Enter cash payments</h3>
      ${field("cash", cashLabel)}
      <details class="business-record manager-optional">
        <summary>Opening cash and cash batches</summary><div class="record-body">
          ${field("opening_cash", "Opening cash", true)}
          ${entrySection("payments", "Cash batches", "List cash payments here if you want the app to add them up.")}
        </div>
      </details>
    </section>
    <section data-till-step="expenses" hidden>
      <h3 tabindex="-1">Till expenses</h3>
      <p>Leave this blank if you paid nothing from the till.</p>
      ${field("expenses", "Till expenses")}
      <details id="manager-till-expense-details" class="business-record manager-optional"><summary>Expense details (optional)</summary>
        <div class="record-body"><label>Expense note (optional)<textarea name="expense_note" rows="2" maxlength="250">${safe(till.expense_note)}</textarea></label>
          ${entrySection("expenses", "Till expense entries", "List money spent from this till if you want the app to add it up.")}
        </div>
      </details>
    </section>
    <section data-till-step="count" hidden>
      <h3 tabindex="-1">Count the cash</h3>
      <p>Count all the cash in your till, including the cash you started with.</p>
      ${field("counted", countLabel)}
      <button type="button" id="manager-count-cash" class="secondary">Count notes and coins</button>
      <dl class="money-entry-details till-preview"><div><dt>Expected cash</dt><dd id="my-till-expected">—</dd></div>
        <div><dt>Difference</dt><dd id="my-till-difference">—</dd></div></dl>
    </section>
    ${managerCashCounter()}`;
  moneyDialog(title, `<form id="manager-till-form" class="money-form">
    ${local ? `<p class="money-form-hint" id="till-draft-message">${sameVersion ? "Unsaved entries restored from this tab."
      : "This till was changed on another screen. Compare the numbers before using the unsaved entries from this screen."}</p>` : ""}
    ${dataFields}
    ${local && !sameVersion && till && !closed ? '<button type="button" class="secondary" id="restore-till-draft">Load unsaved entries from this tab</button>' : ""}
    ${local ? '<button type="button" class="text-button" id="discard-till-draft">Discard unsaved till entries</button>' : ""}
    <p class="money-form-hint" id="till-save-status" role="status"></p>${errorbox}
    ${pages ? `<div class="manager-page-actions">
      <button id="manager-till-next" type="button" class="primary">Next</button>
      <button id="manager-till-back" type="button" class="secondary" hidden>Back</button>
      <button id="manager-close-till" class="primary" value="close" hidden>Close till</button>
      <button class="secondary" value="save">Save till</button>
    </div>` : closed ? '<button class="secondary" value="reopen">Reopen till</button>' :
      '<button class="primary" value="open">Open till</button>'}
  </form>`);
  const form = bindForm("manager-till-form", async (submitted, submitter) => {
    const action = submitter?.value || (till ? "close" : "open");
    const values = fields(submitted);
    if (action === "close" && values.counted === "") {
      submitted.elements.counted.focus();
      throw Error("Count the cash in your till and enter the amount. Enter 0 if the till is empty.");
    }
    const response = await api(tillPath(active), {action, version: till?.version,
      opening_cash: values.opening_cash, cash: values.cash, expenses: values.expenses, counted: values.counted,
      expense_note: values.expense_note, entries: Object.fromEntries(
        Object.entries(collectEntries(submitted)).filter(([category]) => category !== "deliveries"))});
    if (action !== "reopen") clearTillDraft(active);
    active.tillState = response;
    showManagerTillStatus(active, sharedForm);
    if (submitted.isConnected) submitted.closest("dialog").close();
    if (action === "close" && sharedForm.dataset.step === "till") sharedForm.showStep("notes");
  });
  if (local) listen("discard-till-draft", () => {
    if (!window.confirm("Discard the unsaved till entries in this tab? The saved till figures will still be available.")) return;
    clearTillDraft(active);
    showManagerTillStatus(active, sharedForm);
    showManagerTill(active, sharedForm, till, {openingCash});
  });
  if (pages) {
    const sections = [...form.querySelectorAll("[data-till-step]")];
    const next = form.querySelector("#manager-till-next");
    const back = form.querySelector("#manager-till-back");
    const close = form.querySelector("#manager-close-till");
    let current = expense ? 1 : 0;
    const show = (index, focus = true) => {
      current = index;
      for (const [i, section] of sections.entries()) section.hidden = i !== index;
      form.dataset.step = sections[index].dataset.tillStep;
      next.hidden = index === sections.length - 1;
      close.hidden = !next.hidden;
      back.hidden = index === 0;
      if (focus) sections[index].querySelector("h3").focus();
    };
    show(current, false);
    listen(next.id, () => {
      const inputs = sections[current].querySelectorAll("input:not([type=hidden]), select, textarea");
      for (const input of inputs) if (!input.reportValidity()) return;
      show(current + 1);
    });
    listen(back.id, () => show(current - 1));
    const preview = () => {
      const opening = inputAmount(form, "opening_cash", 100, true);
      const cash = inputAmount(form, "cash", 100);
      const expenses = inputAmount(form, "expenses", 100);
      const counted = inputAmount(form, "counted", 100, true);
      const expected = [opening, cash, expenses].includes(null) ? null : opening + cash - expenses;
      document.getElementById("my-till-expected").textContent = expected === null ? "—" : money(expected);
      document.getElementById("my-till-difference").textContent = expected === null || counted === null ? "—" : money(counted - expected);
    };
    bindManagerEntries(form, active, {paymentMethods: ["cash"], preview});
    const onlineEntries = Object.fromEntries(Object.entries(till.entries).map(([category, rows]) =>
      [category, rows.map(entry => ({...entry, amount: entry.amount / 100}))]));
    const restore = (values, entries) => {
      for (const [name, value] of Object.entries(values)) if (form.elements[name]) form.elements[name].value = value;
      for (const category of ["payments", "expenses"]) form.resetEntryTotals(category);
      restoreEntries(form, entries, ["cash"]);
      form.syncEntries();
    };
    const saveLocally = () => {
      const status = document.getElementById("till-save-status");
      try {
        const data = {version: till.version, values: fields(form), entries: collectEntries(form)};
        sessionStorage.setItem(tillDraftKey(active), JSON.stringify(data));
        status.textContent = "Tap Save till to keep these changes. Tap Close till when you’re done for the shift.";
        showManagerTillStatus(active, sharedForm);
      } catch {
        status.textContent = "Keep this page open until you can save your till online.";
      }
    };
    const entries = sameVersion ? local.entries : onlineEntries;
    if (expense) {
      entries.expenses.push({amount: expense.amount, party: expense.payee, reference: expense.reference, note: expense.note});
      form.querySelector("#manager-till-expense-details").open = true;
    }
    restore(sameVersion ? local.values : {}, entries);
    if (expense) saveLocally();
    if (local && !sameVersion) listen("restore-till-draft", event => {
      restore(local.values, local.entries);
      if (local.entries.payments.length) sections[0].querySelector("details").open = true;
      if (local.entries.expenses.length) sections[1].querySelector("details").open = true;
      event.currentTarget.hidden = true;
      document.getElementById("till-draft-message").hidden = true;
      saveLocally();
    });
    form.addEventListener("input", saveLocally);
    form.addEventListener("change", saveLocally);
    form.addEventListener("invalid", event => {
      const panel = event.target.closest("[data-till-step]");
      if (panel) show(sections.indexOf(panel), false);
      const details = event.target.closest("details");
      if (details) details.open = true;
    }, true);
    bindManagerCash(form);
  }
}

function tillBreakdown(id, rows) {
  const columns = [["cash_difference", "Difference"], ...tillMoneyFields.filter(([key]) => key !== "cash_difference")];
  return reportTable(id, [["Manager / shift"], ...columns.map(([, label]) => [label, true])],
    rows.map(till => [`${safe(till.manager)}${till.shift_id ? `<small>Shift #${till.shift_id}</small>` : ""}`,
      ...columns.map(([key]) => key === "cash_difference" && till[key] ?
        `<span class="discrepancy">${money(till[key])}</span>` : money(till[key]))]));
}

function tillCorrectionFields(tills) {
  return tills.map(till => `<fieldset class="manager-entry"><legend>${safe(till.manager)}</legend>
    <div class="field-grid">${["opening_cash", "counted"].map(key =>
      numberField(tillMoneyFields.find(([field]) => field === key)[1] + " (₹)", "till_" + key + "_" + till.manager_id,
        {value: till[key] / 100, required:true})).join("")}</div>
  </fieldset>`).join("");
}

function correctedTillTotals(form, tills) {
  const totals = Object.fromEntries(["cash", "expenses"].map(key => [key, tills.reduce((sum, till) => sum + till[key], 0)]));
  for (const key of ["opening_cash", "counted"]) {
    const amounts = tills.map(till => inputAmount(form, "till_" + key + "_" + till.manager_id, 100, true));
    totals[key] = amounts.includes(null) ? null : amounts.reduce((sum, amount) => sum + amount, 0);
  }
  return totals;
}
