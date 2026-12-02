"use strict";

const tillPath = active => "/shifts/" + active.id + "/tills";
const tillMoneyFields = [
  ["opening_cash", "Opening cash"], ["cash", "Cash collected"], ["expenses", "Till expenses"],
  ["expected", "Expected cash"], ["counted", "Closing cash count"], ["cash_difference", "Difference"],
];

function showManagerTillStatus(active, form) {
  if (!form.isConnected) return;
  const status = document.getElementById("manager-till-status");
  const info = active.tillState;
  if (info) {
    const mine = info.mine ? (info.mine.closed_at ? "Your till is closed." : "Your till is open.") : "Open your till when you start handling cash.";
    status.textContent = mine + " " + (info.open_count === 1 ? "1 till open for this shift." : info.open_count + " tills open for this shift.");
    updatePreview(form, active);
  }
}

async function refreshManagerTills(active, form) {
  const info = await api(tillPath(active));
  active.tillState = info;
  showManagerTillStatus(active, form);
  return info;
}

async function openManagerTill(active, sharedForm, expense = null) {
  const info = await refreshManagerTills(active, sharedForm);
  if (expense) {
    if (!info.mine || info.mine.closed_at) throw Error("Open My till before adding a till expense.");
    const expenses = info.mine.entries.expenses;
    if (expenses.length >= 100) throw Error("Your till already has 100 expense entries.");
    const reference = expense.reference.trim().toLowerCase();
    if (reference && expenses.some(entry => entry.reference.trim().toLowerCase() === reference)) {
      throw Error("This expense reference is already in your till.");
    }
  }
  if (sharedForm.isConnected) showManagerTill(active, sharedForm, info.mine, expense);
}

function showManagerTill(active, sharedForm, till, expense) {
  const title = till ? "My till" : "Open your till";
  const closed = Boolean(till?.closed_at);
  const amount = name => till?.[name] == null ? "" : till[name] / 100;
  const field = (key, label, required = false) => numberField(label + " (₹)", key, {
    value: amount(key), required,
  });
  const dataFields = closed ? `<dl class="money-entry-details">${tillMoneyFields.map(([key, label]) =>
    `<div><dt>${label}</dt><dd>${money(till[key])}</dd></div>`).join("")}</dl>` :
    `<p class="money-form-hint">Enter the cash already in your till at the start. Include it when counting the cash at close.</p>
    ${field("opening_cash", "Opening cash", true)}
    ${till ? `<div class="money-form-grid">${field("cash", "Cash collected")}${field("expenses", "Till expenses")}</div>
      ${field("counted", "Closing cash count")}
      <button type="button" id="manager-count-cash" class="secondary">Count cash by denomination</button>
      <label>Expense note (optional)<textarea name="expense_note" rows="2" maxlength="250">${safe(till.expense_note)}</textarea></label>
      <details class="business-record manager-optional"><summary>Cash batches and expense details</summary><div class="record-body">
        ${entrySection("payments", "Cash batches", "Batch entries calculate this till’s cash collected.")}
        ${entrySection("expenses", "Till expense entries", "Detailed entries calculate this till’s expenses.")}
      </div></details>
      <dl class="money-entry-details"><div><dt>Expected cash</dt><dd id="my-till-expected">—</dd></div>
        <div><dt>Difference</dt><dd id="my-till-difference">—</dd></div></dl>
      ${managerCashCounter()}` : ""}`;
  moneyDialog(title, `<form id="manager-till-form" class="money-form">
    ${dataFields}${errorbox}
    ${closed ? '<button class="secondary" value="reopen">Reopen till</button>' : till ?
      '<button class="primary" value="close">Close till</button><button class="secondary" value="save">Save till</button>' :
      '<button class="primary" value="open">Open till</button>'}
  </form>`);
  const form = bindForm("manager-till-form", async (submitted, submitter) => {
    const action = submitter?.value || (till ? "close" : "open");
    const values = fields(submitted);
    const response = await api(tillPath(active), {action, version: till?.version,
      opening_cash: values.opening_cash, cash: values.cash, expenses: values.expenses, counted: values.counted,
      expense_note: values.expense_note, entries: Object.fromEntries(
        Object.entries(collectEntries(submitted)).filter(([category]) => category !== "deliveries"))});
    active.tillState = response;
    showManagerTillStatus(active, sharedForm);
    if (submitted.isConnected) submitted.closest("dialog").close();
  });
  if (till && !closed) {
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
    const entries = Object.fromEntries(Object.entries(till.entries).map(([category, rows]) =>
      [category, rows.map(entry => ({...entry, amount: entry.amount / 100}))]));
    if (expense) {
      entries.expenses.push({amount: expense.amount, party: expense.payee, reference: expense.reference, note: expense.note});
      form.querySelector("details").open = true;
    }
    restoreEntries(form, entries, ["cash"]);
    form.syncEntries();
    form.addEventListener("invalid", event => {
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
