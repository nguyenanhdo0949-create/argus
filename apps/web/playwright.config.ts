/**
 * Kiểm thử đầu-cuối Console (P3.12): luồng người dùng, trợ năng (axe), hồi quy hình ảnh.
 *
 *   uv run just up               # PostgreSQL, Valkey, S3… (infra/compose/dev.yml)
 *   pnpm test:e2e                # tự dựng Core :8030 trên CSDL argus_e2e (dữ liệu trình diễn tổng hợp) + Console :3030
 *   pnpm test:e2e --grep @visual --update-snapshots   # cập nhật ảnh chuẩn có chủ đích
 *
 * Dùng Chrome có sẵn trên máy (channel "chrome") ⇒ không tải trình duyệt riêng. Một worker: dữ liệu dùng chung, các
 * test chạy theo thứ tự trong cùng kịch bản. Ảnh chuẩn theo nền tảng (font khác nhau giữa Windows và Linux).
 */
import { readFileSync } from "node:fs"
import path from "node:path"

import { defineConfig, devices } from "@playwright/test"

import { ensureQrVideo } from "./e2e/qr-fixture"

const ROOT = path.resolve(import.meta.dirname, "../..")
// Mặc định 8030 (tách khỏi Core dev :8000). Kiểm thử media đặt 8000 vì MediaMTX dev gọi hook xác thực về cổng đó.
const API_PORT = Number(process.env.ARGUS_E2E_API_PORT ?? 8030)
const WEB_PORT = 3030

// Mật khẩu tài khoản trình diễn: một nguồn duy nhất là seed.py (dữ liệu tổng hợp, chỉ dùng cho dev/kiểm thử)
if (!process.env.ARGUS_E2E_PASSWORD) {
  const seed = readFileSync(
    path.join(ROOT, "apps/api/src/argus_api/seed.py"),
    "utf8"
  )
  const m = /^DEMO_PASSWORD\s*=\s*"([^"]+)"/m.exec(seed)
  if (m) process.env.ARGUS_E2E_PASSWORD = m[1]
}

const CORE = `http://127.0.0.1:${API_PORT}`
// Video giả chứa mã QR CCCD tổng hợp cho kiosk (e2e/kiosk-qr.spec.ts)
const QR_VIDEO = ensureQrVideo(
  path.join(import.meta.dirname, "e2e/.results-fixtures/cccd-qr.y4m")
)

export default defineConfig({
  testDir: "./e2e",
  outputDir: "./e2e/.results",
  snapshotPathTemplate:
    "{testDir}/__screenshots__/{platform}/{projectName}/{testFilePath}/{arg}{ext}",
  timeout: 60_000,
  expect: {
    timeout: 15_000,
    toHaveScreenshot: {
      animations: "disabled",
      caret: "hide",
      maxDiffPixelRatio: 0.01,
    },
  },
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [
    ["list"],
    ["html", { open: "never", outputFolder: "e2e/.report" }],
  ],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    channel: "chrome",
    locale: "vi-VN",
    timezoneId: "Asia/Ho_Chi_Minh",
    colorScheme: "dark",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    launchOptions: {
      // Kiosk điểm danh cần webcam: Chrome tự cấp quyền và dùng thiết bị giả (không bật camera thật)
      args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
      ],
    },
  },
  projects: [
    {
      name: "desktop",
      use: { viewport: { width: 1440, height: 900 } },
      testIgnore: [/mobile\.spec\.ts$/, /kiosk-qr\.spec\.ts$/],
    },
    {
      name: "kiosk-qr",
      use: {
        viewport: { width: 1280, height: 800 },
        launchOptions: {
          args: [
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            `--use-file-for-fake-video-capture=${QR_VIDEO}`,
          ],
        },
      },
      testMatch: /kiosk-qr\.spec\.ts$/,
    },
    {
      name: "mobile",
      use: { ...devices["Pixel 7"], channel: "chrome" },
      testMatch: /mobile\.spec\.ts$/,
    },
  ],
  webServer: [
    {
      // Dựng lại CSDL argus_e2e từ kịch bản trình diễn rồi chạy Core — không đụng CSDL dev `argus`
      command: `uv run python scripts/showcase.py --rebuild --serve --db argus_e2e --port ${API_PORT}`,
      cwd: ROOT,
      url: `${CORE}/api/v1/version`,
      timeout: 300_000,
      reuseExistingServer: !process.env.CI,
      stdout: "ignore",
      stderr: "pipe",
      // Nhiều lượt đăng nhập liên tiếp từ 127.0.0.1 trong vài phút: nới giới hạn chống dò mật khẩu CHỈ cho Core kiểm thử
      env: { ARGUS_LOGIN_RATE_LIMIT: "1000" },
    },
    {
      command: `pnpm exec next build && pnpm exec next start -p ${WEB_PORT} -H 127.0.0.1`,
      url: `http://127.0.0.1:${WEB_PORT}/login`,
      timeout: 300_000,
      reuseExistingServer: !process.env.CI,
      stdout: "ignore",
      stderr: "pipe",
      env: {
        ARGUS_E2E: "1",
        NEXT_TELEMETRY_DISABLED: "1",
        ARGUS_CORE_URL: CORE,
        NEXT_PUBLIC_ARGUS_WS_URL: `ws://127.0.0.1:${API_PORT}/api/v1/ws`,
        ARGUS_CSP_CONNECT: `ws://127.0.0.1:${API_PORT} http://127.0.0.1:8889`,
        ARGUS_CSP_MEDIA: "http://127.0.0.1:8333",
      },
    },
  ],
})
