import { defineConfig } from "@playwright/test";
import baseConfig from "./playwright.config.mjs";

const baseUse = { ...baseConfig.use };
delete baseUse.channel;

export default defineConfig({
  ...baseConfig,
  use: baseUse,
  testMatch: "cross-browser-smoke.spec.js",
  retries: 1,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report-cross-browser" }]],
  outputDir: "test-results-cross-browser",
  projects: [
    {
      name: "firefox",
      use: { ...baseUse, browserName: "firefox" },
    },
    {
      name: "webkit",
      use: { ...baseUse, browserName: "webkit" },
    },
  ],
});
