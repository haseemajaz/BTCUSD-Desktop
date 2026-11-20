// Synthetic APIs; the browser never calls a broker.
const {chromium}=require('playwright'),fs=require('fs'),path=require('path'),assert=require('node:assert/strict');
const root=path.resolve(process.argv[2]),out=path.resolve(process.argv[3]),results=[];
(async()=>{const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});try{
for(const width of [1440,390]){
 const page=await browser.newPage({viewport:{width,height:980},reducedMotion:'reduce'}),errors=[];let fail=false,hold=false,pending=null,calls=0,cacheError='';
 const trade=(id,status='OPEN')=>({id,symbol:'BTCUSD',side:'BUY',timeframe:'M15',pattern:'Synthetic history QA',opened_utc:new Date().toISOString(),entry:103,sl:98,tp:110,status,pnl_r:status==='WIN'?2:null,reason:status==='WIN'?'Target reached':'Monitoring sampled bid/ask'});
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async r=>{const u=new URL(r.request().url());if(u.pathname==='/workspace')return r.fulfill({contentType:'text/html',body:fs.readFileSync(path.join(root,'workspace.html'),'utf8')});if(u.pathname==='/api/workspace')return r.fulfill({json:{version:'3.9.93-btc',display:null,display_only:true,connection:{transport_connected:false,phase:'BLOCKED'},paper:{running:true,message:'Waiting for data'},storage:{display_cache_error:cacheError}}});if(u.pathname==='/desktop/execution-status')return r.fulfill({json:{armed:false}});if(u.pathname==='/api/paper/history'){
 calls++;if(hold){await new Promise(resolve=>pending=resolve);pending=null;}
 if(fail)return r.fulfill({status:503,body:'offline'});
 const off=Number(u.searchParams.get('offset')),selected=Number(u.searchParams.get('selected_id'));
 const rows=off===0?[trade(1)]:[trade(21)];return r.fulfill({json:{trades:rows,total:40,offset:off,limit:20,counts:{OPEN:1,WIN:39},selected_trade:selected?trade(selected,'WIN'):null}});
 }return r.fulfill({status:404,body:'missing'})});
 await page.goto('http://127.0.0.1:18993/workspace');await page.waitForFunction(()=>document.getElementById('total').textContent==='40');
 await page.evaluate(()=>{for(let i=1;i<100;i++)clearInterval(i)});
 const pass=name=>results.push({name:`@${width} ${name}`,passed:true});
 // Selected trade is no longer in the page returned by a subsequent poll.
 await page.evaluate(()=>{selected={...historyData.trades[0],id:99};return loadHistory()});
 assert((await page.locator('#detailBadge').innerText()).includes('#99 · WIN'));pass('off-page selection receives its current saved outcome');
 // Failure must not advance the current page cursor.
 fail=true;await page.locator('#next').click();await page.waitForFunction(()=>!historyBusy);
 assert.equal(await page.evaluate(()=>offset),0);assert((await page.locator('#historyRows').innerText()).includes('#1'));pass('failed next-page request preserves displayed page and cursor');
 assert((await page.locator('#historyStatus').innerText()).includes('retained'));pass('history read failure explicitly marks retained records');fail=false;
 // An in-flight request may not be overtaken by another paging action.
 hold=true;const before=calls;await page.locator('#next').click();await page.waitForFunction(()=>historyBusy);
 assert.equal(await page.locator('#next').isDisabled(),true);assert.equal(await page.locator('#previous').isDisabled(),true);assert.equal(await page.locator('#refreshHistory').isDisabled(),true);pass('paging controls disabled while history request pending');
 await page.evaluate(()=>loadHistory(40));assert.equal(calls,before+1);pass('second paging request cannot mutate cursor during pending request');hold=false;pending();await page.waitForFunction(()=>!historyBusy);
 assert.equal(await page.evaluate(()=>offset),20);assert((await page.locator('#pageLabel').innerText()).includes('21–40'));pass('successful pagination commits matching cursor and rows');
 assert.equal(await page.locator('#previous').isDisabled(),false);assert.equal(await page.locator('#next').isDisabled(),true);pass('paging availability restored from committed page');
 cacheError='OSError: disk full';await page.evaluate(()=>loadWorkspace());assert((await page.locator('#cacheStorage').innerText()).includes('disk full'));pass('display-cache storage error is visible independently of paper history');
 cacheError='';await page.evaluate(()=>loadWorkspace());assert.equal(await page.locator('#cacheStorage').isVisible(),false);pass('recovered cache error is cleared');
 assert((await page.locator('#historyStatus').innerText()).includes('Updated'));pass('successful read restores history freshness label');
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);pass('narrow and desktop page contain all content without page overflow');assert.deepEqual(errors,[]);pass('no uncaught browser errors');
 await page.screenshot({path:path.join(path.dirname(out),`workspace-${width}.png`),fullPage:true});await page.close();
}
fs.writeFileSync(out,JSON.stringify({cases:results.length,allPassed:true,results,nativeMT5Tested:false},null,2));console.log(results.length+' new history/recovery browser scenarios passed');
}finally{await browser.close()}})().catch(e=>{console.error(e);process.exit(1)});
