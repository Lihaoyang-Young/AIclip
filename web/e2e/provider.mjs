// Explicit Playwright-only local provider; never used by the production app.
import http from "node:http";

const agentRequests = [];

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
      if (instruction.includes("E2E_AGENT_AFTER_REMOVE")) {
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
      const selection = typeof text === "string" && text.includes("只根据已确认的创作计划");
      const content = selection ? {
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
      reply = {
        id: "playwright-offline",
        choices: [{ message: { content: JSON.stringify(content) } }],
        usage: { total_tokens: 42 },
      };
    }
    sendJson(response, 200, reply);
  });
});

server.listen(19091, "127.0.0.1", () => console.log("Offline Playwright provider ready"));
process.on("SIGTERM", () => server.close(() => process.exit(0)));
