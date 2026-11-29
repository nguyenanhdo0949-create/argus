"use client"

/**
 * Biểu đồ vụ việc (theo skill dataviz): một chuỗi ⇒ một màu (--chart-1), không chú giải thừa,
 * nhãn giá trị ở đầu thanh (giảm phụ thuộc màu), lưới mờ, tooltip khi rê chuột, có bảng dữ liệu kèm.
 */
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  XAxis,
  YAxis,
} from "recharts"

import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart"
import { BEHAVIOR, SEVERITY, severityOf, type Severity } from "@/lib/domain"
import type { Incident } from "@/lib/queries"

const countCfg = {
  count: { label: "Số vụ việc", color: "var(--chart-1)" },
} satisfies ChartConfig

export function ByBehavior({ incidents }: { incidents: Incident[] }) {
  const counts = new Map<string, number>()
  for (const i of incidents)
    for (const b of i.behaviors) counts.set(b, (counts.get(b) ?? 0) + 1)
  const data = [...counts.entries()]
    .map(([b, count]) => ({
      name: BEHAVIOR[b] ?? b,
      code: b.slice(0, 3),
      count,
    }))
    .sort((a, b) => b.count - a.count)
  if (!data.length) return <EmptyChart />
  return (
    <ChartContainer
      config={countCfg}
      className="aspect-auto w-full"
      style={{ height: Math.max(140, data.length * 34 + 24) }}
    >
      <BarChart
        data={data}
        layout="vertical"
        margin={{ left: 8, right: 36, top: 4, bottom: 4 }}
        barCategoryGap={6}
      >
        <CartesianGrid horizontal={false} strokeOpacity={0.35} />
        <XAxis
          type="number"
          allowDecimals={false}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          type="category"
          dataKey="name"
          width={180}
          tickLine={false}
          axisLine={false}
        />
        <ChartTooltip
          cursor={{ fillOpacity: 0.08 }}
          content={<ChartTooltipContent hideIndicator />}
        />
        <Bar
          dataKey="count"
          fill="var(--color-count)"
          radius={[0, 4, 4, 0]}
          maxBarSize={18}
          isAnimationActive={false}
        >
          <LabelList
            dataKey="count"
            position="right"
            className="fill-foreground"
            fontSize={12}
          />
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}

const SEV_COLOR: Record<Severity, string> = {
  LOW: "var(--sev-low)",
  MEDIUM: "var(--sev-medium)",
  HIGH: "var(--sev-high)",
  CRITICAL: "var(--sev-critical)",
}

/** Mức độ là thang trạng thái: màu trạng thái + nhãn chữ (không bao giờ chỉ dựa vào màu). */
export function BySeverity({ incidents }: { incidents: Incident[] }) {
  const order: Severity[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
  const data = order.map((s) => ({
    key: s,
    name: SEVERITY[s].label,
    count: incidents.filter((i) => severityOf(i.severity) === s).length,
  }))
  if (!incidents.length) return <EmptyChart />
  return (
    <ChartContainer config={countCfg} className="aspect-auto h-44 w-full">
      <BarChart
        data={data}
        layout="vertical"
        margin={{ left: 8, right: 36, top: 4, bottom: 4 }}
        barCategoryGap={6}
      >
        <CartesianGrid horizontal={false} strokeOpacity={0.35} />
        <XAxis
          type="number"
          allowDecimals={false}
          tickLine={false}
          axisLine={false}
        />
        <YAxis
          type="category"
          dataKey="name"
          width={110}
          tickLine={false}
          axisLine={false}
        />
        <ChartTooltip
          cursor={{ fillOpacity: 0.08 }}
          content={<ChartTooltipContent hideIndicator />}
        />
        <Bar
          dataKey="count"
          radius={[0, 4, 4, 0]}
          maxBarSize={18}
          isAnimationActive={false}
        >
          {data.map((d) => (
            <Cell key={d.key} fill={SEV_COLOR[d.key]} />
          ))}
          <LabelList
            dataKey="count"
            position="right"
            className="fill-foreground"
            fontSize={12}
          />
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}

/** Phân bố theo thời gian kể từ đầu ca (khung 10 phút). */
export function OverTime({
  incidents,
  startsAt,
  endsAt,
}: {
  incidents: Incident[]
  startsAt: string
  endsAt: string
}) {
  const start = new Date(startsAt).getTime()
  const minutes = Math.max(
    10,
    Math.ceil((new Date(endsAt).getTime() - start) / 60_000)
  )
  const buckets = Array.from({ length: Math.ceil(minutes / 10) }, (_, k) => ({
    label: `${k * 10}′`,
    count: 0,
  }))
  for (const i of incidents) {
    const k = Math.floor((new Date(i.opened_at).getTime() - start) / 600_000)
    if (k >= 0 && k < buckets.length) buckets[k].count += 1
  }
  if (!incidents.length) return <EmptyChart />
  return (
    <ChartContainer config={countCfg} className="aspect-auto h-48 w-full">
      <BarChart
        data={buckets}
        margin={{ left: 0, right: 8, top: 16, bottom: 0 }}
        barCategoryGap={2}
      >
        <CartesianGrid vertical={false} strokeOpacity={0.35} />
        <XAxis
          dataKey="label"
          tickLine={false}
          axisLine={false}
          interval="preserveStartEnd"
        />
        <YAxis
          allowDecimals={false}
          tickLine={false}
          axisLine={false}
          width={28}
        />
        <ChartTooltip
          cursor={{ fillOpacity: 0.08 }}
          content={
            <ChartTooltipContent
              hideIndicator
              labelFormatter={(l) =>
                `Phút ${String(l).replace("′", "")}–${parseInt(String(l)) + 10}`
              }
            />
          }
        />
        <Bar
          dataKey="count"
          fill="var(--color-count)"
          radius={[4, 4, 0, 0]}
          isAnimationActive={false}
        />
      </BarChart>
    </ChartContainer>
  )
}

function EmptyChart() {
  return (
    <p className="py-8 text-center text-sm text-muted-foreground">
      Chưa có dữ liệu cho phạm vi đã chọn.
    </p>
  )
}
