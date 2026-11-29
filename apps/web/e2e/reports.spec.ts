import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Báo cáo: biểu đồ và chế độ bảng số liệu tương đương", async ({
  page,
}) => {
  await login(page, USERS.coordinator, "/reports")
  await expect(
    page.getByRole("heading", { name: "Báo cáo và hậu kiểm", level: 1 })
  ).toBeVisible()
  const view = page.getByRole("group", { name: "Kiểu hiển thị" })
  await expect(view).toBeVisible()
  await expect(page.locator("svg.recharts-surface").first()).toBeVisible()
  await expectAccessible(page)

  await view.getByRole("button", { name: "Bảng số liệu" }).click()
  await expect(page.getByRole("table").first()).toBeVisible()
  await expect(
    page.getByRole("cell", { name: "Sử dụng điện thoại" }).first()
  ).toBeVisible()
})
