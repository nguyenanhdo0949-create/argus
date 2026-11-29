"use client"

import { useQuery } from "@tanstack/react-query"
import * as React from "react"

import { IncidentWorkspace } from "@/components/incident/incident-workspace"
import { Badge } from "@/components/ui/badge"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { Kbd } from "@/components/ui/kbd"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Skeleton } from "@/components/ui/skeleton"
import { useNow } from "@/hooks/use-now"
import { api, unwrap } from "@/lib/api/client"
import { BEHAVIOR, INCIDENT_STATUS, SEVERITY, severityOf } from "@/lib/domain"
import { fmtPct, fmtRelative } from "@/lib/format"
import { cn } from "@/lib/utils"

/**
 * Hàng đợi xử lý: sắp theo ưu tiên = trọng số mức độ × P × e^(−tuổi/τ) + thưởng chờ (Core tính).
 * Bàn phím: J/K chuyển vụ việc, A tiếp nhận, E chuyển cấp, C xác nhận, D bỏ qua — tự sang vụ kế tiếp.
 */
export default function TriagePage() {
  const now = useNow(15_000)
  const q = useQuery({
    queryKey: ["queue"],
    queryFn: () => unwrap(api.GET("/api/v1/incidents/queue")),
    refetchInterval: 20_000,
  })
  const items = React.useMemo(() => q.data ?? [], [q.data])
  const [selected, setSelected] = React.useState<string | null>(null)
  const current =
    selected && items.some((i) => i.id === selected)
      ? selected
      : (items[0]?.id ?? null)
  const listRef = React.useRef<HTMLOListElement>(null)

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      if (
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        (t && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) ||
        document.querySelector("[role=dialog]")
      )
        return
      const k = e.key.toLowerCase()
      if (k !== "j" && k !== "k") return
      e.preventDefault()
      const idx = items.findIndex((i) => i.id === current)
      const next =
        items[
          Math.min(items.length - 1, Math.max(0, idx + (k === "j" ? 1 : -1)))
        ]
      if (next) {
        setSelected(next.id)
        listRef.current
          ?.querySelector(`[data-id="${next.id}"]`)
          ?.scrollIntoView({ block: "nearest" })
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [items, current])

  const advance = React.useCallback(() => {
    const idx = items.findIndex((i) => i.id === current)
    const next = items[idx + 1] ?? items[idx - 1]
    setSelected(next?.id ?? null)
  }, [items, current])

  return (
    <div className="grid min-h-0 flex-1 lg:grid-cols-[360px_minmax(0,1fr)]">
      <aside
        className="flex min-h-0 flex-col border-r lg:h-[calc(100svh-3rem)]"
        aria-label="Hàng đợi vụ việc"
      >
        <div className="flex items-center gap-2 border-b px-3 py-2.5">
          <h2 className="text-sm font-semibold">Chờ xử lý</h2>
          <span className="text-sm text-muted-foreground tabular-nums">
            {items.length}
          </span>
          <span className="ml-auto flex items-center gap-1 text-xs text-muted-foreground">
            <Kbd>J</Kbd>
            <Kbd>K</Kbd> để chuyển
          </span>
        </div>
        {q.isLoading ? (
          <div className="flex flex-col gap-2 p-3">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-16" />
            ))}
          </div>
        ) : items.length === 0 ? (
          <Empty className="border-0">
            <EmptyHeader>
              <EmptyTitle>Hàng đợi trống</EmptyTitle>
              <EmptyDescription>
                Mọi vụ việc trong phạm vi phụ trách của bạn đã được xử lý.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <ScrollArea className="min-h-0 flex-1">
            <ol ref={listRef} className="flex flex-col">
              {items.map((i, idx) => {
                const sev = severityOf(i.severity)
                const active = i.id === current
                return (
                  <li key={i.id} data-id={i.id}>
                    <button
                      type="button"
                      onClick={() => setSelected(i.id)}
                      aria-current={active ? "true" : undefined}
                      className={cn(
                        "grid w-full grid-cols-[20px_1fr] gap-2 border-b px-3 py-2.5 text-left hover:bg-accent focus-visible:bg-accent focus-visible:outline-none",
                        active &&
                          "bg-accent shadow-[inset_3px_0_0_var(--primary)]"
                      )}
                    >
                      <span className="pt-0.5 font-mono text-xs text-muted-foreground tabular-nums">
                        {idx + 1}
                      </span>
                      <span className="flex min-w-0 flex-col gap-1">
                        <span className="truncate text-sm font-medium">
                          {i.behaviors.map((b) => BEHAVIOR[b] ?? b).join(", ")}
                        </span>
                        <span className="flex items-center gap-2 text-xs text-muted-foreground">
                          <Badge variant={sev.toLowerCase() as "low"}>
                            {SEVERITY[sev].label}
                          </Badge>
                          <span className="text-foreground">{i.room_code}</span>
                          <span>{i.seat_label ?? "toàn phòng"}</span>
                          <span className="ml-auto tabular-nums">
                            {fmtRelative(i.opened_at, now)}
                          </span>
                        </span>
                        <span className="flex gap-3 text-xs text-muted-foreground">
                          <span>{INCIDENT_STATUS[i.status]?.label}</span>
                          <span className="tabular-nums">
                            P {fmtPct(i.p_cheat)}
                          </span>
                          <span className="tabular-nums" title="Điểm ưu tiên">
                            ưu tiên {i.priority.toFixed(2)}
                          </span>
                        </span>
                      </span>
                    </button>
                  </li>
                )
              })}
            </ol>
          </ScrollArea>
        )}
      </aside>
      <section
        className="min-w-0 overflow-auto lg:h-[calc(100svh-3rem)]"
        aria-label="Vụ việc đang xem"
      >
        {current ? (
          <IncidentWorkspace
            key={current}
            id={current}
            onActed={(inc) =>
              !["OPEN", "ACKNOWLEDGED"].includes(inc.status) && advance()
            }
          />
        ) : (
          !q.isLoading && (
            <Empty className="m-6 border">
              <EmptyHeader>
                <EmptyTitle>Không có vụ việc cần xử lý</EmptyTitle>
                <EmptyDescription>
                  Khi Edge gửi cảnh báo mới, vụ việc sẽ xuất hiện ở đây kèm âm
                  báo trên thiết bị giám thị.
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          )
        )}
      </section>
    </div>
  )
}
