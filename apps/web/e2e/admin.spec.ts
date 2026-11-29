import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Quản trị: danh sách người dùng, chính sách lưu giữ", async ({ page }) => {
  await login(page, USERS.admin, "/admin/users")
  await expect(
    page.getByRole("heading", { name: "Người dùng", level: 1 })
  ).toBeVisible()
  for (const u of ["khaothi", "truongdiem", "gt01", "thanhtra"]) {
    await expect(page.getByRole("cell", { name: u, exact: true })).toBeVisible()
  }
  await expectAccessible(page)

  await page.goto("/admin/retention")
  await expect(
    page.getByRole("heading", { name: "Lưu giữ dữ liệu", level: 1 })
  ).toBeVisible()
  await expect(
    page.getByRole("spinbutton", { name: "Bằng chứng của vụ việc đã xác nhận" })
  ).toHaveValue("1825")
  await expect(
    page.getByRole("button", { name: "Lưu chính sách" })
  ).toBeDisabled() // chưa đổi gì
  await expectAccessible(page)
})

test("Thanh tra: xác minh toàn bộ chuỗi nhật ký kiểm toán", async ({
  page,
}) => {
  await login(page, "thanhtra", "/admin/audit")
  await expect(
    page.getByRole("heading", { name: "Nhật ký kiểm toán", level: 1 })
  ).toBeVisible()
  await expect(page.getByRole("columnheader", { name: "Băm" })).toBeVisible()
  await page.getByRole("button", { name: "Xác minh toàn bộ chuỗi" }).click()
  await expect(page.locator("p.text-ok")).toBeVisible({ timeout: 30_000 }) // chuỗi băm nguyên vẹn
  await expectAccessible(page)
})
