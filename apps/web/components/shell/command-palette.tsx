"use client"

import {
  MoonIcon,
  PaletteIcon,
  SignOutIcon,
  SirenIcon,
} from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { useRouter } from "next/navigation"
import { useTheme } from "next-themes"
import * as React from "react"

import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command"
import { api, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { SESSION_STATUS } from "@/lib/domain"

import { visibleNav } from "./nav"

export function CommandPalette({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
}) {
  const router = useRouter()
  const { can, logout } = useAuth()
  const { resolvedTheme, setTheme } = useTheme()
  const sessions = useQuery({
    queryKey: ["sessions", "palette"],
    queryFn: () => unwrap(api.GET("/api/v1/sessions")),
    enabled: open && can("exam.read"),
  })
  const incidents = useQuery({
    queryKey: ["incidents", "palette"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/incidents", {
          params: { query: { active_only: true, limit: 30 } },
        })
      ),
    enabled: open && can("incident.read"),
  })

  const go = (href: string) => {
    onOpenChange(false)
    router.push(href)
  }

  return (
    <CommandDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Tìm và chuyển nhanh"
      description="Tìm trang, ca thi, vụ việc hoặc thao tác"
    >
      <CommandInput placeholder="Gõ tên trang, mã ca thi, số ghế…" />
      <CommandList>
        <CommandEmpty>Không có kết quả phù hợp.</CommandEmpty>
        {visibleNav(can).map((g) => (
          <CommandGroup key={g.label} heading={g.label}>
            {g.items.map((i) => (
              <CommandItem
                key={i.href}
                value={`${g.label} ${i.label}`}
                onSelect={() => go(i.href)}
              >
                <i.icon />
                {i.label}
              </CommandItem>
            ))}
          </CommandGroup>
        ))}
        {!!incidents.data?.length && (
          <CommandGroup heading="Vụ việc đang mở">
            {incidents.data.slice(0, 12).map((x) => (
              <CommandItem
                key={x.id}
                value={`vụ việc ${x.room_code} ${x.seat_label ?? ""} ${x.candidate_code ?? ""} ${x.behaviors_vi.join(" ")}`}
                onSelect={() => go(`/incidents/${x.id}`)}
              >
                <SirenIcon />
                <span className="truncate">
                  {x.room_code} {x.seat_label ?? "phòng"} —{" "}
                  {x.behaviors_vi.join(", ")}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {!!sessions.data?.length && (
          <CommandGroup heading="Ca thi">
            {sessions.data.slice(0, 15).map((s) => (
              <CommandItem
                key={s.id}
                value={`ca thi ${s.exam_code} ${s.code} ${s.exam_name}`}
                onSelect={() => go(`/sessions/${s.id}`)}
              >
                <span className="truncate">
                  {s.exam_code} {s.code} — {s.exam_name}
                </span>
                <span className="ml-auto text-xs text-muted-foreground">
                  {SESSION_STATUS[s.status]?.label ?? s.status}
                </span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        <CommandSeparator />
        <CommandGroup heading="Thao tác">
          <CommandItem
            value="đổi giao diện sáng tối"
            onSelect={() =>
              setTheme(resolvedTheme === "light" ? "dark" : "light")
            }
          >
            <MoonIcon />
            Đổi giao diện sáng/tối
          </CommandItem>
          <CommandItem
            value="thư viện giao diện thành phần token design system"
            onSelect={() => go("/design")}
          >
            <PaletteIcon />
            Thư viện giao diện
          </CommandItem>
          <CommandItem
            value="đăng xuất"
            onSelect={async () => {
              onOpenChange(false)
              await logout()
              router.replace("/login")
            }}
          >
            <SignOutIcon />
            Đăng xuất
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
