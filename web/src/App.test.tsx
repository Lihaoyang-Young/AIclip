import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { AppMeta } from "./api/client";

const APP_META: AppMeta = {
  app_name: "AIclip",
  version: "3.0.0-du01",
  phase: "phase3",
  du: "DU-01",
  release_stage: "skeleton",
  baseline_commit: "7bdbd350568eac7f90bbe74253e5bc8818bc9aea",
  build_commit: "test-build",
  stages: [
    { key: "planning", label: "拍摄规划", status: "planned" },
    { key: "assets", label: "素材准备", status: "planned" },
    { key: "editing", label: "智能剪辑", status: "planned" },
    { key: "delivery", label: "成片交付", status: "planned" },
  ],
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function renderApp(path = "/") {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
}

afterEach(() => vi.unstubAllGlobals());

describe("DU-01 application shell", () => {
  it("opens both creation paths from the real project home", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(APP_META)));
    renderApp();
    expect(await screen.findByRole("heading", { name: /把零散的素材/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /从一个创意开始/ })).toHaveAttribute("href", "/workspace/planning");
    expect(screen.getByRole("link", { name: /已有素材，直接剪辑/ })).toHaveAttribute("href", "/workspace/assets");
    expect((await screen.findAllByText(APP_META.version)).length).toBeGreaterThan(0);
    expect(screen.getByText(/基线 7bdbd35/)).toBeInTheDocument();
  });

  it("navigates all four stages and supports a workspace deep link", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(APP_META)));
    const user = userEvent.setup();
    renderApp("/workspace/editing");
    expect(await screen.findByRole("heading", { level: 1, name: "智能剪辑" })).toBeInTheDocument();
    for (const label of ["成片交付", "拍摄规划", "素材准备", "智能剪辑"]) {
      await user.click(screen.getByRole("link", { name: new RegExp(label) }));
      expect(screen.getByRole("heading", { level: 1, name: label })).toBeInTheDocument();
    }
  });

  it("collapses and restores the asset and AI panels", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(APP_META)));
    const user = userEvent.setup();
    renderApp("/workspace/assets");
    await user.click(await screen.findByRole("button", { name: "收起素材栏" }));
    expect(screen.queryByRole("complementary", { name: "素材库" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "展开素材栏" }));
    expect(screen.getByRole("complementary", { name: "素材库" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "收起 AI 助手" }));
    expect(screen.queryByRole("complementary", { name: "AI 剪辑助手" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "展开 AI 助手" }));
    expect(screen.getByRole("complementary", { name: "AI 剪辑助手" })).toBeInTheDocument();
  });

  it("shows a real request failure and retries successfully", async () => {
    const fetchMock = vi.fn()
      .mockRejectedValueOnce(new TypeError("fetch failed"))
      .mockResolvedValueOnce(jsonResponse(APP_META));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("无法连接创作服务");
    await user.click(screen.getByRole("button", { name: "重新连接" }));
    expect((await screen.findAllByText(APP_META.version)).length).toBeGreaterThan(0);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("surfaces an HTTP error instead of presenting stale metadata", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "down" }, 503)));
    renderApp("/workspace/planning");
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 503");
    expect(screen.queryByText(APP_META.version)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeInTheDocument();
  });

  it("rejects malformed success responses without crashing the shell", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ version: 42, stages: [] })));
    renderApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("版本信息不完整");
    expect(screen.getByRole("heading", { name: /把零散的素材/ })).toBeInTheDocument();
  });

  it("redirects an unknown stage and offers a route-level not found page", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(APP_META)));
    const first = renderApp("/workspace/not-a-stage");
    expect(await screen.findByRole("heading", { level: 1, name: "拍摄规划" })).toBeInTheDocument();
    first.unmount();
    renderApp("/not-a-page");
    expect(await screen.findByRole("heading", { name: "没有找到这个页面" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回项目首页" })).toHaveAttribute("href", "/");
  });
});
