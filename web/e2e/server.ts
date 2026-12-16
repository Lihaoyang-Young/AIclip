// Dedicated DU-03 E2E ports: never attach to a developer's existing servers.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

function port(name: string, fallback: number): number {
  const value = Number(process.env[name] ?? fallback);
  if (!Number.isInteger(value) || value < 1024 || value > 65535) throw new Error(`Invalid ${name}`);
  return value;
}
export const WEB_PORT = port("AICLIP_E2E_WEB_PORT", 15173);
export const API_PORT = port("AICLIP_E2E_API_PORT", 18002);
export const PROVIDER_PORT = port("AICLIP_E2E_PROVIDER_PORT", 19091);
export const WEB_ORIGIN = `http://127.0.0.1:${WEB_PORT}`;
export const API_ORIGIN = `http://127.0.0.1:${API_PORT}`;
export const PROVIDER_ORIGIN = `http://127.0.0.1:${PROVIDER_PORT}`;
export const E2E_DATA_DIR = mkdtempSync(join(tmpdir(), "aiclip-du03-e2e-"));
