"use client"

/**
 * Đồ thị thông đồng: nút = thí sinh có ít nhất một cặp bị gắn cờ; cạnh = cặp bị gắn cờ, độ dày theo
 * −log10(q) (q-value sau hiệu chỉnh Benjamini–Hochberg). Bố cục vòng tròn tất định, nhãn luôn hiện
 * (không dựa vào màu), rê chuột vào cạnh để xem số liệu.
 */
export type Finding = {
  a: string
  a_code: string
  a_name: string
  b: string
  b_code: string
  b_name: string
  matches: number
  wrong_matches: number
  expected: number
  omega: number
  p_value: number
  q_value: number
  seat_distance_m: number | null
  flagged: boolean
}

export function CollusionGraph({ findings }: { findings: Finding[] }) {
  const flagged = findings.filter((f) => f.flagged)
  const nodes = [
    ...new Map(
      flagged.flatMap(
        (f) =>
          [
            [f.a, f.a_code],
            [f.b, f.b_code],
          ] as [string, string][]
      )
    ).entries(),
  ]
  if (!nodes.length)
    return (
      <p className="py-8 text-center text-sm text-muted-foreground">
        Không có cặp nào vượt ngưỡng ý nghĩa sau hiệu chỉnh FDR.
      </p>
    )
  const R = 120
  const pos = new Map(
    nodes.map(([id], i) => [
      id,
      [
        160 + R * Math.cos((2 * Math.PI * i) / nodes.length - Math.PI / 2),
        150 + R * Math.sin((2 * Math.PI * i) / nodes.length - Math.PI / 2),
      ],
    ])
  )
  return (
    <svg
      viewBox="0 0 320 300"
      className="mx-auto block w-full max-w-md"
      role="img"
      aria-label={`Đồ thị ${flagged.length} cặp thí sinh nghi thông đồng`}
    >
      {flagged.map((f) => {
        const [x1, y1] = pos.get(f.a)!
        const [x2, y2] = pos.get(f.b)!
        const w = Math.min(6, 1 + -Math.log10(Math.max(f.q_value, 1e-6)))
        return (
          <line
            key={`${f.a}-${f.b}`}
            x1={x1}
            y1={y1}
            x2={x2}
            y2={y2}
            stroke="var(--chart-1)"
            strokeWidth={w}
            strokeLinecap="round"
            opacity={0.8}
          >
            <title>{`${f.a_code} ↔ ${f.b_code}: trùng ${f.matches} câu (${f.wrong_matches} câu sai giống nhau), ω = ${f.omega.toFixed(2)}, q = ${f.q_value.toExponential(1)}`}</title>
          </line>
        )
      })}
      {nodes.map(([id, code]) => {
        const [x, y] = pos.get(id)!
        return (
          <g key={id}>
            <circle
              cx={x}
              cy={y}
              r={7}
              className="fill-card stroke-foreground"
              strokeWidth={1.5}
            />
            <text
              x={x}
              y={y - 12}
              textAnchor="middle"
              className="fill-foreground font-mono text-[10px]"
            >
              {code}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
