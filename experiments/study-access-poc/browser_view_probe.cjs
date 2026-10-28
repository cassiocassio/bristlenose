const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const [liveFile, output, e2eRoot] = process.argv.slice(2);
if(!liveFile || !output || !e2eRoot)throw new Error('live file, output directory and E2E root required');
const { chromium, webkit } = require(path.join(e2eRoot,'node_modules/playwright'));
const assert = require('assert/strict');
const live = JSON.parse(fs.readFileSync(liveFile,'utf8'));
assert.match(live.url, /^http:\/\/127\.0\.0\.1:\d+$/);
const headers = { Authorization:'Bearer synthetic-view-browser-token', 'X-Bristlenose-Report-Generation':live.actor };
const pause = ms => new Promise(resolve => setTimeout(resolve,ms));
function tree(root) {
 const found = {};
 function visit(dir) { for (const entry of fs.readdirSync(dir,{withFileTypes:true})) {
  const file=path.join(dir,entry.name), key=path.relative(root,file);
  if(entry.isDirectory()) visit(file);
  else if(entry.isFile()) found[key]=crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
  else throw new Error('unexpected synthetic source entry');
 } }
 visit(root);return found;
}
(async () => {
 const sessions=[]; const results=[];
 const source=path.join(live.control,'study'); const initial=tree(source);
 try {
  for(const [name,engine] of [['chromium',chromium],['webkit',webkit]]) {
   const browser=await engine.launch({headless:true});
   const session={name,browser,errors:[],external:[]};
   sessions.push(session); // Own it before context/page creation can fail.
   const context=await browser.newContext({viewport:{width:1400,height:1000}});
   session.context=context;
   const page=await context.newPage(); session.page=page;
   const errors=session.errors; const external=session.external;
   page.on('request',request=>{if(!request.url().startsWith(live.url+'/') && !/^(data:|blob:)/.test(request.url()))external.push(request.url());});
   page.on('pageerror', error=>errors.push(error.message));
   const info=await context.request.get(live.url+'/api/projects/1/info',{headers});
   assert.equal(info.status(),200); assert.equal((await info.json()).project_name,'Private identity');
   const navigation=await page.goto(live.url+'/report/quotes/',{waitUntil:'domcontentloaded',timeout:20000});
   assert.equal(navigation.status(),200);
   await page.getByTestId('bn-quote-q-p1-0-text').waitFor({state:'visible',timeout:20000});
   assert.match(await page.getByTestId('bn-quote-q-p1-0-text').innerText(),/A: original quote/);
   assert.deepEqual(await page.evaluate(()=>window.__BRISTLENOSE_REPORT_VIEW__),{epoch:0,checkpoint:null});
   assert.equal(navigation.headers()['x-bristlenose-view-epoch'],'0');
   results.push({browser:name,workingMounted:true});
  }
  const saved='Saved private B for view-bound browser check';
  const written=await sessions[0].context.request.patch(live.url+'/api/projects/1/edits',{headers,data:{'q-p1-0':saved}});
  assert.equal(written.status(),200);
  assert.deepEqual(tree(source),initial); // Includes original DB/WAL and payloads.
  fs.writeFileSync(path.join(live.control,'fence'),'synthetic remote completion');
  const deadline=Date.now()+10000;
  while(!fs.existsSync(path.join(live.control,'fenced'))) {if(Date.now()>deadline)throw new Error('fence did not complete');await pause(25);}
  const fencedSource=tree(source); let pinned;
  for(const session of sessions) {
   assert.match(await session.page.getByTestId('bn-quote-q-p1-0-text').innerText(),/A: original quote/);
   results.find(row=>row.browser===session.name).oldDocumentStillHeldA=true;
   const navigation=await session.page.reload({waitUntil:'domcontentloaded',timeout:20000});
   assert.equal(navigation.status(),200);
   await session.page.getByTestId('bn-quote-q-p1-0-text').waitFor({state:'visible',timeout:20000});
   await session.page.waitForFunction(text=>document.querySelector('[data-testid="bn-quote-q-p1-0-text"]')?.textContent?.includes(text),saved,{timeout:10000});
   const binding=await session.page.evaluate(()=>window.__BRISTLENOSE_REPORT_VIEW__);
   assert.equal(binding.epoch,1); assert.equal(binding.checkpoint,navigation.headers()['x-bristlenose-read-checkpoint']);
   assert.equal(navigation.headers()['x-bristlenose-view-epoch'],'1');
   if(pinned)assert.equal(binding.checkpoint,pinned); pinned=binding.checkpoint;
   assert.deepEqual(session.errors,[]); assert.deepEqual(session.external,[]);
   results.find(row=>row.browser===session.name).retainedMountedWithSavedData=true;
  }
  assert.deepEqual(tree(source),fencedSource);
  const outcome={results,originalSourceUnchangedByEdit:true,sourceUnchangedByRetainedBrowsing:true,manualDocumentReload:true,externalBrowserRequests:false,
   automaticTransition:false,uiReadOnlyAffordancesCertified:false};
  fs.writeFileSync(path.join(output,'result.json'),JSON.stringify(outcome,null,2));
  console.log(JSON.stringify(outcome));
 } catch(error) {
  for(const session of sessions) {
   try {fs.writeFileSync(path.join(output,'failure-'+session.name+'.json'),JSON.stringify({url:session.page.url(),body:(await session.page.locator('body').innerText()).slice(0,12000),rootChildren:await session.page.locator('#bn-app-root').evaluate(node=>node.children.length),errors:session.errors},null,2));} catch {}
  }
  throw error;
 } finally {
  const cleanup=await Promise.allSettled(sessions.map(session=>session.browser.close()));
  fs.writeFileSync(path.join(live.control,'stop'),'done');
  if(cleanup.some(result=>result.status==='rejected')) {
   console.error('An owned browser failed to close'); process.exitCode=1;
  }
 }
})().catch(error=>{console.error(error);process.exitCode=1;});
