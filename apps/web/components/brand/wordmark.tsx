import { cn } from "@/lib/utils"

/** Logo ARGUS: ô ghế 3×3 với một ô "đang được quan sát" + chữ đậm có giãn chữ hẹp. */
export function Wordmark({
  className,
  compact = false,
}: {
  className?: string
  compact?: boolean
}) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <svg viewBox="0 0 24 24" className="size-6 shrink-0" aria-hidden="true">
        {[0, 1, 2].flatMap((r) =>
          [0, 1, 2].map((c) => (
            <rect
              key={`${r}-${c}`}
              x={1 + c * 8}
              y={1 + r * 8}
              width="6"
              height="6"
              className={
                r === 1 && c === 2 ? "fill-primary" : "fill-muted-foreground/40"
              }
            />
          ))
        )}
      </svg>
      {!compact && (
        <span className="flex flex-col leading-none">
          <span className="text-base font-bold tracking-[0.18em]">ARGUS</span>
          <span className="mt-1 text-[11px] text-muted-foreground">
            Giám sát thi có kiểm chứng
          </span>
        </span>
      )}
    </div>
  )
}
