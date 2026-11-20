// Popup behavior only. Fake JS bridge; no MT5/native calls.
const {chromium}=require('playwright');
const fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const app=path.resolve(process.argv[2]||path.join(__dirname,'../..')),out=process.argv[3];
const results=[];function pass(name){results.push({name,passed:true})}
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/local/bin/chromium',args:['--no-sandbox']});
try{
 async function open(options={}){const context=await browser.newContext({viewport:{width:690,height:800}}),page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',route=>route.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(app,'trade_setup.html'),'utf8').replace('</head>',`<script>try{window.nativeBridgeFunctionProbe=new Function('return 7')()}catch(e){window.nativeBridgeFunctionProbe=e.name}</script></head>`)}));
 await page.goto('http://127.0.0.1:18888/');
 assert(await page.locator('#arm').isDisabled());
 await page.evaluate(opts=>{window.calls=[];window.cancelled=0;window.pywebview={api:{preview:async()=>opts.fail?{ok:false,error:'Scanner not ready'}:{ok:true,account:{mode:'DEMO',login:123,server:opts.xss?'<img src=x onerror=alert(1)>':'Fake-Demo',symbol:'BTCUSDm',currency:'USD',equity:10000,news_calendar:'example/news_calendar.csv'}},arm:async p=>{calls.push(p);if(opts.armError)return {ok:false,error:'<script>not executed</script>'};return {ok:true,status:{armed:true}}},cancel:async()=>{cancelled++}}};},options);
 return {page,context,errors}}
 async function ready(x){await x.page.evaluate(()=>dispatchEvent(new Event('pywebviewready')));await x.page.waitForTimeout(20)}
 async function fill(x){await x.page.locator('#review').check()}
 async function close(x){assert.deepEqual(x.errors,[]);await x.context.close()}
 let x=await open();pass('arm unavailable before bridge/account preflight');assert.equal(await x.page.evaluate(()=>window.nativeBridgeFunctionProbe),7);pass('popup CSP permits pywebview-style dynamic bridge function construction');await ready(x);assert(await x.page.locator('#arm').isEnabled());assert((await x.page.locator('#account').innerText()).includes('BTCUSDm'));pass('demo account and exact broker suffix visible');
 assert.equal(await x.page.locator('input[type=text],#confirm').count(),0);pass('no typed security phrase or code is present');
 await x.page.locator('#review').uncheck();await x.page.locator('#arm').click();assert.equal(await x.page.evaluate(()=>calls.length),0);pass('news review acknowledgement required');
 await fill(x);await x.page.locator('#risk').fill('3');await x.page.locator('#arm').click();assert.equal(await x.page.evaluate(()=>calls.length),0);pass('form bounds prevent oversized risk');
 await x.page.locator('#risk').fill('0.25');await x.page.locator('#arm').click();let payload=await x.page.evaluate(()=>calls[0]);assert.deepEqual(payload,{risk_pct:.25,lot_cap:.01,daily_loss_pct:1,max_trades:3,confirmation:{login:123,server:'Fake-Demo',currency:'USD',symbol:'BTCUSDm'},news_reviewed:true});pass('explicit risk lot cap daily caps and account confirmation sent');
 assert(await x.page.locator('#arm').isDisabled());assert((await x.page.locator('#result').innerText()).includes('ARMED — DEMO ONLY'));pass('success locked to single-use demo confirmation');
 await x.page.evaluate(()=>document.getElementById('setup').dispatchEvent(new Event('submit',{cancelable:true})));assert.equal(await x.page.evaluate(()=>calls.length),1);pass('repeated submits cannot arm again');
 assert((await x.page.locator('#result').innerText()).includes('main app window stops'));pass('popup close behavior described');
 await x.page.locator('#cancel').click();assert.equal(await x.page.evaluate(()=>cancelled),1);pass('cancel close uses native bridge');
 await x.page.screenshot({path:out?path.join(path.dirname(out),'trade-setup-preview.png'):'/data/trade-setup-preview.png',fullPage:true});await close(x);
 x=await open({fail:true});await ready(x);assert(await x.page.locator('#arm').isDisabled());assert((await x.page.locator('#result').innerText()).includes('Trading stays disarmed'));pass('failed preview stays disarmed');await close(x);
 x=await open({armError:true});await ready(x);await fill(x);await x.page.locator('#arm').click();assert((await x.page.locator('#result').innerText()).startsWith('Not armed:'));assert(await x.page.locator('#arm').isEnabled());assert.equal(await x.page.locator('#result script').count(),0);pass('arm rejection shown safely without success status');await close(x);
 x=await open({xss:true});await ready(x);assert.equal(await x.page.locator('#account img').count(),0);assert((await x.page.locator('#account').innerText()).includes('<img'));pass('broker labels rendered as text not HTML');await close(x);
 const report={cases:results.length,allPassed:true,browser:browser.version(),nativeWebView2Tested:false,results};if(out)fs.writeFileSync(out,JSON.stringify(report,null,2));console.log(JSON.stringify(report));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
