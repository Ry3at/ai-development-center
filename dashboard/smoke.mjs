// Exercise a fresh offline export in Chromium without touching the user's history.
import {chromium} from 'playwright-core';
import {promisify} from 'node:util';
import {execFile} from 'node:child_process';
import {mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import assert from 'node:assert/strict';

const home = mkdtempSync(join(tmpdir(), 'aidc-ui-'));
let browser;
try {
  function cli(...args) {
    return promisify(execFile)('python3', ['-m','aidc','--home',home,...args], {cwd:'..', timeout:30000});
  }
  await cli('demo');
  await cli('dashboard','--export');
  browser = await chromium.launch({executablePath:process.env.CHROME_BIN || undefined, chromiumSandbox:true});
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.setDefaultTimeout(5000);
  await page.goto(pathToFileURL(join(home, 'dashboard.html')).href);
  await page.getByText('Task dependencies').waitFor();
  assert.equal(await page.locator('.attempt').count(),5);
  assert.equal(await page.locator('.node').count(),3);
  await page.locator('.node').filter({hasText:'total'}).click();
  await page.getByText('Requires addition, multiplication',{exact:false}).waitFor();
  await page.getByText('total.py',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Patch'}).click();
  await page.getByText('+def add', {exact:false}).first().waitFor();
  await page.getByRole('button',{name:'Events'}).click();
  await page.getByText('attempt 1').first().waitFor();
  await page.getByRole('searchbox').fill('absent-job');
  await page.getByText('No matching runs').waitFor();
  await page.getByRole('searchbox').fill('');
  await page.getByText('Task dependencies').waitFor();
  for(const width of [390,1280]){
    await page.setViewportSize({width,height:820});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
  }
  assert.deepEqual(errors,[]);
  console.log('Offline dashboard passed in Chromium');
} finally {
  await browser?.close();
  rmSync(home,{recursive:true,force:true});
}
