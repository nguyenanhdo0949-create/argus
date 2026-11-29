"use client"

import { useQuery } from "@tanstack/react-query"
import Link from "next/link"
import { usePathname } from "next/navigation"

import { Wordmark } from "@/components/brand/wordmark"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
} from "@/components/ui/sidebar"
import { api, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"

import { visibleNav } from "./nav"

export function AppSidebar() {
  const pathname = usePathname()
  const { can, user } = useAuth()
  const groups = visibleNav(can)
  const queue = useQuery({
    queryKey: ["queue", "count"],
    queryFn: () => unwrap(api.GET("/api/v1/incidents/queue")),
    enabled: can("alert.handle"),
    refetchInterval: 30_000,
  })

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader className="h-12 justify-center border-b px-3">
        <Link
          href="/"
          title="Về Trung tâm chỉ huy"
          className="group-data-[collapsible=icon]:hidden"
        >
          <Wordmark />
        </Link>
        <Link
          href="/"
          aria-label="ARGUS — về Trung tâm chỉ huy"
          className="hidden group-data-[collapsible=icon]:block"
        >
          <Wordmark compact />
        </Link>
      </SidebarHeader>
      <SidebarContent>
        {groups.map((g) => (
          <SidebarGroup key={g.label}>
            <SidebarGroupLabel>{g.label}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {g.items.map((item) => {
                  const active =
                    item.href === "/"
                      ? pathname === "/"
                      : pathname.startsWith(item.href)
                  const count =
                    item.badge === "queue" ? (queue.data?.length ?? 0) : 0
                  return (
                    <SidebarMenuItem key={item.href}>
                      <SidebarMenuButton
                        isActive={active}
                        tooltip={item.label}
                        render={<Link href={item.href} />}
                      >
                        <item.icon weight={active ? "fill" : "regular"} />
                        <span>{item.label}</span>
                      </SidebarMenuButton>
                      {count > 0 && (
                        <SidebarMenuBadge className="text-sev-high tabular-nums">
                          {count}
                        </SidebarMenuBadge>
                      )}
                    </SidebarMenuItem>
                  )
                })}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter className="border-t px-3 py-2 text-xs text-muted-foreground group-data-[collapsible=icon]:hidden">
        <span className="truncate">{user?.org_name}</span>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
