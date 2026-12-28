// Test the privileged browser session in a disposable checkout with a local OpenCode stand-in.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {mkdtempSync,rmSync,readFileSync,writeFileSync,existsSync} from 'node:fs';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {once} from 'node:events';

const listener=createServer().listen(0,'127.0.0.1');
await once(listener,'listening');
const port=listener.address().port;
listener.close();
await once(listener,'close');
const home=mkdtempSync(join(tmpdir(),'aidc-develop-'));
const state=join(home,'state');
const prefix=['-m','aidc','--home',state];
const cli=(...args)=>execFileSync('.venv/bin/python',[...prefix,...args],{cwd:'..',encoding:'utf8'});
let server,exited,browser,page;
try{
  cli('init');
  const config=join(state,'config.json'), exe=join(home,'worker');
  writeFileSync(exe,readFileSync('../tests/fixtures/management_worker.py'),{mode:0o700});
  writeFileSync(config,JSON.stringify({...JSON.parse(readFileSync(config)),opencode:exe,model:'test/local',daily_token_limit:5000,daily_cost_limit_usd:1}));
  writeFileSync(join(home,'cli-team'),'');
  const raw=join(home,'proposal.json');
  writeFileSync(raw,JSON.stringify({question:'Which operation?'}));
  server=spawn('.venv/bin/python',[...prefix,'dashboard','--workspace','--allow-model','test/reader','--port',String(port)],
    {cwd:'..',stdio:['ignore','pipe','inherit']});
  exited=once(server,'exit');
  const url=await Promise.race([once(server.stdout,'data').then(([data])=>data.toString().trim().split(' ').at(-1)),
    exited.then(()=>{throw Error('Dashboard failed to start')})]);
  browser=await chromium.launch({executablePath:process.env.CHROME_BIN || undefined,chromiumSandbox:true});
  page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(12000);
  await page.goto(url);
  const button=name=>page.getByRole('button',{name,exact:typeof name==='string'});
  const field=name=>page.getByLabel(name,{exact:true});
  const manager=page.locator('mission-manager');
  const status=state=>page.locator('.missions').getByText(state,{exact:true}).waitFor();
  const confirm=()=>page.once('dialog',dialog=>dialog.accept());
  const mobile=async()=>{
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    await page.setViewportSize({width:1280,height:910});
  };
  const workspace=page.locator('project-workspace');
  const request=field('Development request');
  await request.fill('Build a public integer calculator');
  page.once('dialog',d=>d.dismiss());
  await button('Start with OpenCode').click();
  assert(!existsSync(join(home,'planner-input')));
  confirm();
  await button('Start with OpenCode').click();
  await workspace.getByText('Which operation?',{exact:true}).waitFor();
  assert.equal(await page.locator('.row').count(),0);
  const design={title:'Integer addition',summary:'Two signed inputs, one sum. Try -5 and 8.',
    requests:[{entry:'api.py',method:'POST',path:'/sum',body:[12,14],status:200,expect:{total:26}}],
    examples:['3','6'].map(expect=>({entry:'add.py',args:['-5','8','--save'],expect})),tasks:[
    {role:'software',file:'add.py',prompt:'Build a CLI taking two integer arguments',after:[]},
    {role:'qa',file:'test_add.py',prompt:'Test addition',after:['add.py']},
    {role:'software',file:'api.py',prompt:'Build a FastAPI endpoint',after:[]},
    {role:'software',file:'src/main.ts',prompt:'Build an Angular total counter',after:[]}
  ]};
  writeFileSync(raw,JSON.stringify(design));
  await request.fill('Addition with signed integers');
  confirm();
  await button('Send to manager').click();
  const draft=button(/^Open draft/);
  await draft.waitFor();
  await workspace.locator('.proposed').filter({hasText:'qa · after task1'}).waitFor();
  assert(readFileSync(join(home,'planner-input'),'utf8').includes('Which operation?'));
  assert.equal(await page.locator('.row').count(),0);
  await mobile();
  await page.goto('about:blank');
  await page.goto(url);
  await draft.waitFor();
  await draft.click();
  await status('DRAFT');
  await button('Review plan').click();
  await manager.getByText('Requires task1',{exact:true}).waitFor();
  const checks=manager.locator('.behavior');
  await checks.getByText('Run pytest · test_add.py').waitFor();
  await checks.getByText(/Expected "6"/).waitFor();
  await checks.getByText(/Expect HTTP 200/).waitFor();
  await checks.getByText(/Compile Angular/).waitFor();
  await mobile();
  await manager.getByRole('checkbox').check();
  confirm();
  await button('Approve and queue').click();
  await page.locator('.summary [data-state=QUEUED]').waitFor();
  confirm();
  await button('Start live job').click();
  await page.locator('.worker-progress').filter({hasText:'add.py'}).filter({hasText:'configured idle limit'}).waitFor();
  writeFileSync(join(home,'monitor-ready'),'');
  await page.locator('.summary [data-state=PASSED]').waitFor({timeout:60000});
  await button(/^Manage app-/).click();
  await button('Review result').click();
  await manager.locator('pre').filter({hasText:'return a+b'}).waitFor();
  await checks.getByText(/Attempt 1 .* CLI 2 .* Output mismatch/).waitFor();
  await checks.getByText(/Attempt 2 .* CLI 2 .* Passed/).waitFor();
  await checks.getByText(/Attempt 2 .* pytest .*1\/1 passed/).waitFor();
  await checks.getByText(/Attempt 1 .* Angular .* Build failed TS2322/).waitFor();
  await checks.getByText(/Attempt 1 .* FastAPI .* response mismatch/).waitFor();
  await checks.getByText(/Attempt 2 .* Angular .* Passed/).waitFor();
  await checks.getByText(/Attempt 2 .* FastAPI .* Passed/).waitFor();
  assert((await manager.locator('pre.result').textContent()).includes('sum(n)'));
  assert.equal(await button('Run Python').count(),0);
  await manager.getByRole('checkbox').check();
  confirm();
  await button('Accept result').click();
  await status('ACCEPTED');
  const download=page.waitForEvent('download',{timeout:45000});
  confirm();
  await button('Build Angular ZIP').click();
  const archive=await download;
  const site=join(home,'site');
  execFileSync('unzip',['-q',await archive.path(),'-d',site]);
  const view=await browser.newPage({offline:true});
  view.setDefaultTimeout(6000);
  view.on('pageerror',e=>errors.push(e.message));
  await view.goto(pathToFileURL(join(site,'index.html')).href);
  await view.getByRole('button',{name:'Total 3'}).click();
  await view.getByRole('button',{name:'Total 4'}).waitFor();
  await view.close();
  await field('Arguments · one per line').fill('-5\n8');
  confirm();
  await button('Run Python').click();
  await page.locator('pre.console').waitFor();
  assert.equal((await page.locator('pre.console').textContent()).trim(),'3');
  await field('Arguments · one per line').fill('-5\n8\n--save');
  for(const [version,total] of [[1,'3'],[2,'6']]){
    confirm();
    await button('Run with saved data').click();
    await page.getByText('Saved data · version '+version).waitFor();
    assert.equal((await page.locator('pre.console').textContent()).trim(),total);
  }
  const pending=page.waitForEvent('download');
  await button('Download data ZIP').click();
  const data=await pending;
  const bytes=execFileSync('unzip',['-p',await data.path(),'saved.db']);
  assert.equal(bytes.subarray(0,15).toString(),'SQLite format 3');
  if(existsSync('../.venv/aidc-runtime/fastapi')){
    await page.getByRole('combobox',{name:'Python output'}).selectOption('api.py');
    await page.getByText('Test a FastAPI endpoint').click();
    await page.getByRole('combobox',{name:'HTTP method'}).selectOption('POST');
    await field('Request path').fill('/sum');
    // Only this test fixture gets a bridge. The downloaded ZIP retains its offline policy.
    const front=await browser.newPage({offline:true,serviceWorkers:'block'});
    await front.route('**/*',async route=>{
      const req=route.request(),url=new URL(req.url());
      if(url.origin!=='https://aidc.invalid')return route.abort();
      if(url.pathname==='/')return route.fulfill({contentType:'text/html',
        body:'<app-root></app-root><script src="/app.js"></script>'});
      if(url.pathname==='/app.js')return route.fulfill({path:join(site,'app.js')});
      if(url.pathname!=='/sum'||req.method()!=='POST')return route.abort();
      assert.deepEqual(req.postDataJSON(),[12,14]);
      await field('JSON body (optional)').fill(req.postData());
      confirm();
      await button('Send local request').click();
      const output=page.locator('pre.console').filter({hasText:'HTTP 200'});
      const body=(await output.innerText()).match(/^HTTP 200\n(\{.*\})$/m);
      if(!body)return route.abort();
      const result=JSON.parse(body[1]);
      await route.fulfill({json:result});
    });
    await front.goto('https://aidc.invalid/');
    await front.getByRole('button',{name:'Calculate'}).click();
    await front.getByText('Server total 26').waitFor({timeout:15000});
    await front.close();
  }
  await page.getByRole('combobox',{name:'Python output'}).selectOption('test_add.py');
  confirm();
  await button('Run tests without arguments').click();
  await page.locator('pre.console').filter({hasText:'1, failures or errors 0'}).waitFor();
  if(existsSync('../.venv/aidc-runtime/pytest')){
    confirm();
    await button('Run pytest').click();
    await page.locator('pre.console').filter({hasText:'1 passed'}).waitFor();
  }
  await mobile();
  await button('Request another change').click();
  await workspace.getByText(/Previous delivery · /).waitFor();
  await button('add.py').click();
  await workspace.locator('pre.preview').filter({hasText:'return a+b'}).waitFor();
  await request.fill('Add support for subtraction');
  await page.getByLabel(/Include up to three/).check();
  writeFileSync(raw,JSON.stringify({...design,title:'Subtraction',requests:[],tasks:[
    {...design.tasks[0],prompt:'Extend the existing command with subtraction'}]}));
  confirm();
  await button('Send to manager').click();
  await draft.waitFor();
  const input=readFileSync(join(home,'planner-input'),'utf8');
  assert(input.includes('Addition with signed integers') && input.includes('test_add.py'));
  assert(!input.includes('return a+b'));
  await draft.click();
  await status('DRAFT');
  await page.getByRole('heading',{name:'Subtraction',exact:true}).waitFor();
  await button('Workspace').click();
  await button('add.py').click();
  await button('Edit a copy').click();
  await field('Edit source').fill('def add(a,b): return a + b\n');
  await mobile();
  await button('Save as new project').click();
  await workspace.getByText(/Local edit of/).waitFor();
  await button('add.py').click();
  await workspace.locator('pre.preview').filter({hasText:'return a + b'}).waitFor();
  assert.equal(await workspace.locator('.exchange').count(),0);
  assert.deepEqual(errors,[]);
  console.log('Goal, clarification, restored plan, execution, acceptance, Python preview, tests and follow-up passed');
} catch(error){
  if(page)console.error('UI alerts',await page.getByRole('alert').allTextContents());
  throw error;
} finally {
  await browser?.close();
  server?.kill();
  if(exited)await exited;
  rmSync(home,{recursive:true,force:true});
}
