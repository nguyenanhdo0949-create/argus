"use client"

/**
 * Hiệu chuẩn camera: chấm ≥ 4 điểm trên ảnh chụp từ camera, gán mỗi điểm với một ghế (tọa độ mét
 * lấy từ sơ đồ) hoặc nhập tay ⇒ Core ước lượng homography (DLT chuẩn hóa Hartley), từ chối nếu sai
 * số chiếu lại > 0,3 m. Sau khi lưu, mọi ghế được chiếu NGƯỢC lên ảnh để kiểm tra bằng mắt.
 */
import {
  ArrowLeftIcon,
  ImageSquareIcon,
  TrashIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery } from "@tanstack/react-query"
import { useParams } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { LinkButton } from "@/components/link-button"
import { PageHeader, Panel } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { api, errorMessage, unwrap } from "@/lib/api/client"

type Pt = {
  u: number
  v: number
  seat: string | null
  x: number | null
  y: number | null
}

function invert3(m: number[][]): number[][] {
  const [[a, b, c], [d, e, f], [g, h, i]] = m
  const A = e * i - f * h
  const B = -(d * i - f * g)
  const C = d * h - e * g
  const det = a * A + b * B + c * C
  return [
    [A / det, -(b * i - c * h) / det, (b * f - c * e) / det],
    [B / det, (a * i - c * g) / det, -(a * f - c * d) / det],
    [C / det, -(a * h - b * g) / det, (a * e - b * d) / det],
  ]
}

function apply(h: number[][], x: number, y: number): [number, number] {
  const w = h[2][0] * x + h[2][1] * y + h[2][2]
  return [
    (h[0][0] * x + h[0][1] * y + h[0][2]) / w,
    (h[1][0] * x + h[1][1] * y + h[1][2]) / w,
  ]
}

export default function CalibratePage() {
  const { deviceId } = useParams<{ deviceId: string }>()
  const devices = useQuery({
    queryKey: ["devices"],
    queryFn: () => unwrap(api.GET("/api/v1/devices")),
  })
  const device = devices.data?.find((d) => d.id === deviceId)
  const seats = useQuery({
    queryKey: ["room-seats", device?.room_id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/rooms/{room_id}/seats", {
          params: { path: { room_id: device!.room_id! } },
        })
      ),
    enabled: !!device?.room_id,
  })
  const [img, setImg] = React.useState<{
    url: string
    w: number
    h: number
  } | null>(null)
  const [pts, setPts] = React.useState<Pt[]>([])
  const [yaw, setYaw] = React.useState(90)
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/devices/{device_id}/calibrations", {
          params: { path: { device_id: deviceId } },
          body: {
            image_width: img!.w,
            image_height: img!.h,
            yaw_deg: yaw,
            points: pts.map((p) => ({ px: [p.u, p.v], room_m: [p.x!, p.y!] })),
          },
        })
      ),
    onSuccess: (c) =>
      toast.success(
        `Đã lưu hiệu chuẩn phiên bản ${c.version} — sai số chiếu lại ${c.reprojection_error_m.toFixed(3)} m.`
      ),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const ready = pts.length >= 4 && pts.every((p) => p.x != null && p.y != null)
  const projected = React.useMemo(() => {
    if (!save.data || !seats.data) return []
    const hinv = invert3(save.data.homography as number[][])
    return seats.data.map((s) => ({
      label: s.label,
      p: apply(hinv, s.x_m, s.y_m),
    }))
  }, [save.data, seats.data])

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <div>
        <LinkButton variant="ghost" size="sm" href="/devices">
          <ArrowLeftIcon data-icon="inline-start" />
          Thiết bị
        </LinkButton>
      </div>
      <PageHeader
        title={`Hiệu chuẩn camera ${device?.name ?? ""}`}
        description="Chấm ít nhất 4 điểm trên mặt bàn (ví dụ tâm bàn của 4 ghế ở bốn góc), gán với ghế tương ứng. Điểm càng trải rộng khắp khung hình thì sai số càng nhỏ."
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <Panel title="Ảnh từ camera">
          {!img ? (
            <label className="flex aspect-video cursor-pointer flex-col items-center justify-center gap-2 border border-dashed text-sm text-muted-foreground hover:bg-accent">
              <ImageSquareIcon className="size-8" aria-hidden />
              Chọn ảnh chụp từ camera (JPEG/PNG, đúng độ phân giải luồng)
              <input
                type="file"
                accept="image/*"
                className="sr-only"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (!f) return
                  const url = URL.createObjectURL(f)
                  const im = new Image()
                  im.onload = () =>
                    setImg({ url, w: im.naturalWidth, h: im.naturalHeight })
                  im.src = url
                }}
              />
            </label>
          ) : (
            <div className="relative">
              <svg
                viewBox={`0 0 ${img.w} ${img.h}`}
                className="block w-full cursor-crosshair"
                onClick={(e) => {
                  const svg = e.currentTarget
                  const pt = svg.createSVGPoint()
                  pt.x = e.clientX
                  pt.y = e.clientY
                  const p = pt.matrixTransform(svg.getScreenCTM()?.inverse())
                  setPts([
                    ...pts,
                    {
                      u: Math.round(p.x),
                      v: Math.round(p.y),
                      seat: null,
                      x: null,
                      y: null,
                    },
                  ])
                }}
                role="img"
                aria-label="Ảnh camera; bấm để thêm điểm hiệu chuẩn"
              >
                <image href={img.url} width={img.w} height={img.h} />
                {pts.map((p, i) => (
                  <g key={i}>
                    <circle
                      cx={p.u}
                      cy={p.v}
                      r={img.w / 160}
                      className="fill-primary stroke-background"
                      strokeWidth={img.w / 600}
                    />
                    <text
                      x={p.u + img.w / 120}
                      y={p.v - img.w / 160}
                      className="fill-primary font-mono"
                      fontSize={img.w / 60}
                    >
                      {i + 1}
                    </text>
                  </g>
                ))}
                {projected.map((s) => (
                  <g key={s.label}>
                    <rect
                      x={s.p[0] - img.w / 200}
                      y={s.p[1] - img.w / 200}
                      width={img.w / 100}
                      height={img.w / 100}
                      className="fill-ok/70"
                    />
                    <text
                      x={s.p[0] + img.w / 150}
                      y={s.p[1]}
                      className="fill-ok font-mono"
                      fontSize={img.w / 70}
                    >
                      {s.label}
                    </text>
                  </g>
                ))}
              </svg>
              <p className="mt-2 text-xs text-muted-foreground">
                {projected.length
                  ? "Ô xanh: vị trí ghế chiếu ngược từ sơ đồ lên ảnh — phải trùng mặt bàn thật."
                  : `Ảnh ${img.w}×${img.h}px. Bấm lên mặt bàn để thêm điểm.`}
              </p>
            </div>
          )}
        </Panel>
        <Panel title={`Điểm hiệu chuẩn (${pts.length})`}>
          {pts.map((p, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="w-6 font-mono text-sm">{i + 1}</span>
              <span className="w-24 font-mono text-xs text-muted-foreground tabular-nums">
                ({p.u}, {p.v})
              </span>
              <Select
                items={{
                  __manual__: "Nhập tọa độ tay",
                  ...Object.fromEntries(
                    (seats.data ?? []).map((x) => [
                      x.label,
                      `Ghế ${x.label} (${x.x_m}; ${x.y_m})`,
                    ])
                  ),
                }}
                value={p.seat ?? "__manual__"}
                onValueChange={(v) => {
                  const s = seats.data?.find((x) => x.label === v)
                  setPts(
                    pts.map((q, j) =>
                      j === i
                        ? {
                            ...q,
                            seat: s ? s.label : null,
                            x: s ? s.x_m : q.x,
                            y: s ? s.y_m : q.y,
                          }
                        : q
                    )
                  )
                }}
              >
                <SelectTrigger
                  className="h-7 flex-1"
                  aria-label={`Ghế cho điểm ${i + 1}`}
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    <SelectItem value="__manual__">Nhập tọa độ tay</SelectItem>
                    {(seats.data ?? []).map((s) => (
                      <SelectItem key={s.id} value={s.label}>
                        Ghế {s.label} ({s.x_m}; {s.y_m})
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
              {!p.seat && (
                <>
                  <Input
                    className="h-7 w-16"
                    type="number"
                    step="0.01"
                    placeholder="x"
                    aria-label="x (m)"
                    value={p.x ?? ""}
                    onChange={(e) =>
                      setPts(
                        pts.map((q, j) =>
                          j === i
                            ? {
                                ...q,
                                x:
                                  e.target.value === ""
                                    ? null
                                    : Number(e.target.value),
                              }
                            : q
                        )
                      )
                    }
                  />
                  <Input
                    className="h-7 w-16"
                    type="number"
                    step="0.01"
                    placeholder="y"
                    aria-label="y (m)"
                    value={p.y ?? ""}
                    onChange={(e) =>
                      setPts(
                        pts.map((q, j) =>
                          j === i
                            ? {
                                ...q,
                                y:
                                  e.target.value === ""
                                    ? null
                                    : Number(e.target.value),
                              }
                            : q
                        )
                      )
                    }
                  />
                </>
              )}
              <Button
                size="icon-xs"
                variant="ghost"
                aria-label={`Xóa điểm ${i + 1}`}
                onClick={() => setPts(pts.filter((_, j) => j !== i))}
              >
                <TrashIcon />
              </Button>
            </div>
          ))}
          <label className="flex items-center gap-2 text-sm">
            Hướng nhìn của camera (độ)
            <Input
              className="h-7 w-20"
              type="number"
              value={yaw}
              onChange={(e) => setYaw(Number(e.target.value))}
            />
          </label>
          <Button
            disabled={!img || !ready || save.isPending}
            onClick={() => save.mutate()}
          >
            {save.isPending && <Spinner data-icon="inline-start" />}
            Tính và lưu hiệu chuẩn
          </Button>
          {save.data && (
            <p className="text-sm text-ok">
              Phiên bản {save.data.version}: sai số chiếu lại{" "}
              {save.data.reprojection_error_m.toFixed(3)} m (ngưỡng chấp nhận
              0,3 m). Edge áp dụng ở lần lấy cấu hình kế tiếp.
            </p>
          )}
        </Panel>
      </div>
    </div>
  )
}
