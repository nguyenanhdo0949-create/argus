/**
 * Ghi video demo tự động (docs/product/demo-video.md) — dùng lại máy chủ e2e (Core :8030 + Console :3030).
 *
 *   pnpm exec playwright test -c playwright.demo.config.ts       # ghi khung hình → dist/demo/
 *   apps/edge-agent/.venv/Scripts/python scripts/make_demo_video.py  # ghép MP4 có phụ đề
 *
 * Toàn bộ dữ liệu là dữ liệu trình diễn tổng hợp (scripts/showcase.py) — không có người thật.
 */
import { defineConfig } from "@playwright/test"

import base from "./playwright.config"

export default defineConfig({
  ...base,
  testDir: "./e2e/demo",
  testMatch: /.*\.demo\.ts$/,
  outputDir: "./e2e/.results-demo",
  timeout: 15 * 60_000,
  retries: 0,
  reporter: [["list"]],
  projects: [
    {
      name: "demo",
      use: { viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 },
    },
  ],
})
