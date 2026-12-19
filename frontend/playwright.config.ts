import { defineConfig } from "@playwright/test"

const baseURL = "http://127.0.0.1:5174"

export default defineConfig({
  testDir: "./tests",
  use: { baseURL, browserName: "chromium", reducedMotion: "reduce" },
  webServer: {
    command: "npm run dev -- --mode test --port 5174 --strictPort",
    url: baseURL,
    reuseExistingServer: false,
  },
})
