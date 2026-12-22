// Real FastAPI, Chromium and offline workers. No live authority or profile changes.
import {chromium} from 'playwright-core';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtempSync, rmSync} from 'node:fs';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {once} from 'node:events';

const listener=createServer().listen(0,'127.0.0.1');
await once(listener,'listening');
const port=listener.address().port;
listener.close();
await once(listener,'close');
const home=mkdtempSync(join(tmpdir(),'aidc-connected-'));
const server=spawn('.venv/bin/python',['-m','aidc','--home',home,'dashboard','--port',String(port)],
  {cwd:'..',stdio:['ignore','pipe','inherit']});
const exited=once(server,'exit');
let browser;
try {
  const url=await Promise.race([once(server.stdout,'data').then(([data])=>data.toString().trim().split(' ').at(-1)),
    exited.then(()=>{throw Error('Dashboard failed to start')})]);
  browser=await chromium.launch({executablePath:process.env.CHROME_BIN || undefined,chromiumSandbox:true});
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(12000);
  await page.goto(url);
  const button=name=>page.getByRole('button',{name});
  await page.locator('.capacity').waitFor();
  assert(!page.url().includes('#'));
  await button(/Queue demo/).click();
  await page.getByText('Streaming job events').waitFor();
  await button(/Run next demo/).click();
  await page.locator('.summary [data-state=PASSED]').waitFor();
  await button('Events').click();
  await page.getByText('Review result.patch before applying').waitFor();
  await button('Usage').click();
  await page.getByText(/no model requests/).waitFor();
  assert.equal(await page.locator('.task').count(),5);
  await button('Patch').click();
  await page.getByText('+def add',{exact:false}).first().waitFor();
  assert.deepEqual(errors,[]);
  console.log('Connected dashboard, streaming, demo dispatch, usage and patch passed in Chromium');
} finally {
  await browser?.close();
  server.kill();
  await exited;
  rmSync(home,{recursive:true,force:true});
}
