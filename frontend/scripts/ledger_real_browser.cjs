// Actual HTTP/login/SQLite. No interception or simulated authentication.
const {chromium}=require('playwright');const fs=require('node:fs');const crypto=require('node:crypto');const assert=require('node:assert/strict');
(async()=>{
 const credentials=JSON.parse(fs.readFileSync(process.env.GIIC_LOCAL_CREDENTIALS,'utf8'));
 const out=process.env.GIIC_LEDGER_OUTPUT||'/tmp/giic-ledger-demo';fs.mkdirSync(out,{recursive:true});const api='http://127.0.0.1:8011';
 assert.equal((await fetch(api+'/research/NVDA')).status,401);
 assert.equal((await fetch(api+'/auth/login',{method:'POST',body:new URLSearchParams({username:credentials.username,password:'wrong'})})).status,401);
 const login=await fetch(api+'/auth/login',{method:'POST',body:new URLSearchParams({username:credentials.username,password:credentials.password})});assert.equal(login.status,200);
 const {access_token}=await login.json();const headers={Authorization:`Bearer ${access_token}`};
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});const page=await browser.newPage({viewport:{width:1440,height:1100}});const errors=[];page.on('pageerror',e=>errors.push(e.message));const externalRequests=[];page.on('request',r=>{const u=new URL(r.url());if(!['127.0.0.1','localhost'].includes(u.hostname)&&u.protocol!=='data:')externalRequests.push(r.url());});
 await page.goto('http://127.0.0.1:5176/research-local.html');await page.getByLabel('Usuario',{exact:true}).fill(credentials.username);await page.getByLabel('Contraseña',{exact:true}).fill(credentials.password);await page.getByRole('button',{name:'Ingresar',exact:true}).click();
 const results=[];const sourceHashes=new Set();
 for(const ticker of ['NVDA','TSM','META','PFE','ASML']){
  const r=await fetch(api+'/research/'+ticker,{headers});assert.equal(r.status,200);const data=await r.json();assert.match(data.snapshot_id,/^[a-f0-9]{64}$/);
  const ledger=data.research.financial_ledger;assert.equal(ledger.actionable,false);assert.equal(ledger.methodology_validated,false);assert.equal(ledger.valuation.fair_value_per_listed_unit_usd,null);
  for(const receipt of data.research.source_receipts){if(sourceHashes.has(receipt.sha256))continue;sourceHashes.add(receipt.sha256);const doc=await fetch(api+'/research/sources/'+receipt.sha256,{headers});assert.equal(doc.status,200);assert.match(doc.headers.get('content-disposition'),/^attachment/);assert.equal(doc.headers.get('x-content-type-options'),'nosniff');assert.equal(crypto.createHash('sha256').update(Buffer.from(await doc.arrayBuffer())).digest('hex'),receipt.sha256);}
  await page.getByRole('button',{name:ticker,exact:true}).click();await page.getByRole('heading',{name:'Cómo se construye el valor de '+ticker,exact:true}).waitFor();await page.getByText('Balance más reciente — '+ledger.balance.period_end,{exact:false}).waitFor();await page.getByLabel('Período financiero').selectOption('reported');
  const rendered=await page.getByTestId('financial-ledger').innerText();for(const k of ['revenue','ocf','fcf']){const value=ledger.latest_reported?.metrics[k]?.value;if(value!=null)assert.ok(rendered.includes(new Intl.NumberFormat('es',{maximumFractionDigits:2}).format(value)),ticker+' API/UI financial parity: '+k);}
  await page.getByText('Ingresos',{exact:true}).click();await page.getByText('WACC: componentes, pesos, moneda y fórmulas',{exact:true}).click();await page.screenshot({path:out+'/'+ticker+'.png',fullPage:true});
  results.push({ticker,snapshot_id:data.snapshot_id,balance_date:ledger.balance.period_end,ttm:ledger.ttm&&{start:ledger.ttm.start,end:ledger.ttm.end},valuation_status:ledger.valuation.status,enterprise_value:ledger.valuation.enterprise_value,currency:ledger.currency,blocking_reasons:ledger.valuation.blocking_reasons});
 }
 assert.deepEqual(errors,[]);assert.deepEqual(externalRequests,[]);assert.ok(await page.getByText('Este entorno contiene investigación almacenada',{exact:false}).isVisible());await browser.close();fs.writeFileSync(out+'/verification.json',JSON.stringify({transport:'actual local HTTP, JWT login and persistent SQLite; no interception',official_documents_verified:sourceHashes.size,companies:results,browser_errors:errors,external_requests:externalRequests,research_component:'CompanyResearch',production_tested:false},null,2));console.log(JSON.stringify({companies:results.length,original_documents:sourceHashes.size,output:out}));
})().catch(e=>{console.error(e);process.exit(1)});
