const {test}=require('node:test');
const assert=require('node:assert/strict');
const {execFile,spawn}=require('node:child_process');
const {promisify}=require('node:util');
const {mkdtemp,rm,mkdir}=require('node:fs/promises');
const {tmpdir}=require('node:os');
const path=require('node:path');
const {chromium}=require('playwright');

test('Automation imports, recurring drafts, document review, bank matching and manager inputs work across roles',async t=>{
  const dir=await mkdtemp(path.join(tmpdir(),'petroleum-outgoing-'));
  let origin,browser,logs='';
  const server=spawn(process.env.PYTHON||'python3',['-u','app.py','--port','0','--db',path.join(dir,'test.sqlite3')],{cwd:path.join(__dirname,'..'),env:{...process.env,RENDER:'',PETROLEUM_HOSTED:'',TURSO_DATABASE_URL:'',TURSO_AUTH_TOKEN:'',OPENAI_API_KEY:''},stdio:'pipe'});
  server.stdout.on('data',chunk=>{logs+=chunk;origin=logs.match(/listening at (http:\/\/127\.0\.0\.1:\d+)/)?.[1];});server.stderr.on('data',chunk=>{logs+=chunk;});
  t.after(async()=>{if(browser)await browser.close();server.kill();await new Promise(resolve=>server.exitCode!==null?resolve():server.once('exit',resolve));await rm(dir,{recursive:true,force:true});});
  for(let i=0;i<100&&!origin;i++){if(server.exitCode!==null)throw Error(logs);await new Promise(resolve=>setTimeout(resolve,100));}assert.ok(origin,logs);
  browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();page.setDefaultTimeout(15000);
  const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('requestfailed',r=>{if(['script','stylesheet','font'].includes(r.resourceType()))errors.push(r.url());});
  const login=await context.request.post(origin+'/api/owner/login',{data:{email:'owner@demo.local',password:'OwnerDemo123!'}});assert.equal(login.status(),200);
  const post=async(route,data)=>{const result=await context.request.post(origin+'/api/'+route,{data});assert.equal(result.status(),200,await result.text());return result.json();};
  await post('owner/payroll/staff',{code:'S1',name:'Asha Staff',monthly_salary:15000});
  await post('manager/login',{email:'manager@demo.local',password:'ManagerDemo123!'});
  const firstShift = await post('manager/shift',{openings:{1:100,2:200}});
  const shiftDate = firstShift.business_date;
  await post('manager/shifts/1/submit',{closings:{1:110,2:210},collections:{upi:100,card:200},counted:0});
  await page.goto(origin+'/owner');await page.getByRole('button',{name:'Automation',exact:true}).click();await page.getByRole('heading',{name:'Automation',exact:true}).waitFor();
  const dialog=page.locator('#money-dialog'),save=async name=>{await dialog.getByRole('button',{name,exact:true}).click();await dialog.waitFor({state:'hidden'});};
  // CSVs are staged, not posted; preview and repeat imports are safe.
  await page.getByRole('button',{name:'+ Import CSV',exact:true}).click();await dialog.getByLabel('Or paste CSV').fill(`date,reference,amount,method\n${shiftDate},BANK-UPI,100.00,upi\n`);await dialog.getByRole('button',{name:'Preview import',exact:true}).click();await dialog.getByText('1 rows · 0 duplicates skipped',{exact:true}).waitFor();await save('Confirm import');
  await page.getByRole('button',{name:'Review match',exact:true}).click();await dialog.getByRole('button',{name:'Confirm match',exact:true}).click();await dialog.waitFor({state:'hidden'});await page.getByText('matched',{exact:true}).waitFor();
  let business=await (await context.request.get(origin+'/api/owner/business')).json();assert.equal(business.settlements.find(s=>s.method==='upi').remaining,0);
  await page.getByRole('tab',{name:'Recurring drafts',exact:true}).click();await page.getByRole('button',{name:'+ Add recurring rule',exact:true}).click();await dialog.getByLabel('Rule name').fill('Monthly salaries');await save('Save recurring rule');
  await page.getByRole('button',{name:'Review draft',exact:true}).click();await dialog.getByLabel('Amount (₹)',{exact:true}).fill('14000');await save('Approve draft');let payroll=await (await context.request.get(origin+'/api/owner/payroll')).json();assert.equal(payroll.salaries[0].amount,1400000);assert.equal(payroll.entries.length,0);
  await page.getByRole('button',{name:'+ Add recurring rule',exact:true}).click();await dialog.getByLabel('Prepare',{exact:false}).first().selectOption('bill');await dialog.getByLabel('Rule name').fill('Monthly rent');await dialog.getByLabel('Supplier / payee').fill('Property Owner');await dialog.getByLabel('Monthly bill amount (₹)').fill('5000');await dialog.getByLabel('Description').fill('Station rent');await save('Save recurring rule');await page.getByRole('button',{name:'Review draft',exact:true}).click();await save('Approve draft');
  await page.getByRole('button',{name:'Read a document',exact:true}).click();await dialog.getByLabel('Paste document text').fill('Supplier: Electricity Board\nInvoice: EB-1\nDate: 2026-11-23\nDue date: 2026-11-30\nGrand total: 2000.00');await dialog.getByRole('button',{name:'Extract for review',exact:true}).click();await dialog.getByRole('heading',{name:'Review extracted bill',exact:true}).waitFor();assert.equal(await dialog.getByLabel('Amount (₹)',{exact:true}).inputValue(),'2000.00');await save('Add reviewed bill');await page.getByRole('heading',{name:'To pay',exact:true,level:1}).waitFor();
  const bills=await (await context.request.get(origin+'/api/owner/payables')).json();assert.equal(bills.bills.length,2);assert.equal(bills.entries.length,0);
  await page.getByRole('button',{name:'Automation',exact:true}).click();await page.getByRole('tab',{name:'Reports',exact:true}).click();await page.getByRole('button',{name:'Download daily summary',exact:true}).waitFor();
  const capture=process.env.SCREENSHOT_DIR;if(capture)await mkdir(capture,{recursive:true});
  for(const width of [1440,390,320]){await page.setViewportSize({width,height:1000});for(const tab of ['Imports','Recurring drafts','Alerts','Reports','Connections']){await page.getByRole('tab',{name:tab,exact:true}).click();assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),tab+' at '+width);}if(capture)await page.screenshot({path:path.join(capture,'automation-'+width+'.png'),fullPage:true});}
  // Feed credentials are displayed once, accept canonical gateway data, and can be revoked.
  await page.getByRole('button',{name:'+ Add feed connection',exact:true}).click();await dialog.getByLabel('Connection name').fill('Pump gateway');await dialog.getByLabel('Data type').selectOption('meters');await dialog.getByRole('button',{name:'Create connection',exact:true}).click();const endpoint=await dialog.getByLabel('Endpoint').inputValue(),token=await dialog.getByLabel('Bearer token').inputValue();assert.ok(endpoint.includes('/api/feeds/'));const pushed=await context.request.post(endpoint,{headers:{Authorization:'Bearer '+token},data:{rows:[{date:shiftDate,nozzle:'P-01',reading:120},{date:shiftDate,nozzle:'D-01',reading:220}]}});assert.equal(pushed.status(),200,await pushed.text());await dialog.getByRole('button',{name:'Done',exact:true}).click();await dialog.waitFor({state:'hidden'});
  // Managers only apply imports to an editable shift draft, never to financial ledgers.
  await post('manager/shift',{openings:{}});const manager=await context.newPage();manager.on('pageerror',e=>errors.push(e.message));manager.setDefaultTimeout(15000);await manager.goto(origin+'/manager');await manager.getByRole('button',{name:'Resume shift',exact:true}).click();await manager.getByRole('heading',{name:'Shift entries',exact:true}).waitFor();await manager.getByText('More actions',{exact:true}).click();await manager.getByRole('button',{name:'Load readings or payments',exact:true}).click();const md=manager.locator('#money-dialog');await md.locator('input[type="checkbox"]').nth(0).check();await md.locator('input[type="checkbox"]').nth(1).check();await md.getByRole('button',{name:'Add selected figures to shift',exact:true}).click();await md.waitFor({state:'hidden'});assert.equal(await manager.getByLabel('P-01 closing reading (L)').inputValue(),'120.000');
  // A manager can choose a photo without a configured provider, review it, then save the draft.
  const receiptPath = path.join(dir, 'receipt.png');
  await promisify(execFile)(process.env.PYTHON || 'python3', ['-c', `
from PIL import Image, ImageDraw, ImageFont
import sys
with Image.new("RGB", (800, 320), "white") as receipt:
    ImageDraw.Draw(receipt).multiline_text((30, 25), "Paid to: Cleaner\\nReceipt: RCPT-1\\nTotal: 50.00",
        font=ImageFont.load_default(size=44), fill="black", spacing=10)
    receipt.save(sys.argv[1])
`, receiptPath]);
  const managerTools = manager.locator('#manager-entry-tools');
  if (await managerTools.getAttribute('open') === null) await managerTools.locator(':scope > summary').click();
  await manager.getByRole('button', {name:'Read a receipt or delivery slip', exact:true}).click();
  await md.getByLabel('Document type').selectOption('expense');
  const chooser = manager.waitForEvent('filechooser');
  await md.getByLabel('Choose a photo or PDF').click();
  await (await chooser).setFiles(receiptPath);
  await md.getByRole('button', {name:'Extract for review', exact:true}).click();
  await md.getByRole('heading', {name:'Review extracted expense', exact:true}).waitFor();
  assert.equal(await md.getByLabel('Amount (₹)', {exact:true}).inputValue(), '50.00');
  assert.equal(await md.getByLabel('Reference', {exact:true}).inputValue(), 'RCPT-1');
  await md.getByRole('button', {name:'Add to shift draft', exact:true}).click();
  await md.waitFor({state:'hidden'});
  assert.match(await manager.getByLabel('Expense description', {exact:true}).inputValue(), /Paid to: Cleaner.*Receipt: RCPT-1/);
  await manager.locator('#close-shift[data-step="expenses"]').waitFor();
  await managerTools.locator(':scope > summary').click();
  await manager.getByRole('button', {name:'Read a receipt or delivery slip', exact:true}).click();
  await md.getByLabel('Document type').selectOption('delivery');
  await md.getByLabel('Paste document text').fill('Supplier: Fuel Co\nChallan: CH-21\nQuantity: 100.50\nDiesel');
  await md.getByRole('button', {name:'Extract for review', exact:true}).click();
  await md.getByRole('heading', {name:'Review extracted delivery', exact:true}).waitFor();
  await md.getByRole('button', {name:'Add to shift draft', exact:true}).click();
  await md.waitFor({state:'hidden'});
  const delivery = manager.locator('[data-entry-list="deliveries"]');
  assert.equal(Number(await delivery.getByLabel('Quantity (L)', {exact:true}).inputValue()), 100.5);
  await manager.locator('#close-shift[data-step="expenses"]').waitFor();
  await manager.getByRole('button', {name:'Save now', exact:true}).click();
  await manager.locator('#manager-save-status').getByText(/^Saved /).waitFor();
  const active=await (await context.request.get(origin+'/api/manager/shift?mode=personal')).json();assert.equal(active.active.id,2);const draft=await (await context.request.get(origin+'/api/manager/shifts/2/draft')).json();assert.equal(draft.data.entries.expenses[0].amount,'50.00');
  assert.equal(Number(draft.data.entries.deliveries[0].quantity), 100.5);
  await page.getByRole('button',{name:'Disable',exact:true}).click();const revoked=await context.request.post(endpoint,{headers:{Authorization:'Bearer '+token},data:{rows:[{date:shiftDate,nozzle:'P-01',reading:125}]}});assert.equal(revoked.status(),401);
  assert.deepEqual(errors,[]);
});
