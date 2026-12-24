// Run the local classifiers against public CSV fixtures in an isolated workspace.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import {spawn,execFileSync} from 'node:child_process';
import {mkdtempSync,rmSync,writeFileSync,readFileSync} from 'node:fs';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {once} from 'node:events';

const listener=createServer().listen(0,'127.0.0.1');
await once(listener,'listening');
const port=listener.address().port;
listener.close();
await once(listener,'close');
const home=mkdtempSync(join(tmpdir(),'aidc-experiments-'));
const state=join(home,'state');
const prefix=['-m','aidc','--home',state];
const cli=(...args)=>execFileSync('.venv/bin/python',[...prefix,...args],{cwd:'..',encoding:'utf8'});
let server,exited,browser,page;
try{
  cli('init');
  const auto=join(home,'combined.csv');
  writeFileSync(auto,'value,label\n1,low\n2,low\n3,low\n4,low\n7,high\n8,high\n9,high\n10,high\n');
  cli('experiment','import','lab','examples/evaluation/train.csv','examples/evaluation/holdout.csv',auto);
  server=spawn('.venv/bin/python',[...prefix,'dashboard','--workspace','--port',String(port)],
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
  const field=name=>['Training CSV','Holdout','Gaussian variance floor','Scoring device','Compare accuracy on this split'].includes(name)
    ?page.getByRole('combobox',{name,exact:true}):page.getByLabel(name,{exact:true});
  const mobile=async()=>{
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    await page.setViewportSize({width:1280,height:910});
  };
  const center=page.locator('experiment-center');
  await button('Experiments').click();
  await field('Class column').fill('absent');
  await button('Validate data').click();
  await center.getByText(/Class column missing/).waitFor();
  await field('Class column').fill('label');
  assert.equal(await field('Training CSV').inputValue(),'train.csv');
  await field('Holdout').selectOption('holdout.csv');
  await button('Validate data').click();
  await center.getByText('4 training · 4 holdout').waitFor();
  await field('Class column').fill('other');
  assert.equal(await button('Train and evaluate').count(),0);
  await field('Class column').fill('label');
  await button('Validate data').click();
  const train=async name=>{
    await field('Experiment ID').fill(name);
    await button('Train and evaluate').click();
    await center.getByRole('heading',{name,exact:true}).waitFor({timeout:40000});
  };
  await train('first');
  assert.equal(await field('Experiment ID').inputValue(),'');
  const results=field('Holdout measurements');
  assert.equal(await results.getByText('4/4').count(),2);
  assert.equal(await results.getByText('2/4').count(),1);
  await button('Majority class').click();
  assert.equal(await field('Confusion matrix').locator('td.working').allTextContents().then(x=>x.join(',')),'2,0');
  await field('Gaussian variance floor').selectOption('0.1');
  if(process.env.AIDC_TEST_GPU==='1')await field('Scoring device').selectOption('gpu');
  await train('second');
  await field('Compare accuracy on this split').selectOption('first');
  assert.equal(await results.getByText('0.0 pp',{exact:true}).count(),3);
  await mobile();
  const pending=page.waitForEvent('download');
  await button('Download model and evidence').click();
  const file=await pending;
  assert.equal(file.suggestedFilename(),'second-evaluation.zip');
  const archive=await file.path();
  const entry=name=>JSON.parse(execFileSync('unzip',['-p',archive,name],{encoding:'utf8'}));
  const evidence=entry('metrics.json');
  assert.equal(evidence.variance_floor,0.1);
  assert.equal(evidence.device,process.env.AIDC_TEST_GPU==='1'?'gpu':'cpu');
  assert.equal(evidence.scores.gaussian.correct,4);
  // Independently replay the fitted parameters on the public one-feature holdout.
  const model=entry('model.json');
  assert.equal(model.split,evidence.profile.split);
  const rows=readFileSync('../examples/evaluation/holdout.csv','utf8').trim().split('\n').slice(1);
  for(const [key,classes] of Object.entries(model.candidates)){
    const matrix=model.labels.map(()=>model.labels.map(()=>0));
    for(const row of rows){
      const [value,label]=row.split(',');
      const x=(Number(value)-model.center[0])/model.spread[0];
      const costs=classes.map(c=>c.offset+c.weight[0]*(x-c.mean[0])**2);
      matrix[model.labels.indexOf(label)][costs.indexOf(Math.min(...costs))]++;
    }
    assert.deepEqual(matrix,evidence.scores[key].confusion);
  }
  await field('Class column').fill('label');
  await button('Validate data').click();
  assert.equal(await field('Gaussian variance floor').inputValue(),'0.1');
  await button('Back to mission').click();
  await button('Experiments').click();
  await center.getByRole('heading',{name:'second',exact:true}).waitFor();
  await button(/^first · cpu/).click();
  await center.getByRole('heading',{name:'first',exact:true}).waitFor();
  await field('Training CSV').selectOption('combined.csv');
  await field('Seed').fill('7');
  await button('Validate data').click();
  await center.getByText('6 training · 2 holdout').waitFor();
  await train('stratified');
  assert.equal(await field('Compare accuracy on this split').count(),0);
  await button(/^second · /).click();
  await center.getByRole('heading',{name:'second',exact:true}).waitFor();
  assert.equal(await field('Compare accuracy on this split').locator('option').count(),2);
  assert.deepEqual(errors,[]);
  console.log('Experiment validation, scoring, comparison, evidence, mobile and persisted history passed', evidence.device);
} catch(error){
  if(page)console.error('Experiment alerts',await page.getByRole('alert').allTextContents());
  throw error;
} finally {
  await browser?.close();
  server?.kill();
  if(exited)await exited;
  rmSync(home,{recursive:true,force:true});
}
