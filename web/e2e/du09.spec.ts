import { expect, test } from '@playwright/test';
import { createProject, registerUser } from './helpers';

// Uses an explicit offline fixture at the provider boundary. Real model
// acceptance is separately recorded by scripts/du09_real_acceptance.py.
test('idea → script → manual shot → checklist → refresh → assets', async ({ page }) => {
  await registerUser(page);
  await createProject(page, 'DU09校园活动', 'idea');
  await page.getByLabel('你的创意').fill('记录校园篮球赛');
  await page.getByRole('button', { name: '跳过澄清，直接生成' }).click();
  await expect(page.getByLabel('脚本 1 内容')).toBeVisible();
  await page.getByLabel('脚本 1 内容').fill('手工补充：开场交代篮球赛地点');
  await page.getByRole('button', { name: '保存手工修改' }).click();
  await expect(page.getByText('当前计划已保存', { exact: true })).toBeVisible();
  await page.getByRole('tab', { name: '结构化分镜' }).click();
  await page.getByLabel('景别', { exact: true }).first().fill('近景');
  await page.getByLabel('拍摄状态').first().selectOption('filmed');
  await page.getByRole('button', { name: '保存手工修改' }).click();
  await expect(page.getByText('拍摄完成 1/3', { exact: true })).toBeVisible();
  await page.getByLabel('选择镜头 2供 AI 修改').check();
  await page.getByLabel('自然语言修改要求').fill('只把镜头2的运镜改为缓慢横移');
  await page.getByRole('button', { name: 'AI 局部修改' }).click();
  await expect(page.getByLabel('运镜', { exact: true }).nth(1)).toHaveValue('缓慢横移');
  await expect(page.getByLabel('景别', { exact: true }).first()).toHaveValue('近景');
  await page.getByRole('tab', { name: '拍摄清单' }).click();
  await expect(page.getByLabel('此项已完成').first()).toBeChecked();
  await page.reload();
  await expect(page.getByText('拍摄完成 1/3', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: '使用已有素材，直接开剪' }).click();
  await expect(page).toHaveURL(/workspace\/assets$/);
});

test('API failure keeps the idea draft available for retry', async ({ page }) => {
  await registerUser(page);
  await createProject(page, 'DU09失败恢复', 'idea');
  await page.route('**/plan-commands', (route) => route.fulfill({ status: 502, contentType: 'application/json', body: JSON.stringify({ code: 'planning_provider_failed', message: '模型暂不可用', retryable: true, trace_id: 'e2e' }) }));
  await page.getByLabel('你的创意').fill('校园社团活动');
  await page.getByRole('button', { name: '跳过澄清，直接生成' }).click();
  await expect(page.getByRole('alert')).toContainText('原计划和未提交草稿仍保留');
  await expect(page.getByLabel('你的创意')).toHaveValue('校园社团活动');
  await page.reload();
  await expect(page.getByLabel('你的创意')).toHaveValue('校园社团活动');
});
