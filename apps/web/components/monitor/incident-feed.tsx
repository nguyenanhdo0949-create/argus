"use client"

import Link from "next/link"
import * as React from "react"

import { Badge } from "@/components/ui/badge"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { ScrollArea } from "@/components/ui/scroll-area"
import {
  BEHAVIOR,
  INCIDENT_STATUS,
  SEVERITY,
  behaviorCode,
  severityOf,
} from "@/lib/domain"
import { fmtPct, fmtRelative, fmtTime } from "@/lib/format"
import type { Incident } from "@/lib/queries"
import { cn } from "@/lib/utils"

const BAR: Record<string, string> = {
  LOW: "bg-sev-low",
  MEDIUM: "bg-sev-medium",
  HIGH: "bg-sev-high",
  CRITICAL: "bg-sev-critical",
}

/** Dòng sự kiện vụ việc: mới nhất ở trên; mục mới chèn vào có hiệu ứng ngắn (một lần). */
export function IncidentFeed({
  items,
  fresh,
  className,
}: {
  items: Incident[]
  fresh?: Set<string>
  className?: string
}) {
  const [now, setNow] = React.useState(() => Date.now())
  React.useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15_000)
    return () => clearInterval(t)
  }, [])

  if (!items.length) {
    return (
      <Empty className={cn("border-0", className)}>
        <EmptyHeader>
          <EmptyTitle>Chưa có vụ việc nào đang mở</EmptyTitle>
          <EmptyDescription>
            Cảnh báo mới từ các phòng thi sẽ xuất hiện ở đây ngay khi Edge gửi
            về.
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }
  return (
    <ScrollArea className={cn("min-h-0", className)}>
      <ol
        className="flex flex-col"
        aria-live="polite"
        aria-relevant="additions"
      >
        {items.map((i) => {
          const sev = severityOf(i.severity)
          return (
            <li
              key={i.id}
              className={cn(
                "border-b last:border-b-0",
                fresh?.has(i.id) && "animate-feed-in"
              )}
            >
              <Link
                href={`/incidents/${i.id}`}
                className="grid grid-cols-[3px_1fr] gap-3 px-3 py-2.5 hover:bg-accent focus-visible:bg-accent focus-visible:outline-none"
              >
                <span className={cn("h-full", BAR[sev])} aria-hidden />
                <span className="flex min-w-0 flex-col gap-1">
                  <span className="flex items-baseline gap-2">
                    <span className="truncate text-sm font-medium">
                      {i.behaviors.map((b) => BEHAVIOR[b] ?? b).join(", ")}
                    </span>
                    <span
                      className="ml-auto shrink-0 font-mono text-xs text-muted-foreground tabular-nums"
                      title={fmtTime(i.last_event_at)}
                    >
                      {fmtRelative(i.last_event_at, now)}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    <Badge variant={sev.toLowerCase() as "low"}>
                      {SEVERITY[sev].label}
                    </Badge>
                    <span className="text-foreground">{i.room_code}</span>
                    <span>
                      {i.seat_label ? `ghế ${i.seat_label}` : "toàn phòng"}
                    </span>
                    {i.candidate_code && (
                      <span className="font-mono">{i.candidate_code}</span>
                    )}
                    <span
                      className="ml-auto tabular-nums"
                      title="Xác suất gian lận hợp nhất"
                    >
                      P {fmtPct(i.p_cheat)}
                    </span>
                  </span>
                  <span className="flex items-center gap-3 text-xs text-muted-foreground">
                    <span className="font-mono">
                      {i.behaviors.map(behaviorCode).join(" ")}
                    </span>
                    <span>{INCIDENT_STATUS[i.status]?.label ?? i.status}</span>
                    <span className="tabular-nums">
                      {i.event_count} sự kiện
                    </span>
                  </span>
                </span>
              </Link>
            </li>
          )
        })}
      </ol>
    </ScrollArea>
  )
}
