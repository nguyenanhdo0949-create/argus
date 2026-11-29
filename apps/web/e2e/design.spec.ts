/**
 * Thư viện giao diện (P3.1, thay Storybook — ADR-0023): mọi thành phần dùng chung ở mọi biến thể, chụp ảnh chuẩn ở
 * chế độ tối và sáng + kiểm trợ năng axe. Đổi token hay biến thể thành phần ⇒ test này báo khác biệt.
 * Cập nhật có chủ đích: pnpm test:e2e --grep @visual --update-snapshots
 */
import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test.describe("@visual", () => {
  test("thư viện giao diện: tối và sáng", async ({ page }) => {
    await login(page, USERS.admin, "/design")
    await expect(
      page.getByRole("heading", { name: "Thư viện giao diện", level: 1 })
    ).toBeVisible()
    const main = page.locator("main")
    // Đồng hồ ca thi trên thanh trên đổi theo thời gian ⇒ che khi so ảnh
    const mask = [page.getByRole("link", { name: /CA1 .*thời gian còn lại/ })]
    await expectAccessible(page)
    await expect(main).toHaveScreenshot("design-dark.png", { mask })

    await page.getByRole("button", { name: "Xem chế độ sáng" }).click()
    await expect(page.locator("html")).toHaveClass(/light/)
    await expectAccessible(page)
    await expect(main).toHaveScreenshot("design-light.png", { mask })
  })
})
