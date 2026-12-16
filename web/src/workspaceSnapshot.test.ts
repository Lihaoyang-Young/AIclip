import { describe, expect, it } from 'vitest';
import type { Workspace } from './api/client';
import { acceptWorkspace, commitWorkspaceSnapshot } from './workspaceSnapshot';

describe('out-of-order workspace snapshots', () => {
  const old = { project: { project_id: 'p1', project_revision: 1 }, assets: [], goal: '' } as unknown as Workspace;
  const uploaded = { ...old, project: { ...old.project, project_revision: 2 }, assets: [{ asset_id: 'video1', media_type: 'video' }], goal: 'keep goal' } as Workspace;
  it('reads the latest snapshot after the delayed network response resolves', async () => {
    const state = { current: old };
    let resolve!: (value: Workspace) => void;
    const response = new Promise<Workspace>((done) => { resolve = done; });
    const pending = (async () => { const value = await response; return commitWorkspaceSnapshot(state, value); })();
    state.current = uploaded;
    resolve(old);
    expect(await pending).toBe(uploaded);
    expect(state.current).toBe(uploaded);
  });
  it('retains uploaded assets, goal and returned command revision after a delayed empty GET', () => {
    let accepted = acceptWorkspace(null, old);
    accepted = acceptWorkspace(accepted, uploaded);
    const commandSnapshot = acceptWorkspace(accepted, old);
    expect(commandSnapshot).toBe(uploaded);
    expect(commandSnapshot.assets).toHaveLength(1);
    expect(commandSnapshot.goal).toBe('keep goal');
    expect(commandSnapshot.project.project_revision).toBe(2);
    expect(old.assets).toEqual([]);
  });
  it('accepts a later revision and treats another project independently', () => {
    const later = { ...uploaded, project: { ...uploaded.project, project_revision: 3 } };
    expect(acceptWorkspace(uploaded, later)).toBe(later);
    const other = { ...old, project: { ...old.project, project_id: 'p2' } };
    expect(acceptWorkspace(later, other)).toBe(other);
  });
});
