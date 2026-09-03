import { defineConfig, devices } from "@playwright/test";

const launchOptions = {
  args: ["--enable-unsafe-swiftshader"],
  ...(process.env.PLAYWRIGHT_EXECUTABLE_PATH
    ? { executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH }
    : {}),
};

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  reporter: process.env.CI ? [["line"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: "http://127.0.0.1:3100",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop-chromium",
      use: {
        ...devices["Desktop Chrome"],
        launchOptions,
      },
    },
    {
      name: "mobile-chromium",
      use: {
        ...devices["iPhone 13"],
        browserName: "chromium",
        launchOptions,
      },
    },
  ],
  webServer: {
    command: "npm run dev -- --hostname 127.0.0.1 --port 3100",
    url: "http://127.0.0.1:3100/login",
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
    env: {
      NEXT_PUBLIC_MAPBOX_ACCESS_TOKEN: "pk.test-p036-map-boundary",
      ...(process.env.NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM
        ? { NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM: process.env.NEXT_PUBLIC_ENABLE_CHARGING_REQUEST_FORM }
        : {}),
    },
  },
});
