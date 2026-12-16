import { afterEach, expect, it, vi } from 'vitest';
import { ApiError } from './client';
import { getPlanning, isPlanning, sendPlanning } from './shooting';

const empty = { plan: null, current_revision: 0, progress: { total: 0, filmed: 0, required: 0, required_filmed: 0 }, questions: [], warnings: [] };
afterEach(() => { vi.unstubAllGlobals(); document.cookie = 'aiclip_csrf=; Max-Age=0; path=/'; });
it('loads and validates a planning response through the shared request helper', async () => {
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(empty), { status: 200 }));
  vi.stubGlobal('fetch', fetch);
  expect(await getPlanning('p1')).toEqual(empty);
  expect(fetch).toHaveBeenCalledWith('/api/projects/p1/plans', expect.objectContaining({ method: 'GET' }));
});
it('posts a typed planning command with CSRF and server defaults', async () => {
  document.cookie = 'aiclip_csrf=test-csrf; path=/';
  const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(empty), { status: 200 }));
  vi.stubGlobal('fetch', fetch);
  await sendPlanning('p1', { action: 'generate', expected_revision: 0, idempotency_key: 'request-09', goal: '校园活动' });
  const init = fetch.mock.calls[0][1] as RequestInit;
  expect(init.headers).toMatchObject({ 'X-CSRF-Token': 'test-csrf' });
  expect(JSON.parse(init.body as string)).toMatchObject({ action: 'generate', goal: '校园活动', clarification: '', expected_revision: 0, idempotency_key: 'request-09' });
});
it('preserves the actual planning revision on conflict', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ code: 'planning_revision_conflict', message: '版本冲突', current_revision: 3, trace_id: 't', retryable: false }), { status: 409 })));
  await expect(sendPlanning('p1', { action: 'edit', expected_revision: 1, idempotency_key: 'request-09' })).rejects.toMatchObject({ status: 409, currentRevision: 3 });
});
it('rejects malformed progress and mismatched plan revision', () => {
  expect(isPlanning({ ...empty, progress: {} })).toBe(false);
  expect(isPlanning({ ...empty, current_revision: 2 })).toBe(false);
  expect(ApiError).toBeDefined();
});
