"use client"

import {
  ArrowLeftIcon,
  CrosshairIcon,
  PlusIcon,
  TrashIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useParams } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { LinkButton } from "@/components/link-button"
import { PageHeader, Panel } from "@/components/page-header"
import {
  DoriLegend,
  RoomPlan,
  seatGrid,
  type DoriLevel,
  type PlanCamera,
} from "@/components/rooms/room-plan"
import { SeatEditor } from "@/components/rooms/seat-editor"
import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { fmtPct } from "@/lib/format"
import { useEdgeNodes } from "@/lib/queries"

type Layout = {
  rows: number
  cols: number
  spacing_x_m: number
  spacing_y_m: number
  origin_x_m: number
  origin_y_m: number
  aisles_after_cols: number[]
  aisle_width_m: number
}

export default function RoomDetailPage() {
  const { roomId } = useParams<{ roomId: string }>()
  const { can } = useAuth()
  const room = useQuery({
    queryKey: ["room", roomId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/rooms/{room_id}", {
          params: { path: { room_id: roomId } },
        })
      ),
  })
  const seats = useQuery({
    queryKey: ["room-seats", roomId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/rooms/{room_id}/seats", {
          params: { path: { room_id: roomId } },
        })
      ),
  })
  const r = room.data
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <div>
        <LinkButton variant="ghost" size="sm" href="/rooms">
          <ArrowLeftIcon data-icon="inline-start" />
          Phòng thi
        </LinkButton>
      </div>
      <PageHeader
        title={r ? `${r.code} — ${r.name}` : "Phòng thi"}
        description={
          r
            ? `Kích thước ${r.width_m} × ${r.depth_m} m, ${seats.data?.length ?? r.seat_count} ghế.`
            : undefined
        }
        actions={
          r &&
          can("device.manage") && (
            <EdgeAssign roomId={roomId} current={r.edge_node_id} />
          )
        }
      />
      {r && (
        <Tabs defaultValue="layout">
          <TabsList>
            <TabsTrigger value="layout">Sơ đồ ghế</TabsTrigger>
            {can("org.manage") && (seats.data?.length ?? 0) > 0 && (
              <TabsTrigger value="drag">Chỉnh tay (kéo-thả)</TabsTrigger>
            )}
            <TabsTrigger value="coverage">Thiết kế camera (DORI)</TabsTrigger>
          </TabsList>
          <TabsContent value="layout" className="pt-4">
            <LayoutEditor
              roomId={roomId}
              width={r.width_m}
              depth={r.depth_m}
              saved={(seats.data ?? []).map((s) => ({
                label: s.label,
                x_m: s.x_m,
                y_m: s.y_m,
                accessible: s.is_accessible,
              }))}
              canEdit={can("org.manage") || can("device.manage")}
            />
          </TabsContent>
          {can("org.manage") && seats.data && seats.data.length > 0 && (
            <TabsContent value="drag" className="pt-4">
              <Panel title="Chỉnh tay vị trí ghế">
                <SeatEditor
                  // Dựng lại khi dữ liệu đã lưu thay đổi (sau khi lưu hoặc sinh lưới mới)
                  key={seats.data
                    .map((s) => `${s.id}:${s.x_m}:${s.y_m}`)
                    .join("|")}
                  roomId={roomId}
                  width={r.width_m}
                  depth={r.depth_m}
                  seats={seats.data}
                />
              </Panel>
            </TabsContent>
          )}
          <TabsContent value="coverage" className="pt-4">
            <CoverageTool
              roomId={roomId}
              width={r.width_m}
              depth={r.depth_m}
              seats={(seats.data ?? []).map((s) => ({
                label: s.label,
                x_m: s.x_m,
                y_m: s.y_m,
              }))}
            />
          </TabsContent>
        </Tabs>
      )}
    </div>
  )
}

function num(v: string, d: number) {
  const n = Number(v)
  return Number.isFinite(n) ? n : d
}

function LayoutEditor({
  roomId,
  width,
  depth,
  saved,
  canEdit,
}: {
  roomId: string
  width: number
  depth: number
  saved: { label: string; x_m: number; y_m: number; accessible: boolean }[]
  canEdit: boolean
}) {
  const qc = useQueryClient()
  const [l, setL] = React.useState<Layout>({
    rows: 5,
    cols: 6,
    spacing_x_m: 1.2,
    spacing_y_m: 1.1,
    origin_x_m: 1.0,
    origin_y_m: 1.8,
    aisles_after_cols: [2],
    aisle_width_m: 0.8,
  })
  const [aisles, setAisles] = React.useState("3")
  const [accessible, setAccessible] = React.useState("A1")
  const preview = seatGrid(l)
  const overflow = preview.some((s) => s.x_m > width || s.y_m > depth)
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/rooms/{room_id}/layout", {
          params: { path: { room_id: roomId } },
          body: {
            ...l,
            orientation_deg: 90,
            accessible_seats: accessible
              .split(/[,\s]+/)
              .filter(Boolean)
              .map((x) => x.toUpperCase()),
          },
        })
      ),
    onSuccess: (seats) => {
      toast.success(`Đã lưu sơ đồ ${seats.length} ghế.`)
      void qc.invalidateQueries({ queryKey: ["room-seats", roomId] })
      void qc.invalidateQueries({ queryKey: ["room", roomId] })
      void qc.invalidateQueries({ queryKey: ["rooms"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const field = (k: keyof Layout, label: string, step = 0.1) => (
    <Field>
      <FieldLabel htmlFor={k}>{label}</FieldLabel>
      <Input
        id={k}
        type="number"
        step={step}
        value={String(l[k])}
        onChange={(e) =>
          setL({ ...l, [k]: num(e.target.value, l[k] as number) })
        }
      />
    </Field>
  )
  return (
    <div className="grid gap-6 xl:grid-cols-[22rem_minmax(0,1fr)]">
      {canEdit ? (
        <Panel title="Sinh sơ đồ theo lưới">
          <FieldGroup>
            <div className="grid grid-cols-2 gap-3">
              {field("rows", "Số hàng", 1)}
              {field("cols", "Số cột", 1)}
              {field("spacing_x_m", "Khoảng cách ngang (m)")}
              {field("spacing_y_m", "Khoảng cách dọc (m)")}
              {field("origin_x_m", "Lề trái (m)")}
              {field("origin_y_m", "Cách bảng (m)")}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field>
                <FieldLabel htmlFor="aisles">Lối đi sau cột</FieldLabel>
                <Input
                  id="aisles"
                  value={aisles}
                  onChange={(e) => {
                    setAisles(e.target.value)
                    setL({
                      ...l,
                      aisles_after_cols: e.target.value
                        .split(/[,\s]+/)
                        .filter(Boolean)
                        .map((x) => Number(x) - 1)
                        .filter((x) => x >= 0),
                    })
                  }}
                />
                <FieldDescription>
                  Ví dụ: 3 = lối đi giữa cột 3 và 4.
                </FieldDescription>
              </Field>
              {field("aisle_width_m", "Rộng lối đi (m)")}
            </div>
            <Field>
              <FieldLabel htmlFor="acc">Chỗ ưu tiên</FieldLabel>
              <Input
                id="acc"
                value={accessible}
                onChange={(e) => setAccessible(e.target.value)}
              />
              <FieldDescription>
                Nhãn ghế gần lối ra cho thí sinh cần hỗ trợ (cách nhau bởi dấu
                phẩy).
              </FieldDescription>
            </Field>
            {overflow && (
              <p className="text-sm text-sev-high">
                Một số ghế nằm ngoài kích thước phòng — giảm số hàng/cột hoặc
                khoảng cách.
              </p>
            )}
            <Button
              disabled={save.isPending || overflow}
              onClick={() => save.mutate()}
            >
              {save.isPending && <Spinner data-icon="inline-start" />}
              Lưu sơ đồ {preview.length} ghế
            </Button>
            {saved.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Lưu sơ đồ mới sẽ thay sơ đồ hiện tại ({saved.length} ghế) cho
                các ca thi chưa xếp chỗ.
              </p>
            )}
          </FieldGroup>
        </Panel>
      ) : null}
      <Panel title={canEdit ? "Xem trước (chưa lưu)" : "Sơ đồ hiện tại"}>
        <div className="bg-instrument p-3">
          <RoomPlan
            width={width}
            depth={depth}
            seats={
              canEdit
                ? preview.map((p) => ({
                    ...p,
                    accessible: accessible
                      .toUpperCase()
                      .split(/[,\s]+/)
                      .includes(p.label),
                  }))
                : saved
            }
          />
        </div>
      </Panel>
    </div>
  )
}

type Cov = {
  seats: {
    seat: string
    x_m: number
    y_m: number
    ppm: number
    level: DoriLevel
    distance_m: number
  }[]
  summary: Record<DoriLevel, number>
  identify_ratio: number
}

function CoverageTool({
  roomId,
  width,
  depth,
  seats,
}: {
  roomId: string
  width: number
  depth: number
  seats: { label: string; x_m: number; y_m: number }[]
}) {
  const [cams, setCams] = React.useState<
    (PlanCamera & { resolution_px: number })[]
  >([
    {
      x_m: width / 2,
      y_m: 0.3,
      yaw_deg: 90,
      hfov_deg: 90,
      resolution_px: 2560,
    },
  ])
  const [placing, setPlacing] = React.useState<number | null>(null)
  const run = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/rooms/{room_id}/coverage", {
          params: { path: { room_id: roomId } },
          body: { cameras: cams },
        })
      ) as unknown as Promise<Cov>,
    onError: (e) => toast.error(errorMessage(e)),
  })
  const levels = new Map((run.data?.seats ?? []).map((s) => [s.seat, s.level]))
  const upd = (i: number, k: keyof (typeof cams)[number], v: number) =>
    setCams(cams.map((c, j) => (j === i ? { ...c, [k]: v } : c)))
  return (
    <div className="grid gap-6 xl:grid-cols-[24rem_minmax(0,1fr)]">
      <Panel
        title="Camera"
        actions={
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              setCams([
                ...cams,
                {
                  x_m: width / 2,
                  y_m: depth - 0.3,
                  yaw_deg: 270,
                  hfov_deg: 90,
                  resolution_px: 2560,
                },
              ])
            }
          >
            <PlusIcon data-icon="inline-start" />
            Thêm
          </Button>
        }
      >
        <p className="text-sm text-muted-foreground">
          Mật độ điểm ảnh tại mỗi ghế: W(d) = 2·d·tan(HFOV/2), PPM = độ phân
          giải ngang / W(d). Nhận dạng khuôn mặt cần ≥ 250 px/m (IEC 62676-4).
        </p>
        {cams.map((c, i) => (
          <div key={i} className="flex flex-col gap-2 border p-3">
            <div className="flex items-center gap-2">
              <span className="font-mono text-sm font-semibold">C{i + 1}</span>
              <Button
                size="xs"
                variant={placing === i ? "default" : "ghost"}
                onClick={() => setPlacing(placing === i ? null : i)}
              >
                <CrosshairIcon data-icon="inline-start" />
                {placing === i ? "Bấm vào mặt bằng…" : "Đặt vị trí"}
              </Button>
              <Button
                size="icon-xs"
                variant="ghost"
                className="ml-auto"
                aria-label={`Xóa camera C${i + 1}`}
                disabled={cams.length === 1}
                onClick={() => setCams(cams.filter((_, j) => j !== i))}
              >
                <TrashIcon />
              </Button>
            </div>
            <div className="grid grid-cols-3 gap-2">
              <Input
                aria-label="Hướng (độ)"
                type="number"
                value={c.yaw_deg}
                onChange={(e) =>
                  upd(i, "yaw_deg", num(e.target.value, c.yaw_deg))
                }
                title="Hướng nhìn (độ): 90 = nhìn về cuối phòng"
              />
              <Input
                aria-label="Góc nhìn ngang (độ)"
                type="number"
                value={c.hfov_deg}
                onChange={(e) =>
                  upd(i, "hfov_deg", num(e.target.value, c.hfov_deg))
                }
                title="Góc nhìn ngang HFOV"
              />
              <Select
                items={{ "1920": "1080p", "2560": "4 MP", "3840": "4K" }}
                value={String(c.resolution_px)}
                onValueChange={(v) => upd(i, "resolution_px", Number(v))}
              >
                <SelectTrigger aria-label="Độ phân giải ngang">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {[1920, 2560, 3840].map((p) => (
                      <SelectItem key={p} value={String(p)}>
                        {p === 1920 ? "1080p" : p === 2560 ? "4 MP" : "4K"}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </div>
            <p className="font-mono text-xs text-muted-foreground tabular-nums">
              vị trí ({c.x_m.toFixed(1)}; {c.y_m.toFixed(1)}) m, hướng{" "}
              {c.yaw_deg}°, HFOV {c.hfov_deg}°
            </p>
          </div>
        ))}
        <Button
          disabled={run.isPending || seats.length === 0}
          onClick={() => run.mutate()}
        >
          {run.isPending && <Spinner data-icon="inline-start" />}
          Tính độ phủ
        </Button>
        {seats.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Cần lưu sơ đồ ghế trước.
          </p>
        )}
        {run.data && (
          <dl className="grid grid-cols-2 gap-y-1 text-sm">
            <dt className="text-muted-foreground">
              Tỷ lệ ghế đạt mức nhận dạng
            </dt>
            <dd className="text-right font-semibold tabular-nums">
              {fmtPct(run.data.identify_ratio)}
            </dd>
            {(Object.entries(run.data.summary) as [DoriLevel, number][]).map(
              ([k, v]) => (
                <React.Fragment key={k}>
                  <dt className="text-muted-foreground">{k}</dt>
                  <dd className="text-right tabular-nums">{v}</dd>
                </React.Fragment>
              )
            )}
          </dl>
        )}
      </Panel>
      <Panel title="Mặt bằng">
        <div className="bg-instrument p-3">
          <RoomPlan
            width={width}
            depth={depth}
            cameras={cams}
            seats={seats.map((s) => ({ ...s, level: levels.get(s.label) }))}
            onPick={
              placing === null
                ? undefined
                : (x, y) => {
                    setCams((cs) =>
                      cs.map((c, j) =>
                        j === placing
                          ? { ...c, x_m: +x.toFixed(2), y_m: +y.toFixed(2) }
                          : c
                      )
                    )
                    setPlacing(null)
                  }
            }
            className={placing !== null ? "cursor-crosshair" : undefined}
          />
        </div>
        <DoriLegend />
      </Panel>
    </div>
  )
}

function EdgeAssign({
  roomId,
  current,
}: {
  roomId: string
  current: string | null
}) {
  const qc = useQueryClient()
  const edges = useEdgeNodes()
  const m = useMutation({
    mutationFn: (id: string | null) =>
      unwrap(
        api.PUT("/api/v1/rooms/{room_id}/edge", {
          params: { path: { room_id: roomId } },
          body: { edge_node_id: id },
        })
      ),
    onSuccess: () => {
      toast.success("Đã cập nhật Edge phụ trách phòng.")
      void qc.invalidateQueries({ queryKey: ["room", roomId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Select
      items={{
        __none__: "Chưa gán Edge",
        ...Object.fromEntries(
          (edges.data ?? []).map((e) => [e.id, `Edge ${e.name}`])
        ),
      }}
      value={current ?? "__none__"}
      onValueChange={(v) => m.mutate(v === "__none__" ? null : String(v))}
    >
      <SelectTrigger className="w-56" aria-label="Edge phụ trách phòng">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectGroup>
          <SelectItem value="__none__">Chưa gán Edge</SelectItem>
          {(edges.data ?? []).map((e) => (
            <SelectItem key={e.id} value={e.id}>
              Edge {e.name}
            </SelectItem>
          ))}
        </SelectGroup>
      </SelectContent>
    </Select>
  )
}
