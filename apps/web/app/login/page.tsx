"use client"

import { ArrowClockwiseIcon, ShieldCheckIcon } from "@phosphor-icons/react"
import { useRouter, useSearchParams } from "next/navigation"
import * as React from "react"

import { SeatScan } from "@/components/brand/seat-scan"
import { Wordmark } from "@/components/brand/wordmark"
import { Alert, AlertDescription } from "@/components/ui/alert"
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
import { Spinner } from "@/components/ui/spinner"
import { errorMessage } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"

export default function LoginPage() {
  return (
    <React.Suspense>
      <Login />
    </React.Suspense>
  )
}

function Login() {
  const { login, verifyMfa, status } = useAuth()
  const router = useRouter()
  const params = useSearchParams()
  const next = params.get("next") || "/"
  const [step, setStep] = React.useState<"password" | "mfa">("password")
  const [mfaToken, setMfaToken] = React.useState("")
  const [code, setCode] = React.useState("")
  const [error, setError] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)

  React.useEffect(() => {
    if (status === "authenticated")
      router.replace(next.startsWith("/") ? next : "/")
  }, [status, next, router])

  async function onPassword(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true)
    setError(null)
    try {
      const r = await login(
        String(f.get("org")).trim(),
        String(f.get("username")).trim(),
        String(f.get("password"))
      )
      if (r.kind === "mfa") {
        setMfaToken(r.mfaToken)
        setStep("mfa")
      }
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function onMfa(value = code) {
    setBusy(true)
    setError(null)
    try {
      await verifyMfa(mfaToken, value)
    } catch (err) {
      setError(errorMessage(err))
      setCode("")
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="grid min-h-svh lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      <section
        className="relative hidden flex-col justify-between overflow-hidden border-r bg-sidebar p-10 lg:flex"
        aria-hidden="true"
      >
        <Wordmark />
        <SeatScan className="mx-auto w-full max-w-md" />
        <div className="flex max-w-md flex-col gap-2">
          <p className="text-lg font-medium text-foreground">
            Mỗi cảnh báo đều có bằng chứng, mỗi bằng chứng đều kiểm chứng được.
          </p>
          <p className="text-sm text-muted-foreground">
            Video được xử lý tại điểm thi. Chỉ sự kiện và đoạn clip đã băm
            SHA-256 được gửi về để hội đồng xem xét.
          </p>
        </div>
      </section>

      <section className="flex items-center justify-center px-4 py-12">
        <div className="flex w-full max-w-sm flex-col gap-8">
          <div className="lg:hidden">
            <Wordmark />
          </div>
          {step === "password" ? (
            <form
              // method="post": nếu gửi trước khi JavaScript chạy, mật khẩu đi trong thân yêu cầu — không lên URL/lịch sử/nhật ký
              method="post"
              onSubmit={onPassword}
              className="flex flex-col gap-6"
              noValidate
            >
              <div className="flex flex-col gap-1">
                <h1 className="text-2xl font-semibold">Đăng nhập</h1>
                <p className="text-sm text-muted-foreground">
                  Dùng tài khoản do quản trị tổ chức cấp.
                </p>
              </div>
              {error && (
                <Alert variant="destructive" role="alert">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <FieldGroup>
                <Field>
                  <FieldLabel htmlFor="org">Mã tổ chức</FieldLabel>
                  <Input
                    id="org"
                    name="org"
                    defaultValue="DEMO"
                    autoComplete="organization"
                    required
                    className="uppercase"
                  />
                </Field>
                <Field>
                  <FieldLabel htmlFor="username">Tên đăng nhập</FieldLabel>
                  <Input
                    id="username"
                    name="username"
                    autoComplete="username"
                    required
                    autoFocus
                  />
                </Field>
                <Field>
                  <FieldLabel htmlFor="password">Mật khẩu</FieldLabel>
                  <Input
                    id="password"
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    required
                  />
                  <FieldDescription>
                    Nhập sai nhiều lần sẽ bị khóa tạm thời, thời gian khóa tăng
                    dần.
                  </FieldDescription>
                </Field>
              </FieldGroup>
              <Button type="submit" size="lg" disabled={busy}>
                {busy ? <Spinner data-icon="inline-start" /> : null}
                Đăng nhập
              </Button>
            </form>
          ) : (
            <form
              method="post"
              className="flex flex-col gap-6"
              onSubmit={(e) => {
                e.preventDefault()
                void onMfa()
              }}
            >
              <div className="flex flex-col gap-1">
                <h1 className="flex items-center gap-2 text-2xl font-semibold">
                  <ShieldCheckIcon className="text-primary" aria-hidden />
                  Xác thực hai lớp
                </h1>
                <p className="text-sm text-muted-foreground">
                  Nhập mã 6 số trong ứng dụng xác thực của bạn.
                </p>
              </div>
              {error && (
                <Alert variant="destructive" role="alert">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <Field>
                <FieldLabel htmlFor="otp" className="sr-only">
                  Mã xác thực
                </FieldLabel>
                <InputOTP
                  id="otp"
                  maxLength={6}
                  value={code}
                  onChange={(v) => {
                    setCode(v)
                    if (v.length === 6) void onMfa(v)
                  }}
                  autoFocus
                >
                  <InputOTPGroup>
                    {[0, 1, 2, 3, 4, 5].map((i) => (
                      <InputOTPSlot key={i} index={i} />
                    ))}
                  </InputOTPGroup>
                </InputOTP>
              </Field>
              <div className="flex gap-2">
                <Button
                  type="submit"
                  size="lg"
                  disabled={busy || code.length < 6}
                  className="flex-1"
                >
                  {busy ? <Spinner data-icon="inline-start" /> : null}
                  Xác thực
                </Button>
                <Button
                  type="button"
                  size="lg"
                  variant="ghost"
                  onClick={() => setStep("password")}
                >
                  <ArrowClockwiseIcon data-icon="inline-start" />
                  Quay lại
                </Button>
              </div>
            </form>
          )}
          <p className="text-xs text-muted-foreground">
            Phiên đăng nhập hết hạn sau 15 phút không hoạt động và được gia hạn
            tự động khi bạn đang dùng.
          </p>
        </div>
      </section>
    </main>
  )
}
