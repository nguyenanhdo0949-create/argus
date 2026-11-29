"use client"

import { usePathname, useRouter } from "next/navigation"
import * as React from "react"

import { AppSidebar } from "@/components/shell/app-sidebar"
import { CommandPalette } from "@/components/shell/command-palette"
import { TopBar } from "@/components/shell/top-bar"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { Skeleton } from "@/components/ui/skeleton"
import { useAuth } from "@/lib/auth"

export default function ConsoleLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const { status, user } = useAuth()
  const router = useRouter()
  const pathname = usePathname()
  const restricted =
    !!user && (user.must_change_password || user.mfa_setup_required)
  const mustFix = restricted && pathname !== "/account"
  const [palette, setPalette] = React.useState(false)

  React.useEffect(() => {
    if (status === "anonymous")
      router.replace(`/login?next=${encodeURIComponent(pathname)}`)
  }, [status, pathname, router])

  // Máy chủ đã chặn mọi API khác (403) — đưa người dùng tới nơi khắc phục thay vì hiện trang lỗi
  React.useEffect(() => {
    if (mustFix) router.replace("/account")
  }, [mustFix, router])

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setPalette((v) => !v)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  if (status !== "authenticated" || mustFix) {
    return (
      <div
        className="flex min-h-svh"
        aria-busy="true"
        aria-label="Đang tải phiên làm việc"
      >
        <div className="hidden w-64 border-r bg-sidebar md:block" />
        <div className="flex flex-1 flex-col gap-4 p-6">
          <Skeleton className="h-8 w-64" />
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    )
  }

  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset className="min-w-0">
        <TopBar onOpenPalette={() => setPalette(true)} />
        <div className="flex min-w-0 flex-1 flex-col">{children}</div>
      </SidebarInset>
      <CommandPalette open={palette} onOpenChange={setPalette} />
    </SidebarProvider>
  )
}
