// Real existing-company financial bridge. No new tickers, mock API or intercepted transport.
const {chromium}=require('playwright');const fs=require('node:fs');const assert=require('node:assert/strict');const crypto=require('node:crypto');
(async()=>{
 const credentials=JSON.parse(fs.readFileSync(process.env.GIIC_WORKSPACE_CREDENTIALS,'utf8'));assert.equal(credentials.username,'workspace-proof');
 const out=process.env.GIIC_WORKSPACE_OUTPUT||'/tmp/giic-bridge-browser';fs.mkdirSync(out,{recursive:true});
 const api='http://127.0.0.1:8011';const login=await fetch(api+'/auth/login',{method:'POST',body:new URLSearchParams(credentials)});assert.equal(login.status,200);
 const token=(await login.json()).access_token;const headers={Authorization:'Bearer '+token};
 async function get(path){const response=await fetch(api+path,{headers});assert.equal(response.status,200);return response.json();}
 const before=await get('/workspace/catalog?limit=200');assert.equal(before.documented_companies,43);
 const browser=await chromium.launch({headless:true,executablePath:'/usr/bin/chromium',args:['--no-sandbox']});const page=await browser.newPage({viewport:{width:1700,height:1200}});const errors=[];page.on('pageerror',e=>errors.push(e.message));const checked=[];
 try{
  await page.goto('http://127.0.0.1:5177/research/MSFT');await page.getByLabel('Usuario',{exact:true}).fill(credentials.username);await page.getByLabel('Contraseña',{exact:true}).fill(credentials.password);await page.getByRole('button',{name:'Ingresar a GIIC'}).click();await page.getByTestId('universe-assessment').waitFor();
  for(const ticker of ['MSFT','META']){
   await page.goto('http://127.0.0.1:5177/valuation/'+ticker);const history=page.getByText('Diagnóstico histórico y controles de Nivel 3',{exact:true});if(await history.count())await history.click();const panel=page.getByTestId('equity-bridge');await panel.waitFor();await panel.getByText('Fuentes y conciliación de ajustes',{exact:true}).click();
   const data=await get('/research/'+ticker);const a=data.valuation_assessment;const b=a.bridge_analysis;
   assert.equal(a.fair_value_validated,null);assert.equal(a.per_share_range,null);assert.equal(a.margin_of_safety_conditional,null);assert.equal(b.admissible,false);assert.equal(a.actionable,false);
   assert.ok((await panel.innerText()).includes('No acreditado'));assert.ok((await panel.innerText()).includes('Fair Value final y recomendaciones bloqueados'));
   assert.ok(b.eps_dilution_increment.value>0);assert.ok(b.point_shares.value>0);assert.equal(b.point_shares.unit,'shares');
   assert.ok(Object.values(b.steps).every(s=>s.equity_value===null&&s.fair_value_per_share===null));
   const source=ticker==='MSFT'?b.evidence.restricted_investments_total:b.evidence.restricted_cash_noncurrent;
   assert.ok(source.value>0);const original=await fetch(api+'/research/sources/'+source.source_sha256,{headers});assert.equal(original.status,200);assert.equal(crypto.createHash('sha256').update(Buffer.from(await original.arrayBuffer())).digest('hex'),source.source_sha256);
   if(ticker==='MSFT'){assert.equal(b.finance_leases.value,70973000000);assert.equal(source.value,12600000000);assert.equal(b.identified_debt_and_leases_subtotal,106454000000);}
   else {assert.equal(source.value,12535000000);assert.equal(b.point_shares.status,'derived_class_sum_not_rights_equivalence');}
   checked.push({ticker,source_hash_verified:source.source_sha256,debt_carrying:b.debt.value,finance_leases:b.finance_leases.value,point_shares:b.point_shares.value,historical_eps_dilution:b.eps_dilution_increment.value,admissible:false});
   await page.screenshot({path:out+'/'+ticker+'-bridge.png',fullPage:true});
  }
  const asml=(await get('/research/ASML')).valuation_assessment;assert.equal(asml.capital_reference.currency,'EUR');assert.ok(asml.capital_reference.sources.eur_rates.url.startsWith('https://data-api.ecb.europa.eu/'));assert.equal(asml.capital_cost.wacc,null);
  const tsm=(await get('/research/TSM')).valuation_assessment;assert.equal(tsm.capital_reference,null);assert.ok(tsm.blocking_reasons.some(s=>s.includes('TWD')));
  await page.goto('http://127.0.0.1:5177/opportunities');await page.getByPlaceholder('Ticker o nombre').fill('META');await page.getByRole('link',{name:'Investigar META',exact:true}).waitFor();
  assert.equal((await get('/workspace/catalog?limit=200')).documented_companies,before.documented_companies);assert.deepEqual(errors,[]);
  fs.writeFileSync(out+'/verification.json',JSON.stringify({real_local_browser_api_jwt_sqlite:true,transport_intercepted:false,new_tickers_added:0,documented_companies:43,checked,eur_rf:asml.capital_reference.risk_free,twd:'blocked_missing_native_curve',errors,production_tested:false},null,2));console.log('Existing-company bridge browser passed: MSFT/META originals and blockers, EUR currency basis, TWD failure closed, no universe expansion.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
