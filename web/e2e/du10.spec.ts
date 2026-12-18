import { execFileSync } from 'node:child_process';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { createProject, registerUser } from './helpers';

test('storyboard gap, upload, cached match, manual interval, reload and real export', async ({page}) => {
  await registerUser(page);
  const pid = await createProject(page,'DU10 匹配闭环','idea');
  await page.getByLabel('你的创意').fill('校园活动');
  await page.getByRole('button',{name:'跳过澄清，直接生成'}).click();
  await expect(page.getByLabel('脚本 1 内容')).toBeVisible();
  await page.getByRole('button',{name:/02.*素材准备/}).click();
  const panel=page.getByRole('region',{name:'分镜素材匹配'});
  await panel.getByRole('button',{name:'更新素材匹配'}).click();
  await expect(panel.getByText(/匹配版本 1/)).toBeVisible();
  await expect(panel.getByRole('button',{name:'确认匹配并导出'})).toBeDisabled();
  const file=join(mkdtempSync(join(tmpdir(),'du10-media-')),'du10-fixture.mp4');
  execFileSync('ffmpeg',['-y','-v','error','-f','lavfi','-i','color=c=red:s=160x90:r=30:d=2','-c:v','libx264','-pix_fmt','yuv420p',file]);
  await page.getByLabel('上传真实 MP4',{exact:true}).setInputFiles(file);
  await expect(page.locator('.upload-progress-item.is-done')).toBeVisible();
  await panel.getByRole('button',{name:'更新素材匹配'}).click();
  await expect(panel.getByText(/匹配版本 2/)).toBeVisible({timeout:30000});
  const snapshot = await (await page.request.get(`/api/projects/${pid}/shot-matches`)).json();
  expect(snapshot.analysis_traces.length).toBe(3);
  expect(snapshot.analysis_traces.every((trace: {provider:string}) => trace.provider === 'loopback-fixture')).toBe(true);
  const first=panel.locator('article').first();
  await first.getByLabel('原片起点（秒）').fill('0.2');
  await first.getByLabel('匹配依据').fill('人工修正测试');
  await first.getByRole('button',{name:'保存匹配'}).click();
  await expect(panel.getByText(/匹配版本 3/)).toBeVisible();
  await page.reload();
  await expect(panel.getByText(/人工修正.*人工修正测试/)).toBeVisible();
  // The fixture reuses one interval for three shots; confirm each remaining pick.
  const pending = panel.locator('article').filter({hasText:'自动匹配需要复核'});
  await expect(panel.getByRole('button',{name:'确认匹配并导出'})).toBeDisabled();
  while (await pending.count()) {
    const count = await pending.count();
    const response = page.waitForResponse(r=>r.url().endsWith('/match-commands') && r.request().method()==='POST');
    await pending.first().getByRole('button',{name:'采用候选 1',exact:true}).click();
    expect((await response).status()).toBe(200);
    await expect(pending).toHaveCount(count-1);
  }
  const result=page.waitForResponse(r=>r.url().endsWith('/match-render'));
  await panel.getByRole('button',{name:'确认匹配并导出'}).click();
  expect((await result).status()).toBe(200);
  await expect.poll(async()=>{
    const r=await page.request.get(`/api/projects/${pid}/workspace`);
    return (await r.json()).artifacts.length;
  },{timeout:30000}).toBe(1);
});
