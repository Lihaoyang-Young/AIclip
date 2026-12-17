import { useEffect, useRef, useState } from 'react';
import { request, getProject, type Asset } from '../api/client';
import { getPlanning } from '../api/shooting';
import { isMatches, type Matches } from '../api/matching';
import type { components } from '../api/generated';

type Row = components['schemas']['MatchRow'];
type Candidate = components['schemas']['MatchCandidate'];
type Command = components['schemas']['MatchCommand'];
const base = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

function MatchEditor({ row, assets, disabled, save }: { row: Row; assets: Asset[]; disabled: boolean; save: (c: Candidate | null) => void }) {
  const [assetId, setAssetId] = useState(row.selected?.asset_id ?? assets.find(a => a.media_type === 'video')?.asset_id ?? '');
  const [start, setStart] = useState((row.selected?.start_us ?? 0)/1e6);
  const [end, setEnd] = useState((row.selected?.end_us ?? 1000000)/1e6);
  const [evidence, setEvidence] = useState(row.selected?.evidence ?? '');
  return <article className="planning-card">
    <h3>{row.purpose} {row.required ? '· 必拍' : '· 可选'}</h3>
    {row.needs_review && <p role="status">{row.manual ? '分镜或场景知识已变化，人工区间已保留，请核对并重新保存匹配。' : '自动匹配需要复核：存在重叠区间或同等候选，请核对完整动作，再明确采用候选或保存匹配。'}</p>}
    <p>{row.selected ? `${row.manual ? '人工修正' : '自动匹配'} · ${row.selected.start_us/1e6}–${row.selected.end_us/1e6}秒 · ${row.selected.evidence}` : row.gap}</p>
    {row.candidates.map((c, i) => <p key={i}>候选 {i+1} · {assets.find(a => a.asset_id === c.asset_id)?.display_name} · {c.start_us/1e6}–{c.end_us/1e6}秒 · {c.confidence === 'uncertain' ? '不确定' : '有依据'}：{c.evidence}
      <button disabled={disabled} onClick={() => save(c)}>采用候选 {i+1}</button></p>)}
    <fieldset disabled={disabled}><legend>手动修正 {row.purpose}</legend>
      <label>匹配素材<select value={assetId} onChange={e => setAssetId(e.target.value)}>{assets.filter(a => a.media_type === 'video').map(a => <option key={a.asset_id} value={a.asset_id}>{a.display_name}</option>)}</select></label>
      <label>原片起点（秒）<input type="number" min="0" step="0.001" value={start} onChange={e => setStart(Number(e.target.value))} /></label>
      <label>原片终点（秒）<input type="number" min="0" step="0.001" value={end} onChange={e => setEnd(Number(e.target.value))} /></label>
      <label>匹配依据<input value={evidence} onChange={e => setEvidence(e.target.value)} maxLength={4000} /></label>
      <button disabled={!assetId || !evidence.trim() || end <= start} onClick={() => save({asset_id:assetId, start_us:Math.round(start*1e6), end_us:Math.round(end*1e6), evidence, confidence:'supported'})}>保存匹配</button>
      <button onClick={() => save(null)}>保留缺口</button>
    </fieldset>
    {assetId && <video controls preload="none" aria-label={`匹配预览 ${row.purpose}`} src={`${base(assets.find(a => a.asset_id === assetId)?.project_id ?? '')}/assets/${encodeURIComponent(assetId)}/media#t=${start},${end}`} style={{width:'100%', maxHeight:200}} />}
  </article>;
}

export function MatchingPanel({ projectId, assets, onRefresh, onBusyChange }: { projectId: string; assets: Asset[]; onRefresh: () => Promise<unknown>; onBusyChange: (busy: boolean) => void }) {
  const [matches, setMatches] = useState<Matches | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [skill, setSkill] = useState<'campus'|'talk'|'basketball'>('campus');
  const [message, setMessage] = useState('');
  const [reload, setReload] = useState(0);
  const initialized = useRef(false);
  const assetKey = assets.map(a => a.asset_id + a.content_hash).sort().join(',');
  useEffect(() => {
    const controller = new AbortController();
    request(`${base(projectId)}/shot-matches`, {signal:controller.signal}, isMatches).then(m => {setMatches(current => current && current.version > m.version ? current : m); setError(''); if (!initialized.current && m.version) {setSkill(m.skill_id as typeof skill); initialized.current = true;}}).catch(e => {if (!controller.signal.aborted) setError(String(e.message));});
    return () => controller.abort();
  }, [projectId, assetKey, reload]);

  async function run(action: 'refresh'|'manual'|'render', row?: Row, selection?: Candidate | null) {
    if (busy) return;
    setBusy(true); onBusyChange(true); setError(''); setMessage('');
    try {
      if (action === 'render') {
        const project = await getProject(projectId);
        await request(`${base(projectId)}/match-render`, {method:'POST', body:{expected_revision:matches!.version, expected_project_revision:project.project_revision, idempotency_key:crypto.randomUUID()}}, v => !!v && typeof v === 'object' && 'job' in v);
        setMessage('导出任务已排队；请保持 Worker 运行，在成片交付查看结果。');
      } else {
        const planning = await getPlanning(projectId);
        if (!planning.plan) throw new Error('请先在拍摄规划中生成并保存计划。');
        const command: Command = { action, expected_revision:matches?.version ?? 0, expected_plan_version:planning.current_revision, idempotency_key:crypto.randomUUID(), skill_id:skill, shot_id:row?.shot_id ?? '', selection:selection ?? null };
        const value = await request(`${base(projectId)}/match-commands`, {method:'POST', body:command}, isMatches);
        setMatches(value); setMessage('匹配已保存；人工修正将在补拍更新时保留。');
      }
      await onRefresh();
    } catch (e) {setError(e instanceof Error ? e.message : '匹配失败，原结果保留');}
    finally {setBusy(false); onBusyChange(false);}
  }
  return <section aria-label="分镜素材匹配" className="planning-panel">
    <h2>分镜素材匹配</h2><p>先上传素材，再按已保存的分镜查找原片区间。补拍更新会复用未变化的分析；建议供创作参考。</p>
    <label>匹配场景<select disabled={busy} value={skill} onChange={e => setSkill(e.target.value as typeof skill)}><option value="campus">校园 Vlog</option><option value="talk">口播</option><option value="basketball">篮球</option></select></label>
    <button disabled={busy} onClick={() => void run('refresh')}>{busy ? '正在处理…' : '更新素材匹配'}</button>
    <button disabled={busy} onClick={() => {initialized.current = false; setReload(x => x+1);}}>载入最新匹配</button>
    {error && <p role="alert">{error}</p>}{message && <p role="status">{message}</p>}
    {matches && <><p>匹配版本 {matches.version} · 分镜版本 {matches.plan_version} · Skill {matches.skill_version}</p>
      {matches.stale && <p role="status">计划或素材已变化，请更新匹配后再修正或导出。</p>}
      {matches.rows.map(row => <MatchEditor key={`${matches.version}-${row.shot_id}`} row={row} assets={assets} disabled={busy || matches.stale || skill !== matches.skill_id} save={c => void run('manual',row,c)} />)}
      <details><summary>质量建议（不代表客观检测）</summary>{matches.advice?.map((a,i) => <p key={i}>{a}</p>)}</details>
      <button disabled={busy || matches.stale || !matches.rows.length || matches.rows.some(r => r.required && !r.selected || r.selected && r.needs_review)} onClick={() => void run('render')}>确认匹配并导出</button></>}
  </section>;
}
