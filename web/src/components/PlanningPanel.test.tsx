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
    await waitFor(() => expect(screen.getByRole('button', { name: '保存手工修改' })).toBeEnabled());
    expect(screen.getByLabelText('脚本 1 内容')).toHaveValue('我的草稿');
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
