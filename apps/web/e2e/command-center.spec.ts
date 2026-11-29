import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Trung tâm chỉ huy: phòng đang thi, vụ việc mở, realtime, mở vụ việc", async ({
  page,
}) => {
  await login(page, USERS.chief)
  await expect(
    page.getByRole("heading", { name: "Trung tâm chỉ huy", level: 1 })
  ).toBeVisible()
  await expect(
    page.getByRole("status", { name: "Realtime đã kết nối" })
  ).toBeVisible()

  const rooms = page.getByRole("region", { name: "Các phòng đang thi" })
  await expect(
    rooms.getByRole("heading", { name: "A101", level: 3 })
  ).toBeVisible()
  await expect(
    rooms.getByRole("heading", { name: "A102", level: 3 })
  ).toBeVisible()
  // Ghế có vụ việc được tô màu và đọc được bằng trình đọc màn hình
  await expect(
    rooms.getByRole("button", { name: /^Ghế C4, .*Sử dụng điện thoại/ })
  ).toBeVisible()

  const open = page.getByRole("complementary", { name: "Vụ việc đang mở" })
  await expect(open.getByRole("listitem")).toHaveCount(3)
  await expectAccessible(page)

  await open.getByRole("link", { name: /Sử dụng điện thoại/ }).click()
  await expect(page).toHaveURL(/\/incidents\/[0-9a-f-]{36}$/)
  await expect(
    page.getByRole("heading", { name: "Vì sao hệ thống cảnh báo" })
  ).toBeVisible()
  // Dòng thời gian giải thích: sự kiện bắt đầu + sự kiện cập nhật mang clip bằng chứng
  await expect(
    page.getByText(/phát hiện vật thể: điện thoại/).first()
  ).toBeVisible()

  // Làn tín hiệu theo phút (P3.3): 3 làn + bảng số liệu tương đương
  const lanes = page.getByRole("region", {
    name: "Tín hiệu theo phút của thí sinh",
  })
  await expect(lanes.locator("svg.recharts-surface")).toHaveCount(3)
  await lanes.getByText("Bảng số liệu").click()
  await expect(lanes.getByRole("table")).toBeVisible()
  await expect(lanes.getByRole("cell", { name: "91%" }).first()).toBeVisible()
  await expectAccessible(page)
})
