// Actual popup source; synthetic bridge. No MT5 or native financial execution.
const {chromium}=require('playwright'),fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const app=path.resolve(process.argv[2]),out=process.argv[3],observe=process.argv.includes('--observe');
const results=[];const pass=name=>results.push({name,passed:true});
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/local/bin/chromium',args:['--no-sandbox']});try{
 async function open(width=760){const context=await browser.newContext({viewport:{width,height:650}}),page=await context.newPage(),errors=[];
 page.on('pageerror',e=>errors.push(e.message));await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(app,'trade_setup.html'),'utf8')}));await page.goto('http://127.0.0.1:18890/');
 await page.evaluate(()=>{window.calls=[];window.previews=0;window.cancelled=0;window.serverName='Fake-Demo';window.pywebview={api:{preview:async()=>{previews++;return {ok:true,account:{mode:'DEMO',login:123,server:serverName,currency:'USD',symbol:'BTCUSDm',equity:10000,news_calendar:'test/calendar.csv'}}},arm:payload=>{calls.push(payload);return new Promise(resolve=>window.finishArm=resolve)},cancel:async()=>{cancelled++}}};dispatchEvent(new Event('pywebviewready'))});
 await page.waitForFunction(()=>!document.getElementById('arm').disabled);return {page,context,errors};}
 async function submit(x){await x.page.locator('#review').check();await x.page.locator('#arm').click();await x.page.waitForFunction(()=>calls.length===1)}
 async function locked(page,expected){for(const id of ['risk','lots','loss','count','review','refresh'])assert.equal(await page.locator('#'+id).isDisabled(),expected,id)}
 async function close(x){assert.deepEqual(x.errors,[]);await x.context.close()}
 if(observe){let x=await open();await submit(x);const states=await x.page.evaluate(()=>({payload:calls[0],controls:Object.fromEntries(['risk','lots','loss','count','review','refresh'].map(k=>[k,document.getElementById(k).disabled]))}));fs.writeFileSync(out,JSON.stringify(states,null,2));await close(x);return;}
 for(const width of [760,390]){
 let x=await open(width);assert.equal(await x.page.locator('input[type=text],#confirm').count(),0);pass(`@${width} no typed security challenge`);
 await submit(x);await locked(x.page,true);pass(`@${width} settings and refresh locked while native Start pending`);
 assert(await x.page.locator('#cancel').isEnabled());pass(`@${width} Cancel remains available while pending`);
 assert.deepEqual(await x.page.evaluate(()=>calls[0].confirmation),{login:123,server:'Fake-Demo',currency:'USD',symbol:'BTCUSDm'});pass(`@${width} complete reviewed identity sent without typing`);
 await x.page.evaluate(()=>document.getElementById('setup').dispatchEvent(new Event('submit',{cancelable:true})));assert.equal(await x.page.evaluate(()=>calls.length),1);pass(`@${width} duplicate pending submit ignored`);
 await x.page.evaluate(()=>finishArm({ok:false,error:'Synthetic broker change'}));await x.page.waitForFunction(()=>!document.getElementById('risk').disabled);await locked(x.page,false);assert(await x.page.locator('#arm').isEnabled());pass(`@${width} rejection restores editable controls without claiming armed`);
 assert((await x.page.locator('#result').innerText()).startsWith('Not armed:'));await x.page.locator('#risk').fill('0.1');assert.equal(await x.page.locator('#risk').inputValue(),'0.1');pass(`@${width} limits can be corrected after failure`);
 await x.page.evaluate(()=>serverName='Other-Demo');await x.page.locator('#refresh').click();await x.page.waitForFunction(()=>document.getElementById('account').textContent.includes('Other-Demo'));assert(!(await x.page.locator('#review').isChecked()));pass(`@${width} refreshed account requires a fresh review acknowledgement`);
 await x.page.locator('#arm').click();assert.equal(await x.page.evaluate(()=>calls.length),1);pass(`@${width} no restart without renewed review`);
 await x.page.locator('#review').check();await x.page.locator('#arm').click();await x.page.waitForFunction(()=>calls.length===2);assert.equal(await x.page.evaluate(()=>calls[1].confirmation.server),'Other-Demo');pass(`@${width} renewed Start uses newly displayed server identity`);
 await x.page.evaluate(()=>finishArm({ok:true,status:{armed:true,limits:{risk_pct:.1,lot_cap:.01,daily_loss_pct:.3,max_trades:1}}}));await x.page.waitForFunction(()=>document.getElementById('result').textContent.startsWith('ARMED'));await locked(x.page,true);pass(`@${width} successful session remains read-only`);
 assert.equal(await x.page.locator('#loss').inputValue(),'0.3');assert.equal(await x.page.locator('#count').inputValue(),'1');pass(`@${width} durable effective daily caps shown, not higher requested caps`);
 const before=await x.page.evaluate(()=>previews);await x.page.evaluate(()=>document.getElementById('refresh').onclick());assert.equal(await x.page.evaluate(()=>previews),before);pass(`@${width} committed refresh cannot relabel the session`);
 await x.page.evaluate(()=>document.getElementById('setup').dispatchEvent(new Event('submit',{cancelable:true})));assert.equal(await x.page.evaluate(()=>calls.length),2);pass(`@${width} committed submit remains single-use`);
 await x.page.evaluate(()=>scrollTo(0,document.documentElement.scrollHeight));const m=await x.page.evaluate(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,y:scrollY,h:document.documentElement.scrollHeight,v:innerHeight}));assert(m.scrollWidth<=width);assert(m.y+m.v>=m.h-2);pass(`@${width} locked popup scrolls to the result without overflow`);
 if(out)await x.page.screenshot({path:path.join(path.dirname(out),`popup-v90-armed-${width}.png`),fullPage:true});await x.page.locator('#cancel').click();assert.equal(await x.page.evaluate(()=>cancelled),1);pass(`@${width} Close still dispatches to native bridge after success`);await close(x);
 }
 const report={cases:results.length,allPassed:true,browser:browser.version(),nativeWebView2Tested:false,results};if(out)fs.writeFileSync(out,JSON.stringify(report,null,2));console.log(JSON.stringify({cases:results.length,allPassed:true}));
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
