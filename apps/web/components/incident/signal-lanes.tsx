"use client"

/**
 * Làn tín hiệu theo phút của thí sinh trong vụ việc (P3.3).
 *
 * Theo skill dataviz: mỗi đại lượng một làn riêng (small multiples, một trục 0–100%), cùng trục thời gian; một màu
 * cho mọi làn vì nhãn chữ đã nói làn nào là gì (màu không mang danh tính); vạch đứt đánh dấu lúc mở vụ việc;
 * lưới mờ; tooltip khi rê chuột; bảng số liệu tương đương cho trình đọc màn hình.
 */
import { useQuery } from "@tanstack/react-query"
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  XAxis,
  YAxis,
} from "recharts"

import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart"
import { api, unwrap } from "@/lib/api/client"

type Point = {
  minute: string
  present_ratio: number
  attention_off_ratio: number
  max_p: number
  events: number
}

const LANES = [
  { key: "present_ratio", label: "Có mặt tại ghế" },
  { key: "attention_off_ratio", label: "Lệch khỏi bài làm" },
  { key: "max_p", label: "Xác suất hợp nhất cao nhất" },
] as const

const cfg = {
  value: { label: "Tỷ lệ", color: "var(--chart-1)" },
} satisfies ChartConfig

const hhmm = (ms: number) =>
  new Date(ms).toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
  })

export function SignalLanes({
  incidentId,
  openedAt,
}: {
  incidentId: string
  openedAt: string
}) {
  const q = useQuery({
    queryKey: ["incident-signals", incidentId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/incidents/{incident_id}/signals", {
          params: { path: { incident_id: incidentId } },
        })
      ),
  })
  const points = (q.data?.points ?? []) as Point[]
  if (q.isLoading) return null
  if (!points.length)
    return (
      <p className="text-sm text-muted-foreground">
        Chưa có tín hiệu theo phút cho thí sinh này. Edge gửi mức tổng hợp mỗi
        phút trong khi thi; Core không lưu khung hình.
      </p>
    )
  const data = points.map((p) => ({ ...p, t: new Date(p.minute).getTime() }))
  const opened = new Date(openedAt)
  opened.setSeconds(0, 0)
  return (
    <div className="flex flex-col gap-1">
      {LANES.map((lane, i) => (
        <div
          key={lane.key}
          className="grid grid-cols-[9.5rem_minmax(0,1fr)] items-center gap-2"
        >
          <span className="text-xs text-muted-foreground">{lane.label}</span>
          <ChartContainer
            config={cfg}
            className="aspect-auto w-full"
            style={{ height: i === LANES.length - 1 ? 84 : 60 }}
            aria-hidden
          >
            <AreaChart
              data={data}
              accessibilityLayer={false} // biểu đồ thuần hiển thị; bảng số liệu bên dưới là nguồn cho trình đọc màn hình
              margin={{ left: 0, right: 8, top: 6, bottom: 0 }}
            >
              <CartesianGrid vertical={false} strokeOpacity={0.3} />
              <XAxis
                dataKey="t"
                type="number"
                domain={["dataMin", "dataMax"]}
                tickFormatter={hhmm}
                tickLine={false}
                axisLine={false}
                hide={i !== LANES.length - 1}
                fontSize={11}
              />
              <YAxis
                domain={[0, 1]}
                ticks={[0, 0.5, 1]}
                tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
                width={36}
                tickLine={false}
                axisLine={false}
                fontSize={10}
              />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    hideIndicator
                    labelFormatter={(_, p) =>
                      hhmm(Number(p?.[0]?.payload?.t ?? 0))
                    }
                    formatter={(v) => `${Math.round(Number(v) * 100)}%`}
                  />
                }
              />
              <ReferenceLine
                x={opened.getTime()}
                stroke="var(--sev-critical)"
                strokeDasharray="4 3"
                ifOverflow="extendDomain"
              />
              <Area
                dataKey={lane.key}
                name={lane.label}
                type="monotone"
                stroke="var(--color-value)"
                strokeWidth={2}
                fill="var(--color-value)"
                fillOpacity={0.14}
                isAnimationActive={false}
              />
            </AreaChart>
          </ChartContainer>
        </div>
      ))}
      <p className="text-xs text-muted-foreground">
        Vạch đứt đỏ: lúc mở vụ việc ({hhmm(opened.getTime())}). Mức tổng hợp mỗi
        phút do Edge tính tại phòng thi.
      </p>
      <details className="text-sm">
        <summary className="cursor-pointer text-muted-foreground">
          Bảng số liệu
        </summary>
        <table className="mt-2 w-full text-xs tabular-nums">
          <caption className="sr-only">
            Tín hiệu theo phút của thí sinh trong vụ việc
          </caption>
          <thead>
            <tr className="text-left text-muted-foreground">
              <th className="py-1 font-medium">Phút</th>
              {LANES.map((l) => (
                <th key={l.key} className="py-1 font-medium">
                  {l.label}
                </th>
              ))}
              <th className="py-1 font-medium">Sự kiện</th>
            </tr>
          </thead>
          <tbody>
            {data.map((p) => (
              <tr key={p.minute} className="border-t">
                <td className="py-1">{hhmm(p.t)}</td>
                {LANES.map((l) => (
                  <td key={l.key} className="py-1">
                    {Math.round(p[l.key] * 100)}%
                  </td>
                ))}
                <td className="py-1">{p.events}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}
