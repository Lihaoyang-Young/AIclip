import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
const server = await createServer({
  root: fileURLToPath(new URL('..', import.meta.url)),
  server: { host: '127.0.0.1', port: Number(process.env.AICLIP_E2E_WEB_PORT ?? 15173), strictPort: true },
});
await server.listen();
const monitor = setInterval(async () => {
  if (existsSync(process.env.AICLIP_E2E_STOP_FILE)) {
    clearInterval(monitor);
    await server.close();
  }
}, 100);
