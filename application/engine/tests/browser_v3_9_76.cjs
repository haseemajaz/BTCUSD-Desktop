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
 function data(){const d=fixtures();d['/api/confluence']={ready:true,publication_gate:d['/api/state'].publication_gate,buy:{score:9,max_score:10,grade:'A',action:'CURRENT BUY',reasons:['<b>escaped reason</b>']},sell:{score:0,max_score:10,grade:'F',action:'No sell',reasons:[]}};return d}
 async function refresh(x,patch){return x.page.evaluate(async patch=>{fetch=async()=>({ok:true,json:async()=>patch});await loadConfluence();return {buy:document.getElementById('cg-buy').textContent,sell:document.getElementById('cg-sell').textContent,action:document.getElementById('ca-buy').textContent}},patch)}
 let x=await open('backtest.html',data()),v=await x.page.evaluate(()=>({grade:document.getElementById('cg-buy').textContent,reason:document.getElementById('cr-buy').textContent,tags:document.querySelectorAll('#cr-buy b').length}));assert.equal(v.grade,'A (9/10)');assert.equal(v.tags,0);assert(v.reason.includes('<b>'));record('eligible confluence renders with escaped reasons',v);
 v=await x.page.evaluate(async()=>{fetch=async()=>({ok:false,status:503,json:async()=>{throw Error('must not parse failed HTTP')}});await loadConfluence();return {grade:document.getElementById('cg-buy').textContent,reasons:document.getElementById('cr-buy').textContent}});assert.equal(v.grade,'—');assert.equal(v.reasons,'');record('HTTP failure clears prior high confluence',v);v=await refresh(x,data()['/api/confluence']);assert.equal(v.buy,'A (9/10)');record('healthy response restores confluence after failure',v);await close(x);
 x=await open('backtest.html',data());v=await x.page.evaluate(async()=>{fetch=async()=>{throw Error('offline')};await loadConfluence();return document.getElementById('cg-buy').textContent});assert.equal(v,'—');record('network failure clears prior confluence',v);await close(x);
 const blocked=data()['/api/confluence'];blocked.ready=false;x=await open('backtest.html',data());v=await refresh(x,blocked);assert.equal(v.buy,'—');assert.equal(v.sell,'—');record('explicit unavailable packet clears both panels',v);await close(x);
 for(const bad of ['missingSell','nullScore','stringScore','outOfRange','zeroMaximum','badReasons']){
  const p=data()['/api/confluence'];if(bad==='missingSell')delete p.sell;if(bad==='nullScore')p.sell.score=null;if(bad==='stringScore')p.sell.score='0';if(bad==='outOfRange')p.sell.score=11;if(bad==='zeroMaximum')p.sell.max_score=0;if(bad==='badReasons')p.sell.reasons={};
  x=await open('backtest.html',data());v=await refresh(x,p);assert.equal(v.buy,'—');assert.equal(v.sell,'—');record('malformed second panel cannot leave first panel current: '+bad,v);await close(x);
 }
 x=await open('backtest.html',data());v=await x.page.evaluate(()=>{const original=performance.now.bind(performance);Object.defineProperty(performance,'now',{value:()=>original()+25000});confluenceExpiry();return document.getElementById('cg-buy').textContent});assert.equal(v,'—');record('monotonic local expiry clears confluence without another fetch',v);await close(x);
 x=await open('backtest.html',data());v=await x.page.evaluate(async p=>{let count=0,release;fetch=()=>{count++;return new Promise(r=>release=()=>r({ok:true,json:async()=>p}))};const first=loadConfluence();await loadConfluence();release();await first;return {count,grade:document.getElementById('cg-buy').textContent}},data()['/api/confluence']);assert.equal(v.count,1);assert.equal(v.grade,'A (9/10)');record('confluence poll does not overlap',v);await close(x);
 const zero=data();zero['/api/confluence'].buy={score:0,max_score:10,grade:'F',action:'No live signals',reasons:[]};x=await open('backtest.html',zero);v=await x.page.locator('#cg-buy').innerText();assert.equal(v,'F (0/10)');record('legitimate zero score is preserved',v);await close(x);
 x=await open('backtest.html',data(),200,undefined,503);v=await x.page.locator('#cg-buy').innerText();assert.equal(v,'—');record('missing shared helper fails closed without page exceptions',v);await close(x);
 for(const type of ['blockedGate','malformedReady']){const p=data()['/api/confluence'];if(type==='blockedGate')p.publication_gate.ready=false;else p.ready=1;x=await open('backtest.html',data());v=await refresh(x,p);assert.equal(v.buy,'—');assert.equal(v.sell,'—');record('affirmative confluence requires literal readiness and eligible gate: '+type,v);await close(x)}
 const expiring=data();expiring['/api/confluence'].expires_utc=new Date(Date.now()+15000).toISOString();x=await open('backtest.html',expiring);v=await x.page.evaluate(()=>{const original=Date.now;Date.now=()=>original()+16000;const publicationStillFresh=ConfluenceGuard.gate(confluencePacket);confluenceExpiry();return {publicationStillFresh,grade:document.getElementById('cg-buy').textContent}});assert(v.publicationStillFresh);assert.equal(v.grade,'—');record('signal expiry clears scores before publication TTL',v);await close(x);
 const report={cases:results.length,browser:browser.version(),allPassed:true,results};if(output)fs.writeFileSync(output,JSON.stringify(report,null,2));console.log(JSON.stringify({cases:results.length,allPassed:true}));
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
