// Dedicated DU-03 E2E ports: never attach to a developer's existing servers.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

export const WEB_ORIGIN = "http://127.0.0.1:15173";
export const API_ORIGIN = "http://127.0.0.1:18002";
export const PROVIDER_ORIGIN = "http://127.0.0.1:19091";
export const E2E_DATA_DIR = mkdtempSync(join(tmpdir(), "aiclip-du03-e2e-"));
