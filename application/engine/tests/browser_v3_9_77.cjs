/* Actual packaged page consumes real Flask fixtures. External traffic aborted. */
const {chromium}=require('playwright');
const {spawnSync}=require('child_process');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const fixtures=spawnSync(process.env.PYTHON||'python3',[path.join(root,'tests/report_browser_fixtures_v3_9_77.py'),root],{cwd:root,encoding:'utf8',timeout:30000});
assert.equal(fixtures.status,0,fixtures.stderr);const packets=JSON.parse(fixtures.stdout),results=[];
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/local/bin/chromium',args:['--no-sandbox']});
 try{
  for(const packet of packets){
   const context=await browser.newContext();const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',async route=>{
    const u=new URL(route.request().url());if(u.hostname!=='127.0.0.1')return route.abort();
    if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(root,'backtest.html'),'utf8')});
    if(u.pathname==='/publication-guard.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync(path.join(root,'publication_guard.js'),'utf8')});
    if(u.pathname==='/api/backtest/results')return route.fulfill({status:packet.status,contentType:'application/json',body:JSON.stringify(packet.body)});
    const d=u.pathname==='/api/backtest/status'?{running:false,worker_busy:false,step:'idle',error:'',progress:0}:{ready:false};
    return route.fulfill({contentType:'application/json',body:JSON.stringify(d)});
   });
   await page.goto('http://127.0.0.1:18777/');
   await page.waitForFunction(()=>document.getElementById('top-status').textContent.includes('Saved previous run:')||document.getElementById('top-status').textContent.includes('Last run:')||document.getElementById('error-panel').style.display==='block'||document.getElementById('run-btn').disabled);
   const state=await page.evaluate(()=>({visible:document.getElementById('results').style.display!=='none',status:document.getElementById('top-status').textContent,error:document.getElementById('error-panel').textContent,disabled:document.getElementById('run-btn').disabled}));
   assert.equal(state.visible,packet.visible,packet.name);
   if(packet.visible){assert(state.status.includes('0 completed trades — no performance evidence'));assert.equal(state.disabled,false)}
   else if(packet.status===202)assert.equal(state.disabled,true);
   else{assert.equal(state.disabled,false);assert(state.error.includes('Results unavailable'))}
   assert.deepEqual(errors,[]);results.push({name:packet.name,passed:true,http_status:packet.status,observation:state});
   if(packet.name==='saved explicit denial'){
    const good=packets.find(p=>p.name==='stable retry after transition');
    const recovery=await page.evaluate(async good=>{fetch=async()=>({ok:true,status:200,json:async()=>good});await loadResults();return {visible:document.getElementById('results').style.display!=='none',errorDisplay:document.getElementById('error-panel').style.display}},good.body);
    assert.equal(recovery.visible,true);assert.equal(recovery.errorDisplay,'none');results.push({name:'explicit manual refresh recovers only with stable affirmative response',passed:true,observation:recovery});
   }
   await context.close();
  }
  const report={cases:results.length,allPassed:true,browser:browser.version(),source:'real Flask responses; synthetic local page transport',results};
  if(process.argv[3])fs.writeFileSync(process.argv[3],JSON.stringify(report,null,2));console.log(JSON.stringify({cases:report.cases,allPassed:true}));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
