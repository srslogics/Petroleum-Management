"use strict";

function businessOverview(data) {
  const count = data.exceptions_count;
  const shifts = data.active_shifts;
  const ready = shifts.filter(item => item.handed_over).length;
  const balance = data.customer_balance + data.market_balance;
  return `<section class="owner-control-summary" aria-label="Current operations and balances">
    <button id="overview-operations" type="button" class="overview-action" aria-label="View operations">
      <span class="action-label">${navigationIcon('operations')} Station shifts</span>
      <strong>${shifts.length ? (shifts.length - ready) + ' in progress' : 'No active shift'}</strong>
      <span class="action-detail">${ready ? ready + ' awaiting reconciliation' : shifts.length ? shifts.map(item => safe(item.opener)).join(", ") : 'Ready when your team is'}<span aria-hidden="true">↗</span></span>
    </button>
    <button id="overview-exceptions" type="button" class="overview-action ${count ? 'needs-attention' : ''}" aria-label="${count} exceptions need attention">
      <span class="action-label">${navigationIcon('exceptions')} Exceptions</span><strong>${count ? count + ' to check' : 'All clear'}</strong>
      <span class="action-detail">${count ? 'All dates · Open the inbox' : 'All dates · No open issues'}<span aria-hidden="true">↗</span></span>
    </button>
    <button id="overview-money" type="button" class="overview-action" aria-label="To collect ${money(balance)}">
      <span class="action-label">${navigationIcon('money')} To collect</span><strong>${money(balance)}</strong>
      <span class="action-detail">All dates · View amounts owed<span aria-hidden="true">↗</span></span>
    </button>
  </section>`;
}

function bindBusinessOverview() {
  for (const view of ['operations', 'exceptions', 'money']) listen('overview-' + view, () => openBusiness(view));
}

const businessText = (label, name, required = true, limit = 150) => `<label>${label}<input name="${name}" ${required ? 'required' : ''} maxlength="${limit}"></label>`;
const businessNote = (label = 'Note', name = 'note', required = false, limit = 500) => `<label>${label}<textarea name="${name}" ${required ? 'required' : ''} maxlength="${limit}" rows="2"></textarea></label>`;
const businessDate = (label, name, value, required = true) => `<label>${label}<input type="date" name="${name}" value="${safe(value)}" ${required ? 'required' : ''}></label>`;

function openBusiness(view = 'operations', afterRender) {
  const render = {ledger: showLedger, money: showMoney, banking: data => showMoney(data, true), exceptions: showExceptions, operations: showOperations}[view];
  const query = view === 'ledger' && ledgerView.date ? '?as_of=' + encodeURIComponent(ledgerView.date) : '';
  return loadOwnerView('/business/' + view + query, data => {
    render(data);
    afterRender?.(data);
  });
}

function saveBusinessForm(id, route, extra, view) {
  bindForm(id, async form => {
    await api(route, { ...fields(form), ...extra });
    await openBusiness(view);
    showBusinessNotice('Saved successfully.');
  });
}

function downloadCustomerStatement(customer, today) {
  const rows = [['Customer', customer.name], ['As of (IST)', today], ['Credit sales (INR)', customer.sales / 100],
    ['Repayments (INR)', customer.repaid / 100], ['Outstanding (INR)', customer.balance / 100], ['Due date', customer.due_date], [],
    ['Date', 'Type', 'Amount (INR)', 'Reference', 'Note'],
    ...customer.transactions.map(row => [row.date, row.type, row.amount / 100, row.reference, row.note])];
  const csv = '\ufeff' + rows.map(row => row.map(cell => {
    let value = String(cell ?? '');
    if (typeof cell === 'string' && /^[\s\u0000-\u001f]*[=+@-]/.test(value)) value = "'" + value;
    return '"' + value.replace(/"/g, '""') + '"';
  }).join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
  const link = document.createElement('a'); link.href = url; link.download = 'customer-statement-' + today + '.csv';
  document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function currentShiftCard(active) {
  const suffix = active?.independent ? "-" + active.id : "";
  const ready = active?.till_status?.length && active.till_status.every(till => till.finished);
  return `<section class="card card-flow" aria-labelledby="current-shift-heading${suffix}">
    <header class="section-head">
      <div><h2 id="current-shift-heading${suffix}">${active?.independent ?
        (ready ? "Ready to reconcile" : "Manager shift in progress") : "Current open shift"}</h2>
        ${active?.history_entry ? `<p>Past shift · ${businessDay(active.business_date)} · Shift ${active.shift_slot}</p>` : ""}
        ${active ? `<p>Shift #${active.id} · Opened by ${safe(active.opener)}</p>` : ''}
      </div>
      ${suffix ? "" : '<button id="refresh-operations" class="secondary" type="button">Refresh status</button>'}
    </header>
    ${active ? `<dl class="shift-facts">
      <div><dt>Status</dt><dd>${moneyBadge(ready ? 'Ready to reconcile' : active.overdue ? 'Overdue' : 'Open', active.overdue && !ready ? 'warning' : 'positive')}${active.overdue && !ready ? '<small>Open for 12 hours or more</small>' : ''}</dd></div>
      <div><dt>Time open</dt><dd>${active.hours} hours</dd></div>
      <div><dt>Opened</dt><dd><time datetime="${safe(active.opened_at)}">${timestamp(active.opened_at)}</time></dd></div>
      <div><dt>Business date</dt><dd><time datetime="${safe(active.business_date)}">${businessDay(active.business_date, 'medium')}</time></dd></div>
    </dl>
    <div class="opening-meters"><h3>Opening readings</h3>
      <dl class="meter-grid">${active.nozzles.map(item => `<div>
        <dt><strong>${safe(item.code)}</strong> ${fuelTag(item.fuel)}</dt><dd>${item.opening === null ? "Awaiting opening reading" : volume(item.opening)}</dd>
        ${item.opening_saved_by ? `<small>Recorded by ${safe(item.opening_saved_by)}</small>` : ""}
      </div>`).join('')}</dl>
    </div>
    ${active.till_status?.length ? `<div><h3>Manager tills</h3>
      <dl class="key-values">${active.till_status.map(till => `<div><dt>${safe(till.manager)}</dt>
        <dd>${moneyBadge(till.closed ? "Closed" : "Open", till.closed ? "neutral" : "positive")}</dd></div>`).join("")}</dl></div>` : ""}
    <div class="workspace-actions">
      ${active.independent && ready ? "" : `<button id="record-shift-meters${suffix}" type="button" class="secondary">Enter closing meter readings</button>`}
      ${active.per_till && (!active.independent || ready) ? `<button id="close-station-shift${suffix}" type="button" class="primary">${active.independent ? "Reconcile shift" : "Review and close shift"}</button>` : ""}
    </div>`
      : '<p class="inline-empty">No shift is currently open.</p>'}
  </section>`;
}

async function openShiftMeterReadings(active, button) {
  const path = "/shifts/" + active.id + "/meters";
  const {nozzles, version} = await api(path);
  if (!button.isConnected) return;
  const dialog = moneyDialog("Closing meter readings", `<form id="shift-meter-form" class="money-form">
    <p class="money-form-hint">Shift #${active.id}. Enter the readings from the meter. If the nozzle was unused and the meter did not move, enter the same reading at open and close.</p>
    ${nozzles.map(nozzle => `<div>
        ${nozzle.opening === null ? numberField(nozzle.code + " opening reading (L)", "opening_" + nozzle.id, {
          step: "0.001", placeholder: "Enter opening reading",
        }) : `<small>Opening ${volume(nozzle.opening)} · ${safe(nozzle.fuel)}</small>`}
        ${numberField(nozzle.code + " closing reading (L)", "closing_" + nozzle.id, {
          step: "0.001", min: nozzle.opening === null ? 0 : decimal(nozzle.opening, 1000), value: nozzle.closing, placeholder: "Enter meter reading",
        })}
      </div>`).join("")}
    ${errorbox}<button class="primary">Save closing readings</button>
  </form>`);
  const original = fields(dialog.querySelector("form"));
  bindForm("shift-meter-form", async form => {
    const changed = Object.entries(fields(form)).filter(([name, value]) => original[name] !== value);
    const openings = Object.fromEntries(changed.filter(([name, value]) => name.startsWith("opening_") && value)
      .map(([name, value]) => [name.slice(8), value]));
    const closings = Object.fromEntries(changed.filter(([name]) => name.startsWith("closing_"))
      .map(([name, value]) => [name.slice(8), value]));
    await api(path, {version, openings, closings});
    dialog.close();
    showBusinessNotice("Closing readings saved to the shift draft.");
  });
}

async function reviewStationClosing(active, button) {
  const path = "/shifts/" + active.id;
  const {version, till_revision, nozzles, tills, testing} = await api(path + "/meters");
  if (!button.isConnected) return;
  const missing = nozzles.filter(nozzle => {
    const closing = Number(nozzle.closing);
    return nozzle.opening === null || !String(nozzle.closing).trim() || !Number.isFinite(closing) ||
      closing > 1000000000 || Math.round(closing * 1000) < nozzle.opening;
  });
  const open = tills.filter(till => !till.closed_at);
  const excessive = fuelNames.filter(fuel => testing[fuel] > nozzles.filter(n => n.fuel === fuel)
    .reduce((total, n) => total + Math.round(Number(n.closing) * 1000) - n.opening, 0));
  const ready = tills.length > 0 && !open.length && !missing.length;
  moneyDialog("Review station shift", `<p class="money-dialog-intro">Shift #${active.id}. Closing the shift saves the readings and till figures in your Daily report.</p>
    ${missing.length ? `<p class="inline-warning">Add meter readings for ${missing.map(nozzle => safe(nozzle.code)).join(", ")} using Enter closing meter readings.</p>` : ""}
    ${open.length ? `<p class="inline-warning">Tills still open for ${open.map(till => safe(till.manager)).join(", ")}.</p>` : ""}
    <h3 id="owner-closing-meters">Meter readings</h3>
    ${reportTable("owner-closing-meters", [["Nozzle"], ["Opening", true], ["Closing", true]],
      nozzles.map(nozzle => [safe(nozzle.code), nozzle.opening === null ? "Missing" : volume(nozzle.opening),
        String(nozzle.closing).trim() && Number.isFinite(Number(nozzle.closing)) ? volume(Math.round(Number(nozzle.closing) * 1000)) : "Missing"]))}
    ${tills.length && !open.length ? `<h3 id="owner-closing-tills">Manager tills</h3>${tillBreakdown("owner-closing-tills", tills)}` : ""}
    <form id="owner-close-shift" class="money-form">
      ${fuelNames.map(fuel => ready && excessive.includes(fuel)
        ? `<p class="inline-warning">${fuel} testing (${volume(testing[fuel])}) exceeds meter litres.</p>` +
          numberField("Correct " + fuel + " testing (L)", "testing_" + fuel, {required:true,step:"0.001"})
        : `<p>${fuel} testing · ${volume(testing[fuel])}</p>`).join("")}
      ${errorbox}<button class="primary" ${ready ? "" : "disabled"}>Close station shift</button></form>`, true);
  bindForm("owner-close-shift", async form => {
    const report = await api(path + "/close-from-draft", {draft_version: version, till_revision,
      testing_corrections:Object.fromEntries(excessive.map(fuel => [fuel, form.elements["testing_" + fuel].value]))});
    showReport(report, "operations");
    showBusinessNotice("Station shift closed. It is now in the Daily report.");
  });
}

function showOperations(data) {
  const shifts = data.pending_shifts;
  shell(`${heading('', 'Operations', 'Monitor the current shift, set stock alerts and follow up on corrections.')}
    ${shifts.length && shifts.every(shift => shift.independent) ? '<button id="refresh-operations" class="secondary" type="button">Refresh status</button>' : ""}
    ${shifts.length ? shifts.map(currentShiftCard).join("") : currentShiftCard(null)}
    ${data.cancelled_shifts?.length ? `<section class="card card-flow" aria-labelledby="cancelled-shifts-title">
      <h2 id="cancelled-shifts-title">Cancelled shifts</h2>
      <div class="record-list">${data.cancelled_shifts.map(item => `<details class="business-record">
        <summary><span><strong>${businessDay(item.business_date)} · Shift ${item.shift_slot}</strong>
          <small>${safe(item.manager)} · Record #${item.id}</small>
          ${item.draft_entries?.length ? '<small class="discrepancy">Cancelled with draft entries</small>' : ""}</span></summary>
        <div class="record-body"><p translate="no">${safe(item.reason)}</p>
          ${item.draft_entries?.length ? `<p>Draft entries excluded from totals</p>
            <dl class="key-values">${item.draft_entries.map(([label,value]) =>
              `<div><dt>${safe(label)}</dt><dd>${safe(value)}</dd></div>`).join("")}</dl>` : ""}
          <p class="quiet">Opened ${timestamp(item.opened_at)} · Cancelled ${timestamp(item.cancelled_at)}</p>
        </div></details>`).join("")}</div>
    </section>` : ""}
    <section class="card card-flow">
      <header class="section-head"><div><h2>Tank capacities and low stock thresholds</h2><p>Set a combined usable capacity and low stock threshold for each fuel.</p></div></header>
      <div class="fuel-grid tank-grid">${fuelNames.map(fuel => `<form class="business-form tank-form" id="tank-${fuel}">
        <div><h3>${fuelTag(fuel)}</h3><p class="quiet">Book stock <strong>${volume(data.stock[fuel])}</strong></p></div>
        ${numberField('Usable capacity (L)', 'capacity', {required:true, step:'0.001', min:0.001, value: data.tanks[fuel] ? data.tanks[fuel].capacity / 1000 : undefined})}
        ${numberField('Low stock warning at or below (L)', 'low_level', {required:true, step:'0.001', value: data.tanks[fuel] ? data.tanks[fuel].low_level / 1000 : undefined})}
        ${errorbox}<button class="primary">Save ${fuel} tank</button></form>`).join('')}</div>
    </section>
    <section class="card card-flow">
      <header class="section-head"><div><h2>Corrections and manager edits</h2><p>Review changes sent by managers and replies to your requests.</p></div></header>
      ${data.corrections.length ? `<div class="record-list">${data.corrections.map(item => `<details class="business-record">
        <summary><span><strong>${item.requester_role === 'manager' ? 'Manager edit · ' : ''}Shift #${item.shift_id}</strong><small>${timestamp(item.requested_at)}</small></span>
          ${moneyBadge(item.resolved_at ? 'Closed' : item.requester_role === 'manager' ? 'Needs owner review' : item.responded_at ? 'Response received' : 'Awaiting manager', item.resolved_at ? 'neutral' : 'warning')}</summary>
        <div class="record-body">${requestDetails(item)}
        ${item.submitted_at ? `<button type="button" id="correction-shift-${item.id}" class="secondary">Open shift #${item.shift_id}</button>` : ''}
        ${item.resolved_at ? '' : correctionResolution(item)}</div>
      </details>`).join('')}</div>` : '<p class="inline-empty">No correction requests.</p>'}
    </section>`, 'operations');
  listen('refresh-operations', () => openBusiness('operations'));
  for (const shift of shifts) {
    const suffix = shift.independent ? "-" + shift.id : "";
    const meters = 'record-shift-meters' + suffix;
    const close = 'close-station-shift' + suffix;
    if (document.getElementById(meters)) listen(meters, event => openShiftMeterReadings(shift, event.currentTarget));
    if (document.getElementById(close)) listen(close, event => reviewStationClosing(shift, event.currentTarget));
  }
  fuelNames.forEach(fuel => saveBusinessForm('tank-' + fuel, '/tanks', {fuel}, 'operations'));
  data.corrections.forEach(item => {
    if (item.submitted_at) listen('correction-shift-' + item.id, () => openShiftReport(item.shift_id, 'operations'));
    if (!item.resolved_at) saveBusinessForm('resolve-' + item.id, '/corrections/' + item.id + '/resolve', {}, 'operations');
  });
}

function requestDetails(item) {
  if (item.requester_role === 'manager') {
    const edit = JSON.parse(item.response);
    return `<dl class="record-notes">
      <div><dt>Entry</dt><dd>${safe(edit.label)}</dd></div>
      ${role === 'owner' ? `<div><dt>Manager</dt><dd>${safe(item.requester)}</dd></div>` : ''}
      <div><dt>Before</dt><dd translate="no">${safe(managerEditValue(edit.before, edit.scale))}</dd></div>
      <div><dt>After</dt><dd translate="no">${safe(managerEditValue(edit.after, edit.scale))}</dd></div>
      <div><dt>Reason</dt><dd translate="no">${safe(item.reason)}</dd></div>
      ${item.resolved_at ? `<div><dt>Owner resolution</dt><dd translate="no">${safe(item.resolution)}</dd></div>` : ''}
    </dl>`;
  }
  return `<dl class="record-notes">
    <div><dt>Request</dt><dd translate="no">${safe(item.reason)}</dd></div>
    ${item.response ? `<div><dt>Manager response</dt><dd translate="no">${safe(item.response)}</dd></div>` : ''}
    ${item.resolved_at ? `<div><dt>Owner resolution</dt><dd translate="no">${safe(item.resolution)}</dd></div>` : ''}
  </dl>`;
}

function correctionResolution(item) {
  return `<form id="resolve-${item.id}" class="business-form">
    ${businessNote('Resolution / adjustment made', 'resolution', true, 1000)}
    ${errorbox}<button class="primary">${item.requester_role === 'manager' ? 'Mark reviewed' : 'Close request'}</button>
  </form>`;
}

function managerEditValue(value, scale) {
  if (value === null || value === '') return '—';
  return scale === 3 ? volume(value) : scale === 2 ? money(value) : value;
}

function showExceptions(data) {
  const pending = data.exceptions.filter(item => !item.acknowledgement).length;
  shell(`${heading('', 'Exception inbox', 'Review station issues across all business dates and record your follow-up.')}
    <section class="card card-flow">
    <header class="section-head"><div><h2>Station exceptions</h2><p>${pending} need attention · ${data.exceptions.length} active</p></div>
      <label class="compact-filter">Show<select id="exception-filter"><option value="open">Needs attention</option><option value="all">All active exceptions</option></select></label></header>
    <div class="record-list">${data.exceptions.map((item, index) => `<details class="business-record exception-record" data-ack="${Boolean(item.acknowledgement)}" ${item.acknowledgement ? 'hidden' : ''}>
      <summary><span><strong>${safe(item.kind)}</strong><small>${safe(item.message)}</small></span>
        ${moneyBadge(item.acknowledgement ? 'Acknowledged' : 'Needs attention', item.acknowledgement ? 'neutral' : 'warning')}</summary>
      <div class="record-body">
      ${item.shift_id ? `<button type="button" class="secondary" id="exception-shift-${index}">Open shift #${item.shift_id}</button>` : ''}
      ${item.acknowledgement ? `<dl class="record-notes"><div><dt>Follow-up recorded</dt><dd>${safe(item.acknowledgement.note)}</dd></div></dl><small>${timestamp(item.acknowledgement.created_at)}</small>` : `<form id="ack-${index}" class="business-form">${businessNote('Follow-up / action taken', 'note', true)}<p class="quiet">Acknowledging adds a note to this exception. The recorded figures stay as entered.</p>${errorbox}<button class="primary">Acknowledge</button></form>`}
      </div></details>`).join('')}</div>
    <p id="exception-empty" class="inline-empty" role="status" ${pending ? 'hidden' : ''}>${data.exceptions.length ? 'No exceptions need attention.' : 'No active exceptions.'}</p></section>`, 'exceptions');
  listen('exception-filter', event => {
    const showAll = event.target.value === 'all';
    document.querySelectorAll('.exception-record').forEach(row => { row.hidden = !showAll && row.dataset.ack === 'true'; });
    document.querySelector('#exception-empty').hidden = showAll ? data.exceptions.length > 0 : pending > 0;
  }, 'change');
  data.exceptions.forEach((item, index) => {
    if (item.shift_id) listen('exception-shift-' + index, async () => {
      if (data.active_shifts?.some(shift => shift.id === item.shift_id)) await openBusiness('operations');
      else await openShiftReport(item.shift_id, 'exceptions');
    });
    if (!item.acknowledgement) saveBusinessForm('ack-' + index, '/exceptions/acknowledge', {key:item.key}, 'exceptions');
  });
}

function whatsappNumber(phone) {
  const digits = phone.replace(/[\s().-]/g, "").replace(/^\+/, "");
  return /^[1-9]\d{7,14}$/.test(digits) ? digits : "";
}

function whatsappUrl(message, digits = "") {
  const url = new URL("https://wa.me/" + digits);
  if (message) url.searchParams.set("text", message);
  return url.href;
}

function whatsappLink(label, message, digits = "") {
  return `<a class="secondary whatsapp-link" href="${safe(whatsappUrl(message, digits))}" target="_blank" rel="noopener noreferrer">${safe(label)}</a>`;
}

function openWhatsAppComposer(message, title = "Send with WhatsApp", party = "", savedPhone = "") {
  moneyDialog(title, `<form id="whatsapp-form" class="money-form">
    ${contactNameField("Find a saved contact (optional)", "contact", savedPhone ? party : "", {required: false, phoneField: "recipient"})}
    <label>WhatsApp number (optional)<input name="recipient" type="tel" maxlength="24" placeholder="+91 …" autocomplete="off" value="${safe(savedPhone)}" ${savedPhone ? 'data-from-contact="true"' : ''} aria-describedby="whatsapp-recipient-help"></label>
    <p id="whatsapp-recipient-help" class="money-form-hint">Include the country code, or leave this blank to choose a contact in WhatsApp.</p>
    <div><label for="whatsapp-message">Message</label><textarea id="whatsapp-message" name="message" rows="6" maxlength="2000">${safe(message)}</textarea></div>
    ${errorbox}<button class="primary" type="submit">Open WhatsApp</button>
  </form>`);
  const form = bindForm("whatsapp-form", form => {
    const phone = form.elements.recipient.value.trim();
    const digits = whatsappNumber(phone);
    const text = form.elements.message.value.trim();
    if (phone && (!phone.startsWith("+") || !digits)) {
      throw new Error("Enter a mobile number starting with + and its country code.");
    }
    if (!text) throw new Error("Write a message.");
    window.open(whatsappUrl(text, digits), "_blank", "noopener,noreferrer");
  }, false);
  if (party && !savedPhone) ownerContacts().then(contacts => {
    const contact = matchingContact(contacts, party);
    if (!contact?.phone || !form.isConnected || form.elements.contact.value || form.elements.recipient.value) return;
    form.elements.contact.value = contact.name;
    form.elements.recipient.value = contact.phone;
    form.elements.recipient.dataset.fromContact = 'true';
  }).catch(() => {});
}

function managerControls(manager) {
  return `<details class="business-record">
    <summary><span><strong>${safe(manager.name)}</strong><small>${safe(manager.login_id)}</small></span>
      ${moneyBadge(manager.disabled ? 'Inactive' : 'Active', manager.disabled ? 'neutral' : 'positive')}</summary>
    <div class="record-body">
      <form id="edit-manager-${manager.id}" class="business-form"><h3>Manager details</h3>
        <div class="field-grid">
          <label>Name<input name="name" value="${safe(manager.name)}" required maxlength="80"></label>
          <label>Mobile number<input name="phone" type="tel" value="${safe(manager.login_id)}" required maxlength="24"></label>
        </div>${errorbox}<button class="secondary">Save manager details</button></form>
      <form id="reset-manager-${manager.id}" class="business-form"><h3>Password reset</h3>
        <label>New password<input name="password" type="password" required minlength="15" maxlength="200" autocomplete="new-password"></label>
        ${errorbox}<button class="secondary">Reset password and sign out</button></form>
      <div class="record-actions"><h3>Account access</h3>
        <p class="quiet">${manager.disabled ? 'This manager’s sign-in is disabled.' : 'Deactivation ends active sessions and keeps historical shifts.'}</p>
        <div class="workspace-actions">
          <form id="status-manager-${manager.id}" class="business-form">${errorbox}<button class="secondary">${manager.disabled ? 'Activate manager' : 'Deactivate manager'}</button></form>
          <form id="revoke-manager-${manager.id}" class="business-form">${errorbox}<button class="secondary">Sign out all manager sessions</button></form>
        </div>
      </div>
    </div></details>`;
}

function bindManagerControls(managers) {
  managers.forEach(manager => {
    for (const [prefix, action] of [['edit','edit'], ['reset','reset_password'], ['status',manager.disabled ? 'enable' : 'disable'], ['revoke','revoke_sessions']]) {
      bindForm(prefix + '-manager-' + manager.id, async form => {
        await api('/managers/' + manager.id, {...fields(form), action});
        await openTeam();
        showBusinessNotice('Manager account updated. Previous sessions have ended.');
      });
    }
  });
}

function correctionPanel(shift) {
  const requests = shift.corrections || [];
  const revisions = shift.revisions || [];
  return `<section class="card card-flow">
    <header class="section-head"><div><h2>Corrections and clarification</h2>
      <p>Corrections retain the original report and are available until another shift, bank record or repayment depends on it.</p></div></header>
    <button type="button" id="correct-report" class="secondary">Correct report figures</button>
    <form id="request-correction" class="business-form record-actions"><h3>Request clarification</h3>
      ${businessNote('Ask the manager to clarify or correct', 'reason', true)}${errorbox}<button class="secondary">Send correction request</button></form>
    ${requests.length || revisions.length ? `<div class="record-list">
      ${requests.map(item => `<article class="business-record">
        <header class="section-head record-heading"><h3>${item.requester_role === 'manager' ? 'Manager edit' : 'Correction request'}</h3>${moneyBadge(item.resolved_at ? 'Closed' : item.requester_role === 'manager' ? 'Needs owner review' : 'Open', item.resolved_at ? 'neutral' : 'warning')}</header>
        <div class="record-body">${requestDetails(item)}
          ${item.requester_role === 'manager' && !item.resolved_at ? correctionResolution(item) : ''}</div>
      </article>`).join('')}
      ${revisions.map(item => `<details class="business-record">
        <summary><span><strong>Correction by ${safe(item.actor)}</strong><small>${timestamp(item.created_at)}</small></span></summary>
        <div class="record-body"><p>${safe(item.reason)}</p>${revisionComparison(item)}</div>
      </details>`).join('')}
    </div>` : ''}</section>`;
}

function revisionComparison(item) {
  const describe = report => {
    const actual = fuelNames.reduce((sum, fuel) => {
      const item = report.fuels[fuel];
      const testing = item.testing_fuel ?? report.nozzles.filter(n => n.fuel === fuel)
        .reduce((total,n) => total + (n.testing_fuel || 0), 0);
      const sold = BigInt(Math.max(0, item.litres - testing));
      return sum + Number((sold * BigInt(item.rate) + 500n) / 1000n);
    }, 0);
    const rows = { 'Actual sales': money(actual), 'Total collections': money(report.collection_total),
      ...(report.tills?.length ? {'Opening cash': money(report.opening_cash)} : {}),
      'Cash counted': money(report.counted), 'Cash difference': money(report.tills?.some(t => t.cash_from_count) ? null : report.cash_difference), 'Till expenses': money(report.expenses),
      'Expense note': report.expense_note || '—', 'Handover note': report.shift_note || '—' };
    for (const till of report.tills || []) {
      const label = till.manager + ' (till ' + till.manager_id + ')';
      rows[label + ' opening cash'] = money(till.opening_cash);
      rows[label + ' closing cash count'] = money(till.counted);
    }
    Object.keys(methodNames).forEach(method => { rows[methodNames[method] + ' collections'] = money(report.collections[method]); });
    for (const [method, label] of Object.entries(fleetMethods)) {
      rows[label + ' collections'] = money(report.fleet_payments?.[method] || 0);
    }
    report.nozzles.forEach(nozzle => { rows[nozzle.code + ' closing meter'] = volume(nozzle.closing); });
    fuelNames.forEach(fuel => {
      rows[fuel + ' testing fuel'] = volume(report.fuels[fuel].testing_fuel ??
        report.nozzles.filter(n => n.fuel === fuel).reduce((total,n) => total + (n.testing_fuel || 0),0));
    });
    fuelNames.forEach(fuel => {
      rows[fuel + ' delivered'] = volume(report.fuels[fuel].delivery);
      rows[fuel + ' physical stock'] = report.fuels[fuel].physical === null ? 'No reading' : volume(report.fuels[fuel].physical);
    });
    Object.entries(report.entries || {}).forEach(([category, entries]) => {
      rows[category + ' detail'] = entries.map(entry => [entry.method || entry.fuel || '', entry.amount === undefined ? volume(entry.quantity) : money(entry.amount), entry.party, entry.reference, entry.note].filter(Boolean).join(' · ')).join('; ') || 'No entries';
    });
    return rows;
  };
  const before = describe(JSON.parse(item.original_json)), after = describe(JSON.parse(item.replacement_json));
  const priorReview = JSON.parse(item.original_review || 'null');
  return `${priorReview ? `<p>Previous review: ${timestamp(priorReview.reviewed_at)} · ${safe(priorReview.note || 'No note')}</p>` : ''}<div class="table-scroll"><table><thead><tr><th>Changed figure</th><th>Before</th><th>After</th></tr></thead><tbody>${Object.keys(before).filter(key => before[key] !== after[key]).map(key => `<tr><th>${safe(key)}</th><td>${safe(before[key])}</td><td>${safe(after[key])}</td></tr>`).join('')}</tbody></table></div>`;
}

function bindCorrectionPanel(shift, source) {
  listen('correct-report', () => showClosing({...shift, rates:Object.fromEntries(fuelNames.map(fuel => [fuel, shift.fuels[fuel].rate]))}, shift, source));
  bindForm('request-correction', async form => {
    await api('/shifts/' + shift.id + '/corrections', fields(form));
    await openShiftReport(shift.id, source);
  });
  for (const item of shift.corrections || []) {
    if (item.requester_role !== 'manager' || item.resolved_at) continue;
    bindForm('resolve-' + item.id, async form => {
      await api('/corrections/' + item.id + '/resolve', fields(form));
      await openShiftReport(shift.id, source);
    });
  }
}

function fillCorrectionForm(form, shift) {
  const put = (name, value) => { if (form.elements[name]) form.elements[name].value = value; };
  shift.nozzles.forEach(item => put('closing_' + item.id, item.closing / 1000));
  fuelNames.forEach(fuel => put('testing_' + fuel, shift.fuels[fuel].testing_fuel / 1000));
  fuelNames.forEach(fuel => {
    put('delivery_' + fuel, shift.fuels[fuel].delivery / 1000);
    put('physical_' + fuel, shift.fuels[fuel].physical === null ? '' : shift.fuels[fuel].physical / 1000);
  });
  Object.keys(methodNames).forEach(method => put(method, shift.collections[method] / 100));
  Object.keys(fleetMethods).forEach(method => put(method, (shift.fleet_payments?.[method] || 0) / 100));
  for (const name of ['expenses','counted']) put(name, shift[name] / 100);
  put('expense_note', shift.expense_note || ''); put('shift_note', shift.shift_note || '');
  const entries = Object.fromEntries(Object.entries(shift.entries || {}).map(([category, rows]) => [category, rows.map(row => ({...row,
    ...(row.amount === undefined ? {} : {amount: row.amount / 100}), ...(row.quantity === undefined ? {} : {quantity: row.quantity / 1000})}))]));
  if (shift.tills?.length) {
    entries.payments = (entries.payments || []).filter(row => row.method !== "cash");
    delete entries.expenses;
  }
  restoreEntries(form, entries, shift.tills?.length ? ["upi", "card", "credit"] : undefined);
  form.dispatchEvent(new Event('change', {bubbles:true}));
}

async function openManagerRequests() {
  const requests = await api('/corrections');
  shell(`${heading('', 'Owner requests', 'If the owner asks about a shift, read the question and send your answer below.')}
    <div class="stack request-list">${requests.length ? requests.map(item => `<article class="card card-flow">
      <header class="section-head"><div><h2>Shift #${item.shift_id}</h2><p>${safe(item.requester)} · ${timestamp(item.requested_at)}</p></div>
        ${moneyBadge(item.resolved_at ? 'Closed' : item.responded_at ? 'Awaiting owner' : 'Please reply', item.resolved_at ? 'neutral' : item.responded_at ? 'positive' : 'warning')}</header>
      ${requestDetails(item)}
      ${!item.resolved_at && !item.responded_at ? `<form id="respond-${item.id}" class="business-form">${businessNote('Your answer and any corrected numbers', 'response', true, 1000)}${errorbox}<button class="primary">Send answer</button></form>` : ''}
    </article>`).join('') : `<section class="card empty-card">
      ${navigationIcon('requests')}<div><h2>No requests from the owner</h2><p>If the owner has a question about a shift, you’ll see it here.</p></div>
    </section>`}</div>`, 'requests');
  requests.forEach(item => { if (!item.resolved_at && !item.responded_at) bindForm('respond-' + item.id, async form => {
    await api('/corrections/' + item.id + '/respond', fields(form)); await openManagerRequests();
  }); });
}

async function openManagerPastShifts(day = ownerToday(), notice = "") {
  const slots = await api('/past-shifts?status=1&date=' + encodeURIComponent(day));
  const labels = {completed: "Completed", in_progress: "In progress", cancelled: "Cancelled"};
  const colors = {completed: "positive", in_progress: "warning", cancelled: ""};
  const row = record => `<div class="past-shift-row">
    <span class="money-badge ${colors[record.status]}">${labels[record.status]}</span>
    <small>Shift #${record.id}</small>
    ${record.status === 'in_progress' ? `<button id="resume-past-${record.id}" class="secondary" type="button">Resume shift</button>` : ""}
    ${record.status === 'completed' ? `<button id="edit-past-${record.id}" class="secondary" type="button">Edit entries</button>` : ""}
  </div>`;
  shell(`${heading('', 'Past shifts', 'Choose a date to add or edit shift entries.')}
    <section class="card card-flow manager-shift-setup">
      <form id="past-shift-date" class="business-form">
        ${dayPicker(day, true)}
        ${errorbox}<button class="primary">Show shifts</button>
      </form>
      <div class="record-list">${slots.map(slot => `<div class="business-record record-body past-shift-slot">
        <strong>${safe(managerShiftLabel(slot.shift_slot))}</strong>
        ${slot.records.map(row).join("")}
        ${slot.records.every(record => record.status === "cancelled") ? `<div class="past-shift-row">
          ${slot.records.length ? "" : '<span class="money-badge">Not started</span>'}
          <button id="add-past-${slot.shift_slot}" type="button" class="secondary">Add entries</button>
        </div>` : ""}
      </div>`).join('')}</div>
    </section>`, 'past-shifts');
  if (notice) showBusinessNotice(notice);
  bindDayPicker(() => document.getElementById('past-shift-date').requestSubmit());
  bindForm('past-shift-date', form => openManagerPastShifts(form.elements.date.value));
  for (const {shift_slot: slot} of slots) {
    const button = document.getElementById("add-past-" + slot);
    if (!button) continue;
    listen(button.id, async () => {
      const state = await api(managerSetupPath(day, slot));
      if (!button.isConnected) return;
      if (state.active) throw Error("Finish or cancel your open shift in My shift first.");
      showManager(state, {historyDay: day, selectedSlot: slot, startStep: 2});
    });
  }
  for (const shift of slots.flatMap(slot => slot.records)) {
    if (shift.status === 'in_progress') listen('resume-past-' + shift.id, async event => {
      const button = event.currentTarget;
      const state = await api('/shift?mode=personal');
      if (!button.isConnected) return;
      if (state.active?.id !== shift.id) return openManagerPastShifts(day);
      if (state.active.independent) return showManagerEntry(state.active);
      showManager(state);
    });
    if (shift.status === 'completed') listen('edit-past-' + shift.id, () => openManagerPastEntry(shift.id, day));
  }
}

async function openManagerPastEntry(id, day, notice = "") {
  const shift = await api('/past-shifts/' + id);
  const title = businessDay(shift.date) + ' · Shift #' + shift.id;
  shell(`${heading(title, 'Edit past entries', 'Choose the entry you want to change.')}
    <section class="card card-flow manager-shift-setup">
      <form id="past-shift-field" class="business-form">
        <label>Entry to edit<select name="field" required>
          <option value="">Choose an entry</option>
          ${Object.entries(shift.fields).map(([key, field]) => `<option value="${safe(key)}">${safe(field.label)}</option>`).join('')}
        </select></label>
        ${errorbox}<button class="primary">Next</button>
        <button id="back-past-date" class="secondary" type="button">Back</button>
      </form>
    </section>
    ${shift.edits.length ? `<section class="card card-flow manager-shift-setup"><h2>Edits you sent</h2>
      <div class="record-list">${shift.edits.map(edit => `<details class="business-record">
        <summary><span>${safe(JSON.parse(edit.response).label)}<small>${timestamp(edit.requested_at)}</small></span>
          ${moneyBadge(edit.resolved_at ? 'Reviewed' : 'Waiting for owner', edit.resolved_at ? 'neutral' : 'warning')}</summary>
        <div class="record-body">${requestDetails(edit)}</div>
      </details>`).join('')}</div></section>` : ''}`, 'past-shifts');
  if (notice) showBusinessNotice(notice);
  listen('back-past-date', () => openManagerPastShifts(day));
  bindForm('past-shift-field', form => showManagerPastEdit(shift, day, form.elements.field.value, title));
}

function showManagerPastEdit(shift, day, key, title) {
  const field = shift.fields[key];
  const input = field.scale ? numberField(field.scale === 3 ? 'Correct number (L)' : 'Correct number (₹)', 'value', {
    value: field.value === null ? undefined : decimal(field.value, 10 ** field.scale),
    min: decimal(field.minimum, 10 ** field.scale),
    step: field.scale === 3 ? '0.001' : '0.01', required: !field.optional,
  }) : `<label>Correct details<textarea name="value" maxlength="1000">${safe(field.value)}</textarea></label>`;
  shell(`${heading(title, 'Change an entry')}
    <section class="card card-flow manager-shift-setup">
      <h2>${safe(field.label)}</h2>
      <dl class="key-values"><div><dt>Saved value</dt><dd translate="no">${safe(managerEditValue(field.value, field.scale))}</dd></div></dl>
      <form id="past-shift-edit" class="business-form">
        ${input}
        ${businessNote('Why are you changing it?', 'reason', true, 500)}
        <p class="quiet">The owner will see your edit. The shift report stays as it was until the owner makes a correction.</p>
        ${errorbox}<button class="primary">Send edit to owner</button>
        <button id="back-past-entry" class="secondary" type="button">Back</button>
      </form>
    </section>`, 'past-shifts');
  listen('back-past-entry', () => openManagerPastEntry(shift.id, day));
  bindForm('past-shift-edit', async form => {
    await api('/past-shifts/' + shift.id, {...fields(form), field: key, before: field.value});
    if (form.isConnected) await openManagerPastEntry(shift.id, day, 'Edit sent to the owner.');
  });
}

function showBusinessNotice(message) {
  const notice = document.querySelector('#notice');
  if (notice) { notice.className = 'success'; notice.hidden = false; notice.textContent = message; }
}
function configuredTankStatus(fuel, item, tank) {
  if (!tank) return '<p class="quiet">Capacity not configured. Set usable capacity and low stock threshold in Operations.</p>';
  const percent = Math.max(0, Math.round(item.calculated / tank.capacity * 100));
  const warning = item.calculated > tank.capacity ? 'Above configured capacity' : item.calculated <= tank.low_level ? 'Low stock warning' : '';
  return `<p class="${warning ? 'discrepancy' : 'quiet'}">${percent}% of ${volume(tank.capacity)} capacity${warning ? ' · ' + warning : ''}</p>`;
}
function restoreEntries(form, entries, paymentMethods) {
  for (const [category, rows] of Object.entries(entries || {})) {
    const list = form.querySelector(`[data-entry-list="${category}"]`);
    if (!list || !Array.isArray(rows)) continue;
    list.textContent = '';
    for (const row of rows) {
      list.insertAdjacentHTML('beforeend', entryRow(category, paymentMethods));
      const element = list.lastElementChild;
      if (role === 'owner') bindContactFields(element);
      element.querySelectorAll('[data-field]').forEach(input => {
        if (row[input.dataset.field] !== undefined) input.value = row[input.dataset.field];
      });
    }
  }
}
