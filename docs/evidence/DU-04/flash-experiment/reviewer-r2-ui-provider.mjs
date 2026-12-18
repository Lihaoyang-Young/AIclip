// Reviewer-owned local provider for the independent R2 subtitle recovery UI probe.
// Delayed ASR gives the browser time to make a real conflicting manual edit.
import http from "node:http";

const PORT = 19092;
const ASR_DELAY_MS = 1800;

const server = http.createServer((request, response) => {
  if (request.method === "GET" && request.url === "/health") {
    response.writeHead(200, { "Content-Type": "application/json" });
    response.end(JSON.stringify({ status: "ok" }));
    return;
  }
  const chunks = [];
  request.on("data", (chunk) => chunks.push(chunk));
  request.on("end", () => {
    const reply = request.url === "/asr"
      ? {
          output: {
            sentences: [{
              begin_time: 0,
              end_time: 900,
              text: "UI recovered dialogue",
              sentence_end: true,
            }],
          },
          usage: { input_tokens: 5 },
        }
      : { id: "reviewer-offline", choices: [{ message: { content: "{}" } }], usage: { total_tokens: 1 } };
    const body = JSON.stringify(reply);
    const send = () => {
      response.writeHead(200, {
        "Content-Type": "application/json",
        "Content-Length": Buffer.byteLength(body),
      });
      response.end(body);
    };
    if (request.url === "/asr") setTimeout(send, ASR_DELAY_MS);
    else send();
  });
});

server.listen(PORT, "127.0.0.1", () => console.log("REVIEWER_PROVIDER_READY"));
process.on("SIGTERM", () => server.close(() => process.exit(0)));
