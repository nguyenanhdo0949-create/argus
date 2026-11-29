/** Dự án "mobile" (Pixel 7): PWA giám thị và kiosk điểm danh — nút lớn, ít lựa chọn, dùng bằng ngón tay. */
import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("PWA giám thị: thấy cảnh báo phòng mình, tiếp nhận bằng nút lớn", async ({
  page,
}) => {
  await login(page, "gt05", "/proctor") // gt05 trực phòng A101
  await expect(
    page.getByRole("heading", { name: "Giám thị", level: 1 })
  ).toBeVisible()
  const alert = page.getByRole("button", {
    name: /^C4 A101 Sử dụng điện thoại/,
  })
  await expect(alert).toBeVisible()
  expect((await alert.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(44) // vùng chạm ≥ 44 px
  await expectAccessible(page)

  await alert.click()
  const go = page.getByRole("button", { name: "Tôi đang đến kiểm tra" })
  await expect(go).toBeVisible()
  expect((await go.boundingBox())?.height ?? 0).toBeGreaterThanOrEqual(48)
  await go.click()
  await expect(page.getByText("Đã nhận — đến kiểm tra ghế.")).toBeVisible()
})

test("Kiosk điểm danh: nhập số báo danh rồi chuyển sang bước camera", async ({
  page,
}) => {
  await login(page, USERS.chief)
  // Trên điện thoại đồng hồ ca thi bị ẩn ⇒ lấy mã ca từ liên kết (kể cả phần tử ẩn)
  const href = await page
    .locator('a[href^="/sessions/"]')
    .first()
    .getAttribute("href")
  const sessionId = href?.split("/").pop()
  await page.goto(`/kiosk/${sessionId}`)
  await expect(
    page.getByRole("heading", { name: "Nhập số báo danh", level: 1 })
  ).toBeVisible()
  await expectAccessible(page)

  const next = page.getByRole("button", { name: "Tiếp", exact: true })
  await expect(next).toBeDisabled()
  await page.getByLabel("Số báo danh").fill("TS0009")
  await expect(next).toBeEnabled()
  await next.click()
  // Camera giả của Chrome (--use-fake-device-for-media-stream) — không bật webcam thật
  await expect(page.getByLabel("Hình từ camera kiosk")).toBeVisible()
  // Ba tư thế liveness chủ động; tư thế đầu là nhìn thẳng
  await expect(
    page.getByRole("list", { name: "Tiến độ chụp" }).getByRole("listitem")
  ).toHaveCount(3)
  await expect(
    page.getByText("Nhìn thẳng vào camera", { exact: true }).first()
  ).toBeVisible()
})

test("PWA ngoại tuyến: thao tác khi mất mạng được lưu, tự gửi khi có mạng; trang ngoại tuyến", async ({
  page,
  context,
}) => {
  await login(page, "gt05", "/proctor")
  await expect(
    page.getByRole("heading", { name: "Giám thị", level: 1 })
  ).toBeVisible()
  // Service worker (bản production) đã cài và nắm quyền trang
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true))
  const alert = page.getByRole("button", {
    name: /^B2 A101 Nhìn bài người khác/,
  })
  await expect(alert).toBeVisible()

  await context.setOffline(true)
  const banner = page.getByRole("status").filter({ hasText: "Mất mạng" })
  await expect(banner).toBeVisible()
  await alert.click()
  await page.getByRole("button", { name: "Bỏ qua", exact: true }).click()
  await page
    .getByLabel("Ghi chú")
    .fill("Thí sinh chỉnh lại kính, không nhìn bài")
  await page.getByRole("button", { name: "Bỏ qua cảnh báo" }).click()
  await expect(
    page.getByText("Mất mạng — đã lưu thao tác, sẽ tự gửi khi có mạng.")
  ).toBeVisible()
  await expect(banner).toContainText("1 thao tác chờ gửi")

  // Mở lại ứng dụng khi mất mạng ⇒ trang ngoại tuyến do service worker phục vụ
  const again = await context.newPage()
  await again.goto("/proctor")
  await expect(
    again.getByRole("heading", { name: "Mất kết nối mạng" })
  ).toBeVisible()
  await again.close()

  await context.setOffline(false)
  await expect(
    page.getByText("Đã gửi 1 thao tác đã lưu khi mất mạng.")
  ).toBeVisible({ timeout: 20_000 })
  await expect(alert).toBeHidden() // đã bỏ qua ⇒ rời danh sách
  expect(
    await page.evaluate(() => localStorage.getItem("argus.proctor.pending"))
  ).toBeNull() // xóa ngay sau khi gửi
})
