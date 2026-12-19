// Explicit Playwright-only local provider; never used by the production app.
import http from "node:http";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const agentRequests = [];
const generationSubmissions = [];
const generationDirectory = mkdtempSync(join(tmpdir(), "aiclip-du11-provider-"));
const generationMedia = join(generationDirectory, "generated.mp4");
execFileSync("ffmpeg", [
  "-nostdin", "-v", "error", "-xerror", "-y",
  "-f", "lavfi", "-i", "color=c=navy:s=1280x720:r=30:d=2",
  "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
  "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
  "-c:a", "aac", generationMedia,
], { stdio: "pipe", timeout: 60_000 });

function sendJson(response, status, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(status, {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(body),
  });
  response.end(body);
}

const server = http.createServer((request, response) => {
  if (request.method === "GET" && request.url === "/health") {
    sendJson(response, 200, { status: "ok" });
    return;
  }
  if (request.method === "GET" && request.url === "/requests") {
    sendJson(response, 200, { count: agentRequests.length, requests: agentRequests });
    return;
  }
  if (request.method === "GET" && request.url === "/generation-requests") {
    sendJson(response, 200, { count: generationSubmissions.length, requests: generationSubmissions });
    return;
  }
  if (request.method === "GET" && request.url?.startsWith("/tasks/")) {
    const taskId = decodeURIComponent(request.url.slice("/tasks/".length));
    sendJson(response, 200, {
      output: {
        task_id: taskId, task_status: "SUCCEEDED",
        video_url: `http://127.0.0.1:${providerPort}/generated-media`,
      },
      request_id: "playwright-generation-query",
      usage: { duration: 2, output_video_duration: 2, video_count: 1, SR: 720, size: "1280*720" },
    });
    return;
  }
  if (request.method === "GET" && request.url === "/generated-media") {
    const body = readFileSync(generationMedia);
    response.writeHead(200, { "Content-Type": "video/mp4", "Content-Length": body.length });
    response.end(body);
    return;
  }
  const chunks = [];
  request.on("data", (chunk) => chunks.push(chunk));
  request.on("end", () => {
    const raw = Buffer.concat(chunks).toString("utf-8");
    let payload = null;
    try {
      payload = raw ? JSON.parse(raw) : null;
    } catch {
      payload = null;
    }
    const text = JSON.stringify(payload);
    if (request.method === "POST" && request.url === "/generate-video") {
      generationSubmissions.push(payload);
      const taskId = `playwright-generation-${generationSubmissions.length}`;
      sendJson(response, 200, {
        output: { task_id: taskId, task_status: "PENDING" },
        request_id: "playwright-generation-submit",
      });
      return;
    }
    if (typeof text === "string" && text.includes("GENERATION_SUGGESTION_V1")) {
      if (text.includes("DU11_INVALID_REPLY")) {
        sendJson(response, 200, { choices: [{ message: { content: "not JSON" } }] });
        return;
      }
      sendJson(response, 200, {
        id: "playwright-generation-suggestion",
        choices: [{ message: { content: JSON.stringify({ suggestions: [{
          purpose: "broll", prompt: "校园图书馆外的蓝色测试空镜",
          rationale: "用明确标记的离线候选补充场景衔接", duration_us: 2, reference_asset_ids: [],
        }] }) } }],
        usage: { total_tokens: 18 },
      });
      return;
    }
    if (typeof text === "string" && text.includes("AGENT_EDIT_V1")) {
      agentRequests.push(payload);
      const messages = Array.isArray(payload?.messages) ? payload.messages : [];
      const message = messages.find((item) => typeof item?.content === "string" && item.content.includes("AGENT_CONTEXT_JSON:"));
      const prompt = message ? message.content : "";
      let context = null;
      try {
        context = JSON.parse(prompt.split("AGENT_CONTEXT_JSON:\n")[1].split("\n用户指令：\n")[0]);
      } catch {
        context = null;
      }
      const instruction = prompt.includes("\n用户指令：\n") ? prompt.split("\n用户指令：\n")[1] : "";
      const clip = context && Array.isArray(context.selected_clips) ? context.selected_clips[0] : null;
      let commands = [];
      if (instruction.includes("E2E_DU06_EFFECTS") && clip) {
        commands = ["scale", "opacity"].map((property) => ({
          type: "set_keyframes", clip_id: clip.id, registry_id: "transform", property,
          keyframes: [
            { time_us: 0, value: property === "scale" ? 1 : 0.2, interpolation: "smoothstep" },
            { time_us: clip.duration_us / 2, value: property === "scale" ? 1.1 : 0.6, interpolation: "linear" },
            { time_us: clip.duration_us, value: property === "scale" ? 1.2 : 1, interpolation: "linear" },
          ],
        }));
        if (instruction.includes("WITH_TRANSITION") && context.selected_clips?.[1]) {
          commands.unshift({ type: "set_transition", clip_id: clip.id,
            to_clip_id: context.selected_clips[1].id, transition_type: "cross_dissolve",
            duration_us: 1000000, ripple_mode: "linked" });
        }
      } else if (instruction.includes("E2E_AGENT_AFTER_REMOVE")) {
        commands = [{ type: "trim_clip", clip_id: "removed-clip-unknown", source_in: 0, source_out: 500000 }];
      } else if (instruction.includes("E2E_AGENT_VOLUME")) {
        if (clip) commands = [{ type: "set_audio", clip_id: clip.id, volume: 0.2, muted: false }];
      } else if (clip) {
        commands = [{ type: "trim_clip", clip_id: clip.id, source_in: 0, source_out: 500000, link_mode: "linked" }];
      }
      const content = JSON.stringify({ summary: "E2E离线Agent测试提案", commands });
      const reply = {
        id: "playwright-offline-agent",
        choices: [{ message: { content } }],
        usage: { total_tokens: 24 },
      };
      const delay = instruction.includes("E2E_AGENT_DELAY") ? 2200 : 0;
      if (delay > 0) {
        setTimeout(() => sendJson(response, 200, reply), delay);
      } else {
        sendJson(response, 200, reply);
      }
      return;
    }
    let reply;
    if (request.url === "/asr") {
      reply = {
        output: { sentences: [{
          begin_time: 0,
          end_time: 900,
          text: "Test dialogue",
          sentence_end: true,
        }] },
        usage: { input_tokens: 5 },
      };
    } else {
      // Analyzer uses JSON escaping; parse before matching Chinese prompt text.
      let planningTask;
      try { planningTask = JSON.parse(payload.messages?.find((message) => message.role === 'user')?.content); } catch { /* Media prompts are not structured planning tasks. */ }
      const selection = text.includes("只根据已确认的创作计划");
      const planning = text.includes('storyboard_shots');
      const localPlanning = planningTask?.action === 'regenerate';
      const matching = text.includes('storyboard-match-v1');
      const matchingAsset = /source_id=([a-f0-9]+)/.exec(text)?.[1];
      const observing = text.includes('source-observation-v1');
      const aligning = planningTask?.task === 'align-observed-events-v1';
      const content = observing ? {events:[{event_id:'event-1',kind:'scene',start_us:0,end_us:1000000,description:'Offline fixture: red test frame',evidence:'Offline fixture, not content acceptance',confidence:'supported',complete:true,requires:[]}]} : aligning ? {candidates:[{event_id:'event-1',confidence:'supported',evidence:'Offline fixture alignment'}]} : matching ? { candidates: [{asset_id:matchingAsset, start_us:0, end_us:1000000, evidence:'Offline fixture: red test frame', confidence:'supported'}] } : localPlanning ? {
        patches: planningTask.selected_objects.map(({ target }) => ({ ...target, changes: target.kind === 'shot' ? { movement: '缓慢横移' } : target.kind === 'plan' ? { narrative: '突出团队合作的叙事' } : { text: '选中内容的局部补充' } })),
      } : planning ? {
        schema_version: 1, version: 1, goal: '校园篮球赛', narrative: '准备、比赛、收尾', protected_properties: {},
        script: [1, 2, 3].map((i) => ({ id: `b${i}`, text: `脚本${i}`, shot_ids: [`s${i}`] })),
        storyboard_shots: [1, 2, 3].map((i) => ({ id: `s${i}`, purpose: '交代现场', action: '记录现场动作', dialogue: '', framing: '全景', camera_position: '平视', movement: '固定', required: true, status: 'planned' })),
        checklist: [1, 2, 3].map((i) => ({ id: `c${i}`, shot_id: `s${i}`, text: `拍摄任务${i}`, notes: '', completed: false })),
      } : selection ? {
        tool: "assemble",
        workflow_id: "campus_vlog_v1",
        clips: [{
          source_id: "video_01",
          start: 0,
          end: 1,
          reason: "保留完整测试动作",
        }],
      } : {
        summary: "已识别开场、活动经过和结果",
        steps: [
          ["开场交代", "场地与人物已入场"],
          ["活动经过", "机器人完成测试动作"],
          ["结果或收尾", "可见结果画面"],
        ].map(([node, evidence]) => ({
          node,
          source_ids: ["video_01"],
          evidence,
          action: "",
          purpose: "",
          fallback: "",
        })),
      };
      if (planning && !localPlanning && planningTask?.goal?.includes('多清单回归')) {
        content.checklist.push({ id: 'c1_extra', shot_id: 's1', text: '镜头1补拍特写', notes: '', completed: false });
      }
      reply = {
        id: "playwright-offline",
        choices: [{ message: { content: JSON.stringify(content) } }],
        usage: { total_tokens: 42 },
      };
    }
    sendJson(response, 200, reply);
  });
});

const providerPort = Number(process.env.AICLIP_E2E_PROVIDER_PORT ?? 19091);
if (!Number.isInteger(providerPort) || providerPort < 1024 || providerPort > 65535) throw new Error("Invalid provider port");
server.listen(providerPort, "127.0.0.1", () => console.log("Offline Playwright provider ready"));
process.on("SIGTERM", () => server.close(() => process.exit(0)));

if (process.env.AICLIP_E2E_STOP_FILE) {
  const { existsSync } = await import('node:fs');
  const monitor = setInterval(() => {
    if (existsSync(process.env.AICLIP_E2E_STOP_FILE)) {
      clearInterval(monitor);
      server.close(() => process.exit(0));
    }
  }, 100);
}
