import assert from 'node:assert/strict';
import {writeFileSync,readFileSync,existsSync} from 'node:fs';
import {join} from 'node:path';

export async function verifyRoadmap({page,url,workspace,request,manager,button,field,confirm,mobile,status,raw,home}){
  const panel=workspace.locator('project-roadmap');
  const prompt=join(home,'planner-input');
  await field('Project ID').fill('calculator');
  await button('Create local project').click();
  await panel.locator('.roadmap > summary').click();
  await button('Plan milestones').click();
  await field('Project goal').fill('Plan a calculator with usage instructions');
  const items=[{milestone:'Basics',request:'Add two numbers'},{milestone:'Release',request:'Document the result'}];
  writeFileSync(raw,JSON.stringify(items));
  page.once('dialog',d=>d.dismiss());
  await button('Suggest milestones with OpenCode').click();
  assert(!existsSync(prompt));
  confirm();
  await button('Suggest milestones with OpenCode').click();
  await field('Request 2').waitFor();
  assert.equal(await field('Request 2').inputValue(),items[1].request);
  assert.deepEqual(JSON.parse(readFileSync(prompt,'utf8').trim().split('\n').at(-1)),{goal:'Plan a calculator with usage instructions'});
  await button('Add roadmap item').click();
  await field('Request 3').waitFor();
  await panel.locator('.road-item').nth(2).getByText('Move up').click();
  await page.waitForFunction(()=>document.querySelectorAll('.road-item textarea')[2]?.value==='Document the result');
  await panel.locator('.road-item').nth(1).getByText('Remove item').click();
  await field('Request 3').waitFor({state:'detached'});
  assert.equal(await field('Request 2').inputValue(),items[1].request);
  await field('After accepting a result').selectOption('milestone');
  await mobile();
  await button('Save roadmap').click();
  await panel.getByText('0 / 2 accepted').waitFor();
  await page.goto('about:blank');
  await page.goto(url);
  await panel.getByText('0 / 2 accepted').waitFor();
  for(let i=0;i<2;i++){
    const file=i?'README.md':'add.py';
    writeFileSync(raw,JSON.stringify({title:items[i].milestone,summary:'Implement this item',
      tasks:[{file,role:'software',prompt:items[i].request,after:[]}]}));
    await button('Prepare next request').click();
    await workspace.getByText('Tracking the next roadmap item').waitFor();
    assert.equal(await request.inputValue(),items[i].request);
    confirm();
    await button('Send to manager').click();
    await button(/^Open draft/).click();
    assert(!readFileSync(prompt,'utf8').includes(items[1-i].request));
    await status('DRAFT');
    await button('Review plan').click();
    await manager.getByText('Roadmap item '+(i+1)+' · '+items[i].milestone).waitFor();
    await manager.getByRole('checkbox').check();
    confirm();
    await button('Approve and queue').click();
    await page.locator('.summary [data-state=QUEUED]').waitFor();
    confirm();
    await button('Start live job').click();
    await page.locator('.summary [data-state=PASSED]').waitFor({timeout:30000});
    await button(/^Manage (calculator|step)-/).click();
    await button('Review result').click();
    await manager.getByRole('checkbox').check();
    confirm();
    const before=readFileSync(prompt,'utf8');
    await button('Accept result').click();
    await button('Return to roadmap').click();
    if(!i){
      await panel.getByText('1 / 2 accepted').waitFor();
      await button('Continue with accepted files').click();
      await button('add.py').waitFor();
      await button('Edit roadmap').click();
      await field('After accepting a result').selectOption('automatic');
      await button('Save roadmap').click();
      await panel.getByText(/Always prepare the next project/).waitFor();
    }
    assert.equal(readFileSync(prompt,'utf8'),before);
  }
  await panel.getByText('2 / 2 accepted').waitFor();
  await panel.getByText('All roadmap items accepted.').waitFor();
  await button('README.md').click();
  await workspace.locator('pre.preview').filter({hasText:'Call add'}).waitFor();
  await button('add.py').click();
  await workspace.locator('pre.preview').filter({hasText:'return a+b'}).waitFor();
  await mobile();
  console.log('Roadmap proposal, editing, milestone checkpoint, two accepted missions and automatic follow-up passed');
}
