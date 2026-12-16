import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { changePlanField, progressView, recoverProgress } from './planningProgress';
import { getPlanning, sendPlanning, type Planning, type PlanCommandInput, type PlanPatch, type PlanTarget, type ShootingPlan } from '../api/shooting';

type Props = { projectId: string; disabled: boolean; onContinue: () => void; onBusyChange: (busy: boolean) => void };
type Draft = { goal: string; clarification: string; instruction: string; edits: Record<string, Record<string, unknown>>; selected: PlanTarget[]; baseRevision: number | null };
const emptyDraft: Draft = { goal: '', clarification: '', instruction: '', edits: {}, selected: [], baseRevision: null };
const keyOf = (target: PlanTarget) => `${target.kind}:${target.id}`;

function planObject(plan: ShootingPlan, key: string): Record<string, unknown> | undefined {
  const [kind, id] = key.split(':');
  const obj = kind === 'plan' && id === 'plan' ? plan
    : kind === 'script' ? plan.script.find((item) => item.id === id)
    : kind === 'shot' ? plan.storyboard_shots.find((item) => item.id === id)
    : kind === 'checklist' ? plan.checklist.find((item) => item.id === id) : undefined;
  return obj as Record<string, unknown> | undefined;
}

function displayValue(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value) ?? '（无）';
}

function readDraft(key: string): Draft {
  try {
    const d = JSON.parse(sessionStorage.getItem(key) ?? 'null') as Draft | null;
    if (d && typeof d.goal === 'string' && typeof d.clarification === 'string' && typeof d.instruction === 'string'
      && d.edits && typeof d.edits === 'object' && Array.isArray(d.selected)) return {
        ...d, baseRevision: Number.isSafeInteger(d.baseRevision) && d.baseRevision! >= 0 ? d.baseRevision : null,
      };
  } catch { /* Storage may be unavailable. The in-memory draft still works. */ }
  return emptyDraft;
}

export function PlanningPanel({ projectId, disabled, onContinue, onBusyChange }: Props) {
  const storageKey = `aiclip:planning-draft:${projectId}`;
  const [draft, setDraft] = useState(() => readDraft(storageKey));
  const [data, setData] = useState<Planning | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState<'script' | 'shot' | 'checklist'>('script');
  const [requiredOnly, setRequiredOnly] = useState(false);
  const alive = useRef(true);
  const lock = useRef(false);
  // Retain the same key after transport failures so a lost response can replay.
  const pending = useRef<{ text: string; key: string } | null>(null);

  useEffect(() => {
    alive.current = true;
    const controller = new AbortController();
    getPlanning(projectId, controller.signal).then(setData).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : '无法读取拍摄规划');
    }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => { alive.current = false; controller.abort(); onBusyChange(false); };
  }, [projectId]);

  useEffect(() => {
    try { sessionStorage.setItem(storageKey, JSON.stringify(draft)); } catch { /* Keep editable in memory. */ }
  }, [draft, storageKey]);

  async function reload() {
    setLoading(true);
    try { setData(await getPlanning(projectId)); setConflict(false); setError(null); pending.current = null; }
    catch (cause) { setError(cause instanceof Error ? cause.message : '读取失败，请重试'); }
    finally { setLoading(false); }
  }

  async function execute(command: Omit<PlanCommandInput, 'idempotency_key' | 'expected_revision'>, clearEdits = false) {
    if (!data || lock.current || disabled || loading || conflict || versionMismatch) return;
    if (command.action !== 'edit' && pendingCount > 0) return;
    lock.current = true; setBusy(true); onBusyChange(true); setError(null);
    const body = { ...command, expected_revision: command.action === 'edit' ? draft.baseRevision! : data.current_revision };
    const text = JSON.stringify(body);
    if (pending.current?.text !== text) pending.current = { text, key: crypto.randomUUID() };
    try {
      const result = await sendPlanning(projectId, { ...body, idempotency_key: pending.current.key });
      if (!alive.current) return;
      setData(result); setConflict(false); pending.current = null;
      if (clearEdits) setDraft((d) => ({ ...d, edits: {}, baseRevision: null }));
    } catch (cause) {
      if (!alive.current) return;
      setError(cause instanceof Error ? cause.message : '修改失败，原计划和草稿已保留');
      setConflict(cause instanceof ApiError && cause.code === 'planning_revision_conflict');
    } finally {
      lock.current = false;
      if (alive.current) { setBusy(false); onBusyChange(false); }
    }
  }

  function change(target: PlanTarget, field: string, value: unknown) {
    if (data?.plan && !blocked) setDraft((d) => ({ ...d,
      baseRevision: Object.keys(d.edits).length ? d.baseRevision : data.current_revision,
      edits: changePlanField(data.plan!, d.edits, target, field, value),
    }));
  }
  function choose(target: PlanTarget) {
    setDraft((d) => ({ ...d, selected: d.selected.some((t) => keyOf(t) === keyOf(target))
      ? d.selected.filter((t) => keyOf(t) !== keyOf(target)) : [...d.selected, target] }));
  }
  function selection(target: PlanTarget, label: string) {
    return <label className="planning-select"><input type="checkbox" disabled={blocked} checked={draft.selected.some((t) => keyOf(t) === keyOf(target))} onChange={() => choose(target)} />选择{label}供 AI 修改</label>;
  }
  function field(target: PlanTarget, obj: Record<string, unknown>, name: string, label: string, multiline = false) {
    const value = String(draft.edits[keyOf(target)]?.[name] ?? obj[name] ?? '');
    return <label>{label}{multiline
      ? <textarea rows={3} maxLength={name === 'text' ? 8000 : 4000} value={value} onChange={(e) => change(target, name, e.target.value)} />
      : <input maxLength={500} value={value} onChange={(e) => change(target, name, e.target.value)} />}</label>;
  }
  function protections(target: PlanTarget, plan: ShootingPlan) {
    const fields = plan.protected_properties?.[keyOf(target)] ?? [];
    return fields.length > 0 && <details className="planning-protection"><summary>手改保护：{fields.join('、')}</summary>
      <p>AI 会保留这些属性。只在确实希望 AI 重写时解除对应保护。</p>
      {fields.map((name) => <button key={name} type="button" disabled={blocked || pendingCount > 0} onClick={() => void execute({ action: 'protect', targets: [target], protected_fields: [name], protect: false })}>解除 {name} 保护</button>)}
      {pendingCount > 0 && <p>请先保存或放弃手工草稿，再解除保护。</p>}
    </details>;
  }

  const plan = data?.plan;
  const progress = plan ? progressView(plan, draft.edits) : null;
  const pendingCount = Object.keys(draft.edits).length;
  const versionMismatch = !!data && pendingCount > 0 && draft.baseRevision !== data.current_revision;
  const missingTargets = !!plan && Object.keys(draft.edits).some((key) => !planObject(plan, key));
  const blocked = disabled || busy || loading || conflict || versionMismatch;
  const planTarget: PlanTarget = { kind: 'plan', id: 'plan' };

  return <section className="planning-panel" aria-label="拍摄规划工作区" aria-busy={busy || loading}>
    <div className="planning-heading"><div><span className="section-kicker">从想法到现场</span><h2>拍摄计划</h2></div>
      <button type="button" className="button button-secondary" disabled={busy || disabled} onClick={onContinue}>使用已有素材，直接开剪</button></div>
    {loading && <p role="status">正在读取拍摄计划…</p>}
    {error && <div role="alert" className="planning-error"><p>{error}</p><p>原计划和未提交草稿仍保留。</p>
      <button type="button" disabled={busy || loading} onClick={() => void reload()}>载入最新计划（保留草稿）</button></div>}
    {!loading && !data && <button type="button" onClick={() => void reload()}>重试读取拍摄规划</button>}
    {!loading && data && versionMismatch && <div role="alert" className="planning-error">
      <p>{draft.baseRevision === null ? '旧草稿缺少版本信息。' : `草稿基于计划 v${draft.baseRevision}，最新计划为 v${data.current_revision}。`}为避免覆盖其他地方已保存的修改，请先对照最新计划；草稿文字和进度仍保留，不会自动提交。</p>
      {plan && <details open><summary>对照最新计划与草稿</summary><ul>{Object.entries(draft.edits).flatMap(([key, changes]) => {
        const obj = planObject(plan, key);
        return Object.entries(changes).map(([name, value]) => <li key={`${key}:${name}`}>
          <strong>{key} · {name}</strong><div>最新计划：<span>{obj ? displayValue(obj[name]) : '对象已不存在'}</span></div><div>未提交草稿：<span>{displayValue(value)}</span></div>
        </li>);
      })}</ul></details>}
      {missingTargets && <p>部分草稿对象已不存在，不能直接应用到新计划；请先复制需要保留的文字。</p>}
      <button type="button" disabled={disabled || busy || conflict || !plan || missingTargets} onClick={() => {
        pending.current = null;
        setDraft((d) => ({ ...d, baseRevision: data.current_revision }));
      }}>已核对最新计划，保留草稿继续编辑</button>
    </div>}
    {data && !plan && <fieldset disabled={blocked} className="planning-idea"><legend>先说一句创意</legend>
      <label>你的创意<textarea rows={3} maxLength={8000} value={draft.goal} placeholder="例如：记录校园篮球赛，从赛前准备讲到终场击掌" onChange={(e) => setDraft((d) => ({ ...d, goal: e.target.value }))} /></label>
      <details open><summary>补充拍摄条件（可跳过）</summary><ul>{data.questions.map((q) => <li key={q}>{q}</li>)}</ul>
        <label>补充回答<textarea rows={3} maxLength={8000} value={draft.clarification} onChange={(e) => setDraft((d) => ({ ...d, clarification: e.target.value }))} /></label></details>
      <p>不回答也能生成。你可以之后逐项修改脚本、分镜和清单。</p>
      <button type="button" className="button button-primary" disabled={!draft.goal.trim()} onClick={() => void execute({ action: 'generate', goal: draft.goal, clarification: draft.clarification })}>{busy ? '正在生成…' : draft.clarification.trim() ? '根据补充生成计划' : '跳过澄清，直接生成'}</button>
    </fieldset>}
    {data && plan && <>
      <div className="planning-progress" role="status"><strong>拍摄完成 {data.progress.filmed}/{data.progress.total}</strong><span>必拍完成 {data.progress.required_filmed}/{data.progress.required} · 计划 v{plan.version}</span></div>
      {data.warnings.map((warning) => <p className="planning-hint" key={warning}>{warning}</p>)}
      <p className="planning-hint">分镜与清单即时联动：分镜完成会勾选全部关联项；清单全部完成后分镜完成。部分完成或取消勾选会回到待拍摄。选择跳过会取消关联项。上方进度在保存后更新。</p>
      {!!progress?.conflicts.length && <div role="alert" className="planning-error"><p>发现旧草稿中互相矛盾的拍摄进度。请选择以哪一侧为准统一进度；脚本、分镜文字和备注都会保留，然后点击保存。</p>
        <button type="button" disabled={blocked} onClick={() => setDraft((d) => ({ ...d, edits: recoverProgress(plan, d.edits, 'shot') }))}>按分镜状态恢复进度</button>
        <button type="button" disabled={blocked} onClick={() => setDraft((d) => ({ ...d, edits: recoverProgress(plan, d.edits, 'checklist') }))}>按清单勾选恢复进度</button>
      </div>}
      <fieldset disabled={blocked}><legend>创意与叙事</legend>{selection(planTarget, '创意与叙事')}
        {field(planTarget, plan, 'goal', '创作目标', true)}{field(planTarget, plan, 'narrative', '叙事结构', true)}{protections(planTarget, plan)}</fieldset>
      <div className="planning-tabs" role="tablist" aria-label="规划产物">{([['script', '文字脚本'], ['shot', '结构化分镜'], ['checklist', '拍摄清单']] as const).map(([value, label]) =>
        <button type="button" key={value} role="tab" aria-selected={tab === value} onClick={() => setTab(value)}>{label}</button>)}</div>
      <div role="tabpanel" aria-label={tab === 'script' ? '文字脚本' : tab === 'shot' ? '结构化分镜' : '拍摄清单'}>
        {tab === 'script' && plan.script.map((block, i) => { const t: PlanTarget = { kind: 'script', id: block.id }; return <fieldset key={block.id} disabled={blocked}><legend>脚本 {i + 1}</legend>{selection(t, `脚本 ${i + 1}`)}
          {field(t, block, 'text', `脚本 ${i + 1} 内容`, true)}<p>引用分镜：{block.shot_ids.map((id) => plan.storyboard_shots.findIndex((s) => s.id === id) + 1).join('、')}</p>{protections(t, plan)}</fieldset>; })}
        {tab === 'shot' && plan.storyboard_shots.map((shot, i) => { const t: PlanTarget = { kind: 'shot', id: shot.id }; return <fieldset key={shot.id} disabled={blocked}><legend>镜头 {i + 1} · {shot.required ? '必拍' : '选拍'}</legend>{selection(t, `镜头 ${i + 1}`)}
          {field(t, shot, 'purpose', '叙事用途')}{field(t, shot, 'action', '画面与动作', true)}{field(t, shot, 'dialogue', '台词或旁白', true)}
          <div className="planning-fields">{field(t, shot, 'framing', '景别')}{field(t, shot, 'camera_position', '机位')}{field(t, shot, 'movement', '运镜')}</div>
          <label><input type="checkbox" checked={Boolean(draft.edits[keyOf(t)]?.required ?? shot.required)} onChange={(e) => change(t, 'required', e.target.checked)} />必拍镜头</label>
          <label>拍摄状态<select value={progress!.status[shot.id]} onChange={(e) => change(t, 'status', e.target.value)}><option value="planned">待拍摄</option><option value="filmed">已完成</option><option value="skipped">跳过</option></select></label>{protections(t, plan)}</fieldset>; })}
        {tab === 'checklist' && <><label><input type="checkbox" checked={requiredOnly} onChange={(e) => setRequiredOnly(e.target.checked)} />只看必拍</label>
          {plan.checklist.filter((item) => !requiredOnly || plan.storyboard_shots.find((s) => s.id === item.shot_id)?.required).map((item) => { const t: PlanTarget = { kind: 'checklist', id: item.id }; const i = plan.storyboard_shots.findIndex((s) => s.id === item.shot_id); return <fieldset key={item.id} disabled={blocked}><legend>镜头 {i + 1} 清单</legend>{selection(t, `镜头 ${i + 1} 清单`)}
            {field(t, item, 'text', '拍摄任务', true)}{field(t, item, 'notes', '现场备注', true)}
            <label><input type="checkbox" checked={progress!.completed[item.id]} onChange={(e) => change(t, 'completed', e.target.checked)} />此项已完成</label>{protections(t, plan)}</fieldset>; })}</>}
      </div>
      <div className="planning-save"><span>{pendingCount ? `${pendingCount} 个对象有未提交草稿` : '当前计划已保存'}</span>
        <button className="button button-primary" type="button" disabled={blocked || !pendingCount || !!progress?.conflicts.length} onClick={() => {
          const patches: PlanPatch[] = Object.entries(draft.edits).map(([key, changes]) => { const [kind, id] = key.split(':'); return { kind: kind as PlanTarget['kind'], id, changes }; });
          void execute({ action: 'edit', patches }, true);
        }}>保存手工修改</button><button type="button" disabled={disabled || busy || loading || !pendingCount} onClick={() => {
          pending.current = null;
          setDraft((d) => ({ ...d, edits: {}, baseRevision: null }));
        }}>放弃草稿</button></div>
      <fieldset disabled={blocked}><legend>只修改选中的内容</legend><p>已选 {draft.selected.length} 个对象。手改属性会自动保护；其他内容和对象 ID 保持不变。</p>
        <label>自然语言修改要求<textarea rows={3} maxLength={8000} value={draft.instruction} placeholder="例如：让镜头2改成低机位固定拍摄，突出进球后的动作" onChange={(e) => setDraft((d) => ({ ...d, instruction: e.target.value }))} /></label>
        <button type="button" className="button button-primary" disabled={!draft.selected.length || !draft.instruction.trim() || pendingCount > 0} onClick={() => void execute({ action: 'regenerate', instruction: draft.instruction, targets: draft.selected })}>AI 局部修改</button>
        {pendingCount > 0 && <p>请先保存或放弃手工草稿，再让 AI 修改。</p>}
      </fieldset>
    </>}
    {busy && <p role="status">正在处理，原计划在成功保存前保持不变…</p>}
  </section>;
}
