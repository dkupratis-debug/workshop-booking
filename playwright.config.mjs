import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "browser-tests",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:8788",
    browserName: "chromium",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "python scripts/browser_test_server.py",
    url: "http://127.0.0.1:8788/health",
    reuseExistingServer: false,
    timeout: 15_000,
    // Let Python close SQLite and remove its temporary directory on Linux CI.
    // Playwright force-stops Windows servers, so local temp files may remain there.
    gracefulShutdown: { signal: "SIGINT", timeout: 5_000 },
  },
});
