import type { Workspace } from './api/client';

// A delayed GET must not undo an upload or return an older CAS version to a
// command caller after a newer snapshot has already been accepted.
export function acceptWorkspace(current: Workspace | null, incoming: Workspace): Workspace {
  return current?.project.project_id === incoming.project.project_id
    && current.project.project_revision > incoming.project.project_revision ? current : incoming;
}

export function commitWorkspaceSnapshot(state: { current: Workspace | null }, response: Workspace): Workspace {
  const accepted = acceptWorkspace(state.current, response);
  state.current = accepted;
  return accepted;
}
