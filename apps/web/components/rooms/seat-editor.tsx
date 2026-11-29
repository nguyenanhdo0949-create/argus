"use client"

/**
 * Chỉnh sơ đồ ghế bằng kéo-thả (P3.5): chuột, cảm ứng (Pointer Events) hoặc bàn phím
 * (Tab chọn ghế, mũi tên dời 0,1 m, giữ Shift dời 0,5 m).
 * Ràng buộc giống Core (`PUT /rooms/{id}/seat-positions`): ghế nằm trong phòng, tâm-tâm ≥ 0,5 m —
 * vi phạm được tô đỏ và chặn lưu ngay trên máy, trước khi gửi.
 */
import {
  ArrowCounterClockwiseIcon,
  FloppyDiskIcon,
} from "@phosphor-icons/react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api/client"
import { cn } from "@/lib/utils"

type Seat = Schemas["SeatOut"]
type Pos = { x: number; y: number }

/** Khoảng cách tâm-tâm tối thiểu — trùng `MIN_SEAT_GAP_M` của Core */
export const MIN_GAP_M = 0.5
const SNAP_M = 0.05
const SIZE_M = 0.44 // nhỏ hơn khoảng cách tối thiểu ⇒ hai ghế hợp lệ không bao giờ đè hình lên nhau
const EPS = 1e-6

const snap = (v: number) => Math.round(v / SNAP_M) * SNAP_M
const clamp = (v: number, lo: number, hi: number) =>
  Math.min(hi, Math.max(lo, v))
const metres = (v: number) =>
  v.toLocaleString("vi-VN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })

/** Cặp ghế gần nhau hơn `gap` (quét theo trục x đã sắp, giống Core). */
export function seatClashes(
  points: { id: string; label: string; x: number; y: number }[],
  gap = MIN_GAP_M
): { pairs: [string, string][]; ids: Set<string> } {
  const pairs: [string, string][] = []
  const ids = new Set<string>()
  const pts = [...points].sort((a, b) => a.x - b.x)
  for (let i = 0; i < pts.length; i++) {
    for (let j = i + 1; j < pts.length; j++) {
      if (pts[j].x - pts[i].x >= gap) break
      if (Math.hypot(pts[j].x - pts[i].x, pts[j].y - pts[i].y) < gap - EPS) {
        pairs.push(
          [pts[i].label, pts[j].label].sort((a, b) =>
            a.localeCompare(b, "vi", { numeric: true })
          ) as [string, string]
        )
        ids.add(pts[i].id)
        ids.add(pts[j].id)
      }
    }
  }
  return { pairs, ids }
}

export function SeatEditor({
  roomId,
  width,
  depth,
  seats,
}: {
  roomId: string
  width: number
  depth: number
  seats: Seat[]
}) {
  const qc = useQueryClient()
  const [pos, setPos] = React.useState<Map<string, Pos>>(
    () => new Map(seats.map((s) => [s.id, { x: s.x_m, y: s.y_m }]))
  )
  const [selected, setSelected] = React.useState<string | null>(null)
  const svgRef = React.useRef<SVGSVGElement>(null)
  const drag = React.useRef<{ id: string; dx: number; dy: number } | null>(null)

  const at = (id: string): Pos => pos.get(id) ?? { x: 0, y: 0 }
  const changed = seats.filter((s) => {
    const p = at(s.id)
    return Math.abs(p.x - s.x_m) > EPS || Math.abs(p.y - s.y_m) > EPS
  })
  const changedIds = new Set(changed.map((s) => s.id))
  const clash = seatClashes(
    seats.map((s) => ({ id: s.id, label: s.label, ...at(s.id) }))
  )

  const place = (id: string, x: number, y: number) =>
    setPos((prev) => {
      const next = new Map(prev)
      next.set(id, {
        x: +clamp(snap(x), 0, width).toFixed(3),
        y: +clamp(snap(y), 0, depth).toFixed(3),
      })
      return next
    })

  const toRoom = (e: { clientX: number; clientY: number }): Pos | null => {
    const svg = svgRef.current
    const ctm = svg?.getScreenCTM()
    if (!svg || !ctm) return null
    const pt = svg.createSVGPoint()
    pt.x = e.clientX
    pt.y = e.clientY
    const p = pt.matrixTransform(ctm.inverse())
    return { x: p.x, y: p.y }
  }

  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/rooms/{room_id}/seat-positions", {
          params: { path: { room_id: roomId } },
          body: {
            seats: changed.map((s) => ({
              id: s.id,
              x_m: at(s.id).x,
              y_m: at(s.id).y,
            })),
          },
        })
      ),
    onSuccess: () => {
      toast.success(`Đã lưu vị trí ${changed.length} ghế.`)
      void qc.invalidateQueries({ queryKey: ["room-seats", roomId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const reset = () =>
    setPos(new Map(seats.map((s) => [s.id, { x: s.x_m, y: s.y_m }])))

  const endDrag = (e: React.PointerEvent<SVGSVGElement>) => {
    if (!drag.current) return
    drag.current = null
    if (e.currentTarget.hasPointerCapture(e.pointerId))
      e.currentTarget.releasePointerCapture(e.pointerId)
  }

  const pad = 0.4
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">
        Kéo ghế bằng chuột hoặc ngón tay; hoặc bấm Tab để chọn ghế rồi dùng phím
        mũi tên (mỗi bước 0,1 m, giữ Shift: 0,5 m). Hai ghế phải cách nhau tối
        thiểu {metres(MIN_GAP_M)} m.
      </p>
      <div className="bg-instrument p-3">
        <svg
          ref={svgRef}
          viewBox={`${-pad} ${-pad} ${width + 2 * pad} ${depth + 2 * pad}`}
          className="mx-auto block w-full touch-none select-none"
          style={{ maxWidth: `${Math.round((width + 2 * pad) * 64)}px` }}
          role="group"
          aria-label={`Sơ đồ chỉnh tay phòng ${metres(width)} × ${metres(depth)} m, ${seats.length} ghế`}
          onPointerMove={(e) => {
            const d = drag.current
            const p = d && toRoom(e)
            if (d && p) place(d.id, p.x - d.dx, p.y - d.dy)
          }}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
        >
          <rect
            x={0}
            y={0}
            width={width}
            height={depth}
            className="fill-transparent stroke-border"
            strokeWidth={0.05}
          />
          <rect
            x={width * 0.25}
            y={0.08}
            width={width * 0.5}
            height={0.12}
            className="fill-muted-foreground/40"
          />
          <text
            x={width / 2}
            y={0.55}
            textAnchor="middle"
            className="fill-muted-foreground text-[0.24px]"
          >
            Bảng
          </text>
          {seats.map((s) => {
            const p = at(s.id)
            const bad = clash.ids.has(s.id)
            const active = selected === s.id
            return (
              <g
                key={s.id}
                role="button"
                tabIndex={0}
                aria-pressed={active}
                aria-label={`Ghế ${s.label}: ngang ${metres(p.x)} m, dọc ${metres(p.y)} m${bad ? ", quá gần ghế khác" : ""}`}
                data-seat={s.label}
                className="cursor-grab outline-none active:cursor-grabbing"
                onFocus={() => setSelected(s.id)}
                onPointerDown={(e) => {
                  const r = toRoom(e)
                  if (!r) return
                  e.preventDefault()
                  ;(e.currentTarget as SVGGElement).focus()
                  setSelected(s.id)
                  drag.current = { id: s.id, dx: r.x - p.x, dy: r.y - p.y }
                  svgRef.current?.setPointerCapture(e.pointerId)
                }}
                onKeyDown={(e) => {
                  const step = e.shiftKey ? 0.5 : 0.1
                  const move: Record<string, [number, number]> = {
                    ArrowLeft: [-step, 0],
                    ArrowRight: [step, 0],
                    ArrowUp: [0, -step],
                    ArrowDown: [0, step],
                  }
                  const m = move[e.key]
                  if (!m) return
                  e.preventDefault()
                  place(s.id, p.x + m[0], p.y + m[1])
                }}
              >
                <rect
                  x={p.x - SIZE_M / 2}
                  y={p.y - SIZE_M / 2}
                  width={SIZE_M}
                  height={SIZE_M}
                  strokeWidth={active ? 0.06 : 0.025}
                  className={cn(
                    bad
                      ? "fill-sev-critical/60 stroke-sev-critical"
                      : changedIds.has(s.id)
                        ? "fill-primary/45 stroke-primary"
                        : "fill-muted-foreground/25 stroke-muted-foreground/50",
                    active && "stroke-foreground"
                  )}
                />
                <text
                  x={p.x}
                  y={p.y + 0.07}
                  textAnchor="middle"
                  className="pointer-events-none fill-foreground font-mono text-[0.18px]"
                >
                  {s.label}
                </text>
              </g>
            )
          })}
        </svg>
      </div>
      {clash.pairs.length > 0 && (
        <p role="alert" className="text-sm text-sev-critical">
          Ghế quá gần nhau (dưới {metres(MIN_GAP_M)} m):{" "}
          {clash.pairs
            .slice(0, 6)
            .map(([a, b]) => `${a}–${b}`)
            .join(", ")}
          {clash.pairs.length > 6 ? "…" : ""}. Dời ra trước khi lưu.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span
          className="mr-auto text-sm text-muted-foreground tabular-nums"
          aria-live="polite"
        >
          {changed.length
            ? `${changed.length} ghế đã đổi vị trí (chưa lưu)`
            : "Chưa có thay đổi"}
        </span>
        <Button
          variant="outline"
          disabled={!changed.length || save.isPending}
          onClick={reset}
        >
          <ArrowCounterClockwiseIcon data-icon="inline-start" />
          Hoàn tác
        </Button>
        <Button
          disabled={!changed.length || clash.pairs.length > 0 || save.isPending}
          onClick={() => save.mutate()}
        >
          {save.isPending ? (
            <Spinner data-icon="inline-start" />
          ) : (
            <FloppyDiskIcon data-icon="inline-start" />
          )}
          Lưu vị trí
        </Button>
      </div>
    </div>
  )
}
