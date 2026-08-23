import { defineConfig } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const frontendRoot = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(frontendRoot, "..");
const venvPython = process.platform === "win32" ? path.join(repoRoot, ".venv", "Scripts", "python.exe") : path.join(repoRoot, ".venv", "bin", "python");
const python = fs.existsSync(venvPython) ? venvPython : "python";

export default defineConfig({
  testDir: "./e2e",
  // P8 primary surfaces replaced the legacy in-memory Driver/Operator flow.
  // Historical specs remain as migration reference until P10 rewrites their
  // fault/recovery coverage against durable requests and real station data.
  testMatch: ["p8-primary-quality.spec.js"],
  fullyParallel: false,
  // Product demo state is shared by the browser and API; keep the default
  // deterministic while allowing an explicit worker override for isolated runs.
  workers: Number(process.env.P036_E2E_WORKERS || 1),
  retries: process.env.CI ? 2 : 0,
  timeout: 180_000,
  expect: { timeout: 60_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  outputDir: "test-results",
  use: {
    baseURL: "http://127.0.0.1:3000",
    channel: process.env.P036_PLAYWRIGHT_CHANNEL || "chrome",
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
  webServer: [
    {
      command: `${python} -m uvicorn src.product.main:app --host 127.0.0.1 --port 8000`,
      cwd: repoRoot,
      url: "http://127.0.0.1:8000/api/product/snapshot",
      timeout: 180_000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 1_000 },
      reuseExistingServer: !process.env.CI,
      env: {
        ...process.env,
        P036_LLM_MODE: "deterministic",
        P036_CLOCK_MODE: "simulation",
        OMP_NUM_THREADS: "1",
        OPENBLAS_NUM_THREADS: "1",
        MKL_NUM_THREADS: "1",
      },
    },
    {
      command: process.platform === "win32"
        ? "node node_modules\\next\\dist\\bin\\next dev --hostname 127.0.0.1 --port 3000"
        : "node_modules/.bin/next dev --hostname 127.0.0.1 --port 3000",
      cwd: frontendRoot,
      url: "http://127.0.0.1:3000/driver",
      timeout: 180_000,
      gracefulShutdown: { signal: "SIGTERM", timeout: 1_000 },
      reuseExistingServer: !process.env.CI,
      env: {
        ...process.env,
        NEXT_PUBLIC_API_URL: process.env.P036_E2E_API_URL || "http://127.0.0.1:8000",
      },
    },
  ],
});
