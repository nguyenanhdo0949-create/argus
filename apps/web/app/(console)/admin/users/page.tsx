"use client"

import {
  CopyIcon,
  KeyIcon,
  LockOpenIcon,
  PlusIcon,
  ShieldSlashIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader } from "@/components/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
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
import { useNow } from "@/hooks/use-now"
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api/client"
import { ROLE } from "@/lib/domain"
import { fmtDateTime, fmtRelative } from "@/lib/format"

type User = Schemas["UserOut"]
type Role = Schemas["Role"]

export default function UsersPage() {
  const qc = useQueryClient()
  const now = useNow(60_000)
  const users = useQuery({
    queryKey: ["users"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/users")),
  })
  const [open, setOpen] = React.useState(false)
  const [secret, setSecret] = React.useState<{
    username: string
    password: string
  } | null>(null)
  const act = useMutation({
    mutationFn: async ({
      u,
      kind,
    }: {
      u: User
      kind: "unlock" | "reset-password" | "reset-mfa" | "toggle"
    }) => {
      const path = { params: { path: { user_id: u.id } } }
      if (kind === "unlock")
        return unwrap(api.POST("/api/v1/admin/users/{user_id}/unlock", path))
      if (kind === "reset-mfa")
        return unwrap(api.POST("/api/v1/admin/users/{user_id}/reset-mfa", path))
      if (kind === "toggle")
        return unwrap(
          api.PATCH("/api/v1/admin/users/{user_id}", {
            ...path,
            body: { is_active: !u.is_active },
          })
        )
      const r = await unwrap(
        api.POST("/api/v1/admin/users/{user_id}/reset-password", path)
      )
      setSecret({ username: u.username, password: r.temporary_password ?? "" })
      return r
    },
    onSuccess: (_, v) => {
      if (v.kind !== "reset-password") toast.success("Đã cập nhật tài khoản.")
      void qc.invalidateQueries({ queryKey: ["users"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Người dùng"
        description="Phân quyền theo vai trò và phạm vi (toàn tổ chức hoặc một điểm thi). Giám thị chỉ thấy phòng được phân công, trong khung giờ trực."
        actions={
          <Button onClick={() => setOpen(true)}>
            <PlusIcon data-icon="inline-start" />
            Thêm người dùng
          </Button>
        }
      />
      {secret && (
        <Alert>
          <AlertTitle>
            Mật khẩu tạm của {secret.username} — chỉ hiển thị một lần
          </AlertTitle>
          <AlertDescription className="flex items-center gap-2">
            <code className="bg-muted px-2 py-1 font-mono">
              {secret.password}
            </code>
            <Button
              size="icon-xs"
              variant="ghost"
              aria-label="Sao chép mật khẩu tạm"
              onClick={() =>
                void navigator.clipboard
                  .writeText(secret.password)
                  .then(() => toast.success("Đã sao chép."))
              }
            >
              <CopyIcon />
            </Button>
            <span>Người dùng phải đổi mật khẩu ở lần đăng nhập kế tiếp.</span>
            <Button
              size="xs"
              variant="ghost"
              className="ml-auto"
              onClick={() => setSecret(null)}
            >
              Ẩn
            </Button>
          </AlertDescription>
        </Alert>
      )}
      <div className="border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Tài khoản</TableHead>
              <TableHead>Họ tên</TableHead>
              <TableHead>Vai trò</TableHead>
              <TableHead>2FA</TableHead>
              <TableHead>Đăng nhập gần nhất</TableHead>
              <TableHead>Trạng thái</TableHead>
              <TableHead className="w-10" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {(users.data ?? []).map((u) => {
              const locked =
                u.locked_until &&
                new Date(String(u.locked_until)).getTime() > now
              return (
                <TableRow key={u.id}>
                  <TableCell className="font-mono">{u.username}</TableCell>
                  <TableCell>{u.full_name}</TableCell>
                  <TableCell className="text-sm">
                    {[
                      ...new Set(
                        (u.grants ?? []).map(
                          (g) =>
                            ROLE[String((g as { role?: string }).role)] ??
                            String((g as { role?: string }).role)
                        )
                      ),
                    ].join(", ") || "—"}
                  </TableCell>
                  <TableCell>
                    {u.mfa_enabled ? (
                      <Badge variant="ok">Bật</Badge>
                    ) : (
                      <Badge variant="outline">Tắt</Badge>
                    )}
                  </TableCell>
                  <TableCell
                    className="text-muted-foreground tabular-nums"
                    title={
                      u.last_login_at
                        ? fmtDateTime(String(u.last_login_at))
                        : undefined
                    }
                  >
                    {u.last_login_at
                      ? fmtRelative(String(u.last_login_at), now)
                      : "Chưa"}
                  </TableCell>
                  <TableCell>
                    {!u.is_active ? (
                      <Badge variant="secondary">Vô hiệu</Badge>
                    ) : locked ? (
                      <Badge variant="high">Đang khóa</Badge>
                    ) : u.must_change_password ? (
                      <Badge variant="medium">Chờ đổi mật khẩu</Badge>
                    ) : (
                      <Badge variant="ok">Hoạt động</Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <DropdownMenu>
                      <DropdownMenuTrigger
                        render={
                          <Button
                            variant="ghost"
                            size="icon-xs"
                            aria-label={`Thao tác với ${u.username}`}
                          />
                        }
                      >
                        ⋯
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end">
                        <DropdownMenuGroup>
                          <DropdownMenuItem
                            onClick={() => act.mutate({ u, kind: "unlock" })}
                          >
                            <LockOpenIcon />
                            Mở khóa đăng nhập
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={() =>
                              act.mutate({ u, kind: "reset-password" })
                            }
                          >
                            <KeyIcon />
                            Cấp mật khẩu tạm
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={() => act.mutate({ u, kind: "reset-mfa" })}
                          >
                            <ShieldSlashIcon />
                            Đặt lại 2FA
                          </DropdownMenuItem>
                          <DropdownMenuItem
                            onClick={() => act.mutate({ u, kind: "toggle" })}
                          >
                            {u.is_active ? "Vô hiệu hóa" : "Kích hoạt lại"}
                          </DropdownMenuItem>
                        </DropdownMenuGroup>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
      <CreateUser
        open={open}
        onOpenChange={setOpen}
        onCreated={(u, pw) => pw && setSecret({ username: u, password: pw })}
      />
    </div>
  )
}

function CreateUser({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  onCreated: (username: string, pw: string | null) => void
}) {
  const qc = useQueryClient()
  const [role, setRole] = React.useState<Role>("PROCTOR")
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/admin/users", {
          body: {
            username: String(f.get("username")).trim(),
            full_name: String(f.get("full_name")).trim(),
            email: String(f.get("email") || "").trim() || null,
            grants: [{ role, scope_type: "org", scope_id: null }],
          },
        })
      ),
    onSuccess: (u) => {
      toast.success(`Đã tạo tài khoản ${u.username}.`)
      void qc.invalidateQueries({ queryKey: ["users"] })
      onOpenChange(false)
      onCreated(u.username, u.temporary_password ?? null)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Thêm người dùng</DialogTitle>
          <DialogDescription>
            Hệ thống sinh mật khẩu tạm mạnh; người dùng phải đổi ở lần đăng nhập
            đầu.
          </DialogDescription>
        </DialogHeader>
        <form
          id="user-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <div className="grid grid-cols-2 gap-3">
              <Field>
                <FieldLabel htmlFor="username">Tài khoản</FieldLabel>
                <Input
                  id="username"
                  name="username"
                  required
                  autoComplete="off"
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="full_name">Họ tên</FieldLabel>
                <Input id="full_name" name="full_name" required />
              </Field>
            </div>
            <Field>
              <FieldLabel htmlFor="email">Email</FieldLabel>
              <Input id="email" name="email" type="email" />
            </Field>
            <Field>
              <FieldLabel>Vai trò</FieldLabel>
              <Select
                items={ROLE}
                value={role}
                onValueChange={(v) => setRole(v as Role)}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {Object.entries(ROLE).map(([k, v]) => (
                      <SelectItem key={k} value={k}>
                        {v}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </Field>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="user-form" disabled={m.isPending}>
            Tạo tài khoản
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
