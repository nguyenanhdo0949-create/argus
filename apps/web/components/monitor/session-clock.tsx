import { fmtClock } from "@/lib/format"
import { cn } from "@/lib/utils"

/** Thời gian còn lại của ca; quá giờ kết thúc mà chưa đóng ca thì hiện "quá giờ" màu cảnh báo. */
export function SessionClock({
  seconds,
  className,
}: {
  seconds: number
  className?: string
}) {
  const over = seconds < 0
  return (
    <span
      className={cn(
        "font-mono tabular-nums",
        over
          ? "text-sev-medium"
          : seconds < 15 * 60
            ? "text-sev-medium"
            : "text-muted-foreground",
        className
      )}
    >
      {over ? `quá giờ ${fmtClock(-seconds)}` : `còn ${fmtClock(seconds)}`}
    </span>
  )
}
