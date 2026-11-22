"use client"

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { usePathname } from "next/navigation"
import * as React from "react"

import { ThemeProvider } from "@/components/theme-provider"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { ApiError } from "@/lib/api/client"
import { AuthProvider } from "@/lib/auth"
import { RealtimeProvider } from "@/lib/realtime"

export function Providers({ children }: { children: React.ReactNode }) {
  const [qc] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            refetchOnWindowFocus: true,
            retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2,
          },
        },
      })
  )
  // Ứng dụng thi của thí sinh: tách hẳn khỏi phiên nhân viên (không làm mới token Console, không mở
  // kênh realtime) — máy thi dùng chung trình duyệt với giám thị cũng không lộ phiên đăng nhập.
  const path = usePathname() ?? ""
  const candidateApp = path === "/exam" || path.startsWith("/exam/") // KHÔNG khớp "/exams" của Console
  if (candidateApp) {
    return (
      <ThemeProvider>
        <QueryClientProvider client={qc}>
          <TooltipProvider delay={250}>{children}</TooltipProvider>
          <Toaster position="bottom-right" richColors closeButton />
        </QueryClientProvider>
      </ThemeProvider>
    )
  }
  return (
    <ThemeProvider>
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <RealtimeProvider>
            <TooltipProvider delay={250}>{children}</TooltipProvider>
            <Toaster position="bottom-right" richColors closeButton />
          </RealtimeProvider>
        </AuthProvider>
      </QueryClientProvider>
    </ThemeProvider>
  )
}
