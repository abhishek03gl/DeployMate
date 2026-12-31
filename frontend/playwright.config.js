import { randomBytes } from "node:crypto";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig } from "@playwright/test";

const origin = "http://localhost:4177";
const upstream = "http://127.0.0.1:8177";
process.env.DEPLOYMATE_E2E_INVITE ??= randomBytes(32).toString("base64url");
const python = process.platform === "win32" ? "py" : "python";

export default defineConfig({
  testDir: "e2e",
  outputDir: join(tmpdir(), "deploymate-stage14-playwright"),
  workers: 1,
  reporter: "list",
  timeout: 40000,
  use: {
    baseURL: origin,
    channel: process.env.DEPLOYMATE_BROWSER_CHANNEL || undefined,
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  webServer: [
    { command: `${python} e2e/backend.py`, url: `${upstream}/api/health`, reuseExistingServer: false },
    {
      command: "npm run preview -- --host localhost --port 4177 --strictPort",
      url: origin,
      env: { VITE_API_URL: upstream },
      reuseExistingServer: false,
    },
  ],
});
