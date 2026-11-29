/**
 * Kiosk: quét mã QR trên CCCD gắn chip (P3.10). Camera giả của Chrome phát video chứa mã QR tổng hợp
 * (e2e/qr-fixture.ts) ⇒ kiểm cả đường giải mã jsQR thật (Chrome trên Windows/Linux không có BarcodeDetector).
 */
import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Kiosk: quét QR trên CCCD → chụp tự động → kết quả đúng thí sinh", async ({
  page,
}) => {
  await login(page, USERS.chief)
  const href = await page
    .locator('a[href^="/sessions/"]')
    .first()
    .getAttribute("href")
  await page.goto(`/kiosk/${href?.split("/").pop()}`)
  await page.getByRole("button", { name: "Quét mã QR trên CCCD" }).click()
  await expect(
    page.getByRole("heading", { name: "Đưa mã QR trên CCCD vào khung" })
  ).toBeVisible()
  await expect(page.getByRole("status")).toContainText(
    "Chỉ đọc số CCCD; họ tên, ngày sinh, địa chỉ trong mã được bỏ ngay"
  )
  await expectAccessible(page)

  // Đọc được mã ⇒ sang bước chụp, chỉ hiện số CCCD đã che bớt
  await expect(page.getByText("000203****01")).toBeVisible({ timeout: 20_000 })
  // Chụp tự động 3 tư thế rồi gửi; thí sinh chưa đăng ký khuôn mặt ⇒ giám thị xác nhận bằng giấy tờ
  await expect(
    page.getByRole("heading", { name: "Cần giám thị xác nhận", level: 1 })
  ).toBeVisible({ timeout: 40_000 })
  await expect(page.getByText("TS0001")).toBeVisible()
})
