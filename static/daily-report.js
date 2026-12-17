"use strict";

function reportValues(values) {
  return `<dl class="key-values report-values">${values.map(([label, value, flagged]) =>
    `<div class="${flagged === "total" ? "ledger-total" : ""}"><dt>${label}</dt><dd class="${flagged === true ? "discrepancy" : ""}">${value}</dd></div>`
  ).join("")}</dl>`;
}

function reportTable(id, columns, rows) {
  return `<div class="table-scroll report-scroll" role="region" aria-labelledby="${id}" tabindex="0">
    <table class="shift-table report-table">
      <thead><tr>${columns.map(([label, numeric]) =>
        `<th scope="col" class="${numeric ? "numeric" : ""}">${label}</th>`
      ).join("")}</tr></thead>
      <tbody>${rows.map(row => `<tr><th scope="row">${row[0]}</th>${
        row.slice(1).map((value, index) =>
          `<td class="${columns[index + 1][1] ? "numeric" : ""}">${value}</td>`).join("")
      }</tr>`).join("")}</tbody>
    </table>
  </div>`;
}

function openDailyReport() {
  return loadOwnerView(ownerDatePath("/daily-report"), showDailyReport);
}

function dailyFuelSales(data) {
  return `<section class="ledger-section daily-sales" aria-labelledby="day-sales-heading">
    <div class="daily-sales-total">
      <h2 id="day-sales-heading">Actual fuel sales</h2>
      <strong>${money(data.sales)}</strong>
    </div>
    <p>Actual litres sold = meter litres minus testing litres.</p>
    <div class="daily-sales-fuels">${fuelNames.map(fuel => {
      const { litres, sales, rates, testing_fuel } = data.fuels[fuel];
      const calculation = rates.length === 1
        ? `${volume(litres)} × ${money(rates[0])}/L`
        : `${volume(litres)} sold`;
      return `<div class="daily-sales-fuel">
        <h3>${fuelTag(fuel)}</h3>
        <p>${calculation}</p>
        ${testing_fuel ? `<p>Testing fuel ${volume(testing_fuel)}</p>` : ""}
        ${rates.length > 1 ? `<p>Rates used: ${rates.map(rate => money(rate) + "/L").join(", ")}</p>` : ""}
        <strong>${money(sales)}</strong>
      </div>`;
    }).join("")}</div>
  </section>`;
}

function dailyReconciliation(data) {
  const {payments, till} = data;
  const fleet = Object.entries(fleetMethods).filter(([method]) => data.fleet_payments?.[method]);
  return `<div class="ledger-columns">
    <section class="ledger-section">
      <header class="section-head"><h2>Payments recorded</h2></header>
      ${reportValues([
        ["Cash", money(payments.cash)], ["UPI", money(payments.upi)], ["Card", money(payments.card)],
        ...fleet.map(([method, label]) => [label, money(data.fleet_payments[method])]),
        ["Payments received", money(data.receipts), "total"],
        ["Credit sales", money(payments.credit)],
        ["Payments plus credit", money(data.accounted)],
        ["Actual fuel sales", money(data.sales)],
        ["Payments plus credit minus actual sales", money(data.sales_difference), data.sales_difference !== 0],
      ])}
    </section>
    <section class="ledger-section" aria-labelledby="day-cash-heading">
      <header class="section-head"><h2 id="day-cash-heading">Cash counted at close</h2></header>
      ${data.shifts.some(shift => shift.tills.some(drawer => drawer.cash_from_count))
        ? "<p>Tills that use the closing count as cash received have no independent cash check. Shortages and overages include only independently checked tills.</p>" : ""}
      ${reportValues([
        ["Opening cash", money(till.opening_cash ?? 0)],
        ["Recorded cash", money(payments.cash)],
        ["Till expenses", money(till.expenses)],
        ["Expected cash", money(till.expected)],
        ["Cash counted", money(till.counted), "total"],
        ["Cash shortages", money(till.shortage), till.shortage > 0],
        ["Cash overages", money(till.overage), till.overage > 0],
      ])}
    </section>
  </div>`;
}

function dailyDisclosure(id, label, body) {
  return `<details class="daily-disclosure" id="${id}">
    <summary id="${id}-label">${label}</summary>
    <div class="daily-disclosure-body">${body}</div>
  </details>`;
}

function dailyNozzleTable(label, nozzles) {
  return reportTable(label,
    [["Nozzle"], ["Fuel"], ["Opening reading", true], ["Closing reading", true], ["Meter litres", true]],
    nozzles.map(nozzle => [
      safe(nozzle.code), managerFuelTag(nozzle.fuel), volume(nozzle.opening), volume(nozzle.closing), volume(nozzle.litres),
    ]));
}

function dailyShiftDetails(shift) {
  const key = "daily-shift-" + shift.id;
  const slot = shift.shift_slot
    ? `Shift ${shift.shift_slot} <small>${shiftWindows[shift.shift_slot - 1]} · Record #${shift.id}</small>`
    : `Shift #${shift.id}`;
  const fleet = Object.entries(shift.fleet_payments).filter(([, amount]) => amount !== 0);
  const machines = nozzlesByMachine(shift.nozzles);
  const hasEntries = shift.shift_note || shift.expense_note || shift.review_note ||
    Object.values(shift.entries).some(rows => rows.length);
  const receipts = Object.entries(shift.payments).reduce((sum, [method, amount]) =>
    sum + (method === "credit" ? 0 : amount), 0) + fleet.reduce((sum, [, amount]) => sum + amount, 0);
  const meters = machines.map(({name, rows}, index) => {
    const id = key + "-machine-" + index;
    const fuels = fuelNames.filter(fuel => rows.some(nozzle => nozzle.fuel === fuel));
    const totals = fuels.map(fuel => {
      const litres = rows.filter(nozzle => nozzle.fuel === fuel).reduce((sum, nozzle) => sum + nozzle.litres, 0);
      return `<span>${managerFuelName(fuel)} <strong>${volume(litres)}</strong></span>`;
    }).join("");
    return dailyDisclosure(id,
      `<strong>${safe(name || "Unassigned nozzles")}</strong><span class="daily-machine-totals">${totals}</span>`,
      dailyNozzleTable(id + "-label", rows));
  }).join("");
  const tills = shift.tills.length ? dailyDisclosure(key + "-tills", "Cash by till",
    tillBreakdown(key + "-tills-label", shift.tills.map(till => ({...till, shift_id: shift.id})))) : "";
  return dailyDisclosure(key, `<span class="daily-shift-name"><strong>${slot}</strong>
      <small>${safe(shift.submitter)} · ${reviewStatus(shift)}</small>
      ${shift.pending_manager_edits ? moneyBadge("Manager edits to review", "warning") : ""}</span>
      <span class="daily-shift-figure"><small>Actual sales</small><strong>${money(shift.sales)}</strong><small>${volume(shift.litres)} sold</small></span>
      <span class="daily-shift-figure"><small>Cash difference</small><strong class="${shift.cash_difference ? "discrepancy" : ""}">${money(shift.cash_difference)}</strong></span>`,
    `<p class="daily-shift-time">Opened ${timestamp(shift.opened_at)} · Submitted ${timestamp(shift.submitted_at)}</p>
    ${shift.testing_fuel ? `<p><strong>Testing fuel</strong> · ${fuelNames.map(fuel => fuel + " " + volume(shift.fuels[fuel].testing_fuel || 0)).join(" · ")}</p>` : ""}
    ${fuelNames.filter(fuel => shift.fuels[fuel].testing_fuel > shift.fuels[fuel].meter_litres).map(fuel =>
      `<p class="discrepancy">Check ${fuel.toLowerCase()} testing litres. They exceed the meter litres for this shift.</p>`).join("")}
    <div class="daily-shift-breakdown">
      <div><h3>Fuel sold</h3>${reportValues(fuelNames.map(fuel => {
        const entry = shift.fuels[fuel];
        return [managerFuelName(fuel), `${volume(entry.litres)} × ${money(entry.rate)}/L · ${money(entry.sales)}`];
      }))}</div>
      <div><h3>Payments</h3>${reportValues([
        ...Object.entries(methodNames).map(([method, label]) => [label, money(shift.payments[method])]),
        ...fleet.map(([method, amount]) => [fleetMethods[method], money(amount)]),
        ["Payments received", money(receipts), "total"],
        ["Payments plus credit minus actual sales", money(shift.collection_difference), shift.collection_difference !== 0],
      ])}</div>
      <div><h3>Cash at close</h3>${reportValues([
        ["Opening cash", money(shift.opening_cash)], ["Cash collected", money(shift.payments.cash)],
        ["Till expenses", money(shift.expenses)], ["Expected cash", money(shift.expected)], ["Cash counted", money(shift.counted)],
      ])}</div>
    </div>
    ${meters ? `<div class="daily-machines"><h3>Machines and nozzle readings</h3>${meters}</div>` : ""}
    ${tills}
    ${hasEntries ? dailyDisclosure(key + "-entries", "Entries and notes",
      `${recordedEntries(shift.entries, shift.shift_note)}
      ${shift.expense_note ? `<p><strong>Till expense note</strong> · ${safe(shift.expense_note)}</p>` : ""}
      ${shift.review_note ? `<p><strong>Owner review note</strong> · ${safe(shift.review_note)}</p>` : ""}`) : ""}
    <button id="day-shift-${shift.id}" class="text-button daily-original-report" type="button">Open shift #${shift.id} report</button>`);
}

let dailyDetailsDate;
let openDailyDetails = new Set();
let printClosedDetails = [];

function rememberDailyDetails() {
  const report = document.querySelector("#daily-report-breakdown");
  if (report) openDailyDetails = new Set(Array.from(report.querySelectorAll("details[open]"), detail => detail.id));
}

window.addEventListener("beforeprint", () => {
  if (printClosedDetails.length) return;
  printClosedDetails = Array.from(document.querySelectorAll("#daily-report-breakdown details:not([open])"));
  for (const detail of printClosedDetails) detail.open = true;
});
window.addEventListener("afterprint", () => {
  for (const detail of printClosedDetails) detail.open = false;
  printClosedDetails = [];
});

function scheduledGroups(shifts) {
  return [...new Set(shifts.map(s => s.shift_slot))].sort().map(slot => {
    const records = shifts.filter(s => s.shift_slot === slot);
    const sum = key => records.reduce((total, row) => total + row[key], 0);
    return {slot, records, sales:sum("sales"), litres:sum("litres"), testing:sum("testing_fuel")};
  });
}

function showDailyReport(data) {
  rememberDailyDetails();
  if (dailyDetailsDate !== data.date) openDailyDetails.clear();
  dailyDetailsDate = data.date;
  selectedDate = data.date;
  const { payments, till, shifts } = data;
  const fleet = Object.entries(fleetMethods).filter(([method]) => data.fleet_payments?.[method]);
  const pending = shifts.filter(shift => !shift.reviewed_at).length;
  const groups = scheduledGroups(shifts);
  const recordedStock = data.recorded_opening_stock?.amounts;
  shell(`<div class="report-client-print">
    <img src="${safe(brandLogo)}" width="70" height="62" alt=""><strong>${safe(clientName)}</strong>
  </div><div class="dashboard-heading">
    ${heading(businessDay(data.date), "Daily report", reportStation())}
    <div class="report-controls"><label class="date-control">Business date<input id="date" type="date" value="${safe(data.date)}"></label>
      <button id="date-today" class="secondary" type="button">Today</button>
      <button id="refresh-day" class="secondary" type="button">Refresh report</button>
      <button id="whatsapp-day" class="secondary" type="button">Share via WhatsApp</button>
      <button id="print-day" class="secondary" type="button">Print</button>
      <button id="export-day" class="primary" type="button">Export CSV</button>
    </div>
  </div>
  ${shifts.length ? "" : '<p class="ledger-empty">No shifts were submitted for this business date.</p>'}
  ${data.pending.length ? `<p class="inline-warning">Awaiting owner reconciliation · ${data.pending.map(row =>
    safe(row.manager) + " (#" + row.id + ")").join(", ")}. These records are excluded from totals.
    <button type="button" id="day-pending" class="text-button">View operations</button></p>` : ""}
  <div class="ledger-sheet" id="daily-report-breakdown">
  <section class="ledger-section daily-total-heading"><h2>Daily totals</h2></section>
  <section class="ledger-section" aria-label="Daily opening stock">
    <h2 id="recorded-stock">Daily opening stock</h2>
    ${recordedStock ? reportTable("recorded-stock", [["Fuel"], ["Recorded",true], ["Book",true], ["Recorded − book",true]],
      fuelNames.map(fuel => {
        const book = data.fuels[fuel].opening_stock;
        const diff = recordedStock[fuel] - book;
        return [managerFuelName(fuel), volume(recordedStock[fuel]), volume(book),
          `<span class="${diff ? "discrepancy" : ""}">${volume(diff)}</span>`];
      }))
      : '<p class="quiet">Opening stock has not been entered.</p>'}
  </section>
  ${shifts.length ? dailyFuelSales(data) : ""}
  ${ledgerSummary([
    ["Payments received", money(data.receipts)],
    ["Payments plus credit minus sales", money(data.sales_difference)],
    ["Volume sold", volume(data.litres)],
    ["Testing fuel", `${volume(data.testing_fuel || 0)}<small>${fuelNames.map(fuel => fuel + " " + volume(data.fuels[fuel].testing_fuel || 0)).join(" · ")}</small>`],
    ["Submitted shifts", `${groups.length} <small>${shifts.length} records · ${pending} awaiting review</small>`],
  ])}
  <section class="ledger-section">
    ${dailyDisclosure("day-reconciliation", "Daily payment and cash details", dailyReconciliation(data))}
  </section>
  <section class="ledger-section day-shifts">
    <header class="section-head"><h2>By shift</h2></header>
    ${shifts.length ? groups.map(group => {
      const details = group.records.map(dailyShiftDetails).join("");
      if (group.records.length === 1) return details;
      return dailyDisclosure("slot-" + group.slot,
        `<strong>${managerShiftLabel(group.slot)}</strong><span>${group.records.length} records · ${volume(group.litres)} sold</span><strong>${money(group.sales)}</strong>`, details);
    }).join("") : '<p class="quiet">Shifts appear here after submission.</p>'}
  </section>
  <section class="ledger-section">
    <header class="section-head"><div><h2 id="day-stock-heading">Fuel stock movements</h2><p>Stock balances are calculated from submitted shifts. Physical variance is measured against book stock at the reading’s shift.</p></div></header>
    ${reportTable("day-stock-heading", [["Fuel"], ["Opening stock", true], ["Delivered", true], ["Meter litres", true], ["Closing book stock", true], ["Physical reading", true], ["Physical − book", true]],
      fuelNames.map(fuel => {
        const row = data.fuels[fuel];
        const reading = row.physical;
        return [fuelTag(fuel), volume(row.opening_stock), volume(row.delivery), volume(row.meter_litres), volume(row.closing_stock),
          reading ? `${volume(reading.litres)}<small>Shift #${reading.shift_id}</small>` : "No reading",
          reading ? `<span class="${reading.difference ? "discrepancy" : ""}">${volume(reading.difference)}</span>` : "—"];
      }))}
  </section>
  ${data.nozzles.length ? `<section class="ledger-section">
    ${dailyDisclosure("day-meters", "Daily nozzle totals",
      `<p>First opening reading, last closing reading, and total meter litres for the day.</p>
      ${dailyNozzleTable("day-meters-label", data.nozzles)}`)}
  </section>` : ""}
  </div>`, "daily-report");
  for (const id of openDailyDetails) {
    const detail = document.getElementById(id);
    if (detail) detail.open = true;
  }
  if (data.pending.length) listen("day-pending", () => openBusiness("operations"));
  bindDateFilter("/daily-report", showDailyReport);
  listen("whatsapp-day", () => openWhatsAppComposer([
    `${session.station} (${session.station_code}) · Daily report · ${businessDay(data.date)}`,
    shifts.length ? [
      `Submitted shifts: ${groups.length} (${shifts.length} records, ${pending} awaiting review)`,
      `Actual fuel sales: ${money(data.sales)} · ${volume(data.litres)}`,
      ...fuelNames.map(fuel => `${fuel}: ${volume(data.fuels[fuel].litres)} sold · ${money(data.fuels[fuel].sales)}`),
      `Payments received: ${money(data.receipts)}`,
      `Cash: ${money(payments.cash)} · UPI: ${money(payments.upi)} · Card: ${money(payments.card)}`,
      ...fleet.map(([method, label]) => `${label}: ${money(data.fleet_payments[method])}`),
      `Credit sales: ${money(payments.credit)}`,
      `Cash counted: ${money(till.counted)} · Cash difference: ${money(till.cash_difference)}`,
    ].join("\n") : "No shifts were submitted for this business date.",
  ].join("\n\n")));
  listen("print-day", () => window.print());
  listen("export-day", () => downloadDailyReport(data));
  for (const shift of shifts) {
    listen("day-shift-" + shift.id, () => {
      rememberDailyDetails();
      return openShiftReport(shift.id, "daily-report");
    });
  }
}

function reportStation() {
  return session.station + " · " + session.station_code + " · Business time in IST";
}

function dailyCsv(data) {
  const m = value => value === null ? "" : value / 100;
  const l = value => value / 1000;
  const fleet = Object.entries(fleetMethods).filter(([method]) => data.fleet_payments?.[method]);
  const rows = [
    ["Daily station report"], ["Company", clientName], ["Station", session.station], ["Station code", session.station_code],
    ["Business date (IST)", data.date], [],
    ["Summary", "Value"], ["Submitted shifts", scheduledGroups(data.shifts).length], ["Submitted records", data.shifts.length],
    ["Awaiting review", data.shifts.filter(shift => !shift.reviewed_at).length],
    ["Litres sold", l(data.litres)], ["Actual sales (INR)", m(data.sales)],
    ["Testing fuel (L)", l(data.testing_fuel || 0)],
    ...fuelNames.flatMap(fuel => [
      [fuel + " testing fuel (L)", l(data.fuels[fuel].testing_fuel || 0)],
      [fuel + " recorded daily opening stock (L)", data.recorded_opening_stock?.amounts
        ? l(data.recorded_opening_stock.amounts[fuel]) : ""],
    ]),
    ["Cash (INR)", m(data.payments.cash)], ["UPI (INR)", m(data.payments.upi)],
    ["Card (INR)", m(data.payments.card)], ["Credit sales (INR)", m(data.payments.credit)],
    ...fleet.map(([method, label]) => [label + " (INR)", m(data.fleet_payments[method])]),
    ["Receipts excluding credit (INR)", m(data.receipts)], ["Receipts plus credit (INR)", m(data.accounted)],
    ["Receipts plus credit minus actual sales (INR)", m(data.sales_difference)],
    ["Opening cash (INR)", m(data.till.opening_cash ?? 0)],
    ["Till expenses (INR)", m(data.till.expenses)], ["Expected cash (INR)", m(data.till.expected)],
    ["Counted cash (INR)", m(data.till.counted)], ["Net cash difference (INR)", m(data.till.cash_difference)],
    ["Cash shortages (INR)", m(data.till.shortage)], ["Cash overages (INR)", m(data.till.overage)], [],
    ["Fuel", "Litres sold", "Sales (INR)", "Rates (INR/L)", "Meter litres (L)", "Opening stock (L)", "Deliveries (L)",
      "Closing book stock (L)", "Physical reading (L)", "Reading shift", "Shift submitted (IST)",
      "Book stock at reading (L)", "Physical minus book (L)"],
    ...fuelNames.map(fuel => {
      const row = data.fuels[fuel];
      const reading = row.physical;
      return [fuel, l(row.litres), m(row.sales), row.rates.map(rate => m(rate).toFixed(2)).join(" / "),
        l(row.meter_litres), l(row.opening_stock), l(row.delivery), l(row.closing_stock),
        ...(reading ? [l(reading.litres), reading.shift_id, reading.submitted_at, l(reading.book_at_reading), l(reading.difference)]
          : ["", "", "", "", ""])];
    }), [],
    ["Shift", "Manager", "Opened (IST)", "Submitted (IST)", "Actual sales (INR)", "Cash (INR)", "UPI (INR)",
      "Card (INR)", "Credit (INR)", "Expenses (INR)", "Cash difference (INR)", "Receipts plus credit minus sales (INR)",
      "Reviewed by", "Reviewed at (IST)", "Expense note", "Review note", "Expected cash (INR)", "Counted cash (INR)",
      "Scheduled shift", ...fleet.map(([, label]) => label + " (INR)"),
      ...fuelNames.flatMap(fuel => [fuel + " testing fuel (L)", fuel + " sold (L)", fuel + " actual sales (INR)"])],
    ...data.shifts.map(shift => [shift.id, shift.submitter, shift.opened_at, shift.submitted_at, m(shift.sales),
      ...Object.keys(methodNames).map(method => m(shift.payments[method])),
      m(shift.expenses), m(shift.cash_difference), m(shift.collection_difference), shift.reviewer,
      shift.reviewed_at, shift.expense_note, shift.review_note, m(shift.expected), m(shift.counted),
      managerShiftLabel(shift.shift_slot), ...fleet.map(([method]) => m(shift.fleet_payments?.[method] || 0)),
      ...fuelNames.flatMap(fuel => {
        const entry = shift.fuels[fuel];
        return [l(entry.testing_fuel), l(entry.litres), m(entry.sales)];
      })]), [],
    ["Nozzle", "Fuel", "Opening (L)", "Closing (L)", "Meter litres (L)"],
    ...data.nozzles.map(nozzle => [nozzle.code, nozzle.fuel, l(nozzle.opening), l(nozzle.closing), l(nozzle.litres)]),
  ];
  rows.push([], ["Scheduled shift", "Records", "Litres sold", "Testing (L)", "Actual sales (INR)"],
    ...scheduledGroups(data.shifts).map(group => [managerShiftLabel(group.slot), group.records.length, l(group.litres), l(group.testing), m(group.sales)]));
  const recorded = data.recorded_opening_stock?.amounts;
  if (recorded) rows.push([], ["Fuel", "Recorded opening (L)", "Book opening (L)", "Recorded minus book (L)"],
    ...fuelNames.map(fuel => [fuel, l(recorded[fuel]), l(data.fuels[fuel].opening_stock), l(recorded[fuel]-data.fuels[fuel].opening_stock)]));
  const meters = data.shifts.flatMap(shift => nozzlesByMachine(shift.nozzles).flatMap(({name, rows}) =>
    rows.map(nozzle => [shift.id, managerShiftLabel(shift.shift_slot), name || "Unassigned", nozzle.code, nozzle.fuel,
      l(nozzle.opening), l(nozzle.closing), l(nozzle.litres)])));
  if (meters.length) rows.push([], ["Shift record", "Scheduled shift", "Machine", "Nozzle", "Fuel", "Opening (L)", "Closing (L)", "Meter litres (L)"], ...meters);
  const tillRows = data.shifts.flatMap(shift => (shift.tills || []).map(drawer => [shift.id, drawer.manager,
    ...tillMoneyFields.map(([key]) => m(drawer[key]))]));
  if (tillRows.length) rows.push([], ["Shift", "Till manager", ...tillMoneyFields.map(([, label]) => label + " (INR)")], ...tillRows);
  rows.push([], ["Shift", "Entry type", "Method / fuel", "Amount (INR)", "Quantity (L)", "Customer / supplier / payee", "Reference", "Description"]);
  for (const shift of data.shifts) {
    for (const [category, entries] of Object.entries(shift.entries || {})) {
      for (const entry of entries) rows.push([shift.id, category, entry.method || entry.fuel || "",
        entry.amount === undefined ? "" : m(entry.amount), entry.quantity === undefined ? "" : l(entry.quantity),
        entry.party, entry.reference, entry.note]);
    }
    if (shift.shift_note) rows.push([shift.id, "Shift note", "", "", "", "", "", shift.shift_note]);
  }
  return "\ufeff" + rows.map(row => row.map(cell => {
    let value = String(cell ?? "");
    // Spreadsheet apps can interpret operator-prefixed text as formulas.
    if (typeof cell === "string" && /^[\s\u0000-\u001f]*[=+@-]/.test(value)) value = "'" + value;
    return '"' + value.replace(/"/g, '""') + '"';
  }).join(",")).join("\r\n");
}

function downloadDailyReport(data) {
  const url = URL.createObjectURL(new Blob([dailyCsv(data)], {type: "text/csv;charset=utf-8"}));
  const download = document.createElement("a");
  download.href = url;
  download.download = "tuljai-petroleum-daily-" + data.date + ".csv";
  document.body.append(download);
  download.click();
  download.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
