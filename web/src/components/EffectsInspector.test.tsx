import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { EffectsInspector } from "./EffectsInspector";
import { getEffectRegistry, previewTimelineCommands } from "../api/client";
import type { Timeline, TimelineClip } from "../api/contracts";

vi.mock("../api/client", () => ({ getEffectRegistry: vi.fn(), previewTimelineCommands: vi.fn() }));
const clip = { id: "c1", duration_us: 5_000_000, effects: [], timeline_start: 0 } as unknown as TimelineClip;
const timeline = { id: "tl1", project_id: "p1", revision: 3, duration_us: 11_000_000,
  tracks: [{ kind: "video", clips: [clip, { ...clip, id: "c2", duration_us: 6_000_000, timeline_start: 5_000_000 }] }],
} as unknown as Timeline;
beforeEach(() => {
  vi.clearAllMocks();
  Object.defineProperty(window.HTMLElement.prototype, "scrollIntoView", { configurable: true, value: vi.fn() });
  vi.mocked(getEffectRegistry).mockResolvedValue({ version: "du06.1", effects: [{
    id: "transform", version: 1, parameters: { properties: { scale: { default: 1, minimum: 0.1, maximum: 4 } } },
    dynamic_properties: ["scale"], units: { scale: "ratio" }, preview: "approximate", renderer: "ffmpeg-du06",
  }] });
});
it("DU06 reads actual Registry and requires visible preflight before applying transition", async () => {
  const run = vi.fn().mockResolvedValue(true);
  vi.mocked(previewTimelineCommands).mockResolvedValue({
    base_revision: 3, timeline: { ...timeline, duration_us: 10_000_000 }, changes: [{
      command: "set_transition", clip_ids: ["c1", "c2"], summary: "下游位移 -1s",
      time_changes: [{ clip_id: "c2", before_us: 5_000_000, after_us: 4_000_000 }], property_changes: [],
    }],
  });
  const view = render(<EffectsInspector timeline={timeline} clip={clip} kind="video" disabled={false} run={run} />);
  const details = view.container.querySelector("details")!;
  details.open = true; fireEvent(details, new Event("toggle"));
  await waitFor(() => expect(screen.getByLabelText("效果缩放")).toHaveAttribute("max", "4"));
  fireEvent.click(screen.getByRole("button", { name: "预检转场与时间变化" }));
  await waitFor(() => expect(screen.getByRole("region", { name: "提交前效果变化" })).toHaveTextContent("11.000s → 10.000s"));
  await waitFor(() => expect(window.HTMLElement.prototype.scrollIntoView).toHaveBeenCalledWith({ block: "nearest" }));
  expect(run).not.toHaveBeenCalled();
  expect(previewTimelineCommands).toHaveBeenCalledWith("p1", expect.objectContaining({
    expected_revision: 3, commands: [expect.objectContaining({
      type: "set_transition", clip_id: "c1", to_clip_id: "c2", duration_us: 1_000_000, ripple_mode: "linked",
    })],
  }));
  view.rerender(<EffectsInspector timeline={{ ...timeline, revision: 4 }} clip={clip} kind="video" disabled={false} run={run} />);
  expect(screen.getByRole("button", { name: "应用已预检效果" })).toBeDisabled();
  expect(screen.getByText(/预检已陈旧/)).toBeVisible();
});

it("DU08 keeps transition preflight failure beside its button and reveals it", async () => {
  vi.mocked(previewTimelineCommands).mockRejectedValue(new Error("转场与现有重叠冲突"));
  const view = render(<EffectsInspector timeline={timeline} clip={clip} kind="video" disabled={false} run={vi.fn()} />);
  const details = view.container.querySelector("details")!;
  details.open = true; fireEvent(details, new Event("toggle"));
  const button = screen.getByRole("button", { name: "预检转场与时间变化" });
  fireEvent.click(button);
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("转场与现有重叠冲突");
  expect(alert).toHaveClass("effects-preflight-error");
  expect(button.parentElement).toContainElement(alert);
  await waitFor(() => expect(window.HTMLElement.prototype.scrollIntoView).toHaveBeenCalledWith({ block: "nearest" }));
});

it("uses the workspace Registry without a separate capability request", async () => {
  const workspaceRegistry = {
    version: "du06.1", effects: [{
      id: "transform", version: 1,
      parameters: { properties: { scale: { default: 1, minimum: 0.1, maximum: 4 } } },
      dynamic_properties: ["scale"], units: { scale: "ratio" },
      preview: "approximate", renderer: "ffmpeg-du06",
    }],
  };
  const view = render(<EffectsInspector timeline={timeline} clip={clip} kind="video" disabled={false}
    workspaceRegistry={workspaceRegistry} run={vi.fn()} />);
  const details = view.container.querySelector("details")!;
  details.open = true; fireEvent(details, new Event("toggle"));
  await waitFor(() => expect(screen.getByLabelText("效果缩放")).toHaveAttribute("max", "4"));
  expect(getEffectRegistry).not.toHaveBeenCalled();
});

it("DU08 preflights the combined rotate color blur preset with shared keyframes", async () => {
  const workspaceRegistry = {
    version: "du08.1", effects: [{
      id: "transform", version: 1,
      parameters: { properties: { scale: { default: 1, minimum: 0.1, maximum: 4 } } },
      dynamic_properties: ["scale"], units: { scale: "ratio" },
      preview: "approximate", renderer: "ffmpeg-du06",
    }],
  };
  vi.mocked(previewTimelineCommands).mockResolvedValue({ base_revision: 3, timeline, changes: [] });
  const view = render(<EffectsInspector timeline={timeline} clip={clip} kind="video" disabled={false}
    workspaceRegistry={workspaceRegistry} run={vi.fn()} />);
  const details = view.container.querySelector("details")!;
  details.open = true; fireEvent(details, new Event("toggle"));
  fireEvent.change(screen.getByLabelText("旋转角度"), { target: { value: "90" } });
  fireEvent.change(screen.getByLabelText("模糊强度"), { target: { value: "3" } });
  fireEvent.click(screen.getByRole("button", { name: "预检旋转＋调色＋模糊组合" }));
  await waitFor(() => expect(previewTimelineCommands).toHaveBeenCalled());
  const request = vi.mocked(previewTimelineCommands).mock.calls[0][1];
  expect(request.commands).toHaveLength(4);
  expect(request.commands[0]).toMatchObject({ type: "set_effect", effect: { registry_id: "rotate" } });
  expect(request.commands[1]).toMatchObject({ type: "set_keyframes", registry_id: "rotate", property: "angle_deg" });
  expect(request.commands[2]).toMatchObject({ type: "set_effect", effect: { registry_id: "color", params: { preset: "vivid" } } });
  expect(request.commands[3]).toMatchObject({ type: "set_effect", effect: { registry_id: "blur", params: { sigma: 3 } } });
  expect(screen.getByRole("region", { name: "提交前效果变化" })).toBeVisible();
});
