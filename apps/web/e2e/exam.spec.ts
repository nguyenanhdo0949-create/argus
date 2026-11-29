/**
 * Trang thi trên máy (chế độ nhẹ): tiếng Anh cho thí sinh quốc tế (P3.2) — chọn ngôn ngữ, nhớ qua tải lại trang,
 * `lang` của trang đổi theo (trình đọc màn hình đọc đúng giọng), phiếu trả lời tự lưu.
 */
import { expect, test } from "@playwright/test"

import { apiHeaders, expectAccessible, USERS } from "./fixtures"

type Seat = { seat_assignment_id: string; status: string }

test("Trang thi: chọn English, nhớ qua tải lại, làm bài và tự lưu", async ({
  page,
  request,
}) => {
  // Đường dẫn vào bài cho một thí sinh đã điểm danh (giám thị cấp sau check-in)
  const headers = await apiHeaders(request, USERS.chief)
  const sessions = (await (
    await request.get("/api/v1/sessions", { headers })
  ).json()) as { id: string; exam_name: string; status: string }[]
  const sess = sessions.find((x) => x.status === "IN_PROGRESS")
  if (!sess) throw new Error("không có ca đang thi trong dữ liệu trình diễn")
  const plan = (await (
    await request.get(`/api/v1/sessions/${sess.id}/seat-plan`, { headers })
  ).json()) as { rooms: { seats: Seat[] }[] }
  const seat = plan.rooms
    .flatMap((r) => r.seats)
    .find((x) => x.status === "CHECKED_IN")
  if (!seat) throw new Error("không có thí sinh đã điểm danh")
  const issued = await request.post(
    `/api/v1/sessions/${sess.id}/candidate-token`,
    { headers, data: { seat_assignment_id: seat.seat_assignment_id } }
  )
  expect(issued.ok()).toBeTruthy()
  const { token } = (await issued.json()) as { token: string }

  await page.goto(`/exam#t=${token}`)
  await expect(
    page.getByRole("heading", { name: sess.exam_name, level: 1 })
  ).toBeVisible()
  await expect(page.locator("html")).toHaveAttribute("lang", "vi")
  await expect(
    page.getByRole("button", { name: "Bắt đầu làm bài" })
  ).toBeVisible()

  await page.getByRole("button", { name: "English" }).click()
  await expect(page.locator("html")).toHaveAttribute("lang", "en")
  await expect(
    page.getByRole("button", { name: "Start the exam" })
  ).toBeVisible()
  await expect(
    page.getByRole("heading", { name: "During the exam, the system records" })
  ).toBeVisible()
  await expectAccessible(page)

  // Nhớ trên máy thi: tải lại trang vẫn tiếng Anh (token giữ trong sessionStorage, đã xóa khỏi thanh địa chỉ)
  await page.reload()
  await expect(
    page.getByRole("button", { name: "Start the exam" })
  ).toBeVisible()
  expect(page.url()).not.toContain(token)

  await page.getByRole("button", { name: "Start the exam" }).click()
  await expect(
    page.getByRole("heading", { name: "Answer sheet", level: 1 })
  ).toBeVisible()
  await page
    .getByRole("radiogroup", { name: "Question 1", exact: true })
    .getByRole("radio", { name: "B" })
    .click()
  await expect(page.getByText(/^Saved at /)).toBeVisible()
  await expect(page.getByText(/^1\/40 answered$/)).toBeVisible()
  await expect(page.getByRole("timer", { name: "Time left" })).toBeVisible()
})
