import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { NormalizationConsent } from "./NormalizationConsent";
import {
  createNormalizationAuthorization, previewNormalizationScope,
  type NormalizationScopePreviewResponse,
} from "../api/client";
import type { Timeline } from "../api/contracts";

vi.mock("../api/client", () => ({
  previewNormalizationScope: vi.fn(),
  createNormalizationAuthorization: vi.fn(),
}));

const timeline = {
  id: "tl-r031", project_id: "p1", revision: 4,
  audio_master: { normalization: "normalize" },
} as unknown as Timeline;
const scope = {
  timeline_id: "tl-r031", base_revision: 4, timeline_ref: { kind: "timeline", revision: 4, hash: "a".repeat(64) },
  purpose: "export", allow_dynamic: false, audio_master: { normalization: "normalize" },
  expected_samples: 96000, overrides_protected_audio: true,
  affected_protected_clips: [{ clip_id: "clip-original-1", protected_properties: ["volume"], values: {} }],
  preset_id: "du07_frozen_v1", algorithm_version: "bounded_crest_normalizer_v2",
  authorization_required: true, scope_digest: "b".repeat(64), candidate_fingerprint: "c".repeat(64),
  warnings: ["本次归一化会改变受保护音频片段的有效输出；请确认逐项范围。"],
} as NormalizationScopePreviewResponse;

beforeEach(() => vi.clearAllMocks());

describe("R031 normalization single-use consent", () => {
  it("shows exact protected scope, allows explicit dynamic opt-in and issues token only on confirm", async () => {
    vi.mocked(previewNormalizationScope).mockResolvedValue(scope);
    vi.mocked(previewNormalizationScope).mockResolvedValueOnce(scope);
    vi.mocked(previewNormalizationScope).mockResolvedValueOnce({ ...scope, allow_dynamic: true });
    vi.mocked(createNormalizationAuthorization).mockResolvedValue({
      authorization_id: "norm-auth-1", status: "active", timeline_id: "tl-r031",
      base_revision: 4, timeline_ref: scope.timeline_ref, purpose: "export",
      expected_samples: 96000, allow_dynamic: true, overrides_protected_audio: true,
      affected_protected_clips: scope.affected_protected_clips, audio_master: scope.audio_master,
      preset_id: scope.preset_id, algorithm_version: scope.algorithm_version,
      scope_digest: scope.scope_digest, candidate_fingerprint: scope.candidate_fingerprint,
      created_at: "2026-12-16T00:00:00Z", created: true,
    });
    const user = userEvent.setup();
    const authorized = vi.fn();
    render(<NormalizationConsent projectId="p1" timeline={timeline} purpose="export"
      onAuthorized={authorized} onCancel={vi.fn()} />);
    await waitFor(() => expect(previewNormalizationScope).toHaveBeenCalledWith("p1", {
      timeline_id: "tl-r031", expected_revision: 4, purpose: "export", allow_dynamic: false,
    }));
    expect(await screen.findByText(/clip-original-1/)).toBeInTheDocument();
    expect(screen.getByText(/volume/)).toBeInTheDocument();
    expect(createNormalizationAuthorization).not.toHaveBeenCalled();
    await user.click(screen.getByLabelText("允许本次动态限幅"));
    await waitFor(() => expect(previewNormalizationScope).toHaveBeenLastCalledWith("p1", {
      timeline_id: "tl-r031", expected_revision: 4, purpose: "export", allow_dynamic: true,
    }));
    await user.click(await screen.findByRole("button", { name: "确认范围并授权本次处理" }));
    await waitFor(() => expect(createNormalizationAuthorization).toHaveBeenCalledWith("p1", expect.objectContaining({
      timeline_id: "tl-r031", expected_revision: 4, purpose: "export",
      allow_dynamic: true, ack_scope_digest: "b".repeat(64),
    })));
    expect(authorized).toHaveBeenCalledWith("norm-auth-1");
  });

  it("does not mint a token when neither dynamic nor protected override is required", async () => {
    vi.mocked(previewNormalizationScope).mockResolvedValue({
      ...scope, overrides_protected_audio: false, affected_protected_clips: [],
      authorization_required: false, warnings: [],
    });
    const user = userEvent.setup();
    const authorized = vi.fn();
    render(<NormalizationConsent projectId="p1" timeline={timeline} purpose="preview"
      onAuthorized={authorized} onCancel={vi.fn()} />);
    await waitFor(() => expect(previewNormalizationScope).toHaveBeenCalled());
    await user.click(await screen.findByRole("button", { name: "确认并渲染预览" }));
    await waitFor(() => expect(authorized).toHaveBeenCalledWith(null));
    expect(createNormalizationAuthorization).not.toHaveBeenCalled();
  });

  it("keeps dialog open with an error when ack digest is rejected by server", async () => {
    vi.mocked(previewNormalizationScope).mockResolvedValue(scope);
    vi.mocked(createNormalizationAuthorization).mockRejectedValue(new Error("确认的归一化范围摘要与当前Timeline不一致"));
    const user = userEvent.setup();
    const authorized = vi.fn();
    render(<NormalizationConsent projectId="p1" timeline={timeline} purpose="export"
      onAuthorized={authorized} onCancel={vi.fn()} />);
    await waitFor(() => expect(screen.getByRole("button", { name: "确认范围并授权本次处理" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "确认范围并授权本次处理" }));
    expect(await screen.findByText(/确认的归一化范围摘要与当前Timeline不一致/)).toBeInTheDocument();
    expect(authorized).not.toHaveBeenCalled();
  });
});
