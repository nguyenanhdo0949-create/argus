"use client"

import { ShieldCheckIcon } from "@phosphor-icons/react"
import { useMutation } from "@tanstack/react-query"
import QRCode from "qrcode"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader, Panel } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  InputOTP,
  InputOTPGroup,
  InputOTPSlot,
} from "@/components/ui/input-otp"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { api, errorMessage, refreshAccessToken, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { ROLE } from "@/lib/domain"

export default function AccountPage() {
  const { user } = useAuth()
  const [setup, setSetup] = React.useState<{
    secret: string
    qr: string
  } | null>(null)
  const [code, setCode] = React.useState("")
  const [mfaOn, setMfaOn] = React.useState(user?.mfa_enabled ?? false)
  const begin = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/auth/mfa/setup")),
    onSuccess: async (r) =>
      setSetup({
        secret: r.secret,
        qr: await QRCode.toDataURL(r.otpauth_uri, { margin: 1, width: 192 }),
      }),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const enable = useMutation({
    mutationFn: (c: string) =>
      unwrap(api.POST("/api/v1/auth/mfa/enable", { body: { code: c } })),
    onSuccess: () => {
      toast.success(
        "Đã bật xác thực hai lớp. Lần đăng nhập sau cần mã từ ứng dụng."
      )
      setSetup(null)
      setMfaOn(true)
      void refreshAccessToken() // phiên mới không còn hạn chế "chưa bật MFA"
    },
    onError: (e) => {
      toast.error(errorMessage(e))
      setCode("")
    },
  })
  const pw = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/auth/password", {
          body: {
            current_password: String(f.get("cur")),
            new_password: String(f.get("new")),
          },
        })
      ),
    onSuccess: () => {
      toast.success("Đã đổi mật khẩu. Các phiên đăng nhập khác đã bị thu hồi.")
      void refreshAccessToken() // phiên mới không còn hạn chế "mật khẩu tạm"
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  if (!user) return null
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Tài khoản và bảo mật"
        description={`${user.full_name} (${user.username}) — ${user.org_name}`}
      />
      {(user.must_change_password || user.mfa_setup_required) && (
        <Alert variant="destructive">
          <ShieldCheckIcon />
          <AlertTitle>Cần hoàn tất trước khi dùng hệ thống</AlertTitle>
          <AlertDescription>
            {user.must_change_password && (
              <p>
                Tài khoản đang dùng mật khẩu tạm do quản trị cấp — hãy đặt mật
                khẩu mới.
              </p>
            )}
            {user.mfa_setup_required && (
              <p>
                Vai trò của bạn bắt buộc bật xác thực hai lớp — quét mã bằng ứng
                dụng xác thực rồi nhập mã 6 số.
              </p>
            )}
            <p>Các chức năng khác sẽ mở ngay sau khi hoàn tất.</p>
          </AlertDescription>
        </Alert>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <Panel title="Vai trò và quyền">
          <div className="flex flex-wrap gap-2">
            {user.grants.map((g, i) => (
              <Badge key={i} variant="secondary">
                {ROLE[g.role] ?? g.role}{" "}
                {g.scope_type === "site" ? "(một điểm thi)" : "(toàn tổ chức)"}
              </Badge>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            {user.permissions.length} quyền hiệu lực. Quyền được tính lại mỗi
            lần làm mới phiên.
          </p>
        </Panel>
        <Panel title="Xác thực hai lớp (TOTP)">
          {mfaOn ? (
            <p className="flex items-center gap-2 text-sm text-ok">
              <ShieldCheckIcon /> Đang bật. Liên hệ quản trị viên nếu mất thiết
              bị xác thực.
            </p>
          ) : setup ? (
            <div className="flex flex-col gap-3">
              <p className="text-sm text-muted-foreground">
                Quét mã bằng ứng dụng xác thực (Google Authenticator, Microsoft
                Authenticator…), rồi nhập mã 6 số để xác nhận.
              </p>
              {/* eslint-disable-next-line @next/next/no-img-element -- QR sinh cục bộ dạng data URL */}
              <img
                src={setup.qr}
                alt="Mã QR cấu hình ứng dụng xác thực"
                className="size-48 border bg-white p-1"
              />
              <p className="font-mono text-xs break-all text-muted-foreground">
                Khóa nhập tay: {setup.secret}
              </p>
              <InputOTP
                maxLength={6}
                value={code}
                onChange={(v) => {
                  setCode(v)
                  if (v.length === 6) enable.mutate(v)
                }}
                aria-label="Mã xác thực 6 số"
              >
                <InputOTPGroup>
                  {[0, 1, 2, 3, 4, 5].map((i) => (
                    <InputOTPSlot key={i} index={i} />
                  ))}
                </InputOTPGroup>
              </InputOTP>
            </div>
          ) : (
            <>
              <p className="text-sm text-muted-foreground">
                Khuyến nghị bắt buộc cho trưởng điểm thi, hội đồng và quản trị
                viên.
              </p>
              <Button
                className="self-start"
                onClick={() => begin.mutate()}
                disabled={begin.isPending}
              >
                Bật xác thực hai lớp
              </Button>
            </>
          )}
        </Panel>
        <Panel title="Đổi mật khẩu">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              pw.mutate(new FormData(e.currentTarget))
              e.currentTarget.reset()
            }}
          >
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="cur">Mật khẩu hiện tại</FieldLabel>
                <Input
                  id="cur"
                  name="cur"
                  type="password"
                  autoComplete="current-password"
                  required
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="new">Mật khẩu mới</FieldLabel>
                <Input
                  id="new"
                  name="new"
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={12}
                />
                <FieldDescription>
                  Tối thiểu 12 ký tự; không chứa tên đăng nhập hay từ dễ đoán.
                </FieldDescription>
              </Field>
              <Button
                type="submit"
                className="self-start"
                disabled={pw.isPending}
              >
                Đổi mật khẩu
              </Button>
            </FieldGroup>
          </form>
        </Panel>
      </div>
    </div>
  )
}
