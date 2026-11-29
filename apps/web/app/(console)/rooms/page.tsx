"use client"

import { PlusIcon } from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useRouter } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldGroup, FieldLabel } from "@/components/ui/field"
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
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"

const MODE: Record<string, string> = {
  HALL: "Phòng thi giấy",
  CBT: "Phòng máy",
  REMOTE: "Từ xa",
}

export default function RoomsPage() {
  const router = useRouter()
  const { can } = useAuth()
  const sites = useQuery({
    queryKey: ["sites"],
    queryFn: () => unwrap(api.GET("/api/v1/sites")),
  })
  const rooms = useQuery({
    queryKey: ["rooms"],
    queryFn: () => unwrap(api.GET("/api/v1/rooms")),
  })
  const [dialog, setDialog] = React.useState<"site" | "room" | null>(null)
  const siteName = new Map((sites.data ?? []).map((s) => [s.id, s.name]))
  const manage = can("org.manage") || can("device.manage")
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Phòng thi"
        description="Khai báo điểm thi và phòng, sinh sơ đồ ghế theo kích thước thật, kiểm tra độ phủ camera theo chuẩn DORI trước khi lắp đặt."
        actions={
          manage && (
            <>
              <Button variant="outline" onClick={() => setDialog("site")}>
                <PlusIcon data-icon="inline-start" />
                Thêm điểm thi
              </Button>
              <Button
                onClick={() => setDialog("room")}
                disabled={!sites.data?.length}
              >
                <PlusIcon data-icon="inline-start" />
                Thêm phòng
              </Button>
            </>
          )
        }
      />
      <div className="border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-28">Mã</TableHead>
              <TableHead>Tên phòng</TableHead>
              <TableHead>Điểm thi</TableHead>
              <TableHead>Loại</TableHead>
              <TableHead className="text-right">Kích thước</TableHead>
              <TableHead className="text-right">Số ghế</TableHead>
              <TableHead>Edge</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(rooms.data ?? []).map((r) => (
              <TableRow
                key={r.id}
                tabIndex={0}
                className="cursor-pointer"
                onClick={() => router.push(`/rooms/${r.id}`)}
                onKeyDown={(e) =>
                  e.key === "Enter" && router.push(`/rooms/${r.id}`)
                }
              >
                <TableCell className="font-mono">{r.code}</TableCell>
                <TableCell className="font-medium">{r.name}</TableCell>
                <TableCell>{siteName.get(r.site_id) ?? "—"}</TableCell>
                <TableCell>{MODE[r.mode] ?? r.mode}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {r.width_m} × {r.depth_m} m
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {r.seat_count}
                </TableCell>
                <TableCell className="text-sm text-muted-foreground">
                  {r.edge_node_id ? "Đã gán" : "Chưa gán"}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <SiteDialog
        open={dialog === "site"}
        onOpenChange={(v) => setDialog(v ? "site" : null)}
      />
      <RoomDialog
        open={dialog === "room"}
        sites={sites.data ?? []}
        onOpenChange={(v) => setDialog(v ? "room" : null)}
        onCreated={(id) => router.push(`/rooms/${id}`)}
      />
    </div>
  )
}

function SiteDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
}) {
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/sites", {
          body: {
            code: String(f.get("code")).trim(),
            name: String(f.get("name")).trim(),
            address: String(f.get("addr") || "") || null,
          },
        })
      ),
    onSuccess: () => {
      toast.success("Đã thêm điểm thi.")
      void qc.invalidateQueries({ queryKey: ["sites"] })
      onOpenChange(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Thêm điểm thi</DialogTitle>
          <DialogDescription>
            Điểm thi gom các phòng dùng chung một máy Edge và mạng nội bộ.
          </DialogDescription>
        </DialogHeader>
        <form
          id="site-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <div className="grid grid-cols-[8rem_1fr] gap-3">
              <Field>
                <FieldLabel htmlFor="scode">Mã</FieldLabel>
                <Input id="scode" name="code" required />
              </Field>
              <Field>
                <FieldLabel htmlFor="sname">Tên</FieldLabel>
                <Input id="sname" name="name" required />
              </Field>
            </div>
            <Field>
              <FieldLabel htmlFor="addr">Địa chỉ</FieldLabel>
              <Input id="addr" name="addr" />
            </Field>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="site-form" disabled={m.isPending}>
            Thêm điểm thi
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function RoomDialog({
  open,
  sites,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  sites: { id: string; name: string }[]
  onOpenChange: (v: boolean) => void
  onCreated: (id: string) => void
}) {
  const qc = useQueryClient()
  const [site, setSite] = React.useState<string>("")
  const [mode, setMode] = React.useState<"HALL" | "CBT" | "REMOTE">("HALL")
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/rooms", {
          body: {
            site_id: site || sites[0]?.id,
            code: String(f.get("code")).trim(),
            name: String(f.get("name")).trim(),
            mode,
            width_m: Number(f.get("w")),
            depth_m: Number(f.get("d")),
          },
        })
      ),
    onSuccess: (r) => {
      toast.success(`Đã thêm phòng ${r.code}. Tiếp theo: sinh sơ đồ ghế.`)
      void qc.invalidateQueries({ queryKey: ["rooms"] })
      onOpenChange(false)
      onCreated(r.id)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Thêm phòng thi</DialogTitle>
          <DialogDescription>
            Kích thước thật (mét) dùng để vẽ sơ đồ và tính độ phủ camera.
          </DialogDescription>
        </DialogHeader>
        <form
          id="room-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <Field>
              <FieldLabel>Điểm thi</FieldLabel>
              <Select
                items={Object.fromEntries(sites.map((s) => [s.id, s.name]))}
                value={site || sites[0]?.id}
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
            <div className="grid grid-cols-[8rem_1fr] gap-3">
              <Field>
                <FieldLabel htmlFor="rcode">Mã phòng</FieldLabel>
                <Input id="rcode" name="code" required />
              </Field>
              <Field>
                <FieldLabel htmlFor="rname">Tên phòng</FieldLabel>
                <Input id="rname" name="name" required />
              </Field>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <Field>
                <FieldLabel>Loại</FieldLabel>
                <Select
                  items={MODE}
                  value={mode}
                  onValueChange={(v) => setMode(v as typeof mode)}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {Object.entries(MODE).map(([k, v]) => (
                        <SelectItem key={k} value={k}>
                          {v}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
              <Field>
                <FieldLabel htmlFor="w">Rộng (m)</FieldLabel>
                <Input
                  id="w"
                  name="w"
                  type="number"
                  step="0.1"
                  min={2}
                  defaultValue={8}
                  required
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="d">Sâu (m)</FieldLabel>
                <Input
                  id="d"
                  name="d"
                  type="number"
                  step="0.1"
                  min={2}
                  defaultValue={10}
                  required
                />
              </Field>
            </div>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="room-form" disabled={m.isPending}>
            Thêm phòng
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
