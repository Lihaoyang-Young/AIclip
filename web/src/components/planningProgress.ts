import type { PlanTarget, ShootingPlan } from '../api/shooting';

export type PlanEdits = Record<string, Record<string, unknown>>;
const owns = (edits: PlanEdits, key: string, field: string) => Object.hasOwn(edits[key] ?? {}, field);

function remove(edits: PlanEdits, key: string, field: string) {
  if (!edits[key]) return;
  edits[key] = { ...edits[key] };
  delete edits[key][field];
  if (!Object.keys(edits[key]).length) delete edits[key];
}

// Match ShootingService._sync_progress. Drafts retain the user's latest source
// for each shot, rather than submitting two independently editable authorities.
export function progressView(plan: ShootingPlan, edits: PlanEdits) {
  const status: Record<string, string> = {};
  const completed: Record<string, boolean> = {};
  const conflicts: string[] = [];
  for (const shot of plan.storyboard_shots) {
    const key = `shot:${shot.id}`;
    const items = plan.checklist.filter((item) => item.shot_id === shot.id);
    const shotTouched = owns(edits, key, 'status');
    const checksTouched = items.some((item) => owns(edits, `checklist:${item.id}`, 'completed'));
    const shotStatus = String(edits[key]?.status ?? shot.status);
    if (shotTouched && items.some((item) => owns(edits, `checklist:${item.id}`, 'completed')
      && edits[`checklist:${item.id}`].completed !== (shotStatus === 'filmed'))) conflicts.push(shot.id);
    for (const item of items) {
      completed[item.id] = shotTouched ? shotStatus === 'filmed'
        : Boolean(edits[`checklist:${item.id}`]?.completed ?? item.completed);
    }
    status[shot.id] = shotTouched || !checksTouched ? shotStatus
      : items.every((item) => completed[item.id]) ? 'filmed' : 'planned';
  }
  return { status, completed, conflicts };
}

export function changePlanField(plan: ShootingPlan, previous: PlanEdits, target: PlanTarget, field: string, value: unknown): PlanEdits {
  const edits = { ...previous };
  if (target.kind === 'shot' && field === 'status') {
    for (const item of plan.checklist.filter((item) => item.shot_id === target.id)) {
      remove(edits, `checklist:${item.id}`, 'completed');
    }
  } else if (target.kind === 'checklist' && field === 'completed') {
    const item = plan.checklist.find((entry) => entry.id === target.id);
    if (item) {
      const shotKey = `shot:${item.shot_id}`;
      if (owns(previous, shotKey, 'status')) {
        // Keep sibling completions from the previous whole-shot action when
        // switching to individual items (including undoing one completed item).
        const before = progressView(plan, previous);
        for (const sibling of plan.checklist.filter((entry) => entry.shot_id === item.shot_id)) {
          const key = `checklist:${sibling.id}`;
          edits[key] = { ...edits[key], completed: before.completed[sibling.id] };
        }
        remove(edits, shotKey, 'status');
      }
    }
  }
  const key = `${target.kind}:${target.id}`;
  edits[key] = { ...edits[key], [field]: value };
  return edits;
}

export function recoverProgress(plan: ShootingPlan, previous: PlanEdits, source: 'shot' | 'checklist'): PlanEdits {
  const edits = { ...previous };
  for (const id of progressView(plan, previous).conflicts) {
    if (source === 'shot') {
      for (const item of plan.checklist.filter((entry) => entry.shot_id === id)) remove(edits, `checklist:${item.id}`, 'completed');
    } else remove(edits, `shot:${id}`, 'status');
  }
  return edits;
}
