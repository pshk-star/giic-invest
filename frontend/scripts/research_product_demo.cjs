// Local end-to-end test: real financial evidence; simulated Auth/REST, no production writes.
const { chromium }=require('playwright');
const {spawn}=require('node:child_process');
const fs=require('node:fs');
const path=require('node:path');
const bundle=require('../../docs/evidence/research-five-2026-11-19.json');
const ledgers=process.env.GIIC_LEDGER_FIXTURE?JSON.parse(fs.readFileSync(process.env.GIIC_LEDGER_FIXTURE,'utf8')):{};
(async()=>{
 const port=5175,root=process.cwd();
 const server=spawn(process.execPath,[path.join(root,'node_modules/vite/bin/vite.js'),'--host','127.0.0.1','--port',String(port),'--strictPort'],{env:{...process.env,VITE_SUPABASE_URL:'https://research-demo.supabase.co',VITE_SUPABASE_ANON_KEY:'local-transport-only',VITE_FF_UNIFIED:'1',VITE_FF_SCANNER:'1',VITE_FF_FUNDVAL:'1'},stdio:'ignore'});
 let browser;
 const output=process.env.GIIC_DEMO_OUTPUT||'/tmp/giic-research-demo';fs.mkdirSync(output,{recursive:true});
 try{
  for(let i=0;i<100;i++){try{if((await fetch(`http://127.0.0.1:${port}`)).ok)break;}catch{}await new Promise(r=>setTimeout(r,100));}
  browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE_PATH,headless:true,args:['--no-sandbox']});
  const page=await browser.newPage({viewport:{width:1500,height:1000}});let mode='healthy';const errors=[];const screenshots=[];
  page.on('pageerror',e=>errors.push(e.message));
  const uid='00000000-0000-0000-0000-000000000001';
  const enc=x=>Buffer.from(JSON.stringify(x)).toString('base64url');
  const token=enc({alg:'HS256',typ:'JWT'})+'.'+enc({sub:uid,role:'authenticated',aud:'authenticated',exp:Math.floor(Date.now()/1000)+3600})+'.local';
  await page.addInitScript(({uid,token})=>localStorage.setItem('sb-research-demo-auth-token',JSON.stringify({access_token:token,refresh_token:'local',expires_at:Math.floor(Date.now()/1000)+3600,expires_in:3600,token_type:'bearer',user:{id:uid,aud:'authenticated',email:'demo-local@example.test'}})),{uid,token});
  await page.route('https://research-demo.supabase.co/**',async route=>{
   const url=new URL(route.request().url());let data=[];
   if((mode==='feed-error'&&url.pathname.endsWith('/valuation_runs'))||(mode==='fund-error'&&url.pathname.endsWith('/fundamentals'))){await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({message:'source unavailable (injected test)'})});return;}
   if(url.pathname.includes('/auth/'))data={id:uid,email:'demo-local@example.test',aud:'authenticated'};
   if(url.pathname.endsWith('/instruments'))data=Object.entries(bundle.companies).map(([ticker,c])=>({ticker,name:c.name,asset_class:'equity',currency:'USD',status:'active',sector:null}));
   if(url.pathname.endsWith('/fundamentals'))data=Object.entries(bundle.companies).map(([ticker,c])=>({ticker,payload:{...c.fundamentals,financial_quality:c.financial_quality,financial_ledger:ledgers[ticker]}}));
   if(url.pathname.endsWith('/prices'))data=Object.entries(bundle.companies).map(([ticker,c])=>({ticker,close:c.quote_price,currency:'USD',as_of:c.quote_date}));
   // No invented positions, capital, historical series or scanner scores. No full run is fabricated.
   await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
  });
  const visit=async(route)=>{await page.goto(`http://127.0.0.1:${port}${route}`);await page.waitForLoadState('networkidle');};
  const label=async()=>page.evaluate(()=>{const p=document.createElement('p');p.id='local-demo-label';p.textContent='DEMOSTRACIÓN LOCAL · Datos oficiales reales; sesión y transporte simulados. Sin cartera real ni publicación gobernante.';p.style.cssText='background:#483500;color:#fff;padding:12px;position:relative;z-index:100';document.body.prepend(p);});
  await visit('/command');
  await page.getByRole('link',{name:'Oportunidades',exact:true}).click();await page.waitForLoadState('networkidle');
  if(!(await page.getByTestId('opportunity-disclosure').innerText()).includes('No accionable'))throw Error('factor ranking lost its block');
  await page.getByRole('link',{name:'Research',exact:true}).click();
  await page.getByPlaceholder(/Busca o escribe/).fill('NVDA');await page.getByPlaceholder(/Busca o escribe/).press('Enter');
  await page.getByTestId('financial-quality').waitFor();
  for(const [ticker,c] of Object.entries(bundle.companies)){
   await visit('/research/'+ticker);await page.getByTestId('financial-quality').waitFor();
   if(ledgers[ticker]){await page.getByTestId('financial-ledger').waitFor();if(!(await page.getByTestId('financial-ledger').innerText()).includes(ledgers[ticker].balance.period_end))throw Error(ticker+' ledger missing from active Research route');}
   const quality=page.getByTestId('financial-quality');
   const row=quality.locator('[data-metric="revenue"]');
   const expected=new Intl.NumberFormat('es-MX',{maximumFractionDigits:2}).format(c.financial_quality.metrics.revenue.official.value);
   if(!(await row.innerText()).includes(expected))throw Error(ticker+' financial amount changed across backend/frontend');
   if(!(await row.innerText()).includes(c.financial_quality.metrics.revenue.official.unit))throw Error(ticker+' currency lost');
   if(await quality.locator('a[href^="https://www.sec.gov/Archives/"]').count()===0)throw Error(ticker+' no official documents');
   if(!(await quality.innerText()).includes('Valoración bloqueada por datos'))throw Error(ticker+' critical stale balance hidden');
   if(!(await page.locator('#risks').innerText()).includes('Calidad financiera:'))throw Error(ticker+' quality blocks missing from Risk panel');
   await label();await quality.scrollIntoViewIfNeeded();
   const filename=path.join(output,ticker+'.png');await page.screenshot({path:filename,fullPage:true});screenshots.push(filename);
   console.log('REAL_RESEARCH',ticker,expected,c.financial_quality.metrics.revenue.official.unit,'blocked; historical research available');
  }
  await visit('/research/NVDA');
  for(const id of ['financials','valuation','risks']){await page.locator(`a[href="#${id}"]`).click();if(!await page.locator('#'+id).isVisible())throw Error('broken research anchor '+id);}
  await page.getByRole('link',{name:'Mi cartera',exact:true}).last().click();await page.waitForLoadState('networkidle');
  await visit('/advisor');
  // Failure in the valuation service must not hide documented Research; retry must work.
  mode='feed-error';await visit('/research/NVDA');await page.getByTestId('financial-quality').waitFor();
  if(!(await page.locator('body').innerText()).includes('No se pudo cargar el feed'))throw Error('valuation source error not shown');
  mode='healthy';await page.getByRole('button',{name:'Actualizar investigación'}).click();await page.waitForLoadState('networkidle');
  if((await page.locator('body').innerText()).includes('No se pudo cargar el feed'))throw Error('retry failed');
  mode='fund-error';await visit('/research/NVDA');
  if(!(await page.locator('body').innerText()).includes('Fundamentales: source unavailable (injected test)'))throw Error('fundamental failure silently ignored');
  if(!await page.getByText('Ficha de la empresa',{exact:true}).isVisible())throw Error('one failed source hid the whole company');
  mode='healthy';await page.getByRole('button',{name:'Actualizar investigación'}).click();await page.waitForLoadState('networkidle');await page.getByTestId('financial-quality').waitFor();
  if((await page.locator('body').innerText()).includes('Fundamentales: source unavailable (injected test)'))throw Error('fundamentals retry did not recover');
  const summary={kind:bundle.kind,financial_data:'real SEC + read-only persisted fundamentals',transport:'simulated',production_writes:0,tickers:Object.keys(bundle.companies),screenshots,errors};
  fs.writeFileSync(path.join(output,'verification.json'),JSON.stringify(summary,null,2));
  console.log('RESEARCH_BROWSER_ERRORS',JSON.stringify(errors));if(errors.length)process.exitCode=1;
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
