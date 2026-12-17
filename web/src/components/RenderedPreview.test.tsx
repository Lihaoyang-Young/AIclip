import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RenderedPreview } from "./RenderedPreview";
import {
  createTimelinePreview, getJob, previewNormalizationScope,
  type NormalizationScopePreviewResponse,
} from "../api/client";
import type { Job, Timeline } from "../api/client";

vi.mock("../api/client", () => ({
  createTimelinePreview: vi.fn(), getJob: vi.fn(), cancelJob: vi.fn(),
  previewNormalizationScope: vi.fn(), createNormalizationAuthorization: vi.fn(),
}));
const timeline = { id: "tl1", project_id: "p1", revision: 3 } as Timeline;
const job = (status: Job["status"], revision = 3) => ({
  job_id: "preview1", project_id: "p1", type: "timeline_preview", status,
  result: { timeline_id: "tl1", timeline_revision: revision, artifact_id: "artifact1" },
}) as Job;
afterEach(() => { vi.useRealTimers(); vi.clearAllMocks(); });

describe("DU06 low-res rendered preview fencing", () => {
  it("only displays a result for the current Timeline revision", async () => {
    vi.mocked(createTimelinePreview).mockResolvedValue({ job: job("succeeded"), project: {} as never, created: false });
    const view = render(<RenderedPreview timeline={timeline} />);
    fireEvent.click(screen.getByRole("button", { name: /渲染低清预览/ }));
    await waitFor(() => expect(screen.getByLabelText("FFmpeg低清渲染预览")).toHaveAttribute("src", "/api/projects/p1/artifacts/artifact1/download"));
    view.rerender(<RenderedPreview timeline={{ ...timeline, revision: 4 }} />);
    expect(screen.queryByLabelText("FFmpeg低清渲染预览")).not.toBeInTheDocument();
  });
  it("discards a creation response that arrives after a revision change", async () => {
    let resolve!: (value: Awaited<ReturnType<typeof createTimelinePreview>>) => void;
    vi.mocked(createTimelinePreview).mockImplementation(() => new Promise((r) => { resolve = r; }));
    const view = render(<RenderedPreview timeline={timeline} />);
    fireEvent.click(screen.getByRole("button", { name: /渲染低清预览/ }));
    view.rerender(<RenderedPreview timeline={{ ...timeline, revision: 4 }} />);
    await act(async () => resolve({ job: job("succeeded"), project: {} as never, created: true }));
    expect(screen.queryByLabelText("FFmpeg低清渲染预览")).not.toBeInTheDocument();
  });
  it("polls its own persistent job independently of workspace state", async () => {
    vi.mocked(createTimelinePreview).mockResolvedValue({ job: job("queued"), project: {} as never, created: true });
    vi.mocked(getJob).mockResolvedValue(job("succeeded"));
    render(<RenderedPreview timeline={timeline} />);
    fireEvent.click(screen.getByRole("button", { name: /渲染低清预览/ }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("queued"));
    await waitFor(() => expect(screen.getByLabelText("FFmpeg低清渲染预览")).toBeInTheDocument(), { timeout: 2000 });
    expect(getJob).toHaveBeenCalledWith("p1", "preview1");
  });

  it("reopens consent after a failed normalized job and retries without a page reload", async () => {
    const normalized = { ...timeline, audio_master: { normalization: "normalize" } } as Timeline;
    vi.mocked(previewNormalizationScope).mockResolvedValue({
      timeline_id: timeline.id, base_revision: timeline.revision,
      timeline_ref: { kind: "timeline", revision: timeline.revision, hash: "a".repeat(64) },
      purpose: "preview", allow_dynamic: false, audio_master: { normalization: "normalize" },
      expected_samples: 96_000, overrides_protected_audio: false, affected_protected_clips: [],
      preset_id: "du07_frozen_v1", algorithm_version: "bounded_crest_normalizer_v2",
      authorization_required: false, scope_digest: "b".repeat(64), candidate_fingerprint: "c".repeat(64), warnings: [],
    } as NormalizationScopePreviewResponse);
    vi.mocked(createTimelinePreview)
      .mockResolvedValueOnce({ job: { ...job("failed"), error_message: "线性增益不足" }, project: {} as never, created: true })
      .mockResolvedValueOnce({ job: job("succeeded"), project: {} as never, created: true });
    render(<RenderedPreview timeline={normalized} />);

    fireEvent.click(screen.getByRole("button", { name: /渲染低清预览/ }));
    const firstConfirm = await screen.findByRole("button", { name: "确认并渲染预览" });
    await waitFor(() => expect(firstConfirm).toBeEnabled());
    fireEvent.click(firstConfirm);
    await screen.findByRole("button", { name: "配置本次归一化许可" });

    fireEvent.click(screen.getByRole("button", { name: /渲染低清预览/ }));
    const retryConfirm = await screen.findByRole("button", { name: "确认并渲染预览" });
    await waitFor(() => expect(retryConfirm).toBeEnabled());
    fireEvent.click(retryConfirm);
    await waitFor(() => expect(screen.getByLabelText("FFmpeg低清渲染预览")).toBeInTheDocument());
    expect(createTimelinePreview).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("dialog", { name: "归一化单次许可范围" })).not.toBeInTheDocument();
  });
});
