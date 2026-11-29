import { statSync } from "node:fs"

import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Lập kế hoạch: ca thi, thử phân công giám thị tối ưu, sơ đồ phòng PDF", async ({
  page,
}) => {
  await login(page, USERS.coordinator)
  await page
    .getByRole("link", { name: /CA1 .*thời gian còn lại/ })
    .first()
    .click()
  await expect(
    page.getByRole("heading", { name: /^Ca CA1 — Lập trình Python/, level: 2 })
  ).toBeVisible()
  await expect(page.getByText("60 thí sinh")).toBeVisible()

  // Sơ đồ phòng: hai phòng, ghế đọc được tên + SBD; bản in PDF
  const tabs = page.getByRole("tablist")
  await expect(
    tabs.getByRole("tab", { name: "Phòng và chỗ ngồi" })
  ).toHaveAttribute("aria-selected", "true")
  await expect(
    page.getByRole("group", { name: "Sơ đồ chỗ ngồi phòng A101" })
  ).toBeVisible()
  await expect(
    page.getByRole("group", { name: "Sơ đồ chỗ ngồi phòng A102" })
  ).toBeVisible()
  await expectAccessible(page)
  const [pdf] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Tải sơ đồ phòng (PDF)" }).click(),
  ])
  expect(pdf.suggestedFilename()).toMatch(/\.pdf$/)
  expect(statSync(await pdf.path()).size).toBeGreaterThan(2000)

  // Phân công giám thị: chỉ thử (không áp dụng) — CP-SAT trả lời giải hợp lệ kèm chênh lệch tải
  await tabs.getByRole("tab", { name: "Giám thị" }).click()
  await page.getByRole("button", { name: "Thử phương án" }).click()
  await expect(page.getByText(/Kết quả: (OPTIMAL|FEASIBLE)/)).toBeVisible({
    timeout: 45_000,
  })
  await expect(page.getByText(/chênh lệch tải \d+/)).toBeVisible()
})
