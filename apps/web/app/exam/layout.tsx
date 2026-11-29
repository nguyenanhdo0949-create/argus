import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "Bài thi",
  description: "Ứng dụng làm bài thi trên máy của thí sinh",
  robots: { index: false, follow: false },
}

export default function ExamLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return children
}
