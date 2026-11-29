/**
 * Phát camera từ trình duyệt qua WebRTC-WHIP vào MediaMTX (P2.10) — đầu-cuối thật với camera giả của Chrome.
 * Cần MediaMTX dev (`uv run just up`) và Core ở cổng 8000 (MediaMTX dev gọi hook xác thực về cổng đó):
 *   ARGUS_E2E_MEDIA=1 ARGUS_E2E_API_PORT=8000 pnpm test:e2e media
 * Không chạy trong CI mặc định (cần MediaMTX trỏ hook về Core kiểm thử).
 */
import { expect, test } from "@playwright/test"

import { login, USERS } from "./fixtures"

const MEDIAMTX_API = "http://127.0.0.1:9997"

test.skip(
  process.env.ARGUS_E2E_MEDIA !== "1",
  "Đặt ARGUS_E2E_MEDIA=1 (cần MediaMTX dev + Core :8000)"
)

test("Phát camera từ trình duyệt: WHIP có token, MediaMTX nhận luồng, dừng là tắt", async ({
  page,
}) => {
  await login(page, USERS.admin, "/devices")
  const link = page.getByRole("link", { name: "Phát từ trình duyệt" }).first()
  await expect(link).toBeVisible()
  await link.click()
  await expect(
    page.getByRole("heading", { name: "Phát camera từ trình duyệt", level: 2 })
  ).toBeVisible()
  const desc = await page
    .getByText(/— luồng /)
    .first()
    .textContent()
  const streamPath = /luồng (\S+)/.exec(desc ?? "")?.[1]
  expect(streamPath).toBeTruthy()

  const status = page.getByRole("status").filter({ hasText: "Trạng thái" })
  await expect(status).toContainText("Chưa phát")
  await page.getByRole("button", { name: "Bắt đầu phát" }).click()
  await expect(status).toContainText("Đang phát", { timeout: 20_000 })

  // MediaMTX đã nhận luồng đúng đường dẫn của thiết bị (đã qua hook xác thực của Core)
  await expect
    .poll(
      async () => {
        const r = await page.request.get(`${MEDIAMTX_API}/v3/paths/list`)
        const items = (await r.json()).items as {
          name: string
          ready: boolean
          bytesReceived: number
        }[]
        const p = items.find((i) => i.name === streamPath)
        return p?.ready && p.bytesReceived > 0
      },
      { timeout: 20_000 }
    )
    .toBe(true)

  await page.getByRole("button", { name: "Dừng và tắt camera" }).click()
  await expect(status).toContainText("Chưa phát")
  await expect
    .poll(async () => {
      const r = await page.request.get(`${MEDIAMTX_API}/v3/paths/list`)
      const items = (await r.json()).items as { name: string; ready: boolean }[]
      return items.find((i) => i.name === streamPath)?.ready ?? false
    })
    .toBe(false)
})
