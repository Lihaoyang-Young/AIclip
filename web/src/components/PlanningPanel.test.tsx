import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PlanningPanel } from './PlanningPanel';
import { ApiError } from '../api/client';
import type { Planning } from '../api/shooting';

const api = vi.hoisted(() => ({ get: vi.fn(), send: vi.fn() }));
vi.mock('../api/shooting', () => ({ getPlanning: api.get, sendPlanning: api.send }));

const empty: Planning = { plan: null, current_revision: 0, progress: { total: 0, filmed: 0, required: 0, required_filmed: 0 }, questions: ['主体是什么？', '给谁看？', '风格是什么？'], warnings: [] };
const loaded: Planning = { ...empty, current_revision: 1, plan: {
  schema_version: 1, version: 1, goal: '校园活动', narrative: '准备、经过、收尾', protected_properties: {},
  script: [{ id: 'script_1', text: '介绍活动', shot_ids: ['shot_1'] }],
  storyboard_shots: [{ id: 'shot_1', purpose: '交代现场', action: '拍活动入口', dialogue: '', framing: '全景', camera_position: '平视', movement: '固定', required: true, status: 'planned' }],
  checklist: [{ id: 'check_1', shot_id: 'shot_1', text: '拍入口', notes: '', completed: false }],
} };
function setup() {
  const onBusy = vi.fn();
  const onContinue = vi.fn();
  return { ...render(<PlanningPanel projectId="project-09" disabled={false} onBusyChange={onBusy} onContinue={onContinue} />), onBusy, onContinue };
}
beforeEach(() => { vi.clearAllMocks(); sessionStorage.clear(); api.get.mockResolvedValue(empty); });

describe('DU09 planning workspace', () => {
  function multiChecklist() {
    const result = structuredClone(loaded);
    result.plan!.checklist.push({ id: 'check_2', shot_id: 'shot_1', text: '补拍特写', notes: '', completed: false });
    api.get.mockResolvedValue(result);
    return result;
  }
  async function tab(name: string) { fireEvent.click(await screen.findByRole('tab', { name })); }
  function save() { fireEvent.click(screen.getByRole('button', { name: '保存手工修改' })); }
  it('links shot-only drafts immediately and submits only shot progress', async () => {
    multiChecklist(); api.send.mockResolvedValue(loaded); setup();
    await tab('结构化分镜');
    fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'filmed' } });
    await tab('拍摄清单');
    expect(screen.getAllByLabelText('此项已完成').every((input) => (input as HTMLInputElement).checked)).toBe(true);
    save();
    await waitFor(() => expect(api.send).toHaveBeenCalledWith('project-09', expect.objectContaining({ patches: [{ kind: 'shot', id: 'shot_1', changes: { status: 'filmed' } }] })));
  });
  it('aggregates checklist-only edits, keeping partial progress planned', async () => {
    multiChecklist(); api.send.mockResolvedValue(loaded); setup();
    await tab('拍摄清单');
    fireEvent.click(screen.getAllByLabelText('此项已完成')[0]);
    await tab('结构化分镜'); expect(screen.getByLabelText('拍摄状态')).toHaveValue('planned');
    await tab('拍摄清单'); fireEvent.click(screen.getAllByLabelText('此项已完成')[1]);
    await tab('结构化分镜'); expect(screen.getByLabelText('拍摄状态')).toHaveValue('filmed');
    save();
    await waitFor(() => expect(api.send).toHaveBeenCalledWith('project-09', expect.objectContaining({ patches: [
      { kind: 'checklist', id: 'check_1', changes: { completed: true } }, { kind: 'checklist', id: 'check_2', changes: { completed: true } },
    ] })));
  });
  it('cross-tab undo preserves sibling completions and text through failed save and remount', async () => {
    multiChecklist(); api.send.mockRejectedValue(new Error('保存失败'));
    let view = setup(); await tab('结构化分镜');
    fireEvent.change(screen.getByLabelText('景别'), { target: { value: '我的特写' } });
    fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'filmed' } });
    await tab('拍摄清单'); fireEvent.click(screen.getAllByLabelText('此项已完成')[0]);
    expect(screen.getAllByLabelText('此项已完成')[1]).toBeChecked();
    await tab('结构化分镜'); expect(screen.getByLabelText('拍摄状态')).toHaveValue('planned');
    save(); await screen.findByRole('alert');
    expect(api.send.mock.calls[0][1].patches).toEqual([
      { kind: 'shot', id: 'shot_1', changes: { framing: '我的特写' } },
      { kind: 'checklist', id: 'check_1', changes: { completed: false } },
      { kind: 'checklist', id: 'check_2', changes: { completed: true } },
    ]);
    view.unmount(); view = setup(); await tab('结构化分镜');
    expect(screen.getByLabelText('拍摄状态')).toHaveValue('planned'); expect(screen.getByLabelText('景别')).toHaveValue('我的特写');
    await tab('拍摄清单'); expect(screen.getAllByLabelText('此项已完成')[0]).not.toBeChecked(); expect(screen.getAllByLabelText('此项已完成')[1]).toBeChecked();
    await tab('结构化分镜'); fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'filmed' } });
    api.send.mockResolvedValue(loaded); save();
    await waitFor(() => expect(api.send.mock.calls[1][1].patches).toEqual([{ kind: 'shot', id: 'shot_1', changes: { framing: '我的特写', status: 'filmed' } }]));
  });
  it('matches skipped and uncomplete semantics without losing unrelated edits', async () => {
    const result = multiChecklist(); result.plan!.storyboard_shots[0].status = 'skipped'; api.get.mockResolvedValue(result);
    setup(); await tab('结构化分镜'); expect(screen.getByLabelText('拍摄状态')).toHaveValue('skipped');
    fireEvent.change(screen.getByLabelText('景别'), { target: { value: '近景' } });
    expect(screen.getByLabelText('拍摄状态')).toHaveValue('skipped');
    await tab('拍摄清单'); fireEvent.click(screen.getAllByLabelText('此项已完成')[0]);
    await tab('结构化分镜'); expect(screen.getByLabelText('拍摄状态')).toHaveValue('planned');
    fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'filmed' } });
    fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'planned' } });
    await tab('拍摄清单'); expect(screen.getAllByLabelText('此项已完成').every((input) => !(input as HTMLInputElement).checked)).toBe(true);
    await tab('结构化分镜'); fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'skipped' } });
    await tab('拍摄清单'); expect(screen.getAllByLabelText('此项已完成').every((input) => !(input as HTMLInputElement).checked)).toBe(true);
  });
  it.each(['分镜状态', '清单勾选'])('recovers old conflicting drafts by %s while retaining all text', async (source) => {
    multiChecklist(); api.send.mockResolvedValue(loaded);
    sessionStorage.setItem('aiclip:planning-draft:project-09', JSON.stringify({ goal: '保留创意', clarification: '', instruction: '保留指令', selected: [], edits: {
      'shot:shot_1': { status: 'filmed', framing: '旧景别' }, 'checklist:check_1': { completed: false, notes: '旧备注' }, 'script:script_1': { text: '旧脚本' },
    } }));
    setup(); await screen.findByText(/发现旧草稿/);
    expect(screen.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
    expect(screen.getByRole('button', { name: `按${source}恢复进度` })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' }));
    fireEvent.click(screen.getByRole('button', { name: `按${source}恢复进度` }));
    expect(screen.queryByText(/发现旧草稿/)).not.toBeInTheDocument();
    expect(screen.getByLabelText('脚本 1 内容')).toHaveValue('旧脚本');
    await tab('结构化分镜'); expect(screen.getByLabelText('景别')).toHaveValue('旧景别');
    expect(screen.getByLabelText('拍摄状态')).toHaveValue(source === '分镜状态' ? 'filmed' : 'planned');
    await tab('拍摄清单'); expect(screen.getAllByLabelText('现场备注')[0]).toHaveValue('旧备注');
    if (source === '分镜状态') expect(screen.getAllByLabelText('此项已完成')[0]).toBeChecked();
    else expect(screen.getAllByLabelText('此项已完成')[0]).not.toBeChecked();
    save(); await waitFor(() => expect(api.send).toHaveBeenCalledOnce());
    const patches = api.send.mock.calls[0][1].patches;
    expect(patches.find((p: { kind: string }) => p.kind === 'shot').changes).toEqual(source === '分镜状态' ? { status: 'filmed', framing: '旧景别' } : { framing: '旧景别' });
  });
  it('can skip unanswered clarification and generate from a sentence', async () => {
    api.send.mockResolvedValue(loaded);
    setup();
    fireEvent.change(await screen.findByLabelText('你的创意'), { target: { value: '校园活动' } });
    fireEvent.click(screen.getByRole('button', { name: '跳过澄清，直接生成' }));
    await screen.findByLabelText('创作目标');
    expect(api.send).toHaveBeenCalledWith('project-09', expect.objectContaining({ action: 'generate', expected_revision: 0, goal: '校园活动', clarification: '' }));
  });
  it('keeps a manual draft after 409 and explicit reload', async () => {
    api.get.mockResolvedValue(loaded);
    api.send.mockRejectedValue(new ApiError('拍摄计划已更新', { status: 409, code: 'planning_revision_conflict', retryable: false, traceId: 't', currentRevision: 2 }));
    setup();
    fireEvent.change(await screen.findByLabelText('脚本 1 内容'), { target: { value: '我的草稿' } });
    fireEvent.click(screen.getByRole('button', { name: '保存手工修改' }));
    await screen.findByRole('alert');
    expect(screen.getByLabelText('脚本 1 内容')).toHaveValue('我的草稿');
    api.get.mockResolvedValue({ ...loaded, current_revision: 2, plan: { ...loaded.plan!, version: 2 } });
    fireEvent.click(screen.getByRole('button', { name: '载入最新计划（保留草稿）' }));
    await screen.findByText(/草稿基于计划 v1/);
    expect(screen.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
    expect(api.send).toHaveBeenCalledOnce();
    fireEvent.click(screen.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' }));
    await waitFor(() => expect(screen.getByRole('button', { name: '保存手工修改' })).toBeEnabled());
    expect(screen.getByLabelText('脚本 1 内容')).toHaveValue('我的草稿');
  });
  it('does not silently rebase restored progress over another client revision', async () => {
    api.get.mockResolvedValue(loaded);
    const view = setup(); await tab('结构化分镜');
    fireEvent.change(screen.getByLabelText('拍摄状态'), { target: { value: 'filmed' } });
    await tab('文字脚本');
    fireEvent.change(screen.getByLabelText('脚本 1 内容'), { target: { value: '我的未提交脚本' } });
    expect(JSON.parse(sessionStorage.getItem('aiclip:planning-draft:project-09')!).baseRevision).toBe(1);
    view.unmount();
    const remote = structuredClone(loaded);
    remote.current_revision = 2; remote.plan!.version = 2;
    remote.plan!.storyboard_shots[0].status = 'skipped';
    remote.plan!.script[0].text = '另一客户端的新脚本';
    api.get.mockResolvedValue(remote);
    setup(); await screen.findByText(/草稿基于计划 v1/);
    expect(screen.getByRole('button', { name: '保存手工修改' })).toBeDisabled();
    expect(screen.getByText('另一客户端的新脚本')).toBeInTheDocument();
    expect(screen.getByText('skipped')).toBeInTheDocument();
    expect(api.send).not.toHaveBeenCalled();
    // Refreshing again must not turn the unacknowledged draft into a v2 draft.
    expect(JSON.parse(sessionStorage.getItem('aiclip:planning-draft:project-09')!).baseRevision).toBe(1);
    fireEvent.click(screen.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' }));
    expect(screen.getByLabelText('脚本 1 内容')).toHaveValue('我的未提交脚本');
    const saved = structuredClone(remote); saved.current_revision = 3; saved.plan!.version = 3;
    api.send.mockResolvedValue(saved); save();
    await waitFor(() => expect(api.send).toHaveBeenCalledWith('project-09', expect.objectContaining({ action: 'edit', expected_revision: 2 })));
    await screen.findByText('当前计划已保存');
    fireEvent.change(screen.getByLabelText('脚本 1 内容'), { target: { value: '保存后的新修改' } });
    save();
    await waitFor(() => expect(api.send).toHaveBeenLastCalledWith('project-09', expect.objectContaining({ expected_revision: 3 })));
  });
  it('restores a same-version draft without an unnecessary rebase', async () => {
    api.get.mockResolvedValue(loaded);
    const view = setup();
    fireEvent.change(await screen.findByLabelText('脚本 1 内容'), { target: { value: '同版本草稿' } });
    view.unmount(); setup();
    expect(await screen.findByLabelText('脚本 1 内容')).toHaveValue('同版本草稿');
    expect(screen.queryByRole('button', { name: '已核对最新计划，保留草稿继续编辑' })).not.toBeInTheDocument();
    api.send.mockResolvedValue(loaded); save();
    await waitFor(() => expect(api.send).toHaveBeenCalledWith('project-09', expect.objectContaining({ expected_revision: 1 })));
  });
  it('keeps removed-target drafts for inspection but does not rebind invalid targets', async () => {
    sessionStorage.setItem('aiclip:planning-draft:project-09', JSON.stringify({ goal: '', clarification: '', instruction: '', selected: [], baseRevision: 1, edits: { 'shot:removed': { dialogue: '不能丢失的旁白' } } }));
    api.get.mockResolvedValue({ ...loaded, current_revision: 2 });
    setup(); await screen.findByText(/草稿基于计划 v1/);
    expect(screen.getByText('不能丢失的旁白')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '已核对最新计划，保留草稿继续编辑' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: '放弃草稿' }));
    await screen.findByText('当前计划已保存');
    expect(api.send).not.toHaveBeenCalled();
  });
  it('requires saving pending edits before changing protection revision', async () => {
    const protectedPlan = structuredClone(loaded);
    protectedPlan.plan!.protected_properties = { 'script:script_1': ['text'] };
    api.get.mockResolvedValue(protectedPlan); setup();
    const unprotect = await screen.findByRole('button', { name: '解除 text 保护', hidden: true });
    expect(unprotect).toBeEnabled();
    fireEvent.change(screen.getByLabelText('脚本 1 内容'), { target: { value: '仍未保存' } });
    expect(unprotect).toBeDisabled();
    expect(api.send).not.toHaveBeenCalled();
  });
  it('releases parent busy when unmounted during generation', async () => {
    let resolve: (value: Planning) => void = () => {};
    api.send.mockImplementation(() => new Promise<Planning>((done) => { resolve = done; }));
    const view = setup();
    fireEvent.change(await screen.findByLabelText('你的创意'), { target: { value: '校园活动' } });
    fireEvent.click(screen.getByRole('button', { name: '跳过澄清，直接生成' }));
    await waitFor(() => expect(view.onBusy).toHaveBeenLastCalledWith(true));
    view.unmount();
    expect(view.onBusy).toHaveBeenLastCalledWith(false);
    await act(async () => { resolve(loaded); });
    expect(view.onBusy).toHaveBeenLastCalledWith(false);
  });
  it('sends only selected shot IDs to natural language editing', async () => {
    api.get.mockResolvedValue(loaded); api.send.mockResolvedValue(loaded); setup();
    await screen.findByLabelText('创作目标');
    fireEvent.click(screen.getByRole('tab', { name: '结构化分镜' }));
    fireEvent.click(screen.getByLabelText('选择镜头 1供 AI 修改'));
    fireEvent.change(screen.getByLabelText('自然语言修改要求'), { target: { value: '只调整动作指导' } });
    fireEvent.click(screen.getByRole('button', { name: 'AI 局部修改' }));
    await waitFor(() => expect(api.send).toHaveBeenCalledWith('project-09', expect.objectContaining({ targets: [{ kind: 'shot', id: 'shot_1' }], action: 'regenerate' })));
  });
  it('allows direct asset flow without a ShootingPlan', async () => {
    const view = setup(); await screen.findByLabelText('你的创意');
    fireEvent.click(screen.getByRole('button', { name: '使用已有素材，直接开剪' }));
    expect(view.onContinue).toHaveBeenCalledOnce(); expect(api.send).not.toHaveBeenCalled();
  });
});
