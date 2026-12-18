import { afterEach, describe, expect, it, vi } from "vitest";
import { getTimelineHistory } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const NOW = "2026-12-16T00:00:00Z";

afterEach(() => vi.unstubAllGlobals());

describe("DU-05 R1 review fixes: persisted recovery history contract", () => {
  it("accepts the recovery transaction kind in history responses", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      timeline_id: "timeline-1", revision: 3, can_undo: true, can_redo: false,
      undo_stack: [{
        transaction_id: "tx-recovery", kind: "recovery",
        actor_id: "agent:job:recovery-job", summary: "已恢复旧计划字幕为正式Timeline字幕",
        commands: [], revision_before: 2, revision_after: 3, created_at: NOW,
      }],
      redo_stack: [],
      transactions: [{
        transaction_id: "tx-recovery", kind: "recovery",
        actor_id: "agent:job:recovery-job", summary: "已恢复旧计划字幕为正式Timeline字幕",
        commands: [], revision_before: 2, revision_after: 3, created_at: NOW,
      }],
    })));
    const history = await getTimelineHistory("p1");
    expect(history.undo_stack?.[0].kind).toBe("recovery");
    expect(history.transactions?.[0].revision_after).toBe(3);
  });

  it("still rejects unknown history kinds", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      timeline_id: "timeline-1", revision: 3, can_undo: true, can_redo: false,
      undo_stack: [{
        transaction_id: "tx-x", kind: "arbitrary_tool",
        actor_id: "agent:job:x", summary: "", commands: [],
        revision_before: 2, revision_after: 3, created_at: NOW,
      }],
      redo_stack: [], transactions: [],
    })));
    await expect(getTimelineHistory("p1")).rejects.toMatchObject({ code: "invalid_response" });
  });
});
