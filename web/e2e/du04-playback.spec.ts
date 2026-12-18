import { execFileSync } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

function silentVideo(name: string, color: string, seconds: number): string {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du04-b2-video-"));
  const file = join(directory, name);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", `color=c=${color}:s=320x180:r=30:d=${seconds}`,
    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", file,
  ], { stdio: "pipe" });
  return file;
}

function wavMusic(name: string, seconds: number): string {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du04-b2-music-"));
  const file = join(directory, name);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", `sine=frequency=440:sample_rate=48000:duration=${seconds}`,
    "-c:a", "pcm_s16le", file,
  ], { stdio: "pipe" });
  return file;
}

async function workspace(page: Page) {
  const projectId = /\/projects\/([^/]+)\//.exec(page.url())![1];
  const response = await page.request.get(`/api/projects/${projectId}/workspace`);
  expect(response.status()).toBe(200);
  return await response.json() as {
    project: { project_id: string; project_revision: number };
    assets: Array<{ asset_id: string; display_name: string; media_url: string }>;
    timeline: { id: string; revision: number; duration_us: number; tracks: Array<{ id: string; clips: Array<Record<string, any>> }> };
    timeline_ref: { revision: number; hash: string };
  };
}

async function csrfToken(page: Page): Promise<string> {
  const cookie = (await page.context().cookies()).find((item) => item.name === "aiclip_csrf");
  expect(cookie).toBeTruthy();
  return cookie!.value;
}

async function timelineCommand(
  page: Page, projectId: string, timelineId: string, expectedRevision: number, commands: unknown[],
): Promise<{ timeline: { revision: number; tracks: Array<{ id: string; clips: Array<Record<string, any>> }> } }> {
  const response = await page.request.post(`/api/projects/${projectId}/commands`, {
    headers: { "X-CSRF-Token": await csrfToken(page) },
    data: {
      timeline_id: timelineId,
      expected_revision: expectedRevision,
      idempotency_key: `b2-${crypto.randomUUID()}`,
      commands,
    },
  });
  expect(response.status()).toBe(200);
  return await response.json() as { timeline: { revision: number; tracks: Array<{ id: string; clips: Array<Record<string, any>> }> } };
}

async function enterEditing(page: Page): Promise<void> {
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await expect(page.getByLabel("选择素材")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision 1/)).toBeVisible();
}

async function waitForAudioReady(page: Page): Promise<void> {
  await expect.poll(() => page.evaluate(() => {
    const audio = document.querySelector("audio") as HTMLAudioElement | null;
    return audio?.readyState ?? 0;
  }), { timeout: 15_000 }).toBeGreaterThanOrEqual(2);
}

async function waitForVideoReady(page: Page): Promise<void> {
  await expect.poll(() => page.evaluate(() => {
    const video = document.querySelector('video[aria-label="Timeline即时预览"]') as HTMLVideoElement | null;
    return video?.readyState ?? 0;
  }), { timeout: 15_000 }).toBeGreaterThanOrEqual(2);
}

type PlaybackSample = {
  t: number;
  playhead: number;
  playing: boolean;
  videoSrc: string | null;
  videoTime: number | null;
  videoPaused: boolean | null;
  gap: string | null;
  audios: Array<{ src: string | null; time: number; paused: boolean }>;
};

test("real Chromium playback crosses trimmed clip, gap, next clip and looped selected-range tail without rewinding", async ({ page }, testInfo: TestInfo) => {
  test.setTimeout(180_000);
  const red = silentVideo("play-red.mp4", "red", 2);
  const blue = silentVideo("play-blue.mp4", "blue", 1.5);
  const music = wavMusic("play-loop.wav", 1);
  await registerUser(page, `b2play-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "B2 真实播放", "assets");
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(red);
  await expect(page.getByRole("button", { name: /play-red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(blue);
  await expect(page.getByRole("button", { name: /play-blue\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  await expect(page.getByRole("button", { name: /play-loop\.wav/ })).toBeVisible({ timeout: 30_000 });
  await enterEditing(page);
  const projectId = /\/projects\/([^/]+)\//.exec(page.url())![1];
  const initial = await workspace(page);
  const asset = (name: string) => {
    const found = initial.assets.find((item) => item.display_name === name);
    expect(found).toBeTruthy();
    return found!;
  };
  const redAsset = asset("play-red.mp4");
  const blueAsset = asset("play-blue.mp4");
  const musicAsset = asset("play-loop.wav");
  const added = await timelineCommand(page, projectId, initial.timeline.id, initial.timeline.revision, [
    { type: "add_clip", track_id: "video-v1", asset_id: redAsset.asset_id, loop: false },
    { type: "add_clip", track_id: "video-v1", asset_id: blueAsset.asset_id, loop: false },
    { type: "add_clip", track_id: "audio-music", asset_id: musicAsset.asset_id, source_in: 200_000, source_out: 700_000, timeline_start: 0, loop: true },
  ]);
  const videoClips = added.timeline.tracks.find((track) => track.id === "video-v1")!.clips;
  const redClip = videoClips.find((clip) => clip.asset_id === redAsset.asset_id)!;
  const blueClip = videoClips.find((clip) => clip.asset_id === blueAsset.asset_id)!;
  const musicClip = added.timeline.tracks.find((track) => track.id === "audio-music")!.clips[0];
  const trimmed = await timelineCommand(page, projectId, initial.timeline.id, added.timeline.revision, [
    { type: "trim_clip", clip_id: redClip.id, source_in: 0, source_out: 800_000, link_mode: "current" },
    { type: "trim_clip", clip_id: blueClip.id, source_in: 0, source_out: 1_000_000, link_mode: "current" },
    { type: "trim_clip", clip_id: musicClip.id, timeline_end_us: 4_500_000, link_mode: "current" },
  ]);
  expect(trimmed.timeline.revision).toBe(initial.timeline.revision + 2);
  await page.reload();
  await expect(page.locator(".timeline-toolbar").getByText(new RegExp(`Timeline revision ${trimmed.timeline.revision}`))).toBeVisible();
  await expect(page.locator(".timeline-duration")).toContainText("00:04.500");
  await expect(page.getByLabel("时间轴播放位置")).toHaveAttribute("max", "4500000");
  await waitForVideoReady(page);
  await waitForAudioReady(page);
  await page.getByLabel("时间轴播放位置").fill("0");
  await page.evaluate(() => {
    const target = window as unknown as { __b2samples: unknown[]; __b2timer: number };
    target.__b2samples = [];
    target.__b2timer = window.setInterval(() => {
      const slider = document.querySelector<HTMLInputElement>('input[aria-label="时间轴播放位置"]');
      const video = document.querySelector<HTMLVideoElement>('video[aria-label="Timeline即时预览"]');
      const gap = document.querySelector(".preview-gap")?.textContent ?? null;
      const audios = Array.from(document.querySelectorAll("audio")).map((audio) => ({
        src: audio.getAttribute("src"),
        time: audio.currentTime,
        paused: audio.paused,
      }));
      target.__b2samples.push({
        t: performance.now(),
        playhead: slider ? Number(slider.value) : -1,
        playing: Boolean(document.querySelector('button[aria-label="暂停时间轴"]')),
        videoSrc: video?.getAttribute("src") ?? null,
        videoTime: video?.currentTime ?? null,
        videoPaused: video?.paused ?? null,
        gap,
        audios,
      });
    }, 25);
  });
  await page.getByRole("button", { name: "播放时间轴" }).click();
  await expect(page.getByRole("button", { name: "暂停时间轴" })).toBeVisible({ timeout: 5_000 });
  await expect(page.getByRole("button", { name: "播放时间轴" })).toBeVisible({ timeout: 20_000 });
  const samples = await page.evaluate(() => {
    const target = window as unknown as { __b2samples: PlaybackSample[]; __b2timer: number };
    window.clearInterval(target.__b2timer);
    return target.__b2samples;
  });
  expect(samples.length).toBeGreaterThan(80);
  const finalPlayhead = Math.max(...samples.map((sample) => sample.playhead));
  expect(finalPlayhead).toBe(4_500_000);
  for (let index = 1; index < samples.length; index += 1) {
    expect(samples[index].playhead, `playhead rewind at sample ${index}: ${JSON.stringify(samples.slice(Math.max(0, index - 2), index + 2))}`)
      .toBeGreaterThanOrEqual(samples[index - 1].playhead);
  }
  const playing = samples.filter((sample) => sample.playing);
  const redSamples = playing.filter((sample) => sample.playhead >= 150_000 && sample.playhead <= 650_000);
  expect(redSamples.some((sample) => sample.videoSrc?.includes(redAsset.asset_id) && sample.videoPaused === false && (sample.videoTime ?? 0) > 0.1)).toBe(true);
  const gapSamples = playing.filter((sample) => sample.playhead >= 900_000 && sample.playhead <= 1_900_000);
  expect(gapSamples.length).toBeGreaterThan(10);
  expect(gapSamples.every((sample) => sample.videoSrc === null && sample.gap?.includes("无视频区间"))).toBe(true);
  const blueSamples = playing.filter((sample) => sample.playhead >= 2_150_000 && sample.playhead <= 2_900_000);
  expect(blueSamples.some((sample) => sample.videoSrc?.includes(blueAsset.asset_id) && sample.videoPaused === false && (sample.videoTime ?? 0) > 0.1)).toBe(true);
  const tailSamples = playing.filter((sample) => sample.playhead >= 3_100_000 && sample.playhead <= 4_400_000);
  expect(tailSamples.length).toBeGreaterThan(20);
  expect(tailSamples.every((sample) => sample.videoSrc === null)).toBe(true);
  const musicTimes = playing.flatMap((sample) => {
    const track = sample.audios.find((audio) => audio.src?.includes(musicAsset.asset_id));
    return track && !track.paused ? [track.time] : [];
  });
  expect(musicTimes.length).toBeGreaterThan(60);
  // Selected loop source range is [0.2s, 0.7s); allow only the preview's <=80ms sync tolerance.
  expect(Math.min(...musicTimes)).toBeGreaterThanOrEqual(0.18);
  expect(Math.max(...musicTimes)).toBeLessThanOrEqual(0.79);
  let wraps = 0;
  for (let index = 1; index < musicTimes.length; index += 1) {
    if (musicTimes[index] < musicTimes[index - 1] - 0.2) wraps += 1;
  }
  expect(wraps).toBeGreaterThanOrEqual(5);
  const tailMusic = tailSamples.flatMap((sample) => {
    const track = sample.audios.find((audio) => audio.src?.includes(musicAsset.asset_id));
    return track && !track.paused ? [track.time] : [];
  });
  expect(tailMusic.length).toBeGreaterThan(15);
  let tailWraps = 0;
  for (let index = 1; index < tailMusic.length; index += 1) {
    if (tailMusic[index] < tailMusic[index - 1] - 0.2) tailWraps += 1;
  }
  expect(tailWraps).toBeGreaterThanOrEqual(2);
  const playbackSummary = {
    finalPlayhead, sampleCount: samples.length, playingSamples: playing.length,
    redSamples: redSamples.length, gapSamples: gapSamples.length, blueSamples: blueSamples.length,
    tailSamples: tailSamples.length, musicTimeMin: Math.min(...musicTimes), musicTimeMax: Math.max(...musicTimes),
    wraps, tailWraps,
  };
  console.log("[b2-playback]", JSON.stringify(playbackSummary));
  await testInfo.attach("b2-playback-summary.json", {
    body: Buffer.from(JSON.stringify(playbackSummary, null, 2), "utf8"),
    contentType: "application/json",
  });
});

test("real 409 conflict keeps the draft across reload and resubmits against the latest revision", async ({ page }) => {
  test.setTimeout(120_000);
  const red = silentVideo("conflict-red.mp4", "red", 2);
  await registerUser(page, `b2conflict-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "B2 409 草稿", "assets");
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(red);
  await expect(page.getByRole("button", { name: /conflict-red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await enterEditing(page);
  await page.getByLabel("选择素材").selectOption({ label: "conflict-red.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 conflict-red\.mp4 0\.000秒/ })).toBeVisible();
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision 2/)).toBeVisible();
  const pageB = await page.context().newPage();
  const commandRequests: Array<{ expected_revision: number; commands: Array<Record<string, unknown>> }> = [];
  const commandStatuses: number[] = [];
  pageB.on("request", (request) => {
    if (request.method() === "POST" && /\/commands$/.test(request.url())) {
      commandRequests.push(request.postDataJSON() as { expected_revision: number; commands: Array<Record<string, unknown>> });
    }
  });
  pageB.on("response", (response) => {
    if (response.request().method() === "POST" && /\/commands$/.test(response.url())) commandStatuses.push(response.status());
  });
  await pageB.goto(page.url());
  await expect(pageB.locator(".timeline-toolbar").getByText(/Timeline revision 2/)).toBeVisible();
  const clipButtonName = /视频 V1 conflict-red\.mp4 0\.000秒/;
  await expect(pageB.getByRole("button", { name: clipButtonName })).toBeVisible();

  await page.getByRole("button", { name: clipButtonName }).click();
  await page.getByLabel("到（秒）").fill("1.5");
  await page.getByRole("button", { name: "保存裁切" }).click();
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision 3/)).toBeVisible();
  await expect(page.getByRole("button", { name: clipButtonName })).toContainText("1.500s");

  await pageB.getByRole("button", { name: clipButtonName }).click();
  await pageB.getByLabel("到（秒）").fill("0.5");
  await pageB.getByRole("button", { name: "保存裁切" }).click();
  await expect(pageB.locator(".timeline-message.is-error")).toContainText("草稿仍保留");
  await expect(pageB.getByLabel("到（秒）")).toHaveValue("0.5");
  await expect.poll(() => commandStatuses.length).toBe(1);
  expect(commandStatuses).toEqual([409]);
  expect(commandRequests[0].expected_revision).toBe(2);
  expect(commandRequests[0].commands[0]).toMatchObject({ type: "trim_clip", source_out: 500_000 });
  const afterConflict = await workspace(page);
  expect(afterConflict.timeline.revision).toBe(3);
  const clipAfterConflict = afterConflict.timeline.tracks.find((track) => track.id === "video-v1")!.clips[0];
  expect(clipAfterConflict.source_out).toBe(1_500_000);
  await expect(pageB.locator(".timeline-toolbar").getByText(/Timeline revision 2/)).toBeVisible();

  await pageB.getByRole("button", { name: /载入最新/ }).click();
  await expect(pageB.locator(".timeline-toolbar").getByText(/Timeline revision 3/)).toBeVisible();
  await expect(pageB.locator(".timeline-message.is-error")).toHaveCount(0);
  await expect(pageB.locator(".timeline-message[role='status']")).toContainText("草稿");
  await pageB.getByRole("button", { name: clipButtonName }).click();
  await expect(pageB.getByLabel("到（秒）")).toHaveValue("0.5");
  await pageB.getByRole("button", { name: "保存裁切" }).click();
  await expect(pageB.locator(".timeline-toolbar").getByText(/Timeline revision 4/)).toBeVisible();
  await expect(pageB.getByRole("button", { name: clipButtonName })).toContainText("0.500s");
  await expect.poll(() => commandStatuses.length).toBe(2);
  expect(commandStatuses).toEqual([409, 200]);
  expect(commandRequests[1].expected_revision).toBe(3);
  expect(commandRequests[1].commands[0]).toMatchObject({ type: "trim_clip", source_out: 500_000 });
  const finalState = await workspace(page);
  expect(finalState.timeline.revision).toBe(4);
  const finalClip = finalState.timeline.tracks.find((track) => track.id === "video-v1")!.clips[0];
  expect(finalClip.source_out).toBe(500_000);
  await pageB.close();
});

test("real WebAudio gain produces proportionally louder PCM RMS above 1 and cleans up on navigation", async ({ page }, testInfo: TestInfo) => {
  test.setTimeout(120_000);
  await page.addInitScript(() => {
    type Probe = {
      taps: AnalyserNode[];
      gains: GainNode[];
      resumes: number;
      closes: number;
      disconnects: number;
      events: string[];
    };
    const probe: Probe = { taps: [], gains: [], resumes: 0, closes: 0, disconnects: 0, events: [] };
    const mediaIds = new WeakMap<HTMLMediaElement, number>();
    let nextMediaId = 1;
    const mediaId = (media: HTMLMediaElement) => {
      let id = mediaIds.get(media);
      if (id === undefined) {
        id = nextMediaId++;
        mediaIds.set(media, id);
        probe.events.push(`media:${id}:${media.getAttribute("src")}:clip=${media.getAttribute("data-clip-id")}`);
      }
      return id;
    };
    const target = window as unknown as {
      __aiclipProbe?: Probe;
      __aiclipRms?: () => number | null;
      __aiclipProbeState?: () => Record<string, unknown>;
    };
    target.__aiclipProbe = probe;
    const nodeProto = AudioNode.prototype as unknown as {
      connect: (...args: unknown[]) => unknown;
      disconnect: (...args: unknown[]) => unknown;
    };
    const originalConnect = nodeProto.connect;
    nodeProto.connect = function (this: AudioNode, ...args: unknown[]) {
      const destination = args[0];
      if (this instanceof GainNode && destination instanceof AudioNode && destination === this.context.destination) {
        const tagged = this as GainNode & { __aiclipTap?: AnalyserNode };
        if (!tagged.__aiclipTap) {
          const gainIndex = probe.gains.indexOf(this);
          probe.events.push(`gain-connect:${gainIndex}:gain=${this.gain.value.toFixed(3)}`);
          const analyser = this.context.createAnalyser();
          analyser.fftSize = 2048;
          analyser.smoothingTimeConstant = 0;
          originalConnect.call(this, analyser);
          tagged.__aiclipTap = analyser;
          probe.taps.push(analyser);
        }
      }
      return originalConnect.apply(this, args);
    };
    const originalDisconnect = nodeProto.disconnect;
    nodeProto.disconnect = function (this: AudioNode, ...args: unknown[]) {
      probe.disconnects += 1;
      const gainIndex = this instanceof GainNode ? probe.gains.indexOf(this) : -1;
      probe.events.push(`disconnect:${this.constructor.name}:gain=${gainIndex}`);
      return originalDisconnect.apply(this, args);
    };
    const contextProto = AudioContext.prototype as unknown as {
      createGain: () => GainNode;
      createMediaElementSource: (media: HTMLMediaElement) => MediaElementAudioSourceNode;
      close: () => Promise<void>;
      resume: () => Promise<void>;
    };
    const originalCreateGain = contextProto.createGain;
    contextProto.createGain = function (this: AudioContext) {
      const gain = originalCreateGain.call(this);
      probe.gains.push(gain);
      probe.events.push(`create-gain:${probe.gains.length - 1}`);
      return gain;
    };
    const originalCreateSource = contextProto.createMediaElementSource;
    contextProto.createMediaElementSource = function (this: AudioContext, media: HTMLMediaElement) {
      probe.events.push(`create-source:media=${mediaId(media)}`);
      return originalCreateSource.call(this, media);
    };
    const originalClose = contextProto.close;
    contextProto.close = function (this: AudioContext) {
      probe.closes += 1;
      return originalClose.call(this);
    };
    const originalResume = contextProto.resume;
    contextProto.resume = function (this: AudioContext) {
      probe.resumes += 1;
      return originalResume.call(this);
    };
    target.__aiclipRms = () => {
      const analyser = probe.taps[0];
      if (!analyser) return null;
      const samples = new Float32Array(analyser.fftSize);
      analyser.getFloatTimeDomainData(samples);
      let sum = 0;
      for (const value of samples) sum += value * value;
      return Math.sqrt(sum / samples.length);
    };
    target.__aiclipProbeState = () => ({
      taps: probe.taps.length,
      gainValues: probe.gains.map((gain) => gain.gain.value),
      contextStates: probe.gains.map((gain) => gain.context.state),
      resumes: probe.resumes,
      closes: probe.closes,
      disconnects: probe.disconnects,
      events: probe.events.slice(-30),
    });
  });
  const music = wavMusic("gain-music.wav", 3);
  await registerUser(page, `b2gain-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "B2 WebAudio 增益", "assets");
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  await expect(page.getByRole("button", { name: /gain-music\.wav/ })).toBeVisible({ timeout: 30_000 });
  await enterEditing(page);
  const mark = async (label: string) => page.evaluate((value) => {
    const target = window as unknown as { __aiclipProbe?: { events: string[] } };
    const clips = Array.from(document.querySelectorAll("audio")).map((audio) => audio.getAttribute("data-clip-id"));
    target.__aiclipProbe?.events.push(`mark:${value}:clips=${clips.join(",")}:rev=${document.querySelector(".preview-revision")?.textContent ?? ""}`);
  }, label);
  await page.getByLabel("选择素材").selectOption({ label: "gain-music.wav（音频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /音乐 M1 gain-music\.wav 0\.000秒/ })).toBeVisible();
  await mark("added");
  await page.getByRole("button", { name: /音乐 M1 gain-music\.wav 0\.000秒/ }).click();
  await page.getByLabel("音量（0–4）").fill("0.1");
  await mark("before-save-low");
  await page.getByRole("button", { name: "保存声音" }).click();
  await expect(page.locator(".preview-revision")).toContainText("Timeline revision 3");
  await mark("saved-low");
  await expect(page.getByText(/近似预览（音量受限）/)).toHaveCount(0);
  await waitForAudioReady(page);
  const measure = async (): Promise<{ values: number[]; state: Record<string, unknown>; audio: Record<string, unknown> | null }> => {
    const measured = await page.evaluate(async () => {
      const target = window as unknown as { __aiclipRms?: () => number | null };
      const samples: number[] = [];
      for (let index = 0; index < 24; index += 1) {
        const value = target.__aiclipRms?.() ?? null;
        if (value !== null && Number.isFinite(value)) samples.push(value);
        await new Promise((resolve) => setTimeout(resolve, 50));
      }
      const audios = Array.from(document.querySelectorAll("audio")).map((audio) => ({
        currentTime: audio.currentTime, paused: audio.paused, readyState: audio.readyState,
        ended: audio.ended, volume: audio.volume, muted: audio.muted, playbackRate: audio.playbackRate,
        src: audio.getAttribute("src"), clipId: audio.getAttribute("data-clip-id"),
      }));
      return { samples, audios };
    });
    const state = await page.evaluate(() => {
      const target = window as unknown as { __aiclipProbeState?: () => Record<string, unknown> };
      return target.__aiclipProbeState?.() ?? {};
    });
    return { values: measured.samples, state, audio: { count: measured.audios.length, first: measured.audios[0] ?? null } };
  };
  const medianPositive = (values: number[], diagnostic: unknown) => {
    const positive = values.filter((value) => value > 0.001).sort((a, b) => a - b);
    expect(positive.length, `no audible PCM RMS samples: ${JSON.stringify(values)} diagnostic=${JSON.stringify(diagnostic)}`).toBeGreaterThan(5);
    return positive[Math.floor(positive.length / 2)];
  };
  await page.getByLabel("时间轴播放位置").fill("0");
  await mark("before-play-low");
  await page.getByRole("button", { name: "播放时间轴" }).click();
  await expect(page.getByRole("button", { name: "暂停时间轴" })).toBeVisible({ timeout: 5_000 });
  await page.waitForTimeout(250);
  const low = await measure();
  await page.getByRole("button", { name: "暂停时间轴" }).click();
  await expect(page.getByRole("button", { name: "播放时间轴" })).toBeVisible();
  const lowRms = medianPositive(low.values, low);

  await mark("before-save-high");
  await page.getByLabel("音量（0–4）").fill("1.5");
  await page.getByRole("button", { name: "保存声音" }).click();
  await expect(page.locator(".preview-revision")).toContainText("Timeline revision 4");
  await mark("saved-high");
  await expect(page.getByText(/近似预览（音量受限）/)).toHaveCount(0);
  await waitForAudioReady(page);
  await page.getByLabel("时间轴播放位置").fill("0");
  await mark("before-play-high");
  await page.getByRole("button", { name: "播放时间轴" }).click();
  await expect(page.getByRole("button", { name: "暂停时间轴" })).toBeVisible({ timeout: 5_000 });
  await page.waitForTimeout(250);
  const high = await measure();
  await page.getByRole("button", { name: "暂停时间轴" }).click();
  await expect(page.getByRole("button", { name: "播放时间轴" })).toBeVisible();
  const highRms = medianPositive(high.values, high);

  const ratio = highRms / lowRms;
  expect(Number(low.state.taps)).toBeGreaterThanOrEqual(1);
  expect(Number(high.state.taps)).toBeGreaterThanOrEqual(1);
  expect(Array.isArray(high.state.contextStates) ? high.state.contextStates : []).toContain("running");
  expect(ratio, `expected real PCM amplification >1; low=${lowRms}, high=${highRms}, lowState=${JSON.stringify(low.state)}, highState=${JSON.stringify(high.state)}`)
    .toBeGreaterThan(12);
  const gainSummary = {
    lowRms, highRms, ratio, lowState: low.state, highState: high.state,
    lowAudio: low.audio, highAudio: high.audio,
    lowValues: low.values.map((value) => Number(value.toFixed(5))),
    highValues: high.values.map((value) => Number(value.toFixed(5))),
  };
  const conciseState = (state: Record<string, unknown>) => ({
    taps: state.taps, gainValues: state.gainValues, contextStates: state.contextStates,
    resumes: state.resumes, closes: state.closes, disconnects: state.disconnects,
  });
  console.log("[b2-webaudio]", JSON.stringify({
    lowRms, highRms, ratio, lowState: conciseState(low.state), highState: conciseState(high.state),
    lowAudio: low.audio, highAudio: high.audio,
  }));
  await testInfo.attach("b2-webaudio-gain.json", {
    body: Buffer.from(JSON.stringify(gainSummary, null, 2), "utf8"),
    contentType: "application/json",
  });

  await page.getByRole("link", { name: "返回 AIclip 项目首页" }).click();
  await expect(page.getByRole("heading", { name: "最近项目" })).toBeVisible();
  await expect.poll(async () => page.evaluate(() => {
    const target = window as unknown as { __aiclipProbeState?: () => Record<string, unknown> };
    return Number(target.__aiclipProbeState?.().closes ?? 0);
  }), { timeout: 5_000 }).toBeGreaterThanOrEqual(1);
  const cleanup = await page.evaluate(() => {
    const target = window as unknown as { __aiclipProbeState?: () => Record<string, unknown> };
    return target.__aiclipProbeState?.() ?? {};
  });
  expect(Number(cleanup.disconnects)).toBeGreaterThanOrEqual(1);
  console.log("[b2-cleanup]", JSON.stringify({
    taps: cleanup.taps, gainValues: cleanup.gainValues, contextStates: cleanup.contextStates,
    closes: cleanup.closes, disconnects: cleanup.disconnects,
  }));
});

test("real Chromium without AudioContext clearly marks >1 volume as approximate preview", async ({ page }) => {
  test.setTimeout(120_000);
  await page.addInitScript(() => {
    const target = window as unknown as { AudioContext?: unknown; webkitAudioContext?: unknown };
    Object.defineProperty(target, "AudioContext", { value: undefined, configurable: true, writable: true });
    Object.defineProperty(target, "webkitAudioContext", { value: undefined, configurable: true, writable: true });
  });
  const music = wavMusic("fallback-music.wav", 3);
  await registerUser(page, `b2fallback-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "B2 无WebAudio回退", "assets");
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  await expect(page.getByRole("button", { name: /fallback-music\.wav/ })).toBeVisible({ timeout: 30_000 });
  await enterEditing(page);
  await page.getByLabel("选择素材").selectOption({ label: "fallback-music.wav（音频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /音乐 M1 fallback-music\.wav 0\.000秒/ })).toBeVisible();
  await page.getByRole("button", { name: /音乐 M1 fallback-music\.wav 0\.000秒/ }).click();
  await page.getByLabel("音量（0–4）").fill("1.5");
  await page.getByRole("button", { name: "保存声音" }).click();
  await expect(page.locator(".preview-revision")).toContainText("近似预览（音量受限）");
  await expect(page.getByRole("status").filter({ hasText: "WebAudio" })).toContainText("超过 1 的音量按 1 近似预览");
  const mediaVolume = await page.evaluate(() => (document.querySelector("audio") as HTMLAudioElement | null)?.volume ?? -1);
  expect(mediaVolume).toBe(1);
  const current = await workspace(page);
  expect(current.timeline.revision).toBe(3);
});
