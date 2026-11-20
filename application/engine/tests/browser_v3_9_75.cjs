/* Full packaged-page regressions; synthetic, intercepted local API traffic. */
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]||path.join(__dirname,'..'));
const output=process.argv[3];const results=[];let boot={};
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
 await context.addInitScript(config=>{for(const [k,v] of Object.entries(config.values||{}))localStorage.setItem(k,v);for(const method of config.deny||[])Storage.prototype[method]=function(){throw new DOMException('blocked test storage','SecurityError')};},boot);
 const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{const u=new URL(route.request().url());if(u.hostname!=='127.0.0.1')return route.abort();if(u.pathname==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(root,file),'utf8')});if(u.pathname==='/publication-guard.js')return route.fulfill({status:scriptStatus,contentType:'application/javascript',body:scriptStatus===200?fs.readFileSync(path.join(root,'publication_guard.js'),'utf8'):'/* unavailable */'});if(u.pathname.startsWith('/api/'))return route.fulfill({status,contentType:'application/json',body:JSON.stringify(data[u.pathname]||{})});return route.abort();});
 await page.goto('http://127.0.0.1:18765/');await page.waitForTimeout(300);return {context,page,errors};}
 function record(name,observation){results.push({name,passed:true,observation});}
 async function close(x){assert.deepEqual(x.errors,[],'Unexpected page exceptions');await x.context.close()}
 let x,v;
 boot={deny:['getItem','removeItem','setItem']};x=await open('market_terminal.html');v=await x.page.evaluate(()=>({bars:C.all.length,warning:document.getElementById('storageWarning')?.textContent}));assert.equal(v.bars,60);assert(v.warning.includes('storage'));assert((await x.page.locator('#chart').boundingBox()).height>100);record('denied storage does not prevent chart startup',v);await close(x);
 boot={values:{btcusd_workspace:'{broken'},deny:['removeItem']};x=await open('market_terminal.html');v=await x.page.evaluate(()=>({bars:C.all.length,raw:localStorage.getItem('btcusd_workspace'),drawings:C.drawings.length}));assert.equal(v.bars,60);assert.equal(v.raw,'{broken');assert.equal(v.drawings,0);record('malformed workspace recovers without deleting original',v);await close(x);
 boot={values:{btcusd_workspace:'{broken'}};x=await open('market_terminal.html');v=await x.page.evaluate(()=>localStorage.getItem('btcusd_workspace'));assert.equal(v,'{broken');record('invalid saved data is preserved when removal is permitted',v);await close(x);
 boot={deny:['setItem']};x=await open('market_terminal.html');v=await x.page.evaluate(()=>{document.getElementById('alertPrice').value='200';addAlert();toggleTheme();C.drawings=[{type:'hline',a:{p:99},color:'#45d5f5'}];finishDrawing();return {alerts:C.alerts.length,drawings:C.drawings.length,warning:document.getElementById('storageWarning')?.textContent}});assert.equal(v.alerts,1);assert.equal(v.drawings,1);assert(v.warning.includes('not saved'));record('quota failure keeps manual changes in memory and warns',v);
 v=await x.page.evaluate(()=>{C.alerts=[{price:99,side:'above',fired:false}];checkAlerts();checkAlerts();return {fired:C.alerts[0].fired,text:document.getElementById('alerts').textContent}});assert(v.fired);assert(v.text.includes('Triggered'));record('alert evaluation survives failed persistence',v);await close(x);
 boot={};x=await open('market_terminal.html');
 for(const price of [0,-1,null,'100']){v=await x.page.evaluate(price=>{C.packets.state.price=price;C.alerts=[{price:200,side:'above',fired:false}];checkAlerts();return document.getElementById('alerts').textContent},price);assert(v.includes('Paused'));assert(!v.includes('Monitoring'));record('invalid quote is labelled paused: '+JSON.stringify(price),v)}
 v=await x.page.evaluate(()=>{C.packets.state.price=100;renderAlerts();return document.getElementById('alerts').textContent});assert(v.includes('Monitoring'));record('valid quote retains monitoring label',v);await close(x);
 const good=[{type:'hline',a:{p:99},color:'#45d5f5'},{type:'trend',a:{p:99,i:0},b:{p:101,i:3},color:'#123456'},{type:'rect',a:{p:99,t:'2026-01-01T00:00:00Z'},b:{p:101,t:'2026-01-01T00:15:00Z'}},{type:'fib',a:{p:99,i:0},b:{p:101,i:3}}];
 const bad=[{type:'hline',a:{p:null}},{type:'hline',a:{p:'100'}},{type:'hline',a:{p:-1}},{type:'trend',a:{p:99,i:0}},{type:'rect',a:{p:99,i:0},b:'bad'},{type:'fib',a:{p:99,i:0},b:{p:101,t:'bad'}},{type:'trend',a:{p:99,i:-1},b:{p:101,i:1}}];
 boot={values:{btcusd_workspace:JSON.stringify({drawings:[...good,...bad],tf:'M15',ind:{ema:false},zones:false})}};x=await open('market_terminal.html');v=await x.page.evaluate(()=>({count:C.drawings.length,ema:C.ind.ema,zones:C.zones,bars:C.all.length}));assert.equal(v.count,4);assert.equal(v.ema,false);assert.equal(v.zones,false);assert.equal(v.bars,60);record('workspace keeps valid drawings and rejects incomplete anchors',v);
 v=await x.page.evaluate(()=>{saveWorkspace();return JSON.parse(localStorage.getItem('btcusd_workspace')).drawings.length});assert.equal(v,4);record('valid workspace saves normalized drawings',v);await close(x);
 for(const value of [[],42,'bad',false]){boot={values:{btcusd_workspace:JSON.stringify(value)}};x=await open('market_terminal.html');v=await x.page.evaluate(()=>({count:C.drawings.length,bars:C.all.length}));assert.equal(v.count,0);assert.equal(v.bars,60);record('non-object workspace falls back: '+JSON.stringify(value),v);await close(x)}
 const report={cases:results.length,browser:browser.version(),allPassed:true,results};if(output)fs.writeFileSync(output,JSON.stringify(report,null,2));console.log(JSON.stringify({cases:results.length,allPassed:true}));
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)});
