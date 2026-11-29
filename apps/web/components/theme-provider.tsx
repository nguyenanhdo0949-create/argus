"use client"

import { ThemeProvider as NextThemesProvider } from "next-themes"
import * as React from "react"

/**
 * Mặc định tối ("mực đêm") — phòng điều hành thường thiếu sáng, giảm chói khi trực nhiều giờ.
 * Không gán phím tắt một ký tự cho đổi giao diện: phím đơn dành cho thao tác xử lý vụ việc.
 */
export function ThemeProvider({
  children,
  ...props
}: React.ComponentProps<typeof NextThemesProvider>) {
  return (
    <NextThemesProvider
      attribute="class"
      defaultTheme="dark"
      enableSystem
      disableTransitionOnChange
      {...props}
    >
      {children}
    </NextThemesProvider>
  )
}
