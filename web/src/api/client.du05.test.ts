import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  createAgentTask,
  createAuthorization,
  editTimeline,
  getTimelineHistory,
  type Project,
} from "./client";

const NOW = "2026-12-16T00:00:00Z";
const project: Project = {
  project_id: "p1", name: "项目", start_mode: "assets", status: "active",
  active_stage: "editing", project_revision: 3, schema_version: 1, created_at: NOW, updated_at: NOW,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const history = {
  timeline_id: "timeline-1", revision: 3, can_undo: true, can_redo: false,
  undo_stack: [{
    transaction_id: "tx-1", kind: "agent", actor_id: "agent:job:j1", summary: "Agent裁切",
    commands: ["trim_clip"], revision_before: 2, revision_after: 3, created_at: NOW,
  }],
  redo_stack: [], transactions: [],
};

afterEach(() => vi.unstubAllGlobals());

describe("DU-05 API client contracts", () => {
  it("parses structured conflict details and sends agent tasks/authorizations to the unified endpoints", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      code: "property_protected", message: "需要授权", retryable: false, trace_id: "t",
      details: { conflicts: [{ clip_id: "c1", property: "volume" }] },
    }, 409)));
    const error = await editTimeline("p1", {
      timeline_id: "timeline-1", expected_revision: 3, idempotency_key: "edit-1",
      commands: [{ type: "trim_clip", clip_id: "c1", source_out: 500_000, link_mode: "linked" }],
    }).catch((cause: unknown) => cause);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 409, code: "property_protected",
      details: { conflicts: [{ clip_id: "c1", property: "volume" }] },
    });

    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse({
        job: {
          job_id: "job-1", project_id: "p1", type: "agent_edit", status: "queued",
          input_revision: 3, input_hash: "a".repeat(64), attempt: 1, progress: 0,
          cancel_requested: false, result: null, error_code: null, error_message: null,
          retry_of_job_id: null, created_at: NOW, updated_at: NOW, finished_at: null,
        },
        project, created: true,
      }, 202))
      .mockResolvedValueOnce(jsonResponse({
        project: { ...project, project_revision: 4 },
        timeline: {
          schema_version: 1, id: "timeline-1", project_id: "p1", revision: 4, timebase: 1_000_000,
          fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
          tracks: [], transitions: [], duration_us: 0, metadata: {},
        },
        timeline_ref: { kind: "timeline", revision: 4, hash: "b".repeat(64) },
        transaction_id: "tx-1", new_revision: 4,
        authorizations: [{
          authorization_id: "auth-1", project_id: "p1", timeline_id: "timeline-1", job_id: "job-1",
          base_revision: 3, clip_id: "c1", property: "volume", old_value: 1, new_value: 0.2,
          old_digest: "c".repeat(64), new_digest: "d".repeat(64),
          candidate_fingerprint: "e".repeat(64), status: "consumed", created_at: NOW,
          consumed_at: NOW, consumed_revision: 4, transaction_id: "tx-1",
        }],
        job: {
          job_id: "job-1", project_id: "p1", type: "agent_edit", status: "succeeded",
          input_revision: 3, input_hash: "a".repeat(64), attempt: 1, progress: 1,
          cancel_requested: false, result: { status: "applied" }, error_code: null, error_message: null,
          retry_of_job_id: null, created_at: NOW, updated_at: NOW, finished_at: NOW,
        },
        created: true,
      }, 201));
    vi.stubGlobal("fetch", fetchMock);
    const task = await createAgentTask("p1", {
      instruction: "缩短选中片段",
      context: {
        project_id: "p1", active_stage: "editing", timeline_revision: 3,
        playhead_us: 0, selected_clip_ids: ["c1"], selected_track_id: "video-v1",
      },
      expected_revision: 3, idempotency_key: "agent-1",
    });
    expect(task.created).toBe(true);
    expect(String(fetchMock.mock.calls[0][0])).toBe("/api/projects/p1/agent-tasks");
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: "POST", credentials: "same-origin" });
    const approved = await createAuthorization("p1", {
      timeline_id: "timeline-1", expected_revision: 3, job_id: "job-1",
      grants: [{ clip_id: "c1", property: "volume" }], idempotency_key: "approve-1",
    });
    expect(approved.new_revision).toBe(4);
    expect(approved.authorizations[0].status).toBe("consumed");
    expect(String(fetchMock.mock.calls[1][0])).toBe("/api/projects/p1/authorizations");
  });

  it("validates history responses and rejects malformed or incomplete history", async () => {
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(jsonResponse(history))
      .mockResolvedValueOnce(jsonResponse({ timeline_id: "timeline-1", revision: 3, can_undo: "yes" })));
    const loaded = await getTimelineHistory("p1");
    expect(loaded.can_undo).toBe(true);
    expect(loaded.undo_stack?.[0].actor_id).toBe("agent:job:j1");
    await expect(getTimelineHistory("p1")).rejects.toMatchObject({ code: "invalid_response" });
  });
});
