/**
 * Hồi quy hình ảnh @visual — so với ảnh chuẩn trong e2e/__screenshots__/<nền tảng>/ (font Windows và Linux khác nhau).
 * Chỉ chụp màn hình có nội dung ổn định; phần thay đổi theo thời gian (đồng hồ ca thi) được che.
 * Cập nhật có chủ đích: pnpm test:e2e --grep @visual --update-snapshots
 */
import { expect, test } from "@playwright/test"

import { login, USERS } from "./fixtures"

test.describe("@visual", () => {
  test("trang đăng nhập", async ({ page }) => {
    await page.goto("/login")
    await expect(
      page.getByRole("heading", { name: "Đăng nhập", level: 1 })
    ).toBeVisible()
    await expect(page).toHaveScreenshot("login.png", { fullPage: true })
  })

  test("chính sách lưu giữ (quản trị)", async ({ page }) => {
    await login(page, USERS.admin, "/admin/retention")
    await expect(
      page.getByRole("spinbutton", { name: "Mẫu khuôn mặt" })
    ).toHaveValue("365")
    await expect(page).toHaveScreenshot("retention.png", {
      fullPage: true,
      mask: [page.getByRole("link", { name: /CA1 .*thời gian còn lại/ })],
    })
  })
})
