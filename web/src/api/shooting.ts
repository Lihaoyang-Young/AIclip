import { request } from './client';
import type { components } from './generated';

export type ShootingPlan = components['schemas']['ShootingPlan'];
export type Planning = components['schemas']['PlanningResponse'];
export type PlanCommand = components['schemas']['PlanCommand'];
export type PlanCommandInput = Pick<PlanCommand, 'action' | 'expected_revision' | 'idempotency_key'> & Partial<Omit<PlanCommand, 'action' | 'expected_revision' | 'idempotency_key'>>;
export type PlanTarget = components['schemas']['Target'];
export type PlanPatch = components['schemas']['PlanPatch'];

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}
function strings(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((x) => typeof x === 'string');
}
export function isPlanning(value: unknown): value is Planning {
  if (!record(value) || !Number.isSafeInteger(value.current_revision) || Number(value.current_revision) < 0
    || !record(value.progress) || !['total', 'filmed', 'required', 'required_filmed'].every((key) => record(value.progress) && Number.isSafeInteger(value.progress[key]) && Number(value.progress[key]) >= 0)
    || !strings(value.questions) || !strings(value.warnings)) return false;
  if (value.plan === null) return value.current_revision === 0;
  const p = value.plan;
  if (!record(p) || p.schema_version !== 1 || p.version !== value.current_revision || Number(p.version) < 1
    || typeof p.goal !== 'string' || typeof p.narrative !== 'string' || !record(p.protected_properties)
    || !Object.values(p.protected_properties).every(strings)) return false;
  if (!Array.isArray(p.storyboard_shots) || !p.storyboard_shots.length || !p.storyboard_shots.every((s) => record(s)
    && ['id', 'purpose', 'action', 'dialogue', 'framing', 'camera_position', 'movement'].every((k) => typeof s[k] === 'string')
    && typeof s.required === 'boolean' && ['planned', 'filmed', 'skipped'].includes(String(s.status)))) return false;
  const ids = new Set(p.storyboard_shots.map((s: Record<string, unknown>) => s.id));
  if (ids.size !== p.storyboard_shots.length) return false;
  return Array.isArray(p.script) && p.script.length > 0 && p.script.every((s) => record(s)
    && typeof s.id === 'string' && typeof s.text === 'string' && strings(s.shot_ids) && s.shot_ids.length > 0 && s.shot_ids.every((id) => ids.has(id)))
    && Array.isArray(p.checklist) && p.checklist.length > 0 && p.checklist.every((s) => record(s)
      && typeof s.id === 'string' && ids.has(s.shot_id) && typeof s.text === 'string' && typeof s.notes === 'string' && typeof s.completed === 'boolean');
}
const path = (id: string) => `/api/projects/${encodeURIComponent(id)}`;
export const getPlanning = (id: string, signal?: AbortSignal) => request(`${path(id)}/plans`, { signal }, isPlanning);
export const sendPlanning = (id: string, command: PlanCommandInput) => request(`${path(id)}/plan-commands`, { method: 'POST', body: { goal: '', clarification: '', instruction: '', protect: true, ...command } }, isPlanning);
