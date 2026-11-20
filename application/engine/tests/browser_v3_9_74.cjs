/* Full packaged-page regressions; synthetic, intercepted local API traffic. */
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const output=process.argv[3];const results=[];
function fixtures(ready=true){const now=new Date().toISOString(),gate={ready,age_seconds:0,quote_age_seconds:0,reason:ready?'healthy':'blocked'};
 const flags={ready,generated_utc:now,publication_gate:gate,evidence_freshness:{ready,role:'live_analysis'},cached_previous_analysis:!ready};
 return {'/api/radar':{...flags,candidates:[{timeframe:'M15',direction:'BUY',grade:'A',setup:'REGRESSION_BUY',confluence_score:90,trigger:100,invalidation:90,target1:120,workflow_stage:'WATCH'}],opportunity_clusters:[],timeframe_heatmap:{}},
 '/api/candle-matrix':{...flags,coverage_pct:100,available_timeframes:['M15'],required_timeframes:['M15'],consensus_bias:'BULLISH',frames:{M15:{bias:'BULLISH',score:80,atr:10}}},
 '/api/fib-fvg':{...flags,timeframes:{M15:{fibonacci:{qualified_swing:true,ote_low:90,ote_high:95},fair_value_gaps:[]}}},
 '/api/smc-price-action':{...flags,timeframes:{M15:{structure:{trend:'BULLISH'}}}},
 '/api/ma-rsi':{...flags,timeframes:{M15:{bias:'BULLISH',rsi:{rsi_14:0}}}},
 '/api/state':{connected:true,price:100,bid:99,ask:101,spread:0,quote_time_utc:now,last_scan_epoch:Date.now()/1000,timeframes_ready:8,signals:[],candles:{},publication_gate:gate,publication_state:ready?'READY':'BUILDING',diag:{},error:'',mtf_confluence:{bias:'BULLISH',guidance:'TEST_BIAS',agreeing_groups:3}},
 '/api/terminal/candles':{...flags,timeframe:'M15',symbol:'BTCUSD',candles:Array.from({length:60},(_,i)=>({t:new Date(Date.now()-(60-i)*900000).toISOString(),o:100,h:103,l:97,c:100+i/100,v:10})),count:60},
 '/api/db/backtest':{ready:false},'/api/backtest/status':{},'/api/confluence':{},'/api/db/stats':{}};
}
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/local/bin/chromium',args:['--no-sandbox']});
try{
 async function open(file,data=fixtures(),status=200,storage,scriptStatus=200){const context=await browser.newContext({viewport:{width:1440,height:1000}});if(storage)await context.addInitScript(value=>localStorage.setItem('btcusd_alerts',JSON.stringify(value)),storage);
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{const u=new URL(route.request().url());if(u.hostname!=='127.0.0.1')return route.abort();if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(root,file),'utf8')});if(u.pathname==='/publication-guard.js')return route.fulfill({status:scriptStatus,contentType:'application/javascript',body:scriptStatus===200?fs.readFileSync(path.join(root,'publication_guard.js'),'utf8'):'/* unavailable */'});if(u.pathname.startsWith('/api/'))return route.fulfill({status,contentType:'application/json',body:JSON.stringify(data[u.pathname]||{})});return route.abort();});
 await page.goto('http://127.0.0.1:18765/');await page.waitForTimeout(300);return {context,page,errors};}
 function record(name,observation){results.push({name,passed:true,observation});}
 async function close(x){assert.deepEqual(x.errors,[],'Unexpected page exceptions');await x.context.close()}
 let x=await open('dashboard.html');
 const initial={name:'REVISION_TEST',type:'SESSION',direction:'BULLISH',signal:'BUY',timeframe:'M15',entry:100,sl:90,tp:120,confidence:80,notes:'old',event_id:'same-candle',expires_utc:new Date(Date.now()+20000).toISOString()};
 async function publish(s){return x.page.evaluate(async s=>{fetch=async()=>({ok:true,json:async()=>({...G.rawState,connected:true,publication_gate:{ready:true,age_seconds:0,quote_age_seconds:0},quote_time_utc:new Date().toISOString(),signals:[s],mtf_confluence:{bias:'BULLISH'}})});await fetchRender();return {selected:G.sel,entry:document.getElementById('lv-e').textContent}},s)}
 await publish(initial);
 const latest={...initial,entry:110,sl:95,tp:140,confidence:91,notes:'revised'};
 let v=await publish(latest);assert.equal(v.selected.entry,110);assert.equal(v.selected.notes,'revised');assert.equal(v.entry,'$110.00');record('same-ID revision refreshes selected levels and notes',v);
 v=await x.page.evaluate(s=>{clickS(s);return {selected:G.sel,entry:document.getElementById('lv-e').textContent}},initial);assert.equal(v.selected.entry,110);assert.equal(v.entry,'$110.00');record('historical object resolves to canonical current signal',v);
 v=await x.page.evaluate(()=>{G.signals[0].expires_utc=new Date(Date.now()-1000).toISOString();clickS({...G.signals[0],expires_utc:new Date(Date.now()+20000).toISOString()});return G.sel});assert.equal(v,null);record('caller cannot revive expired canonical signal',v);
 await publish(latest);
 v=await x.page.evaluate(async()=>{fetch=async()=>{throw Error('offline')};await fetchRender();return {sidebar:document.getElementById('sbias').textContent,session:document.getElementById('sesv').textContent}});assert.equal(v.sidebar,'Bias: UNAVAILABLE');assert.equal(v.session,'—');record('invalidation clears sidebar bias and session',v);await close(x);
 x=await open('dashboard.html');
 v=await x.page.evaluate(()=>{rAcc({balance:1000,equity:1100,profit:100,free_margin:900});invalidateDashboard('offline');return ['ac-b','ac-e','ac-p','ac-f'].map(id=>document.getElementById(id).textContent)});assert.deepEqual(v,['—','—','—','—']);record('invalidation clears stale account metrics',v);
 v=await x.page.evaluate(()=>{rAcc({balance:0,equity:0,profit:0,free_margin:0});return ['ac-b','ac-e','ac-p','ac-f'].map(id=>document.getElementById(id).textContent)});assert.deepEqual(v,['$0.00','$0.00','+$0.00','$0.00']);record('zero account values remain valid',v);
 const hostile={...latest,name:'EMA Trend Pullback',event_id:"id' onmouseover='window.__attributeProbe=1' data-x='"};await publish(hostile);
 for(const selector of ['#siglist .sc','#strat-panel .sit']){
  const card=x.page.locator(selector).first();assert.equal(await card.count(),1);assert.equal(await card.getAttribute('onmouseover'),null);await card.evaluate(el=>el.click());v=await x.page.evaluate(()=>({id:G.sel?.event_id,probe:window.__attributeProbe||0}));assert.equal(v.id,hostile.event_id);assert.equal(v.probe,0);record('signal metadata cannot break click attributes: '+selector,v);
 }
 // Force only setup discovery, not rendering, to exercise the third shared sink.
 await x.page.evaluate(s=>{const saved=buildSetups;buildSetups=()=>[{tf:'M15',dir:'BUY',grade:'A',lead:G.signals[0],confluence:{score:8,max:10,hit:{},reasons:[]},session:{ok:true,name:'Test session'},dirPct:100,ageMins:0,htfMatch:'pass',newsRisk:{risk:false},keyLvl:{hit:false},replay:null}];rSetups([s]);buildSetups=saved},hostile);
 const setup=x.page.locator('#setups-list .setup-card').first();assert.equal(await setup.count(),1);assert.equal(await setup.getAttribute('onmouseover'),null);await setup.evaluate(el=>el.click());v=await x.page.evaluate(()=>({id:G.sel?.event_id,probe:window.__attributeProbe||0}));assert.equal(v.id,hostile.event_id);assert.equal(v.probe,0);record('setup metadata cannot break click attributes',v);await close(x);
 const report={cases:results.length,browser:browser.version(),allPassed:true,results};if(output)fs.writeFileSync(output,JSON.stringify(report,null,2));console.log(JSON.stringify({cases:results.length,allPassed:true}));
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
