import { expect, test, type Page } from '@playwright/test';
import { createProject, registerUser } from './helpers';
import type { Planning } from '../src/api/shooting';

async function saveProgress(page: Page) {
  const response = page.waitForResponse((r) => r.url().endsWith('/plan-commands') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '保存手工修改' }).click();
  const result = await response;
  expect(result.status()).toBe(200);
  await expect(page.getByText('当前计划已保存', { exact: true })).toBeVisible();
  return await result.json() as Planning;
}

test('multi-checklist progress stays linked across tabs, saves and reloads', async ({ page }) => {
  await registerUser(page);
  const id = await createProject(page, 'DU09多清单', 'idea');
  await page.getByLabel('你的创意').fill('多清单回归');
  await page.getByRole('button', { name: '跳过澄清，直接生成' }).click();
  await expect(page.getByLabel('脚本 1 内容')).toBeVisible();
  const initial = await (await page.request.get(`/api/projects/${id}/plans`)).json() as Planning;
  const shotId = initial.plan!.storyboard_shots[0].id;
  const checkId = initial.plan!.checklist[0].id;
  const shotTab = page.getByRole('tab', { name: '结构化分镜' });
  const checkTab = page.getByRole('tab', { name: '拍摄清单' });
  const status = page.getByLabel('拍摄状态').first();
  const checks = page.getByLabel('此项已完成');
  // Checklist-only completion: one item is partial; all linked items finish it.
  await checkTab.click(); await checks.first().check();
  await shotTab.click(); await expect(status).toHaveValue('planned');
  let saved = await saveProgress(page);
  expect(saved.plan!.storyboard_shots[0].status).toBe('planned');
  await page.reload(); await checkTab.click(); await expect(checks.first()).toBeChecked(); await expect(checks.nth(3)).not.toBeChecked();
  await checks.nth(3).check(); await shotTab.click(); await expect(status).toHaveValue('filmed');
  saved = await saveProgress(page); expect(saved.progress.filmed).toBe(1);
  // Shot-only undo synchronizes both checklist items before submission.
  await status.selectOption('planned'); await checkTab.click();
  await expect(checks.first()).not.toBeChecked(); await expect(checks.nth(3)).not.toBeChecked();
  await saveProgress(page); await page.reload(); await shotTab.click(); await expect(status).toHaveValue('planned');
  // The old cross-tab UI could submit status=filmed and completed=false.
  await checkTab.click(); await checks.first().check(); await checks.first().uncheck();
  await shotTab.click(); await status.selectOption('filmed');
  await checkTab.click(); await expect(checks.first()).toBeChecked(); await expect(checks.nth(3)).toBeChecked();
  saved = await saveProgress(page); expect(saved.progress.filmed).toBe(1);
  // Whole-shot completion then undo one item keeps its sibling completed.
  await shotTab.click(); await status.selectOption('planned'); await status.selectOption('filmed');
  await checkTab.click(); await checks.first().uncheck();
  await expect(checks.nth(3)).toBeChecked(); await shotTab.click(); await expect(status).toHaveValue('planned');
  saved = await saveProgress(page); expect(saved.progress.filmed).toBe(0);
  await page.reload(); await checkTab.click(); await expect(checks.first()).not.toBeChecked(); await expect(checks.nth(3)).toBeChecked();
  // Skip clears all linked items. Editing a skipped checklist resumes planned.
  await shotTab.click(); await status.selectOption('skipped'); saved = await saveProgress(page);
  const skippedItems = saved.plan!.checklist.filter((c) => c.shot_id === shotId);
  expect(skippedItems).toHaveLength(2);
  expect(skippedItems.every((c) => !c.completed)).toBe(true);
  await page.reload(); await shotTab.click(); await expect(status).toHaveValue('skipped');
  await checkTab.click(); await checks.first().check(); await shotTab.click(); await expect(status).toHaveValue('planned');
  saved = await saveProgress(page); expect(saved.plan!.storyboard_shots[0].status).toBe('planned');
  // A truly contradictory client request is still atomically rejected.
  const csrf = (await page.context().cookies()).find((c) => c.name === 'aiclip_csrf')!.value;
  const rejected = await page.request.post(`/api/projects/${id}/plan-commands`, { headers: { 'X-CSRF-Token': csrf }, data: {
    action: 'edit', expected_revision: saved.current_revision, idempotency_key: crypto.randomUUID(), patches: [
      { kind: 'shot', id: shotId, changes: { status: 'filmed' } }, { kind: 'checklist', id: checkId, changes: { completed: false } },
    ],
  } });
  expect(rejected.status()).toBe(422);
  expect((await rejected.json()).code).toBe('planning_progress_conflict');
  const persisted = await page.request.get(`/api/projects/${id}/plans`);
  expect((await persisted.json()).plan).toEqual(saved.plan);
});

for (const source of ['分镜状态', '清单勾选']) {
  test(`legacy conflict recovery by ${source} retains text after save failure and refresh`, async ({ page }) => {
    await registerUser(page);
    const id = await createProject(page, 'DU09旧草稿恢复', 'idea');
    await page.getByLabel('你的创意').fill('记录校园篮球赛');
    await page.getByRole('button', { name: '跳过澄清，直接生成' }).click();
    await expect(page.getByLabel('脚本 1 内容')).toBeVisible();
    const initial = await (await page.request.get(`/api/projects/${id}/plans`)).json() as Planning;
    await page.evaluate(({ projectId, plan }) => sessionStorage.setItem(`aiclip:planning-draft:${projectId}`, JSON.stringify({
      goal: '保留创意', clarification: '', instruction: '保留修改要求', selected: [], edits: {
        [`shot:${plan!.storyboard_shots[0].id}`]: { status: 'filmed', framing: '旧特写' },
        [`checklist:${plan!.checklist[0].id}`]: { completed: false, notes: '旧备注' },
        [`script:${plan!.script[0].id}`]: { text: '旧脚本' },
      },
    })), { projectId: id, plan: initial.plan });
    await page.reload(); await expect(page.getByText(/发现旧草稿/)).toBeVisible();
    await expect(page.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
    await page.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' }).click();
    await page.getByRole('button', { name: `按${source}恢复进度` }).click();
    await expect(page.getByLabel('脚本 1 内容')).toHaveValue('旧脚本');
    const fail = (route: import('@playwright/test').Route) => route.fulfill({ status: 502, contentType: 'application/json', body: JSON.stringify({ code: 'planning_provider_failed', message: '临时失败', retryable: true, trace_id: 'e2e' }) });
    await page.route('**/plan-commands', fail);
    await page.getByRole('button', { name: '保存手工修改' }).click();
    await expect(page.getByRole('alert')).toContainText('临时失败');
    await page.reload(); await expect(page.getByLabel('脚本 1 内容')).toHaveValue('旧脚本');
    await expect(page.getByText(/发现旧草稿/)).toHaveCount(0);
    await page.getByRole('tab', { name: '结构化分镜' }).click();
    await expect(page.getByLabel('景别', { exact: true }).first()).toHaveValue('旧特写');
    await expect(page.getByLabel('拍摄状态').first()).toHaveValue(source === '分镜状态' ? 'filmed' : 'planned');
    await page.getByRole('tab', { name: '拍摄清单' }).click();
    await expect(page.getByLabel('现场备注').first()).toHaveValue('旧备注');
    await page.unroute('**/plan-commands', fail);
    const saved = await saveProgress(page); expect(saved.progress.filmed).toBe(source === '分镜状态' ? 1 : 0);
    await page.reload(); await page.getByRole('tab', { name: '拍摄清单' }).click();
    if (source === '分镜状态') await expect(page.getByLabel('此项已完成').first()).toBeChecked();
    else await expect(page.getByLabel('此项已完成').first()).not.toBeChecked();
    await expect(page.getByLabel('现场备注').first()).toHaveValue('旧备注');
  });
}

test('restored draft requires revision review and still respects a later server conflict', async ({ page }) => {
  await registerUser(page);
  const id = await createProject(page, 'DU09草稿版本保护', 'idea');
  await page.getByLabel('你的创意').fill('记录校园篮球赛');
  await page.getByRole('button', { name: '跳过澄清，直接生成' }).click();
  await expect(page.getByLabel('脚本 1 内容')).toBeVisible();
  const initial = await (await page.request.get(`/api/projects/${id}/plans`)).json() as Planning;
  const shotId = initial.plan!.storyboard_shots[0].id;
  const csrf = (await page.context().cookies()).find((c) => c.name === 'aiclip_csrf')!.value;
  async function remoteSkip(revision: number) {
    const response = await page.request.post(`/api/projects/${id}/plan-commands`, { headers: { 'X-CSRF-Token': csrf }, data: {
      action: 'edit', expected_revision: revision, idempotency_key: crypto.randomUUID(),
      patches: [{ kind: 'shot', id: shotId, changes: { status: 'skipped' } }],
    } });
    expect(response.status()).toBe(200);
    return await response.json() as Planning;
  }
  await page.getByLabel('脚本 1 内容').fill('未提交文字不能丢失');
  await page.getByRole('tab', { name: '结构化分镜' }).click();
  await page.getByLabel('拍摄状态').first().selectOption('filmed');
  const remote = await remoteSkip(initial.current_revision);
  await page.reload();
  await expect(page.getByText(`草稿基于计划 v${initial.current_revision}`, { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
  expect((await (await page.request.get(`/api/projects/${id}/plans`)).json()).plan.storyboard_shots[0].status).toBe('skipped');
  // Returning from another product stage cannot silently acknowledge the draft either.
  await page.getByRole('button', { name: '使用已有素材，直接开剪' }).click();
  await page.goto(`/projects/${id}/workspace/planning`);
  await expect(page.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
  await page.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' }).click();
  // A second remote edit after review must still produce a real 409.
  const newer = await remoteSkip(remote.current_revision);
  const failed = page.waitForResponse((r) => r.url().endsWith('/plan-commands') && r.request().method() === 'POST');
  await page.getByRole('button', { name: '保存手工修改' }).click();
  const response = await failed;
  expect(response.request().postDataJSON().expected_revision).toBe(remote.current_revision);
  expect(response.status()).toBe(409);
  await expect(page.getByLabel('脚本 1 内容')).toHaveValue('未提交文字不能丢失');
  await page.getByRole('button', { name: '载入最新计划（保留草稿）' }).click();
  await expect(page.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
  await page.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' }).click();
  const saved = await saveProgress(page);
  expect(saved.current_revision).toBe(newer.current_revision + 1);
  expect(saved.plan!.storyboard_shots[0].status).toBe('filmed');
  expect(saved.plan!.script[0].text).toBe('未提交文字不能丢失');
  await page.reload();
  await expect(page.getByText('当前计划已保存', { exact: true })).toBeVisible();
  await expect(page.getByLabel('脚本 1 内容')).toHaveValue('未提交文字不能丢失');
});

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
