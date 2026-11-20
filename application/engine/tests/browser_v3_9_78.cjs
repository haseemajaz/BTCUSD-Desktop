/* Packaged-page metric and deadline regressions; no external network. */
const {chromium}=require('playwright'),{spawnSync}=require('child_process');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const processResult=spawnSync(process.env.PYTHON||'python3',[path.join(root,'tests/report_browser_fixtures_v3_9_78.py'),root],{cwd:root,encoding:'utf8',timeout:30000});
assert.equal(processResult.status,0,processResult.stderr);const packets=JSON.parse(processResult.stdout),good=packets[0],results=[];
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/local/bin/chromium',args:['--no-sandbox']});try{
 async function open(packet=good){const context=await browser.newContext(),page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));await page.route('**/*',route=>{const u=new URL(route.request().url());if(u.hostname!=='127.0.0.1')return route.abort();if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(root,'backtest.html'),'utf8')});if(u.pathname==='/publication-guard.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync(path.join(root,'publication_guard.js'),'utf8')});if(u.pathname==='/api/backtest/results')return route.fulfill({status:packet.status,contentType:'application/json',body:JSON.stringify(packet.body)});return route.fulfill({contentType:'application/json',body:JSON.stringify(u.pathname==='/api/backtest/status'?{running:false,worker_busy:false,step:'idle',error:''}:{ready:false})})});await page.goto('http://127.0.0.1:18778/');await page.waitForFunction(()=>document.getElementById('results').style.display==='block'||document.getElementById('error-panel').style.display==='block');return {context,page,errors}}
 async function state(x){return x.page.evaluate(()=>({visible:document.getElementById('results').style.display==='block',error:document.getElementById('error-panel').textContent,disabled:document.getElementById('run-btn').disabled,status:document.getElementById('top-status').textContent}))}
 async function close(x){assert.deepEqual(x.errors,[]);await x.context.close()}
 function record(name,observation){results.push({name,passed:true,observation})}
 for(const packet of packets){const x=await open(packet),v=await state(x);assert.equal(v.visible,packet.visible,packet.name);assert.equal(v.disabled,false);if(!packet.visible)assert(v.error.includes('Results unavailable'));else assert(v.status.includes('completed trades'));record('real Flask: '+packet.name,{http_status:packet.status,...v});await close(x)}
 for(const bad of ['missingWinRate','missingCount','nullExpectancy','missingProfitFactor','stringCount','booleanWinRate','missingGenerated','nullAverage']){
  const x=await open(),body={...good.body};if(bad==='missingWinRate')delete body.win_rate;if(bad==='missingCount')delete body.wins;if(bad==='nullExpectancy')body.expectancy=null;if(bad==='missingProfitFactor')delete body.profit_factor;if(bad==='stringCount')body.total_trades='0';if(bad==='booleanWinRate')body.win_rate=false;if(bad==='missingGenerated')delete body.generated;if(bad==='nullAverage')body.avg_win_r=null;
  await x.page.evaluate(async d=>{fetch=async()=>({ok:true,status:200,json:async()=>d});await loadResults()},body);const v=await state(x);assert.equal(v.visible,false);assert(v.error.includes('Results unavailable'));record('client independently rejects '+bad,v);await close(x)
 }
 for(const kind of ['type','strategy']){const x=await open();const v=await x.page.evaluate(kind=>{window.Chart=function(){this.destroy=()=>{}};try{if(kind==='type')renderTypeChart({probe:{win_rate:null}});else renderStratChart({probe:{win_rate:'0'}});return {rejected:false}}catch(e){return {rejected:true,message:e.message}}},kind);assert.equal(v.rejected,true);record('chart does not invent zero from '+kind+' invalid rate',v);await close(x)}
 {const x=await open();const v=await x.page.evaluate(()=>{try{renderStratTable({probe:{total:30,win_rate:50,total_r:'2',avg_r:1}});return false}catch(e){return e.message}});assert.equal(v,'Invalid strategy metrics');record('strategy table rejects numeric coercion',v);await close(x)}
 for(const kind of ['start','body','initial','poll']){
  const x=await open();const v=await x.page.evaluate(async ({kind,good})=>{
   const nativeTimer=setTimeout;setTimeout=(fn,ms,...args)=>nativeTimer(fn,ms===8000?20:ms===1000?1:ms,...args);
   let calls=0,late,signal;fetch=async(u,o)=>{calls++;signal=o.signal;if(kind==='body')return {ok:true,status:200,json:()=>new Promise(()=>{})};return new Promise(r=>late=r)};
   let hiddenWhilePending;
   if(kind==='start')await startBacktest();
   if(kind==='body'){const request=loadResults();hiddenWhilePending=document.getElementById('results').style.display==='none';await request;}
   if(kind==='initial')await checkRunningStatus();
   if(kind==='poll'){startPolling();await new Promise(r=>nativeTimer(r,80));}
   const out={kind,calls,aborted:signal.aborted,hiddenWhilePending,visible:document.getElementById('results').style.display==='block',error:document.getElementById('error-panel').textContent,disabled:document.getElementById('run-btn').disabled,startBusy,pollBusy};
   if(kind==='start'){late({ok:true,status:200,json:async()=>({status:'started'})});await new Promise(r=>nativeTimer(r,20));out.lateIgnored=document.getElementById('error-panel').textContent===out.error&&pollTimer===null;out.callsAfterLate=calls;}
   if(kind==='body'){fetch=async()=>({ok:true,status:200,json:async()=>good});await loadResults();out.recovered=document.getElementById('results').style.display==='block'&&document.getElementById('error-panel').style.display==='none';}
   return out;
  },{kind,good:good.body});
  assert.equal(v.calls,1);assert.equal(v.aborted,true);assert.equal(v.visible,false);assert.equal(v.disabled,false);assert.equal(v.startBusy,false);assert.equal(v.pollBusy,false);assert(v.error.includes('timed out'));
  if(kind==='body'){assert.equal(v.hiddenWhilePending,true);assert.equal(v.recovered,true);record('manual healthy refresh recovers after body timeout',{recovered:v.recovered})}
  if(kind==='start'){assert.equal(v.lateIgnored,true);assert.equal(v.callsAfterLate,1);assert(v.error.includes('acknowledgement is uncertain'));record('late start acknowledgement ignored without automatic retry',{lateIgnored:v.lateIgnored,calls:v.callsAfterLate})}
  record('bounded request and UI recovery: '+kind,v);await close(x)
 }
 const report={cases:results.length,allPassed:true,browser:browser.version(),source:'real Flask fixtures plus synthetic browser faults; deadline clock shortened to 20ms',results};if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify(report,null,2));console.log(JSON.stringify({cases:report.cases,allPassed:true}));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
