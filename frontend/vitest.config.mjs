import { defineConfig } from "vitest/config";
import path from "node:path";

export default defineConfig({
  test: {
    environment: "jsdom",
    setupFiles: ["./tests/setup.js"],
    include: ["tests/**/*.{test,spec}.{js,mjs,jsx}"],
  },
  resolve: { alias: { "@": path.resolve(process.cwd()) } },
});
