// Explicit Playwright-only local provider; never used by the production app.
import http from "node:http";

const server = http.createServer((request, response) => {
  if (request.method === "GET" && request.url === "/health") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify({ status: "ok" }));
    return;
  }
  const chunks = [];
  request.on("data", (chunk) => chunks.push(chunk));
  request.on("end", () => {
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
      const raw = Buffer.concat(chunks).toString("utf-8");
      // Analyzer uses JSON escaping; parse before matching Chinese prompt text.
      const text = JSON.stringify(JSON.parse(raw));
      const selection = text.includes("只根据已确认的创作计划");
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
    const body = JSON.stringify(reply);
    response.writeHead(200, {
      "Content-Type": "application/json",
      "Content-Length": Buffer.byteLength(body),
    });
    response.end(body);
  });
});

server.listen(19091, "127.0.0.1", () => console.log("Offline Playwright provider ready"));
process.on("SIGTERM", () => server.close(() => process.exit(0)));
