import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RenderedPreview } from "./RenderedPreview";
import { createTimelinePreview, getJob } from "../api/client";
import type { Job, Timeline } from "../api/client";

vi.mock("../api/client", () => ({ createTimelinePreview: vi.fn(), getJob: vi.fn(), cancelJob: vi.fn() }));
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
});
