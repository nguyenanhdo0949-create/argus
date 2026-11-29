"use client"

/**
 * Sơ đồ phòng thi dạng "thiết bị đo" — yếu tố nhận diện của ARGUS.
 * Vẽ theo TỌA ĐỘ THẬT (mét) của ghế ⇒ lối đi, khoảng cách hiện đúng như phòng; bảng ở phía trên.
 * Mỗi ghế là một nút bấm có nhãn đọc được bằng trình đọc màn hình (không truyền đạt bằng màu đơn thuần:
 * ghế có vụ việc còn có viền dày + ký hiệu mức độ).
 */
import * as React from "react"

import { BEHAVIOR, SEVERITY, severityOf, type Severity } from "@/lib/domain"
import type { Incident, PlanSeat } from "@/lib/queries"
import { cn } from "@/lib/utils"

const SEAT = 0.62 // cạnh ô ghế (m)
const PAD = 0.5

export type SeatState = {
  seat: PlanSeat
  incidents: Incident[]
  severity: Severity | null
  p: number
}

export function seatStates(
  seats: PlanSeat[],
  incidents: Incident[]
): SeatState[] {
  const bySeat = new Map<string, Incident[]>()
  for (const i of incidents)
    if (i.seat_id) bySeat.set(i.seat_id, [...(bySeat.get(i.seat_id) ?? []), i])
  return seats.map((seat) => {
    const list = bySeat.get(seat.seat_id) ?? []
    const top = list.reduce<Incident | null>(
      (a, b) =>
        !a ||
        SEVERITY[severityOf(b.severity)].rank >
          SEVERITY[severityOf(a.severity)].rank
          ? b
          : a,
      null
    )
    return {
      seat,
      incidents: list,
      severity: top ? severityOf(top.severity) : null,
      p: list.reduce((m, i) => Math.max(m, i.p_cheat), 0),
    }
  })
}

const FILL: Record<Severity, string> = {
  LOW: "fill-sev-low/35 stroke-sev-low",
  MEDIUM: "fill-sev-medium/40 stroke-sev-medium",
  HIGH: "fill-sev-high/55 stroke-sev-high",
  CRITICAL: "fill-sev-critical/80 stroke-sev-critical",
}

export function SeatMap({
  states,
  selected,
  onSelect,
  flash,
  compact = false,
  className,
  label,
}: {
  states: SeatState[]
  selected?: string | null
  onSelect?: (s: SeatState) => void
  flash?: Set<string>
  compact?: boolean
  className?: string
  label: string
}) {
  if (!states.length) return null
  const xs = states.map((s) => s.seat.x_m)
  const ys = states.map((s) => s.seat.y_m)
  const minX = Math.min(...xs) - SEAT / 2 - PAD
  const maxX = Math.max(...xs) + SEAT / 2 + PAD
  const minY = Math.min(0, Math.min(...ys) - 1.2)
  const maxY = Math.max(...ys) + SEAT / 2 + PAD
  const w = maxX - minX
  const h = maxY - minY

  return (
    <svg
      viewBox={`${minX} ${minY} ${w} ${h}`}
      className={cn("mx-auto block w-full", className)}
      style={{ maxWidth: `${Math.round(w * 64)}px` }}
      role="group"
      aria-label={label}
    >
      {/* Bảng / bục giám thị */}
      <rect
        x={minX + w * 0.25}
        y={minY + 0.25}
        width={w * 0.5}
        height={0.12}
        className="fill-muted-foreground/40"
      />
      {!compact && (
        <text
          x={minX + w / 2}
          y={minY + 0.75}
          textAnchor="middle"
          className="fill-muted-foreground text-[0.2px]"
        >
          Bảng
        </text>
      )}
      {states.map((st) => {
        const { seat, severity } = st
        const x = seat.x_m - SEAT / 2
        const y = seat.y_m - SEAT / 2
        const isSel = selected === seat.seat_id
        const absent = seat.status === "ABSENT"
        const pending = seat.status === "ASSIGNED"
        const name = `Ghế ${seat.label}, ${seat.candidate_name} (${seat.candidate_code})`
        const desc = st.incidents.length
          ? `${st.incidents.length} vụ việc: ${st.incidents.map((i) => i.behaviors.map((b) => BEHAVIOR[b] ?? b).join(", ")).join("; ")}, mức ${SEVERITY[severity!].label}`
          : absent
            ? "vắng thi"
            : pending
              ? "chưa điểm danh"
              : "bình thường"
        return (
          <g
            key={seat.seat_id}
            role={onSelect ? "button" : "img"}
            tabIndex={onSelect ? 0 : -1}
            aria-label={`${name}: ${desc}`}
            aria-pressed={onSelect ? isSel : undefined}
            onClick={() => onSelect?.(st)}
            onKeyDown={(e) => {
              if (onSelect && (e.key === "Enter" || e.key === " ")) {
                e.preventDefault()
                onSelect(st)
              }
            }}
            className={cn(
              "outline-none",
              onSelect && "cursor-pointer [&:focus-visible>rect]:stroke-ring"
            )}
          >
            <title>{`${name} — ${desc}`}</title>
            <rect
              x={x}
              y={y}
              width={SEAT}
              height={SEAT}
              strokeWidth={severity ? 0.07 : 0.035}
              strokeDasharray={pending ? "0.08 0.06" : undefined}
              className={cn(
                "transition-[fill] duration-300",
                severity
                  ? FILL[severity]
                  : absent
                    ? "fill-transparent stroke-muted-foreground/30"
                    : pending
                      ? "fill-transparent stroke-muted-foreground/60"
                      : "fill-muted-foreground/25 stroke-muted-foreground/40",
                isSel && "stroke-primary",
                flash?.has(seat.seat_id) && "animate-seat-alert"
              )}
              style={isSel ? { strokeWidth: 0.09 } : undefined}
            />
            {severity === "CRITICAL" && (
              <circle
                cx={x + SEAT - 0.1}
                cy={y + 0.1}
                r={0.07}
                className="fill-background"
              />
            )}
            {!compact && (
              <text
                x={seat.x_m}
                y={seat.y_m + 0.09}
                textAnchor="middle"
                className={cn(
                  "pointer-events-none font-mono text-[0.22px] select-none",
                  severity === "CRITICAL"
                    ? "fill-background"
                    : "fill-foreground/80"
                )}
              >
                {seat.label}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

export function SeatLegend({ className }: { className?: string }) {
  const items: [string, string][] = [
    ["Có mặt", "bg-muted-foreground/25 border-muted-foreground/40"],
    ["Chưa điểm danh", "border-dashed border-muted-foreground/60"],
    ["Mức thấp", "bg-sev-low/35 border-sev-low"],
    ["Trung bình", "bg-sev-medium/40 border-sev-medium"],
    ["Cao", "bg-sev-high/55 border-sev-high"],
    ["Nghiêm trọng", "bg-sev-critical/80 border-sev-critical"],
  ]
  return (
    <ul
      className={cn(
        "flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground",
        className
      )}
      aria-label="Chú giải sơ đồ ghế"
    >
      {items.map(([label, cls]) => (
        <li key={label} className="flex items-center gap-1.5">
          <span className={cn("size-3 border", cls)} aria-hidden />
          {label}
        </li>
      ))}
    </ul>
  )
}
