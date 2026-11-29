"use client"

/**
 * Mặt bằng phòng theo mét: ghế, bảng, camera kèm nón nhìn (HFOV) và mức DORI từng ghế.
 * Quy ước góc như Core: yaw = atan2(dy, dx) trong hệ tọa độ phòng (y tăng về cuối phòng);
 * 90° = camera đặt đầu phòng nhìn xuống cuối phòng.
 */
import { cn } from "@/lib/utils"

export type DoriLevel = "IDENTIFY" | "RECOGNIZE" | "OBSERVE" | "DETECT" | "NONE"
export const DORI: Record<
  DoriLevel,
  { label: string; fill: string; dot: string; ppm: string }
> = {
  IDENTIFY: {
    label: "Nhận dạng (≥ 250 px/m)",
    fill: "fill-ok/70",
    dot: "bg-ok",
    ppm: "≥ 250",
  },
  RECOGNIZE: {
    label: "Nhận biết (≥ 125)",
    fill: "fill-info/60",
    dot: "bg-info",
    ppm: "≥ 125",
  },
  OBSERVE: {
    label: "Quan sát (≥ 63)",
    fill: "fill-sev-medium/60",
    dot: "bg-sev-medium",
    ppm: "≥ 63",
  },
  DETECT: {
    label: "Phát hiện (≥ 25)",
    fill: "fill-sev-high/60",
    dot: "bg-sev-high",
    ppm: "≥ 25",
  },
  NONE: {
    label: "Ngoài vùng nhìn",
    fill: "fill-sev-critical/70",
    dot: "bg-sev-critical",
    ppm: "< 25",
  },
}

export type PlanSeatLite = {
  label: string
  x_m: number
  y_m: number
  level?: DoriLevel
  accessible?: boolean
}
export type PlanCamera = {
  x_m: number
  y_m: number
  yaw_deg: number
  hfov_deg: number
}

export function RoomPlan({
  width,
  depth,
  seats,
  cameras = [],
  className,
  onPick,
}: {
  width: number
  depth: number
  seats: PlanSeatLite[]
  cameras?: PlanCamera[]
  className?: string
  onPick?: (x: number, y: number) => void
}) {
  const pad = 0.4
  const range = Math.hypot(width, depth)
  return (
    <svg
      viewBox={`${-pad} ${-pad} ${width + 2 * pad} ${depth + 2 * pad}`}
      className={cn("mx-auto block w-full", className)}
      style={{ maxWidth: `${Math.round((width + 2 * pad) * 56)}px` }}
      role="img"
      aria-label={`Mặt bằng phòng ${width} × ${depth} mét, ${seats.length} ghế, ${cameras.length} camera`}
      onClick={(e) => {
        if (!onPick) return
        const svg = e.currentTarget
        const pt = svg.createSVGPoint()
        pt.x = e.clientX
        pt.y = e.clientY
        const p = pt.matrixTransform(svg.getScreenCTM()?.inverse())
        onPick(
          Math.max(0, Math.min(width, p.x)),
          Math.max(0, Math.min(depth, p.y))
        )
      }}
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
      {cameras.map((c, i) => {
        const a = (c.yaw_deg * Math.PI) / 180
        const h = ((c.hfov_deg / 2) * Math.PI) / 180
        const p1 = [
          c.x_m + range * Math.cos(a - h),
          c.y_m + range * Math.sin(a - h),
        ]
        const p2 = [
          c.x_m + range * Math.cos(a + h),
          c.y_m + range * Math.sin(a + h),
        ]
        return (
          <g key={i}>
            <clipPath id={`room-clip-${i}`}>
              <rect x={0} y={0} width={width} height={depth} />
            </clipPath>
            <path
              d={`M ${c.x_m} ${c.y_m} L ${p1[0]} ${p1[1]} L ${p2[0]} ${p2[1]} Z`}
              className="fill-primary/10 stroke-primary/40"
              strokeWidth={0.03}
              clipPath={`url(#room-clip-${i})`}
            />
            <circle cx={c.x_m} cy={c.y_m} r={0.16} className="fill-primary" />
            <text
              x={c.x_m + 0.22}
              y={c.y_m - 0.15}
              className="fill-primary font-mono text-[0.26px]"
            >
              C{i + 1}
            </text>
          </g>
        )
      })}
      {seats.map((s) => (
        <g key={s.label}>
          <rect
            x={s.x_m - 0.3}
            y={s.y_m - 0.3}
            width={0.6}
            height={0.6}
            strokeWidth={0.03}
            className={cn(
              s.level ? DORI[s.level].fill : "fill-muted-foreground/25",
              "stroke-muted-foreground/50"
            )}
          >
            <title>{`Ghế ${s.label}${s.level ? ` — ${DORI[s.level].label}` : ""}${s.accessible ? " — chỗ ưu tiên" : ""}`}</title>
          </rect>
          <text
            x={s.x_m}
            y={s.y_m + 0.08}
            textAnchor="middle"
            className="pointer-events-none fill-foreground/80 font-mono text-[0.2px]"
          >
            {s.label}
          </text>
          {s.accessible && (
            <circle
              cx={s.x_m + 0.2}
              cy={s.y_m - 0.2}
              r={0.06}
              className="fill-info"
            />
          )}
        </g>
      ))}
    </svg>
  )
}

export function DoriLegend() {
  return (
    <ul
      className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground"
      aria-label="Chú giải mức DORI"
    >
      {(Object.keys(DORI) as DoriLevel[]).map((k) => (
        <li key={k} className="flex items-center gap-1.5">
          <span className={cn("size-3", DORI[k].dot)} aria-hidden />
          {DORI[k].label}
        </li>
      ))}
    </ul>
  )
}

/** Sinh tọa độ ghế giống hệt Core (domain/geometry.seat_grid) để xem trước tức thì. */
export function seatGrid(o: {
  rows: number
  cols: number
  spacing_x_m: number
  spacing_y_m: number
  origin_x_m: number
  origin_y_m: number
  aisles_after_cols: number[]
  aisle_width_m: number
}): PlanSeatLite[] {
  const out: PlanSeatLite[] = []
  for (let r = 0; r < o.rows; r++) {
    for (let c = 0; c < o.cols; c++) {
      const shift =
        o.aisles_after_cols.filter((a) => c > a).length * o.aisle_width_m
      out.push({
        label: `${rowLabel(r)}${c + 1}`,
        x_m: +(o.origin_x_m + c * o.spacing_x_m + shift).toFixed(3),
        y_m: +(o.origin_y_m + r * o.spacing_y_m).toFixed(3),
      })
    }
  }
  return out
}

function rowLabel(r: number) {
  let label = ""
  let n = r + 1
  while (n) {
    const rem = (n - 1) % 26
    label = String.fromCharCode(65 + rem) + label
    n = Math.floor((n - 1) / 26)
  }
  return label
}
