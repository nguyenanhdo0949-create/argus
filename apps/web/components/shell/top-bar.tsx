"use client"

import {
  MagnifyingGlassIcon,
  MoonIcon,
  SignOutIcon,
  SunIcon,
  UserCircleIcon,
} from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useTheme } from "next-themes"
import * as React from "react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Kbd } from "@/components/ui/kbd"
import { Separator } from "@/components/ui/separator"
import { SidebarTrigger } from "@/components/ui/sidebar"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { api, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { ROLE } from "@/lib/domain"
import { fmtClock } from "@/lib/format"
import { useRealtime } from "@/lib/realtime"
import { cn } from "@/lib/utils"

import { titleFor } from "./nav"

export function TopBar({ onOpenPalette }: { onOpenPalette: () => void }) {
  const pathname = usePathname()
  return (
    <header className="sticky top-0 z-20 flex h-12 shrink-0 items-center gap-2 border-b bg-background/90 px-3 backdrop-blur supports-[backdrop-filter]:bg-background/75">
      <SidebarTrigger aria-label="Thu gọn hoặc mở thanh điều hướng" />
      <Separator orientation="vertical" className="mr-1 h-5" />
      <h1 className="truncate text-sm font-semibold">{titleFor(pathname)}</h1>
      <div className="ml-auto flex items-center gap-1.5">
        <MissionClock />
        <LinkStatus />
        <Button
          variant="outline"
          size="sm"
          onClick={onOpenPalette}
          className="hidden gap-2 text-muted-foreground md:inline-flex"
        >
          <MagnifyingGlassIcon data-icon="inline-start" />
          Tìm và chuyển nhanh
          <Kbd>Ctrl K</Kbd>
        </Button>
        <Button
          variant="ghost"
          size="icon-sm"
          onClick={onOpenPalette}
          className="md:hidden"
          aria-label="Tìm và chuyển nhanh"
        >
          <MagnifyingGlassIcon />
        </Button>
        <ThemeToggle />
        <UserMenu />
      </div>
    </header>
  )
}

/** Đồng hồ ca thi: thời gian còn lại của ca đang thi kết thúc sớm nhất. */
function MissionClock() {
  const { can } = useAuth()
  const { data } = useQuery({
    queryKey: ["sessions", "IN_PROGRESS"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions", {
          params: { query: { status: "IN_PROGRESS" } },
        })
      ),
    enabled: can("exam.read"),
    refetchInterval: 60_000,
  })
  const [now, setNow] = React.useState(() => Date.now())
  React.useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [])
  if (!data?.length) return null
  const next = [...data].sort(
    (a, b) => +new Date(a.ends_at) - +new Date(b.ends_at)
  )[0]
  const left = (new Date(next.ends_at).getTime() - now) / 1000
  const warn = left < 15 * 60
  const shown =
    data.length > 1
      ? `${data.length} ca đang thi`
      : `${next.exam_code ?? ""} ${next.code}`.trim()
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Link
            href={`/sessions/${next.id}`}
            className="hidden items-center gap-2 border px-2 py-1 text-xs hover:bg-accent sm:flex"
            aria-label={`${shown} ${left < 0 ? `+${fmtClock(-left)}, đã quá giờ` : `${fmtClock(left)}, thời gian còn lại của ca`}`}
          />
        }
      >
        <span className="size-1.5 animate-pulse bg-ok" aria-hidden />
        <span className="text-muted-foreground">{shown}</span>{" "}
        <span
          className={cn(
            "font-mono tabular-nums",
            warn ? "text-sev-medium" : "text-foreground"
          )}
        >
          {left < 0 ? `+${fmtClock(-left)}` : fmtClock(left)}
        </span>
      </TooltipTrigger>
      <TooltipContent>
        Thời gian còn lại của ca kết thúc sớm nhất
      </TooltipContent>
    </Tooltip>
  )
}

function LinkStatus() {
  const { state } = useRealtime()
  const label =
    state === "live"
      ? "Realtime đã kết nối"
      : state === "connecting"
        ? "Đang kết nối realtime"
        : "Mất kết nối realtime"
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <span
            role="status"
            aria-label={label}
            className="flex size-8 items-center justify-center"
          />
        }
      >
        <span
          className={cn(
            "size-2",
            state === "live" && "bg-ok",
            state === "connecting" && "animate-pulse bg-sev-medium",
            state === "offline" && "bg-sev-critical"
          )}
        />
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const dark = resolvedTheme !== "light"
  return (
    <Button
      variant="ghost"
      size="icon-sm"
      onClick={() => setTheme(dark ? "light" : "dark")}
      aria-label={dark ? "Chuyển giao diện sáng" : "Chuyển giao diện tối"}
    >
      {dark ? <SunIcon /> : <MoonIcon />}
    </Button>
  )
}

function UserMenu() {
  const { user, logout } = useAuth()
  const router = useRouter()
  if (!user) return null
  const roles = [...new Set(user.grants.map((g) => ROLE[g.role] ?? g.role))]
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            variant="ghost"
            size="sm"
            className="gap-2"
            aria-label={`Tài khoản: ${user.full_name}`}
          />
        }
      >
        <UserCircleIcon data-icon="inline-start" />
        <span className="hidden max-w-32 truncate lg:inline">
          {user.full_name}
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex flex-col gap-0.5">
            <span className="text-sm text-foreground">{user.full_name}</span>
            <span className="text-xs font-normal text-muted-foreground">
              {roles.join(", ")}
            </span>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem onClick={() => router.push("/account")}>
            <UserCircleIcon />
            Tài khoản và bảo mật
          </DropdownMenuItem>
          <DropdownMenuItem
            onClick={async () => {
              await logout()
              router.replace("/login")
            }}
          >
            <SignOutIcon />
            Đăng xuất
          </DropdownMenuItem>
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
