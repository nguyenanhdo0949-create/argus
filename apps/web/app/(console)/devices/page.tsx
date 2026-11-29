"use client"

import {
  BroadcastIcon,
  CopyIcon,
  CrosshairIcon,
  PlusIcon,
  ProhibitIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { LinkButton } from "@/components/link-button"
import { PageHeader, Panel } from "@/components/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useNow } from "@/hooks/use-now"
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api/client"
import { fmtDateTime, fmtRelative } from "@/lib/format"
import { useEdgeNodes } from "@/lib/queries"

type Edge = Schemas["EdgeOut"]
const ROLE_LABEL = {
  room_front: "Đầu phòng (thấy mặt)",
  room_back: "Cuối phòng",
  desk: "Bàn thi (CBT/từ xa)",
}
type Heartbeat = {
  mode?: string
  execution_provider?: string
  queue_depth?: number
  version?: string
  cameras?: {
    camera_id: string
    fps: number
    status: string
    latency_ms?: number
  }[]
  notes?: string | null
  /** Giờ Core trừ giờ Edge (giây) — Core tính từ mỗi nhịp tim */
  clock_skew_s?: number
}

/** Lệch quá ngưỡng ⇒ máy Edge chưa đồng bộ NTP (trùng CLOCK_SKEW_WARN_S của Core) */
const CLOCK_SKEW_WARN_S = 2

export default function DevicesPage() {
  const now = useNow(10_000)
  const edges = useEdgeNodes()
  const devices = useQuery({
    queryKey: ["devices"],
    queryFn: () => unwrap(api.GET("/api/v1/devices")),
  })
  const rooms = useQuery({
    queryKey: ["rooms"],
    queryFn: () => unwrap(api.GET("/api/v1/rooms")),
  })
  const sites = useQuery({
    queryKey: ["sites"],
    queryFn: () => unwrap(api.GET("/api/v1/sites")),
  })
  const [dialog, setDialog] = React.useState<"edge" | "device" | null>(null)
  const [revoke, setRevoke] = React.useState<Edge | null>(null)
  const roomCode = new Map((rooms.data ?? []).map((r) => [r.id, r.code]))
  const qc = useQueryClient()
  const doRevoke = useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.POST("/api/v1/edge-nodes/{edge_id}/revoke", {
          params: { path: { edge_id: id } },
        })
      ),
    onSuccess: () => {
      toast.success("Đã thu hồi Edge — khóa API vô hiệu ngay lập tức.")
      setRevoke(null)
      void qc.invalidateQueries({ queryKey: ["edge-nodes"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Thiết bị và Edge"
        description="Edge xử lý video tại điểm thi và chỉ gửi sự kiện cùng clip bằng chứng đã băm về trung tâm. Theo dõi sức khỏe, hiệu chuẩn camera và cấp mã kích hoạt."
        actions={
          <>
            <Button
              variant="outline"
              onClick={() => setDialog("device")}
              disabled={!sites.data?.length}
            >
              <PlusIcon data-icon="inline-start" />
              Thêm camera
            </Button>
            <Button
              onClick={() => setDialog("edge")}
              disabled={!sites.data?.length}
            >
              <PlusIcon data-icon="inline-start" />
              Thêm Edge
            </Button>
          </>
        }
      />
      <Panel title="Máy Edge">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Tên</TableHead>
              <TableHead>Trạng thái</TableHead>
              <TableHead>Heartbeat</TableHead>
              <TableHead>Bộ tăng tốc</TableHead>
              <TableHead className="text-right">Hàng đợi</TableHead>
              <TableHead>Camera</TableHead>
              <TableHead>Phiên bản</TableHead>
              <TableHead className="w-10" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {(edges.data ?? []).map((e) => {
              const hb = (e.heartbeat ?? {}) as Heartbeat
              const last = e.last_heartbeat_at
                ? String(e.last_heartbeat_at)
                : null
              const online = !!last && now - new Date(last).getTime() < 60_000
              return (
                <TableRow key={e.id}>
                  <TableCell className="font-mono">{e.name}</TableCell>
                  <TableCell>
                    {e.status === "PENDING" ? (
                      <Badge variant="outline">Chờ kích hoạt</Badge>
                    ) : e.status === "REVOKED" ? (
                      <Badge variant="critical">Đã thu hồi</Badge>
                    ) : online ? (
                      <Badge variant={hb.mode === "DEGRADED" ? "medium" : "ok"}>
                        {hb.mode === "DEGRADED" ? "Suy giảm" : "Trực tuyến"}
                      </Badge>
                    ) : (
                      <Badge variant="high">Mất kết nối</Badge>
                    )}
                  </TableCell>
                  <TableCell
                    className="text-muted-foreground tabular-nums"
                    title={last ? fmtDateTime(last) : undefined}
                  >
                    {last ? fmtRelative(last, now) : "—"}
                    {online &&
                      hb.clock_skew_s !== undefined &&
                      Math.abs(hb.clock_skew_s) > CLOCK_SKEW_WARN_S && (
                        <span
                          className="block text-xs text-sev-medium"
                          title="Giờ máy Edge lệch so với máy chủ — bật đồng bộ NTP (Windows Time / chrony)"
                        >
                          lệch giờ {hb.clock_skew_s > 0 ? "chậm" : "nhanh"}{" "}
                          {Math.abs(hb.clock_skew_s).toLocaleString("vi-VN", {
                            maximumFractionDigits: 1,
                          })}{" "}
                          s
                        </span>
                      )}
                  </TableCell>
                  <TableCell className="font-mono text-xs">
                    {hb.execution_provider?.replace("ExecutionProvider", "") ??
                      "—"}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {hb.queue_depth ?? "—"}
                  </TableCell>
                  <TableCell className="text-xs">
                    {(hb.cameras ?? []).map((c) => (
                      <span
                        key={c.camera_id}
                        className="mr-2 inline-flex items-center gap-1"
                      >
                        <span
                          className={
                            c.status === "OK"
                              ? "size-1.5 bg-ok"
                              : c.status === "TAMPERED"
                                ? "size-1.5 bg-sev-critical"
                                : "size-1.5 bg-sev-medium"
                          }
                          aria-hidden
                        />
                        <span className="font-mono">
                          {c.camera_id.slice(0, 6)}
                        </span>
                        <span className="text-muted-foreground tabular-nums">
                          {c.fps.toFixed(1)} fps
                        </span>
                      </span>
                    ))}
                  </TableCell>
                  <TableCell className="font-mono text-xs">
                    {e.version ?? "—"}
                  </TableCell>
                  <TableCell>
                    {e.status !== "REVOKED" && (
                      <Button
                        variant="ghost"
                        size="icon-xs"
                        aria-label={`Thu hồi Edge ${e.name}`}
                        onClick={() => setRevoke(e)}
                      >
                        <ProhibitIcon />
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </Panel>
      <Panel title="Camera và thiết bị">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Tên</TableHead>
              <TableHead>Loại</TableHead>
              <TableHead>Phòng</TableHead>
              <TableHead>Vai trò</TableHead>
              <TableHead>Nguồn</TableHead>
              <TableHead>Trạng thái</TableHead>
              <TableHead className="w-36" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {(devices.data ?? []).map((d) => (
              <TableRow key={d.id}>
                <TableCell className="font-mono">{d.name}</TableCell>
                <TableCell>{d.kind}</TableCell>
                <TableCell>
                  {d.room_id ? (roomCode.get(d.room_id) ?? "—") : "—"}
                </TableCell>
                <TableCell>{d.role}</TableCell>
                <TableCell
                  className="max-w-48 truncate font-mono text-xs"
                  title="Địa chỉ nguồn được mã hóa trong CSDL; chỉ hiện phần che"
                >
                  {d.source_hint ?? d.stream_path ?? "—"}
                </TableCell>
                <TableCell>
                  <Badge
                    variant={
                      d.status === "OK"
                        ? "ok"
                        : d.status === "TAMPERED"
                          ? "critical"
                          : "outline"
                    }
                  >
                    {d.status}
                  </Badge>
                </TableCell>
                <TableCell>
                  <div className="flex gap-2">
                    {d.kind === "camera" && d.room_id && (
                      <LinkButton
                        size="xs"
                        variant="outline"
                        href={`/devices/${d.id}/calibrate`}
                      >
                        <CrosshairIcon data-icon="inline-start" />
                        Hiệu chuẩn
                      </LinkButton>
                    )}
                    {d.kind === "camera" && d.stream_path && (
                      <LinkButton
                        size="xs"
                        variant="outline"
                        href={`/devices/${d.id}/capture`}
                      >
                        <BroadcastIcon data-icon="inline-start" />
                        Phát từ trình duyệt
                      </LinkButton>
                    )}
                  </div>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Panel>
      <EdgeDialog
        open={dialog === "edge"}
        onOpenChange={(v) => setDialog(v ? "edge" : null)}
        sites={sites.data ?? []}
        rooms={rooms.data ?? []}
      />
      <DeviceDialog
        open={dialog === "device"}
        onOpenChange={(v) => setDialog(v ? "device" : null)}
        sites={sites.data ?? []}
        rooms={rooms.data ?? []}
      />
      <AlertDialog open={!!revoke} onOpenChange={(o) => !o && setRevoke(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Thu hồi Edge {revoke?.name}?</AlertDialogTitle>
            <AlertDialogDescription>
              Khóa API của máy này bị vô hiệu ngay. Sự kiện chưa gửi vẫn nằm
              trong bộ đệm của máy và cần kích hoạt lại để gửi tiếp.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Hủy</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => revoke && doRevoke.mutate(revoke.id)}
            >
              Thu hồi
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}

function EdgeDialog({
  open,
  onOpenChange,
  sites,
  rooms,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  sites: { id: string; name: string }[]
  rooms: { id: string; code: string; site_id: string }[]
}) {
  const qc = useQueryClient()
  const [site, setSite] = React.useState("")
  const [picked, setPicked] = React.useState<Set<string>>(new Set())
  const [created, setCreated] = React.useState<
    Schemas["EdgeCreatedOut"] | null
  >(null)
  const siteId = site || sites[0]?.id
  const m = useMutation({
    mutationFn: (name: string) =>
      unwrap(
        api.POST("/api/v1/edge-nodes", {
          body: { site_id: siteId, name, room_ids: [...picked] },
        })
      ),
    onSuccess: (e) => {
      setCreated(e)
      void qc.invalidateQueries({ queryKey: ["edge-nodes"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const close = (v: boolean) => {
    onOpenChange(v)
    if (!v) {
      setCreated(null)
      setPicked(new Set())
    }
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Thêm máy Edge</DialogTitle>
          <DialogDescription>
            Mã kích hoạt dùng một lần, hiệu lực 24 giờ và chỉ hiển thị một lần.
          </DialogDescription>
        </DialogHeader>
        {created ? (
          <Alert>
            <AlertTitle>Mã kích hoạt cho Edge {created.name}</AlertTitle>
            <AlertDescription className="flex flex-col gap-2">
              <span className="flex items-center gap-2">
                <code className="bg-muted px-2 py-1 font-mono text-base tracking-widest">
                  {created.activation_code}
                </code>
                <Button
                  size="icon-xs"
                  variant="ghost"
                  aria-label="Sao chép mã"
                  onClick={() =>
                    void navigator.clipboard
                      .writeText(created.activation_code)
                      .then(() => toast.success("Đã sao chép mã kích hoạt."))
                  }
                >
                  <CopyIcon />
                </Button>
              </span>
              <span>Trên máy Edge chạy:</span>
              <code className="bg-muted px-2 py-1 font-mono text-xs">
                argus-edge activate {created.activation_code}
              </code>
            </AlertDescription>
          </Alert>
        ) : (
          <form
            id="edge-form"
            onSubmit={(e) => {
              e.preventDefault()
              m.mutate(String(new FormData(e.currentTarget).get("name")).trim())
            }}
          >
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="ename">Tên máy</FieldLabel>
                <Input
                  id="ename"
                  name="name"
                  required
                  pattern="[A-Za-z0-9_.\-]+"
                  placeholder="edge-a1"
                />
                <FieldDescription>
                  Chữ không dấu, số, dấu gạch.
                </FieldDescription>
              </Field>
              <Field>
                <FieldLabel>Điểm thi</FieldLabel>
                <Select
                  items={Object.fromEntries(sites.map((s) => [s.id, s.name]))}
                  value={siteId}
                  onValueChange={(v) => setSite(String(v))}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {sites.map((s) => (
                        <SelectItem key={s.id} value={s.id}>
                          {s.name}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
              <Field>
                <FieldLabel>Phòng phụ trách</FieldLabel>
                <div className="grid grid-cols-3 gap-2">
                  {rooms
                    .filter((r) => r.site_id === siteId)
                    .map((r) => (
                      <label
                        key={r.id}
                        className="flex items-center gap-2 text-sm"
                      >
                        <Checkbox
                          checked={picked.has(r.id)}
                          onCheckedChange={(v) => {
                            const n = new Set(picked)
                            if (v) n.add(r.id)
                            else n.delete(r.id)
                            setPicked(n)
                          }}
                        />
                        {r.code}
                      </label>
                    ))}
                </div>
              </Field>
            </FieldGroup>
          </form>
        )}
        <DialogFooter>
          {created ? (
            <Button onClick={() => close(false)}>Đã lưu mã</Button>
          ) : (
            <>
              <Button variant="ghost" onClick={() => close(false)}>
                Hủy
              </Button>
              <Button type="submit" form="edge-form" disabled={m.isPending}>
                Tạo mã kích hoạt
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function DeviceDialog({
  open,
  onOpenChange,
  sites,
  rooms,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  sites: { id: string; name: string }[]
  rooms: { id: string; code: string; site_id: string }[]
}) {
  const qc = useQueryClient()
  const [site, setSite] = React.useState("")
  const [room, setRoom] = React.useState("")
  const [role, setRole] = React.useState("room_front")
  const siteId = site || sites[0]?.id
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/devices", {
          body: {
            site_id: siteId,
            room_id: room || null,
            kind: "camera",
            name: String(f.get("name")).trim(),
            role,
            source_uri: String(f.get("uri") || "").trim() || null,
            stream_path: String(f.get("path") || "").trim() || null,
          },
        })
      ),
    onSuccess: () => {
      toast.success(
        "Đã thêm camera. Địa chỉ nguồn (có thể chứa mật khẩu) được mã hóa khi lưu."
      )
      void qc.invalidateQueries({ queryKey: ["devices"] })
      onOpenChange(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Thêm camera</DialogTitle>
          <DialogDescription>
            Camera IP (RTSP/ONVIF) hoặc điện thoại đẩy luồng WHIP.
          </DialogDescription>
        </DialogHeader>
        <form
          id="dev-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <div className="grid grid-cols-2 gap-3">
              <Field>
                <FieldLabel htmlFor="dname">Tên</FieldLabel>
                <Input
                  id="dname"
                  name="name"
                  required
                  pattern="[A-Za-z0-9_.\-]+"
                  placeholder="cam-a101-front"
                />
              </Field>
              <Field>
                <FieldLabel>Vai trò</FieldLabel>
                <Select
                  items={ROLE_LABEL}
                  value={role}
                  onValueChange={(v) => setRole(String(v))}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      <SelectItem value="room_front">
                        Đầu phòng (thấy mặt)
                      </SelectItem>
                      <SelectItem value="room_back">Cuối phòng</SelectItem>
                      <SelectItem value="desk">Bàn thi (CBT/từ xa)</SelectItem>
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Field>
                <FieldLabel>Điểm thi</FieldLabel>
                <Select
                  items={Object.fromEntries(sites.map((s) => [s.id, s.name]))}
                  value={siteId}
                  onValueChange={(v) => setSite(String(v))}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {sites.map((s) => (
                        <SelectItem key={s.id} value={s.id}>
                          {s.name}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
              <Field>
                <FieldLabel>Phòng</FieldLabel>
                <Select
                  items={{
                    __none__: "Chưa gắn phòng",
                    ...Object.fromEntries(rooms.map((r) => [r.id, r.code])),
                  }}
                  value={room || "__none__"}
                  onValueChange={(v) =>
                    setRoom(v === "__none__" ? "" : String(v))
                  }
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      <SelectItem value="__none__">Chưa gắn phòng</SelectItem>
                      {rooms
                        .filter((r) => r.site_id === siteId)
                        .map((r) => (
                          <SelectItem key={r.id} value={r.id}>
                            {r.code}
                          </SelectItem>
                        ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
            </div>
            <Field>
              <FieldLabel htmlFor="uri">Địa chỉ nguồn RTSP</FieldLabel>
              <Input
                id="uri"
                name="uri"
                placeholder="rtsp://user:pass@10.0.0.21:554/stream1"
              />
              <FieldDescription>
                Mã hóa AES-256-GCM khi lưu; giao diện chỉ hiện dạng đã che mật
                khẩu.
              </FieldDescription>
            </Field>
            <Field>
              <FieldLabel htmlFor="path">Đường dẫn luồng (MediaMTX)</FieldLabel>
              <Input
                id="path"
                name="path"
                placeholder="site1/a101/front"
                className="font-mono"
              />
            </Field>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="dev-form" disabled={m.isPending}>
            Thêm camera
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
