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
      const payload = JSON.parse(raw);
      const text = JSON.stringify(payload);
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

if (process.env.AICLIP_E2E_STOP_FILE) {
  const { existsSync } = await import('node:fs');
  const monitor = setInterval(() => {
    if (existsSync(process.env.AICLIP_E2E_STOP_FILE)) {
      clearInterval(monitor);
      server.close(() => process.exit(0));
    }
  }, 100);
}
