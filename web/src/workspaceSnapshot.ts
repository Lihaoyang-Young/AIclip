import type { Workspace } from './api/client';

// A delayed GET must not undo an upload or return an older CAS version to a
// command caller after a newer snapshot has already been accepted.
export function acceptWorkspace(current: Workspace | null, incoming: Workspace): Workspace {
  return current?.project.project_id === incoming.project.project_id
    && current.project.project_revision > incoming.project.project_revision ? current : incoming;
}

export async function refreshWorkspaceSnapshot(latest: () => Workspace | null, request: Promise<Workspace>): Promise<Workspace> {
  const response = await request;
  return acceptWorkspace(latest(), response);
}
