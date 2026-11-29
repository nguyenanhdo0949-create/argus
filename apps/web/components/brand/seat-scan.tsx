import { cn } from "@/lib/utils"

/**
 * Hình minh họa trang đăng nhập: sơ đồ phòng thi 6×8 ghế được "quét" từng hàng.
 * Đây là khoảnh khắc chuyển động duy nhất của màn hình; tôn trọng prefers-reduced-motion.
 */
const ROWS = 6
const COLS = 8
const FLAGGED = new Set(["1-5", "3-2", "4-6"])

export function SeatScan({ className }: { className?: string }) {
  return (
    <svg
      viewBox={`0 0 ${COLS * 40} ${ROWS * 40 + 28}`}
      className={cn("overflow-visible", className)}
    >
      <rect
        x="0"
        y="0"
        width={COLS * 40}
        height="10"
        className="fill-muted-foreground/25"
      />
      {Array.from({ length: ROWS }).flatMap((_, r) =>
        Array.from({ length: COLS }).map((__, c) => {
          const key = `${r}-${c}`
          const flagged = FLAGGED.has(key)
          return (
            <rect
              key={key}
              x={c * 40 + 6}
              y={r * 40 + 34}
              width="28"
              height="28"
              className={cn(
                "motion-safe:animate-[seat-scan_6s_ease-in-out_infinite]",
                flagged ? "fill-sev-critical/80" : "fill-muted-foreground/20"
              )}
              style={{ animationDelay: `${r * 0.35 + c * 0.04}s` }}
            />
          )
        })
      )}
      <style>{`
        @keyframes seat-scan {
          0%, 100% { opacity: 1 }
          8% { opacity: .35 }
          16% { opacity: 1 }
        }
      `}</style>
    </svg>
  )
}
