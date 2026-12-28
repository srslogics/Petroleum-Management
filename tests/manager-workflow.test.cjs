const {test}=require('node:test');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {mkdtemp,rm,mkdir,readFile}=require('node:fs/promises');
const {tmpdir}=require('node:os');
const path=require('node:path');
const {chromium,webkit,devices}=require('playwright');

async function interceptPost(page, path, response) {
  await page.evaluate(({path, response}) => {
    const fetch = window.fetch;
    window.restoreFetch = () => { window.fetch = fetch; };
    window.fetch = (url, options) => {
      if (String(url).endsWith(path) && options?.method === 'POST') {
        return response
          ? Promise.resolve(new Response(JSON.stringify({error:response.error}), {
            status:response.status, headers:{'Content-Type':'application/json'},
          }))
          : Promise.reject(new TypeError('Network connection lost'));
      }
      return fetch(url, options);
    };
  }, {path, response});
}

const restoreFetch = page => page.evaluate(() => window.restoreFetch?.());

const shiftChoice = (page, slot) => page.locator(`input[name="shift_slot"][value="${slot}"]`);
const shiftTimes = ['Shift 1 · 8 am to 2 pm', 'Shift 2 · 2 pm to 8 pm', 'Shift 3 · 8 pm to 8 am'];

async function resumeShift(page) {
  await page.locator('#setup-to-nozzles').click();
  await page.locator('#close-shift').waitFor();
}

const legacySteps = ['meters', 'testing', 'collections', 'expenses', 'notes', 'review'];
const tillSteps = ['meters', 'testing', 'collections', 'till', 'notes', 'review'];

async function managerPage(page, destination) {
  const form = page.locator('#close-shift');
  const steps = await form.locator('#manager-panel-till').count() ? tillSteps : legacySteps;
  let current = steps.indexOf(await form.getAttribute('data-step'));
  const target = steps.indexOf(destination);
  assert.ok(current >= 0 && target >= 0, destination);
  while (current !== target) {
    await page.locator(current < target ? '#manager-step-next' : '#manager-step-back').click();
    current += current < target ? 1 : -1;
    await page.locator(`#close-shift[data-step="${steps[current]}"]`).waitFor();
    assert.equal(await form.locator('.manager-panel:visible').count(), 1);
  }
}

async function managerTool(page, name) {
  const tools = page.locator('#manager-entry-tools');
  if (await tools.getAttribute('open') === null) await tools.locator(':scope > summary').click();
  await tools.getByRole('button', {name, exact:true}).click();
}

test('Manager entry drafts, simple totals, cash counter and final submission work on phones and desktop',async t=>{
  const dir=await mkdtemp(path.join(tmpdir(),'petroleum-outgoing-'));
  let origin,browser,logs='';
  const server=spawn(process.env.PYTHON||'python3',['-u','app.py','--port','0','--db',path.join(dir,'test.sqlite3')],{cwd:path.join(__dirname,'..'),env:{...process.env,RENDER:'',PETROLEUM_HOSTED:'',TURSO_DATABASE_URL:'',TURSO_AUTH_TOKEN:''},stdio:'pipe'});
  server.stdout.on('data',chunk=>{logs+=chunk;origin=logs.match(/listening at (http:\/\/127\.0\.0\.1:\d+)/)?.[1];});server.stderr.on('data',chunk=>{logs+=chunk;});
  t.after(async()=>{if(browser)await browser.close();server.kill();await new Promise(resolve=>server.exitCode!==null?resolve():server.once('exit',resolve));await rm(dir,{recursive:true,force:true});});
  for(let i=0;i<100&&!origin;i++){if(server.exitCode!==null)throw Error(logs);await new Promise(resolve=>setTimeout(resolve,100));}assert.ok(origin,logs);
  browser=await (process.env.MANAGER_TEST_WEBKIT==='1' ? webkit : chromium).launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000},serviceWorkers:'block'});const page=await context.newPage();page.setDefaultTimeout(15000);
  const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('requestfailed',r=>{if(['script','stylesheet','font'].includes(r.resourceType()))errors.push(r.url());});
  const login=await context.request.post(origin+'/api/manager/login',{data:{email:'manager@demo.local',password:'ManagerDemo123!'}});assert.equal(login.status(),200);
  await page.goto(origin+'/manager');await page.getByRole('heading',{name:'Choose your shift',exact:true}).waitFor();
  const openingStock = page.getByRole('region', {name:'Daily opening stock'});
  const enterStock = openingStock.getByRole('button', {name:'Enter opening stock',exact:true});
  await openingStock.getByText('Not entered yet', {exact:true}).waitFor();
  const desktopSummary = await openingStock.locator('.manager-stock-summary').boundingBox();
  const desktopAction = await enterStock.boundingBox();
  assert.ok(desktopAction.x >= desktopSummary.x + desktopSummary.width);
  await page.setViewportSize({width:320, height:900});
  assert.ok(await openingStock.evaluate(card => card.scrollWidth <= card.clientWidth + 1));
  await enterStock.click();
  const stockForm = page.locator('#manager-opening-stock-form');
  await stockForm.getByLabel('Petrol opening stock (L)').fill('1500.25');
  await stockForm.getByLabel('Diesel opening stock (L)').fill('2000');
  await stockForm.getByRole('button', {name:'Save daily opening stock',exact:true}).click();
  await openingStock.getByText('2 edits left',{exact:true}).waitFor();
  await openingStock.getByText('1,500.25 L', {exact:true}).waitFor();
  await openingStock.getByText('2,000 L', {exact:true}).waitFor();
  assert.ok(await openingStock.evaluate(card => card.scrollWidth <= card.clientWidth + 1));
  await page.setViewportSize({width:1440, height:1000});
  // An existing shift stays on the previous cash workflow until it is submitted.
  assert.equal((await context.request.post(origin + '/api/manager/shift', {
    data:{openings:{1:'100',2:'200'}},
  })).status(), 200);
  await page.reload();
  for (const name of shiftTimes) await page.getByRole('radio', {name, exact:true}).waitFor();
  assert.equal(await page.getByRole('radio', {checked:true}).count(), 1);
  assert.equal(await page.locator('input[name="shift_slot"]:disabled').count(), 2);
  assert.ok(!await page.getByRole('heading', {name:'Closing readings'}).isVisible());
  await page.getByRole('button', {name:'Resume shift', exact:true}).click();
  await page.getByRole('button', {name:'Choose your shift', exact:true}).click();
  await page.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  await resumeShift(page);
  assert.equal(await openingStock.count(), 0);
  assert.equal(await page.getByLabel('Credit (₹)',{exact:true}).count(),0);assert.equal(await page.getByLabel('Customer / account',{exact:true}).count(),0);
  await managerPage(page, 'review');await page.getByRole('button',{name:'Review entries',exact:true}).click();assert.equal(await page.getByLabel('P-01 closing reading (L)').evaluate(el=>el===document.activeElement),true);
  await page.getByLabel('P-01 closing reading (L)').fill('110');await page.getByLabel('D-01 closing reading (L)').fill('210');
  assert.equal(await page.locator('#manager-panel-meters input[name^="testing_"]').count(), 0);
  await managerPage(page, 'testing');
  await page.getByRole('heading', {name:'Testing fuel', exact:true}).waitFor();
  await page.getByLabel('Testing petrol (L)').fill('2.125');
  await page.getByLabel('Testing diesel (L)').fill('1.5');
  await managerPage(page, 'collections');await page.getByLabel('Cash collected (₹)',{exact:true}).fill('500');await page.getByLabel('UPI collected (₹)').fill('1000');await page.getByLabel('Card collected (₹)').fill('468');
  await page.getByRole('button',{name:'Count notes and coins',exact:true}).click();const cash=page.locator('#manager-cash-dialog');await cash.getByLabel('₹200 × quantity',{exact:true}).fill('2');await cash.getByLabel('₹50 × quantity',{exact:true}).fill('1');await cash.getByRole('button',{name:'Use counted total',exact:true}).click();assert.equal(await page.getByLabel('Actual cash counted (₹)',{exact:true}).inputValue(),'450.00');
  await page.getByText('Payment references (optional)',{exact:true}).click();let batches=page.locator('[data-entry-list="payments"]').locator('..');await batches.getByRole('button',{name:'Add entry',exact:true}).click();await batches.getByLabel('Payment method').selectOption('upi');await batches.getByLabel('Amount (₹)',{exact:true}).fill('1000');await batches.getByLabel('Receipt / transaction reference',{exact:true}).fill('UTR-1');assert.equal(await batches.getByLabel('Payment method').locator('option').count(),3);assert.equal(await page.getByLabel('Cash collected (₹)',{exact:true}).inputValue(),'500');assert.equal(await page.getByLabel('UPI collected (₹)').getAttribute('readonly'),'');
  assert.equal(await page.locator('.manager-panel').count(), 6);
  assert.ok(!await page.getByRole('heading', {name:'Fuel left in the tanks', exact:true}).isVisible());
  await page.getByText('More actions', {exact:true}).click();
  await page.getByText('Stock and delivery details (optional)', {exact:true}).click();
  await page.getByLabel('Petrol left in tank (litres)').fill('8000');
  await page.getByText('Add supplier or delivery slip details (optional)',{exact:true}).click();let section=page.locator('[data-entry-list="deliveries"]').locator('..');await section.getByRole('button',{name:'Add tanker delivery',exact:true}).click();await section.getByLabel('Quantity (L)',{exact:true}).fill('100');await section.getByLabel('Supplier / tanker',{exact:true}).fill('Fuel Supplier');await section.getByLabel('Invoice / challan number',{exact:true}).fill('CH-1');
  await managerPage(page, 'expenses');await page.getByText('Individual expenses (optional)',{exact:true}).click();section=page.locator('[data-entry-list="expenses"]').locator('..');await section.getByRole('button',{name:'Add entry',exact:true}).click();await section.getByLabel('Amount (₹)',{exact:true}).fill('50');await section.getByLabel('Paid to',{exact:true}).fill('Cleaner');await section.getByLabel('Expense description',{exact:true}).fill('Cleaning');await managerPage(page, 'notes');await page.getByLabel('Shift note (optional)',{exact:true}).fill('Check hose');
  await managerTool(page, 'Save now');await page.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  await page.evaluate(() => {
    const stepKey = Object.keys(sessionStorage).find(key => key.endsWith(':step'));
    sessionStorage.setItem(stepKey, 'deliveries');
  });
  page.on('dialog',d=>d.accept());await page.reload();await resumeShift(page);
  assert.equal(await page.locator('#close-shift').getAttribute('data-step'), 'expenses');
  assert.equal(await page.getByLabel('P-01 closing reading (L)').inputValue(),'110');assert.equal(await page.getByLabel('Expense description',{exact:true}).inputValue(),'Cleaning');await managerPage(page, 'notes');assert.equal(await page.getByLabel('Shift note (optional)',{exact:true}).inputValue(),'Check hose');
  // Offline edits survive a same-tab refresh/navigation, and reconnect saves them.
  await interceptPost(page, '/api/manager/shifts/1/draft');await page.getByLabel('Shift note (optional)',{exact:true}).fill('Offline note');await managerTool(page, 'Save now');await page.locator('#manager-save-status').getByText(/Saved only on this screen/).waitFor();
  await page.getByRole('button',{name:'Past shifts',exact:true}).click();
  await page.locator('#past-shifts:not([aria-busy])').waitFor();
  assert.equal(await page.getByLabel('Shift note (optional)',{exact:true}).inputValue(),'Offline note');
  await restoreFetch(page);await managerTool(page, 'Save now');await page.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  await interceptPost(page, '/api/manager/shifts/1/draft');await page.getByLabel('Shift note (optional)',{exact:true}).fill('Local unsaved note');await managerTool(page, 'Save now');await page.locator('#manager-save-status').getByText(/Saved only on this screen/).waitFor();await page.reload();await resumeShift(page);await managerPage(page, 'notes');assert.equal(await page.getByLabel('Shift note (optional)',{exact:true}).inputValue(),'Local unsaved note');await restoreFetch(page);await managerTool(page, 'Save now');await page.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  // A second editor is detected before stale data is submitted.
  const other=await context.newPage();other.on('dialog',d=>d.accept());await other.goto(origin+'/manager');await resumeShift(other);
  await page.getByLabel('Shift note (optional)',{exact:true}).fill('First tab note');await managerTool(page, 'Save now');await page.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  await managerPage(other, 'notes');await other.getByLabel('Shift note (optional)',{exact:true}).fill('Second tab note');await managerTool(other, 'Save now');await other.locator('#manager-save-status').getByText(/Someone else changed these entries/).waitFor();await other.getByRole('button',{name:'Load saved entries',exact:true}).click();await other.getByRole('dialog').getByRole('button',{name:'Load saved entries',exact:true}).click();await other.locator('#money-dialog').waitFor({state:'hidden'});await managerPage(other, 'notes');assert.equal(await other.getByLabel('Shift note (optional)',{exact:true}).inputValue(),'First tab note');await other.close();
  const capture=process.env.SCREENSHOT_DIR;if(capture)await mkdir(capture,{recursive:true});
  for(const width of [1440,390,320]){await page.setViewportSize({width,height:1000});for(const tab of legacySteps){await managerPage(page,tab);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),tab+' at '+width);}if(capture)await page.screenshot({path:path.join(capture,'manager-'+width+'.png'),fullPage:true});}
  // The owner has an independent session and can keep the report open while the manager works.
  const ownerContext = await browser.newContext();
  const owner = await ownerContext.newPage();
  const ownerErrors = [];
  owner.on('pageerror', error => ownerErrors.push(error.message));
  const ownerLogin = await ownerContext.request.post(origin + '/api/owner/login', {
    data: {email:'owner@demo.local', password:'OwnerDemo123!'},
  });
  assert.equal(ownerLogin.status(), 200);
  await owner.goto(origin + '/owner');
  await owner.getByRole('button', {name:'Daily report', exact:true}).click();
  await owner.getByText('No shifts were submitted for this business date.').waitFor();
  await managerPage(page, 'review');await page.getByRole('button',{name:'Review entries',exact:true}).click();const review=page.locator('#money-dialog');await review.getByRole('heading',{name:'Review shift entries',exact:true}).waitFor();await review.getByText('CH-1',{exact:false}).waitFor();await review.getByRole('button',{name:'Back to entries',exact:true}).click();assert.equal(await page.getByLabel('Shift note (optional)',{exact:true}).inputValue(),'First tab note');
  await managerPage(page, 'review');await page.getByRole('button',{name:'Review entries',exact:true}).click();if(capture)await page.screenshot({path:path.join(capture,'manager-review-320.png'),fullPage:true});await interceptPost(page, '/api/manager/shifts/1/submit', {status:503,error:'Temporary test failure. Try again.'});await review.getByRole('button',{name:'Submit shift closing',exact:true}).click();await review.locator('.form-error').getByText(/Temporary test failure/).waitFor();assert.equal(await page.getByLabel('Shift note (optional)',{exact:true}).inputValue(),'First tab note');await restoreFetch(page);await review.getByRole('button',{name:'Submit shift closing',exact:true}).click();await page.getByRole('heading',{name:'Open a shift',exact:true}).waitFor();assert.match(await page.locator('main').textContent(),/Shift #1 submitted/);
  const shift = await (await ownerContext.request.get(origin + '/api/owner/shifts/1')).json();
  assert.deepEqual(shift.collections, {cash:50000, upi:100000, card:46800, credit:0});
  assert.equal(shift.counted, 45000);
  assert.equal(shift.expenses, 5000);
  assert.equal(shift.entries.deliveries[0].reference, 'CH-1');
  assert.equal(shift.fuels.Petrol.physical, 8000000);
  assert.equal(shift.fuels.Petrol.testing_fuel, 2125);
  assert.equal(shift.fuels.Diesel.testing_fuel, 1500);
  assert.equal(shift.shift_note, 'First tab note');
  assert.equal(shift.cash_difference, 0);

  await owner.getByRole('button', {name:'Refresh report'}).click();
  await owner.locator('#daily-shift-1 > summary').waitFor();
  const fuelSales = owner.getByRole('region', {name:'Actual fuel sales', exact:true});
  await fuelSales.getByText('₹1,607.49', {exact:true}).waitFor();
  await fuelSales.getByText('7.875 L × ₹104.50/L', {exact:true}).waitFor();
  await fuelSales.getByText('₹822.94', {exact:true}).waitFor();
  await fuelSales.getByText('8.5 L × ₹92.30/L', {exact:true}).waitFor();
  await fuelSales.getByText('₹784.55', {exact:true}).waitFor();
  const daily = await (await ownerContext.request.get(origin + '/api/owner/daily-report?date=' + shift.business_date)).json();
  assert.equal(daily.sales, 160749);
  assert.equal(daily.litres, 16375);
  assert.equal(daily.testing_fuel, 3625);
  await owner.getByText('Petrol 2.125 L · Diesel 1.5 L', {exact:true}).waitFor();
  await owner.getByRole('region', {name:'Daily opening stock'}).getByText('1,500.25 L',{exact:true}).waitFor();
  assert.deepEqual(daily.payments, shift.collections);
  assert.deepEqual(daily.till, {opening_cash:0, expenses:5000, expected:45000, counted:45000, cash_difference:0, shortage:0, overage:0});
  assert.equal(daily.fuels.Petrol.closing_stock, daily.fuels.Petrol.opening_stock + 90000);
  assert.equal(daily.fuels.Petrol.physical.litres, 8000000);
  assert.deepEqual(daily.shifts[0].entries, shift.entries);
  await owner.getByRole('button', {name:'Share via WhatsApp'}).click();
  const share = owner.getByRole('dialog', {name:'Send with WhatsApp'});
  const message = await share.getByLabel('Message', {exact:true}).inputValue();
  assert.match(message, /Actual fuel sales: ₹1,607\.49 · 16\.375 L/);
  assert.match(message, /Cash counted: ₹450\.00 · Cash difference: ₹0\.00/);
  assert.ok(!message.includes('First tab note'));
  await share.getByRole('button', {name:'Close dialog'}).click();

  await owner.locator('#daily-shift-1 > summary').click();
  await owner.locator('#daily-shift-1').getByText('7.875 L × ₹104.50/L · ₹822.94', {exact:true}).waitFor();
  await owner.locator('#daily-shift-1').getByText('8.5 L × ₹92.30/L · ₹784.55', {exact:true}).waitFor();
  await owner.getByRole('button', {name:'Open shift #1 report', exact:true}).click();
  await owner.getByLabel('Review note').fill('Matched shift records');
  await owner.getByRole('button', {name:'Mark as reviewed'}).click();
  await owner.getByText('Matched shift records', {exact:true}).waitFor();
  await owner.locator('#back').click();
  await owner.locator('#daily-shift-1 > summary').waitFor();
  assert.equal(await owner.locator('#daily-shift-1').getAttribute('open'), '');
  const downloadEvent = owner.waitForEvent('download');
  await owner.getByRole('button', {name:'Export CSV'}).click();
  const download = await downloadEvent;
  assert.equal(download.suggestedFilename(), 'tuljai-petroleum-daily-' + shift.business_date + '.csv');
  const csv = await readFile(await download.path(), 'utf8');
  for (const line of [
    '"Actual sales (INR)","1607.49"',
    '"UPI (INR)","1000"',
    '"CH-1"',
    '"UTR-1"',
    '"First tab note"',
    '"Matched shift records","450","450"',
  ]) assert.ok(csv.includes(line), 'Missing CSV value: ' + line);
  // Export and print must not use the prior date's numbers while fetching a new date.
  await owner.evaluate(() => {
    const fetch = window.fetch;
    const gate = new Promise(resolve => { window.releaseReportDate = resolve; });
    window.fetch = async (url, options) => {
      if (String(url).includes('/daily-report?date=2020-01-01')) await gate;
      return fetch(url, options);
    };
    const date = document.getElementById('date');
    date.value = '2020-01-01';
    date.dispatchEvent(new Event('change', {bubbles:true}));
  });
  try {
    await owner.waitForFunction(() => document.querySelector('#export-day')?.disabled);
    assert.equal(await owner.getByRole('button', {name:'Print', exact:true}).isDisabled(), true);
    assert.equal(await owner.getByRole('button', {name:'Share via WhatsApp'}).isDisabled(), true);
  } finally {
    await owner.evaluate(() => window.releaseReportDate());
  }
  await owner.getByText('No shifts were submitted for this business date.').waitFor();
  assert.equal(await fuelSales.count(), 0);
  assert.equal(await owner.getByRole('button', {name:'Export CSV'}).isEnabled(), true);
  await owner.getByRole('button', {name:'Share via WhatsApp'}).click();
  assert.match(await share.getByLabel('Message', {exact:true}).inputValue(), /1 January 2020[\s\S]*No shifts were submitted/);
  await share.getByRole('button', {name:'Close dialog'}).click();
  await owner.getByRole('button', {name:'Today', exact:true}).click();
  await owner.locator('#daily-shift-1 > summary').waitFor();
  assert.equal(await owner.getByLabel('Business date').inputValue(), shift.business_date);
  await owner.getByRole('button', {name:'Overview', exact:true}).click();
  await owner.getByRole('button', {name:'Open shift 1 report'}).waitFor();
  assert.match(await owner.getByRole('region', {name:'Daily fuel sales'}).textContent(), /1,607\.49/);
  // Two signed-in managers handle separate nozzles and their own cash during the same shift.
  for (const [id, code] of [[1, 'M1-N1'], [2, 'M1-N2']]) {
    assert.equal((await ownerContext.request.post(origin + '/api/owner/settings', {data:{rename_nozzle:{id, code}}})).status(), 200);
  }
  await owner.getByRole('button', {name:'Settings', exact:true}).click();
  const nozzleForm = owner.locator('#nozzle');
  for (const [name, code, fuel] of [['M3', 'M2-N1', 'Petrol'], ['High-flow pump', 'M2-N2', 'Diesel']]) {
    await owner.getByLabel('Machine name', {exact:true}).fill(name);
    await owner.getByRole('button', {name:'Add machine', exact:true}).click();
    await owner.getByRole('status').getByText('Machine added.').waitFor();
    await nozzleForm.getByLabel('Nozzle code').fill(code);
    await nozzleForm.getByLabel('Fuel', {exact:true}).selectOption(fuel);
    await nozzleForm.getByLabel('Machine', {exact:true}).selectOption({label:name});
    await nozzleForm.getByRole('button', {name:'Add nozzle', exact:true}).click();
    await owner.getByRole('status').getByText('Nozzle added.').waitFor();
  }
  await page.reload();
  await page.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  assert.ok(!await page.getByRole('heading', {name:'Opening readings', exact:true}).isVisible());
  for (const name of shiftTimes) {
    const choice = page.getByRole('radio', {name, exact:true});
    await choice.waitFor();
    assert.ok(await choice.isEnabled());
  }
  await shiftChoice(page, '3').check();
  const secondCredentials = {identifier:'9000000003', password:'AnotherManagerPass!'};
  assert.equal((await ownerContext.request.post(origin + '/api/owner/managers', {
    data:{name:'Ravi Kumar', phone:secondCredentials.identifier, password:secondCredentials.password},
  })).status(), 200);
  const phone = process.env.MANAGER_TEST_WEBKIT === '1' ? devices['iPhone 13'] : devices['Pixel 7'];
  const secondContext = await browser.newContext({...phone, deviceScaleFactor:1, serviceWorkers:'block'});
  const second = await secondContext.newPage();
  second.setDefaultTimeout(15000);
  second.on('pageerror', error => errors.push(error.message));
  await second.goto(origin + '/manager');
  const language = second.getByLabel('Language / भाषा', {exact:true});
  await language.selectOption('hi');
  await second.getByRole('heading', {name:'लॉग इन करें', exact:true}).waitFor();
  await second.getByLabel('मोबाइल नंबर या ईमेल', {exact:true}).fill(secondCredentials.identifier);
  await language.selectOption('mr');
  assert.equal(await second.getByLabel('मोबाइल नंबर किंवा ईमेल', {exact:true}).inputValue(), secondCredentials.identifier);
  assert.equal(await second.locator('html').getAttribute('lang'), 'mr');
  await language.selectOption('en');
  await second.getByLabel('Mobile number or email').fill(secondCredentials.identifier);
  await second.getByLabel('Password', {exact:true}).fill(secondCredentials.password);
  await second.getByRole('button', {name:'Sign in', exact:true}).click();
  await second.getByRole('heading', {name:'Open a shift', exact:true}).waitFor();
  // Keep exercising a shared shift created by the previous app.
  const oldShift = await context.request.post(origin + '/api/manager/shift', {
    data:{opening_cash:100, allow_pending_openings:true, shift_slot:3},
  });
  assert.equal(oldShift.status(), 200, await oldShift.text());
  await page.reload();
  await page.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();

  await page.getByRole('button', {name:'Choose nozzles', exact:true}).click();
  await page.getByRole('heading', {name:'Choose your machines and nozzles', exact:true}).waitFor();
  assert.ok(await page.getByRole('button', {name:'Enter opening readings', exact:true}).isDisabled());
  await page.locator('[data-setup-step="2"]').getByText('M1 · Machine 1', {exact:true}).click();
  await page.getByRole('checkbox', {name:'M1-N1 · MS (Petrol)', exact:true}).check();
  await page.getByRole('checkbox', {name:'M1-N2 · HSD (Diesel)', exact:true}).check();
  await page.locator('[data-setup-step="2"]').getByText('M3', {exact:true}).click();
  await page.getByRole('checkbox', {name:'M2-N1 · MS (Petrol)', exact:true}).check();
  await page.getByRole('button', {name:'Enter opening readings', exact:true}).click();
  assert.ok(!await page.locator('[name="opening_4"]').isVisible());
  await page.getByRole('button', {name:'Join open shift', exact:true}).click();
  assert.equal(await page.locator('[name="opening_3"]').evaluate(input => input === document.activeElement), true);
  await page.locator('[name="opening_3"]').fill('700.25');
  await page.getByRole('button', {name:'Back', exact:true}).click();
  await page.getByRole('button', {name:'Enter opening readings', exact:true}).click();
  assert.equal(await page.locator('[name="opening_3"]').inputValue(), '700.25');

  assert.equal(await page.locator('[name=opening_cash]').count(), 0);
  await page.getByRole('button', {name:'Join open shift', exact:true}).click();
  await page.getByRole('heading', {name:'Shift entries', exact:true}).waitFor();
  await page.getByText(/^Shift 3 · 8 pm to 8 am/).waitFor();
  const startedShift = await (await context.request.get(origin + '/api/manager/shift')).json();
  assert.equal(startedShift.active.shift_slot, 3);
  assert.deepEqual(startedShift.active.my_nozzle_ids, [1, 2, 3]);
  assert.deepEqual(startedShift.active.nozzles.map(nozzle => nozzle.opening), [110000,210000,700250,null]);
  assert.equal(await page.getByLabel('M1-N1 closing reading (L)').inputValue(), '');
  assert.equal(await page.evaluate(() => Object.keys(sessionStorage).filter(k => k.startsWith('tuljai-draft:') && k.endsWith(':1')).length), 0);

  const secondTill = second.locator('#money-dialog');
  const oldTill = await secondContext.request.post(origin + '/api/manager/shifts/2/tills', {
    data:{action:'open', opening_cash:200},
  });
  assert.equal(oldTill.status(), 200, await oldTill.text());
  await second.reload();
  await second.getByText('The station shift is already open.', {exact:false}).waitFor();
  assert.ok(await shiftChoice(second, '3').isChecked());
  await second.getByRole('button', {name:'Choose nozzles', exact:true}).click();
  await language.selectOption('hi');
  await second.getByRole('heading', {name:'अपनी मशीन और नोज़ल चुनें', exact:true}).waitFor();
  await language.selectOption('en');
  await second.locator('[data-setup-step="2"]').getByText('High-flow pump', {exact:true}).click();
  await second.getByRole('checkbox', {name:'M2-N2 · HSD (Diesel)', exact:true}).check();
  await second.getByRole('button', {name:'Enter opening readings', exact:true}).click();
  assert.ok(!await second.locator('[name="opening_1"]').isVisible());
  await second.locator('[name="opening_4"]').fill('800.5');
  await language.selectOption('mr');
  await second.getByRole('heading', {name:'सुरुवातीची मीटर रीडिंग', exact:true}).waitFor();
  assert.equal(await second.locator('[name="opening_4"]').inputValue(), '800.5');
  await language.selectOption('en');

  assert.equal(await second.locator('[name=opening_cash]').count(), 0);
  await second.getByRole('button', {name:'Join open shift', exact:true}).click();
  await second.getByRole('heading', {name:'Shift entries', exact:true}).waitFor();
  await managerPage(second, 'till');
  await second.getByText('Your till is open.', {exact:true}).waitFor();
  await managerPage(second, 'meters');

  await owner.getByRole('button', {name:'Operations', exact:true}).click();
  const openShift = owner.getByRole('region', {name:'Current open shift'});
  await openShift.getByRole('heading', {name:'Manager tills'}).waitFor();
  await openShift.getByText('Asha Patil', {exact:true}).waitFor();
  await openShift.getByText('Ravi Kumar', {exact:true}).waitFor();
  await openShift.getByText('Recorded by Ravi Kumar', {exact:true}).waitFor();
  await managerTool(second, 'Read a receipt or delivery slip');
  await secondTill.getByLabel('Document type').selectOption('expense');
  await secondTill.getByLabel('Paste document text').fill('Paid to: Cleaner\nReceipt: RCPT-TILL-2\nTotal: 10.00');
  await secondTill.getByRole('button', {name:'Extract for review', exact:true}).click();
  await secondTill.getByRole('button', {name:'Add to My till', exact:true}).click();
  await secondTill.getByRole('heading', {name:'My till', exact:true}).waitFor();
  assert.equal(await secondTill.getByLabel('Till expenses (₹)', {exact:true}).inputValue(), '10.00');
  await secondTill.getByRole('button', {name:'Save till', exact:true}).click();
  await secondTill.waitFor({state:'hidden'});

  // Managers save different closing readings and collections without overwriting each other.
  await second.getByLabel('M2-N2 closing reading (L)').fill('800.5');
  await managerPage(second, 'collections');
  await second.getByLabel('UPI collected (₹)').fill('1200');
  await second.getByLabel('HP Pay collected (₹)').fill('170');
  await second.getByLabel('DT Plus collected (₹)').fill('30.25');
  await managerTool(second, 'Save now');
  await second.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  await page.getByLabel('M1-N1 closing reading (L)').fill('120');
  await page.getByLabel('M1-N2 closing reading (L)').fill('220');
  await page.getByLabel('M2-N1 closing reading (L)').fill('700.25');
  await managerTool(page, 'Save now');
  await page.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  await managerPage(page, 'collections');
  assert.equal(await page.getByLabel('UPI collected (₹)').inputValue(), '1200');
  assert.equal(await page.getByLabel('HP Pay collected (₹)').inputValue(), '170');
  assert.equal(await page.getByLabel('DT Plus collected (₹)').inputValue(), '30.25');
  await managerTool(page, 'Refresh shift');
  assert.equal(await page.locator('[name="closing_4"]').inputValue(), '800.5');
  await managerTool(second, 'Refresh shift');
  await second.locator('#manager-save-status').getByText('Saved entries are up to date.').waitFor();
  await managerPage(second, 'meters');
  assert.equal(await second.locator('[name="closing_2"]').inputValue(), '220');

  // Separate fields merge. Two edits to the same figure require a choice.
  await page.getByLabel('UPI collected (₹)').fill('1220');
  await managerTool(page, 'Save now');
  await page.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  await managerPage(second, 'collections');
  await second.getByLabel('UPI collected (₹)').fill('1230');
  await managerTool(second, 'Save now');
  await second.locator('#manager-save-status').getByText(/Someone else changed these entries/).waitFor();
  assert.equal(await second.getByLabel('UPI collected (₹)').inputValue(), '1230');
  await second.getByRole('button', {name:'Load saved entries', exact:true}).click();
  await secondTill.getByRole('button', {name:'Load saved entries', exact:true}).click();
  await secondTill.waitFor({state:'hidden'});
  await managerPage(second, 'collections');
  assert.equal(await second.getByLabel('UPI collected (₹)').inputValue(), '1220');

  await managerPage(page, 'collections');
  await page.getByRole('heading', {name:'UPI, card, HP Pay and DT Plus', exact:true}).waitFor();
  assert.equal(await page.getByLabel('Cash from customers (₹)', {exact:true}).count(), 0);
  await managerPage(page, 'review');await page.getByRole('button', {name:'Review my work', exact:true}).click();
  await page.locator('#close-shift .form-error').getByText('Open My till and close your till before finishing.', {exact:true}).waitFor();

  await Promise.all([page, second].map(async tab => {
    await managerPage(tab, 'till');
    await tab.getByRole('button', {name:'My till', exact:true}).click();
  }));
  assert.equal(await review.getByLabel('Cash from customers (₹)', {exact:true}).count(), 0);
  assert.equal(await review.locator('[name=opening_cash]').count(), 0);

  await review.getByLabel('Till expenses (₹)', {exact:true}).fill('50');
  await review.getByRole('button', {name:'Next', exact:true}).click();
  await review.getByRole('button', {name:'Count notes and coins'}).click();
  const personalCount = page.locator('#manager-cash-dialog');
  await personalCount.getByLabel('₹500 × quantity', {exact:true}).fill('1');
  await personalCount.getByLabel('Other cash (₹)', {exact:true}).fill('45');
  await personalCount.getByRole('button', {name:'Use counted total', exact:true}).click();
  assert.equal(await review.getByLabel('Cash counted at the end (₹)', {exact:true}).inputValue(), '545.00');
  assert.equal(await review.getByText('Expected cash', {exact:true}).count(), 0);
  assert.equal(await review.getByText('Difference', {exact:true}).count(), 0);

  assert.equal(await secondTill.getByLabel('Till expenses (₹)', {exact:true}).inputValue(), '10.00');
  await secondTill.getByRole('button', {name:'Next', exact:true}).click();
  await secondTill.getByLabel('Cash counted at the end (₹)', {exact:true}).fill('445');
  assert.ok(await second.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  if (capture) await second.screenshot({path:path.join(capture,'manager-own-till-phone.png')});
  await interceptPost(second, '/api/manager/shifts/2/tills');
  await secondTill.getByRole('button', {name:'Save till', exact:true}).click();
  await secondTill.locator('.form-error').getByText(/./).waitFor();
  await restoreFetch(second);
  await second.reload();
  await resumeShift(second);
  await second.getByRole('button', {name:'My till', exact:true}).click();
  await secondTill.getByText('Unsaved entries restored from this tab.', {exact:true}).waitFor();

  await secondTill.getByRole('button', {name:'Next', exact:true}).click();
  assert.equal(await secondTill.getByLabel('Cash counted at the end (₹)', {exact:true}).inputValue(), '445');
  await Promise.all([review, secondTill].map(drawer => drawer.getByRole('button', {name:'Close till', exact:true}).click()));
  await Promise.all([review, secondTill].map(drawer => drawer.waitFor({state:'hidden'})));
  await openShift.getByRole('button', {name:'Refresh status'}).click();
  await openShift.getByText('Closed', {exact:true}).first().waitFor();
  assert.equal(await openShift.getByText('Closed', {exact:true}).count(), 2);

  // The picker is private to each manager and keeps shared readings available for submission.
  await managerPage(page, 'meters');
  await page.getByRole('button', {name:'My nozzles', exact:true}).click();
  const fourthMachine = review.locator('[data-machine-nozzles]').filter({has:page.getByRole('heading', {name:'High-flow pump', exact:true})});
  assert.ok(!await fourthMachine.getByRole('checkbox', {name:'M2-N2 · HSD (Diesel)', exact:true}).isChecked());
  await review.getByRole('button', {name:'Save my nozzles'}).click();
  await review.waitFor({state:'hidden'});
  await page.getByLabel('M2-N2 closing reading (L)').waitFor({state:'hidden'});
  assert.equal(await page.getByRole('heading', {name:'High-flow pump', exact:true}).count(), 0);
  await page.reload();
  await resumeShift(page);
  await page.getByText('3 selected', {exact:true}).waitFor();
  await page.getByLabel('M2-N2 closing reading (L)').waitFor({state:'hidden'});
  const one = await (await context.request.get(origin + '/api/manager/shift')).json();
  const two = await (await secondContext.request.get(origin + '/api/manager/shift')).json();
  assert.deepEqual(one.active.my_nozzle_ids, [1, 2, 3]);
  assert.deepEqual(two.active.my_nozzle_ids, [4]);
  const shiftLanguage = page.getByLabel('Language / भाषा', {exact:true});
  await shiftLanguage.selectOption('hi');
  await page.getByRole('button', {name:'मेरे नोज़ल', exact:true}).waitFor();
  assert.equal(await page.getByLabel('M1-N1 आखिरी रीडिंग (लीटर)', {exact:true}).inputValue(), '120');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Hindi shift at 320px');
  await shiftLanguage.selectOption('mr');
  await page.reload();
  await page.getByRole('radio', {name:'शिफ्ट 3 · रात्री 8 ते सकाळी 8', exact:true}).waitFor();
  await resumeShift(page);
  await page.getByRole('button', {name:'माझे नोझल', exact:true}).waitFor();
  assert.equal(await shiftLanguage.inputValue(), 'mr');
  assert.equal(await page.getByLabel('M1-N1 शेवटचे रीडिंग (लिटर)', {exact:true}).inputValue(), '120');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'Marathi shift at 320px');
  await shiftLanguage.selectOption('en');
  await page.getByRole('button', {name:'My nozzles', exact:true}).waitFor();
  // Leave another nozzle's closing reading missing. The manager can still finish their own work.
  let meterState = await (await ownerContext.request.get(origin + '/api/owner/shifts/2/meters')).json();
  assert.equal((await ownerContext.request.post(origin + '/api/owner/shifts/2/meters', {
    data:{version:meterState.version, closings:{4:''}},
  })).status(), 200);
  await managerPage(page, 'review');await page.getByRole('button', {name:'Review my work', exact:true}).click();
  await review.getByRole('heading', {name:'Review my work'}).waitFor();
  assert.equal(await review.getByRole('rowheader', {name:'M2-N2', exact:true}).count(), 0);
  await review.getByRole('button', {name:'Finish my work'}).click();
  await page.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  await page.getByRole('heading', {name:'Open a shift', exact:true}).waitFor();
  await page.reload();
  await page.getByRole('heading', {name:'Open a shift', exact:true}).waitFor();
  await shiftChoice(page, '2').check();
  assert.equal((await (await context.request.get(origin + '/api/manager/shift')).json()).active.id, 2);
  await openShift.getByRole('button', {name:'Review and close shift'}).click();
  const closingReview = owner.getByRole('dialog', {name:'Review station shift'});
  await closingReview.getByText('Add meter readings for M2-N2', {exact:false}).waitFor();
  assert.ok(await closingReview.getByRole('button', {name:'Close station shift', exact:true}).isDisabled());
  await closingReview.getByRole('button', {name:'Close dialog'}).click();
  await openShift.getByRole('button', {name:'Enter closing meter readings'}).click();
  const ownerMeters = owner.getByRole('dialog', {name:'Closing meter readings'});
  await ownerMeters.getByLabel('M2-N2 closing reading (L)', {exact:true}).fill('800.5');
  await ownerMeters.getByRole('button', {name:'Save closing readings', exact:true}).click();
  await ownerMeters.waitFor({state:'hidden'});
  await openShift.getByRole('button', {name:'Review and close shift'}).click();
  await closingReview.getByRole('button', {name:'Close station shift', exact:true}).click();
  await owner.getByText('Station shift closed. It is now in the Daily report.').waitFor();
  await page.getByRole('heading', {name:'Open a shift', exact:true}).waitFor();
  assert.ok(await shiftChoice(page, '2').isChecked());
  await owner.getByRole('button', {name:'Daily report', exact:true}).click();
  const secondShiftPanel = owner.locator('#daily-shift-2');
  const secondShiftSummary = secondShiftPanel.locator('summary').first();
  await secondShiftSummary.waitFor({state:'attached'});
  // Two submissions can share a time slot, depending on the station clock.
  const slot = owner.locator('details[id^="slot-"]:not([open])').filter({has:secondShiftPanel});
  if (await slot.count()) await slot.locator(':scope > summary').click();
  await secondShiftSummary.waitFor();
  const dayPayments = owner.locator('#day-reconciliation');
  assert.equal(await dayPayments.getAttribute('open'), null);
  await dayPayments.locator('summary').click();
  await dayPayments.getByRole('heading', {name:'Payments recorded', exact:true}).waitFor();
  const reconciliation = dayPayments.getByRole('region', {name:'Cash counted at close'});
  await reconciliation.getByText('₹300.00', {exact:true}).waitFor();
  await reconciliation.getByText('Cash shortages', {exact:true}).waitFor();
  await reconciliation.getByText('Cash overages', {exact:true}).waitFor();
  assert.equal(await reconciliation.getByText('Net difference (counted − expected)', {exact:true}).count(), 0);
  await dayPayments.locator('summary').click();
  assert.match(await secondShiftSummary.textContent(), /Shift 3.*8 pm to 8 am/s);
  assert.equal(await secondShiftPanel.getAttribute('open'), null);
  await secondShiftSummary.click();
  const pump = secondShiftPanel.locator('details').filter({has:owner.locator('summary').getByText('High-flow pump', {exact:true})});
  await pump.locator('summary').click();
  await pump.getByRole('row', {name:/M2-N2.*800.5 L/}).waitFor();
  assert.equal(await pump.getByRole('row', {name:/M1-N1/}).count(), 0);
  await secondShiftPanel.getByText('Cash by till', {exact:true}).click();
  const table = secondShiftPanel.getByRole('region', {name:'Cash by till'}).getByRole('table');
  await table.getByRole('row', {name:/Asha Patil.*Not independently checked/}).waitFor();
  await table.getByRole('row', {name:/Ravi Kumar.*Not independently checked/}).waitFor();
  const shiftTwo = await (await ownerContext.request.get(origin + '/api/owner/shifts/2')).json();
  assert.equal(shiftTwo.shift_slot, 3);
  assert.deepEqual(shiftTwo.fleet_payments, {hp_pay:17000, dt_plus:3025});
  assert.equal(shiftTwo.collection_total, 241025);
  assert.equal(shiftTwo.collections.cash, 99000);
  assert.ok(shiftTwo.tills.every(till => till.cash_from_count && till.cash === till.counted));
  const secondDaily = await (await ownerContext.request.get(origin + '/api/owner/daily-report?date=' + shiftTwo.business_date)).json();
  assert.deepEqual(secondDaily.fleet_payments, shiftTwo.fleet_payments);
  assert.equal(secondDaily.receipts, 437825);
  const tillCsvEvent = owner.waitForEvent('download');
  await owner.getByRole('button', {name:'Export CSV'}).click();
  const tillCsv = await readFile(await (await tillCsvEvent).path(), 'utf8');
  assert.ok(tillCsv.includes('"HP Pay (INR)","170"'));
  assert.ok(tillCsv.includes('"DT Plus (INR)","30.25"'));
  assert.ok(tillCsv.includes('"2","Shift 3 · 8 pm to 8 am","High-flow pump","M2-N2","Diesel","800.5","800.5","0"'));
  await owner.evaluate(() => window.dispatchEvent(new Event('beforeprint')));
  assert.equal(await owner.locator('#daily-shift-1').getAttribute('open'), '');
  await owner.evaluate(() => window.dispatchEvent(new Event('afterprint')));
  assert.equal(await owner.locator('#daily-shift-1').getAttribute('open'), null);
  assert.equal(await secondShiftPanel.getAttribute('open'), '');
  await owner.setViewportSize({width:320, height:900});
  assert.ok(await owner.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'expanded shift at 320px');
  if (capture) await owner.screenshot({path:path.join(capture,'daily-report-expanded-320.png'),fullPage:true});
  await owner.setViewportSize({width:1280, height:900});
  if (capture) await owner.screenshot({path:path.join(capture,'daily-report-expanded-1280.png'),fullPage:true});
  assert.ok(tillCsv.includes('"2","Asha Patil","100","545","50","","545",""'));
  assert.ok(tillCsv.includes('"2","Ravi Kumar","200","445","10","","445",""'));
  await owner.getByRole('button', {name:'Open shift #2 report', exact:true}).click();
  await owner.getByRole('button', {name:'Correct report figures'}).click();
  await owner.getByLabel('Reason for correcting this report').fill('Recounted first till');
  await owner.getByRole('group', {name:'Asha Patil', exact:true}).getByLabel('Closing cash count (₹)').fill('550');
  assert.equal(await owner.getByLabel('HP Pay (₹)', {exact:true}).inputValue(), '170');
  await owner.getByLabel('HP Pay (₹)', {exact:true}).fill('180');
  await owner.getByRole('button', {name:'Save report correction'}).click();
  await owner.getByText('Correction saved. Original report retained.').waitFor();
  const corrected = await (await ownerContext.request.get(origin + '/api/owner/shifts/2')).json();
  assert.deepEqual(corrected.fleet_payments, {hp_pay:18000, dt_plus:3025});
  assert.equal(corrected.collection_total, shiftTwo.collection_total + 1500);
  await owner.getByText('Correction by Rohan Deshmukh', {exact:true}).click();
  await owner.getByRole('row', {name:/Asha Patil.*closing cash count.*545.*550/}).waitFor();
  await owner.getByRole('row', {name:/HP Pay collections.*170.*180/}).waitFor();

  // An entries page that was left open should return to shift choice when the owner closes it.
  const next = await (await context.request.post(origin + '/api/manager/shift', {data:{openings:{}}})).json();
  await page.reload();
  await resumeShift(page);
  const statusPath = origin + '/api/manager/shifts/' + next.id + '/status';
  assert.deepEqual(await (await context.request.get(statusPath)).json(), {submitted:false, finished:false, cancelled:false});
  const closings = Object.fromEntries(next.nozzles.map(nozzle => [nozzle.id, String(nozzle.opening / 1000)]));
  const ownerSubmit = await ownerContext.request.post(origin + '/api/owner/shifts/' + next.id + '/submit', {
    data:{closings, collections:{}, counted:'0'},
  });
  assert.equal(ownerSubmit.status(), 200);
  assert.deepEqual(await (await context.request.get(statusPath)).json(), {submitted:true, finished:false, cancelled:false});
  await page.evaluate(() => window.dispatchEvent(new Event('focus')));
  await page.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  await page.getByText('The previous shift has already been submitted.', {exact:true}).waitFor();

  async function openPersonalShift(tab, machine, nozzle, slot, opening) {
    await shiftChoice(tab, slot).check();
    await tab.getByRole('button', {name:'Choose nozzles', exact:true}).click();
    await tab.locator('[data-setup-step="2"]').getByText(machine, {exact:true}).click();
    await tab.getByRole('checkbox', {name:nozzle, exact:true}).check();
    assert.equal(await tab.locator('.setup-selection').textContent(),'1 selected');
    await tab.getByRole('button', {name:'Enter opening readings', exact:true}).click();
    assert.equal(await tab.locator('.step-meter progress').getAttribute('value'),'3');
    const reading = tab.getByRole('spinbutton', {name:'Opening reading (L)', exact:true});
    assert.equal(await reading.inputValue(), '');
    await tab.getByText('Previous closing reading', {exact:true}).locator('..').filter({visible: true}).waitFor();
    await tab.getByRole('button', {name:'Open shift', exact:true}).click();
    assert.ok(await reading.isVisible(), 'A manual reading is required');
    await reading.fill(opening);
    await tab.getByRole('button', {name:'Refresh readings', exact:true}).click();
    await tab.getByText('Latest opening readings loaded.', {exact:true}).waitFor();
    assert.equal(await reading.inputValue(), opening);
    assert.equal(await tab.locator('[name=opening_cash]').count(), 0);
    await tab.getByRole('button', {name:'Open shift', exact:true}).click();
    await tab.getByRole('heading', {name:'Shift entries', exact:true}).waitFor();
  }

  await second.reload();
  await second.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  await openPersonalShift(page, 'M1 · Machine 1', 'M1-N1 · MS (Petrol)', '1', '120');
  await openPersonalShift(second, 'High-flow pump', 'M2-N2 · HSD (Diesel)', '1', '800.5');
  await page.getByLabel('M1-N1 closing reading (L)').fill('125');
  assert.equal(await page.locator('#manager-opening-stock').count(),0);
  const advance = page.locator('#manager-step-next');
  await page.getByLabel('Testing petrol (L)').fill('6');
  await advance.click();
  await page.getByText('Testing fuel cannot exceed the meter litres.').waitFor();
  await page.getByLabel('Testing petrol (L)').fill('1');
  await advance.click();
  await page.getByText('Step 2 of 3').waitFor();
  await page.getByLabel('UPI collected (₹)').fill('200');
  await page.getByLabel('Till expenses (₹)').fill('12');
  await page.getByRole('button', {name:'Add credit sale'}).click();
  await page.getByLabel('Customer name').fill('Test Fleet');
  await page.getByLabel('Credit amount (₹)').fill('100.50');
  await advance.click();
  assert.ok(await page.locator('[name=counted]').isVisible());
  await page.getByLabel('Cash counted at the end (₹)').fill('0');
  await advance.click();
  await page.getByText('Step 3 of 3').waitFor();
  await page.locator('#personal-summary').getByText('₹200.00').waitFor();
  await page.locator('#personal-summary').getByText('₹100.50').waitFor();
  await page.locator('#manager-step-back').click();
  await page.getByLabel('Cash counted at the end (₹)').fill('50');
  await advance.click();
  await page.locator('#personal-summary').getByText('₹50.00').waitFor();
  const staleTab = await context.newPage();
  await staleTab.goto(origin + '/manager');
  await resumeShift(staleTab);
  assert.equal(await staleTab.locator('[name=counted]').inputValue(),'50');
  assert.equal(await staleTab.getByLabel('Customer name').inputValue(), 'Test Fleet');
  await page.getByRole('button', {name:'Submit shift', exact:true}).click();
  await page.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  await staleTab.evaluate(() => window.dispatchEvent(new Event('focus')));
  await staleTab.getByRole('heading', {name:'Choose your shift', exact:true}).waitFor();
  await staleTab.close();
  const pending = await (await ownerContext.request.get(origin + '/api/owner/business/money')).json();
  assert.ok(pending.pending_credits.some(row => row.party === 'Test Fleet' && row.amount === 10050));
  await openPersonalShift(page, 'M1 · Machine 1', 'M1-N1 · MS (Petrol)', '2', '126.25');
  await page.getByText('Opening 126.25 L', {exact:false}).waitFor();
  const cancelShift = page.getByRole('button', {name:'Cancel shift',exact:true});
  await cancelShift.click();
  await page.getByRole('button',{name:'Keep shift'}).click();
  await page.getByRole('button',{name:'Choose your shift',exact:true}).click();
  await page.getByRole('button',{name:'Resume shift',exact:true}).waitFor();
  await cancelShift.click();
  const confirmCancel = page.getByRole('button',{name:'Confirm cancellation'});
  await confirmCancel.click();
  const reason = page.getByLabel('Reason for cancellation');
  assert.ok(await reason.isVisible());
  await reason.fill('Wrong shift <2>');
  await confirmCancel.click();
  await page.getByText('Shift cancelled. The nozzles are available again.').waitFor();
  assert.equal(await page.getByRole('radio',{disabled:false}).count(),3);
  await openPersonalShift(page, 'M1 · Machine 1', 'M1-N1 · MS (Petrol)', '2', '125');
  await page.getByLabel('M1-N1 closing reading (L)').fill('135');
  await advance.click();
  await page.getByLabel('Cash counted at the end (₹)').fill('500');
  await advance.click();
  await page.getByText('Step 3 of 3').waitFor();
  await cancelShift.click();
  await reason.fill('Wrong time');
  await confirmCancel.click();
  const mistake = page.getByRole('checkbox', {name:/I entered these details by mistake/});
  await mistake.waitFor();
  await confirmCancel.click();
  assert.ok(await mistake.isVisible());
  await mistake.check();
  await confirmCancel.click();
  await page.getByText('Shift cancelled. The nozzles are available again.').waitFor();
  await second.getByRole('heading', {name:'Shift entries', exact:true}).waitFor();
  await owner.getByRole('button', {name:'Operations', exact:true}).click();
  const cancellations = owner.getByRole('region',{name:'Cancelled shifts'});
  await cancellations.getByText('Cancelled with draft entries').click();
  await cancellations.getByText('500', {exact:true}).waitFor();
  await cancellations.locator('summary').last().click();
  await cancellations.getByText('Wrong shift <2>',{exact:true}).waitFor();
  const reconciliationCard = owner.getByRole('region', {name:'Ready to reconcile'});
  await reconciliationCard.getByText('Asha Patil', {exact:true}).waitFor();
  await reconciliationCard.getByRole('button', {name:'Reconcile shift', exact:true}).click();
  await owner.getByRole('button', {name:'Close station shift', exact:true}).click();
  await owner.getByText('Station shift closed. It is now in the Daily report.').waitFor();
  // Send a bill from a phone and open the original from the owner's list.
  await page.setViewportSize({width:320, height:900});
  await page.getByRole('button', {name:'Bills', exact:true}).click();
  await page.getByRole('heading', {name:'Send a bill to the owner'}).waitFor();
  const bill = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aC1sAAAAASUVORK5CYII=', 'base64');
  await page.getByLabel('Choose a bill', {exact:true}).setInputFiles({name:'Supplier receipt.png', mimeType:'image/png', buffer:bill});
  await page.getByRole('button', {name:'Send bill', exact:true}).click();
  await page.getByText('Bill sent to the owner.', {exact:true}).waitFor();
  await page.getByRole('region', {name:'Bills you sent'}).getByText('Supplier receipt.png', {exact:true}).waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await owner.setViewportSize({width:390, height:900});
  const more = owner.getByRole('button', {name:'More', exact:true});
  if (await more.getAttribute('aria-expanded') === 'false') await more.click();
  await owner.getByRole('button', {name:'Bills', exact:true}).click();
  const billItem = owner.getByRole('listitem').filter({hasText:'Supplier receipt.png'});
  await billItem.getByText('Asha Patil', {exact:true}).waitFor();
  const opened = owner.waitForEvent('popup');
  await billItem.getByRole('link', {name:'View bill'}).click();
  const original = await opened;
  await original.waitForLoadState();
  const file = await ownerContext.request.get(original.url());
  assert.equal(file.headers()['content-type'], 'image/png');
  assert.deepEqual(await file.body(), bill);
  await original.close();
  assert.deepEqual(ownerErrors, []);
  assert.deepEqual(errors, []);
});
