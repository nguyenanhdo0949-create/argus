"use client"

/**
 * Ứng dụng thi trên trình duyệt (CBT/Remote — chế độ "nhẹ", không cần cài đặt).
 *
 * Luồng: giám thị cấp đường dẫn (sau check-in) → thí sinh mở trên máy thi → kiểm tra trước giờ thi →
 * "Bắt đầu làm bài" (toàn màn hình) → phiếu trả lời tự lưu → "Nộp bài" (khóa phiếu).
 * Trong giờ thi, ứng dụng ghi nhận và gửi về hội đồng thi các thao tác rời bài thi (thoát toàn màn
 * hình, chuyển cửa sổ/tab, dán khối văn bản lớn, chụp màn hình, thêm màn hình) và thống kê nhịp gõ —
 * thí sinh được thông báo rõ trước khi bắt đầu. Không chụp màn hình, không ghi nội dung gõ.
 */
import {
  ArrowsOutIcon,
  CheckCircleIcon,
  CloudCheckIcon,
  CloudSlashIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import * as React from "react"

import { Wordmark } from "@/components/brand/wordmark"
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
import { Kbd } from "@/components/ui/kbd"
import { Spinner } from "@/components/ui/spinner"
import { useNow } from "@/hooks/use-now"
import { errorMessage, unwrap } from "@/lib/api/client"
import {
  type ExamMe,
  KeystrokeProfiler,
  TelemetryQueue,
  examApi,
  isExtendedScreen,
  readExamToken,
  stripTokenFromUrl,
} from "@/lib/exam-client"
import { fmtClock, fmtTime } from "@/lib/format"
import { cn } from "@/lib/utils"

const LETTERS = "ABCDEFGH"
let tokenSnapshot: string | null | undefined

/** Dán đường dẫn mới vào tab đang mở chỉ đổi phần "#" (không tải lại trang) ⇒ đọc lại token. */
function subscribeHash(onChange: () => void) {
  const handler = () => {
    tokenSnapshot = undefined
    onChange()
  }
  window.addEventListener("hashchange", handler)
  return () => window.removeEventListener("hashchange", handler)
}

function useExamToken(): string | null {
  return React.useSyncExternalStore(
    subscribeHash,
    () => {
      if (tokenSnapshot === undefined) tokenSnapshot = readExamToken()
      return tokenSnapshot
    },
    () => null
  )
}

export default function ExamPage() {
  const token = useExamToken()
  React.useEffect(() => stripTokenFromUrl(), [token])
  const me = useQuery({
    queryKey: ["exam-me", token],
    queryFn: () => unwrap(examApi.GET("/api/v1/exam-client/me")),
    enabled: !!token,
    retry: 1,
    refetchInterval: (q) =>
      q.state.data &&
      q.state.data.session_status !== "IN_PROGRESS" &&
      !q.state.data.submitted_at
        ? 15_000
        : false,
  })
  if (!token) {
    return (
      <Screen>
        <Notice
          icon={
            <WarningCircleIcon
              className="size-10 text-sev-medium"
              weight="duotone"
            />
          }
          title="Chưa có đường dẫn vào bài thi"
        >
          Mở đúng đường dẫn hoặc quét mã QR do giám thị cung cấp sau khi bạn
          điểm danh. Mỗi đường dẫn chỉ dùng cho một thí sinh.
        </Notice>
      </Screen>
    )
  }
  if (me.isPending) {
    return (
      <Screen>
        <div className="flex items-center gap-3 text-lg text-muted-foreground">
          <Spinner /> Đang tải thông tin bài thi…
        </div>
      </Screen>
    )
  }
  if (me.isError) {
    return (
      <Screen>
        <Notice
          icon={
            <WarningCircleIcon
              className="size-10 text-sev-high"
              weight="duotone"
            />
          }
          title="Không mở được bài thi"
        >
          {errorMessage(me.error)}. Đường dẫn có thể đã hết hạn — hãy báo giám
          thị để được cấp lại.
        </Notice>
      </Screen>
    )
  }
  return <ExamFlow me={me.data} />
}

function Screen({ children }: { children: React.ReactNode }) {
  return (
    <main className="theme-paper flex min-h-svh flex-col items-center justify-center bg-background p-6 text-foreground">
      {children}
    </main>
  )
}

function Notice({
  icon,
  title,
  children,
}: {
  icon: React.ReactNode
  title: string
  children: React.ReactNode
}) {
  return (
    <div className="flex max-w-lg flex-col items-center gap-4 text-center">
      {icon}
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      <p className="text-base text-muted-foreground">{children}</p>
    </div>
  )
}

type Phase = "brief" | "exam" | "submitted"

function ExamFlow({ me }: { me: ExamMe }) {
  const [phase, setPhase] = React.useState<Phase>(
    me.submitted_at ? "submitted" : "brief"
  )
  const [submittedAt, setSubmittedAt] = React.useState<string | null>(
    me.submitted_at ?? null
  )
  const [answered, setAnswered] = React.useState(
    me.answers.filter((a) => a >= 0).length
  )
  const telemetry = React.useMemo(() => new TelemetryQueue(), [])

  if (phase === "submitted") {
    return (
      <Screen>
        <Notice
          icon={
            <CheckCircleIcon
              className="size-12 text-primary"
              weight="duotone"
            />
          }
          title="Đã nộp bài"
        >
          Bài của thí sinh {me.candidate_code} đã được ghi nhận lúc{" "}
          {fmtTime(submittedAt)} với {answered}/{me.question_count} câu đã trả
          lời. Bạn có thể rời khỏi máy theo hướng dẫn của giám thị.
        </Notice>
      </Screen>
    )
  }
  if (phase === "brief")
    return (
      <Brief me={me} onStart={() => setPhase("exam")} telemetry={telemetry} />
    )
  return (
    <AnswerSheet
      me={me}
      telemetry={telemetry}
      onSubmitted={(at, n) => {
        setSubmittedAt(at)
        setAnswered(n)
        setPhase("submitted")
      }}
    />
  )
}

function Brief({
  me,
  onStart,
  telemetry,
}: {
  me: ExamMe
  onStart: () => void
  telemetry: TelemetryQueue
}) {
  const now = useNow(1000)
  const started = me.session_status === "IN_PROGRESS"
  const toStart = (new Date(me.starts_at).getTime() - now) / 1000
  const extended = typeof window === "undefined" ? null : isExtendedScreen()
  const fullscreenOk =
    typeof document !== "undefined" && !!document.fullscreenEnabled
  const begin = () => {
    // Không chờ Promise: một số trình duyệt nhúng/kiosk không bao giờ trả lời ⇒ không được chặn thí sinh
    // vào bài; trạng thái toàn màn hình thực tế được theo dõi bằng sự kiện fullscreenchange.
    document.documentElement
      .requestFullscreen?.()
      .catch(() =>
        telemetry.push("fullscreen_exit", { reason: "request_denied" })
      )
    if (extended) telemetry.push("multi_screen", { at_start: true })
    onStart()
  }
  return (
    <main className="theme-paper min-h-svh bg-background text-foreground">
      <div className="mx-auto flex max-w-3xl flex-col gap-8 px-6 py-12">
        <Wordmark />
        <header className="flex flex-col gap-2">
          <p className="text-sm text-muted-foreground">
            Ca {me.session_code} · Phòng {me.room_code} · Ghế {me.seat_label}
            {me.variant ? ` · Mã đề ${me.variant}` : ""}
          </p>
          <h1 className="text-3xl font-semibold tracking-tight text-balance">
            {me.exam_name}
          </h1>
          <p className="text-lg">
            {me.candidate_name}{" "}
            <span className="font-mono text-muted-foreground">
              — SBD {me.candidate_code}
            </span>
          </p>
        </header>
        <section
          className="grid gap-px border bg-border sm:grid-cols-3"
          aria-label="Kiểm tra trước giờ thi"
        >
          <Check
            ok={fullscreenOk}
            label="Chế độ toàn màn hình"
            detail={
              fullscreenOk
                ? "Trình duyệt hỗ trợ"
                : "Trình duyệt không hỗ trợ — báo giám thị"
            }
          />
          <Check
            ok={extended === null ? null : !extended}
            label="Một màn hình"
            detail={
              extended === null
                ? "Trình duyệt không cho biết"
                : extended
                  ? "Có màn hình phụ — hãy tháo ra"
                  : "Không có màn hình phụ"
            }
          />
          <Check
            ok={true}
            label="Kết nối hội đồng thi"
            detail="Đã xác thực thí sinh"
          />
        </section>
        <section className="flex flex-col gap-3 text-base leading-relaxed">
          <h2 className="text-lg font-semibold">
            Trong giờ thi, hệ thống ghi nhận
          </h2>
          <ul className="flex list-disc flex-col gap-1 pl-5 text-muted-foreground">
            <li>
              Thoát chế độ toàn màn hình, chuyển sang cửa sổ hoặc thẻ khác, và
              thời gian rời bài thi.
            </li>
            <li>
              Dán khối văn bản lớn, phím chụp màn hình, việc cắm thêm màn hình.
            </li>
            <li>
              Nhịp gõ phím ở dạng thống kê thời gian — không ghi lại bạn gõ phím
              nào.
            </li>
          </ul>
          <p className="text-muted-foreground">
            Hệ thống không chụp màn hình và không quyết định vi phạm; mọi ghi
            nhận được giám thị xem xét theo quy chế thi. Bài làm được lưu tự
            động sau mỗi lần chọn đáp án.
          </p>
        </section>
        <div className="flex flex-wrap items-center gap-4">
          <Button
            size="lg"
            className="h-12 px-6 text-base"
            disabled={!started}
            onClick={begin}
          >
            <ArrowsOutIcon data-icon="inline-start" />
            Bắt đầu làm bài
          </Button>
          <p className="text-sm text-muted-foreground">
            {started
              ? "Ca thi đã bắt đầu."
              : toStart > 0
                ? `Ca thi bắt đầu sau ${fmtClock(toStart)} — nút sẽ mở khi giám thị bắt đầu ca.`
                : "Đang chờ giám thị bắt đầu ca thi…"}
          </p>
        </div>
      </div>
    </main>
  )
}

function Check({
  ok,
  label,
  detail,
}: {
  ok: boolean | null
  label: string
  detail: string
}) {
  return (
    <div className="flex flex-col gap-1 bg-card p-4">
      <span className="flex items-center gap-2 font-medium">
        {ok === null ? (
          <WarningCircleIcon className="text-muted-foreground" />
        ) : ok ? (
          <CheckCircleIcon className="text-primary" weight="fill" />
        ) : (
          <WarningCircleIcon className="text-sev-high" weight="fill" />
        )}
        {label}
      </span>
      <span className="text-sm text-muted-foreground">{detail}</span>
    </div>
  )
}

function AnswerSheet({
  me,
  telemetry,
  onSubmitted,
}: {
  me: ExamMe
  telemetry: TelemetryQueue
  onSubmitted: (at: string, answered: number) => void
}) {
  const [answers, setAnswers] = React.useState<number[]>(() => [...me.answers])
  const [current, setCurrent] = React.useState(0)
  const [saved, setSaved] = React.useState<{
    at: string | null
    ok: boolean
    pending: boolean
  }>({ at: me.saved_at ?? null, ok: true, pending: false })
  const [online, setOnline] = React.useState(true)
  const [outOfFullscreen, setOutOfFullscreen] = React.useState(false)
  const [confirm, setConfirm] = React.useState(false)
  const [submitting, setSubmitting] = React.useState(false)
  const [submitError, setSubmitError] = React.useState<string | null>(null)
  const answersRef = React.useRef(answers)
  const dirty = React.useRef(false)
  const rows = React.useRef<(HTMLDivElement | null)[]>([])
  const sheet = React.useRef<HTMLDivElement | null>(null)
  React.useEffect(() => sheet.current?.focus(), [])

  const save = React.useCallback(async () => {
    if (!dirty.current) return
    dirty.current = false
    setSaved((s) => ({ ...s, pending: true }))
    try {
      const r = await unwrap(
        examApi.PUT("/api/v1/exam-client/answers", {
          body: { answers: answersRef.current },
        })
      )
      setSaved({ at: r.saved_at, ok: true, pending: false })
    } catch {
      dirty.current = true // thử lại ở lần lưu kế tiếp
      setSaved((s) => ({ ...s, ok: false, pending: false }))
    }
  }, [])

  const choose = (q: number, opt: number) => {
    const next = [...answersRef.current]
    next[q] = next[q] === opt ? -1 : opt
    answersRef.current = next
    dirty.current = true
    setAnswers(next)
  }

  // Tự lưu: 0,8 s sau thay đổi cuối; thử lại mỗi 10 s nếu đang lỗi
  React.useEffect(() => {
    const t = setTimeout(() => void save(), 800)
    return () => clearTimeout(t)
  }, [answers, save])
  React.useEffect(() => {
    const t = setInterval(() => void save(), 10_000)
    return () => clearInterval(t)
  }, [save])

  const submit = React.useCallback(async () => {
    setSubmitting(true)
    setSubmitError(null)
    try {
      const r = await unwrap(
        examApi.POST("/api/v1/exam-client/submit", {
          body: { answers: answersRef.current },
        })
      )
      telemetry.push("heartbeat", { submitted: true })
      await telemetry.flush()
      telemetry.stop()
      if (document.fullscreenElement)
        await document.exitFullscreen().catch(() => undefined)
      onSubmitted(r.submitted_at ?? r.saved_at, r.answered)
    } catch (e) {
      setSubmitError(errorMessage(e))
      setSubmitting(false)
    }
  }, [onSubmitted, telemetry])

  // Giám sát toàn vẹn trong giờ thi (chỉ siêu dữ liệu)
  React.useEffect(() => {
    const unsubscribe = telemetry.subscribe(setOnline)
    telemetry.start()
    const ks = new KeystrokeProfiler()
    let fsLeft: number | null = null
    let hiddenAt: number | null = null
    let blurAt: number | null = null
    let extended = isExtendedScreen()
    const onFs = () => {
      if (!document.fullscreenElement) {
        fsLeft = performance.now()
        setOutOfFullscreen(true)
      } else if (fsLeft !== null) {
        telemetry.push("fullscreen_exit", {}, performance.now() - fsLeft)
        fsLeft = null
        setOutOfFullscreen(false)
      }
    }
    const onVis = () => {
      if (document.visibilityState === "hidden") hiddenAt = performance.now()
      else if (hiddenAt !== null) {
        telemetry.push("visibility_hidden", {}, performance.now() - hiddenAt)
        hiddenAt = null
      }
    }
    const onBlur = () => {
      blurAt = performance.now()
    }
    const onFocus = () => {
      if (blurAt !== null && performance.now() - blurAt > 500)
        telemetry.push("window_blur", {}, performance.now() - blurAt)
      blurAt = null
    }
    const onPaste = (e: ClipboardEvent) => {
      const n = e.clipboardData?.getData("text")?.length ?? 0
      if (n >= 50) telemetry.push("paste_large", { chars: n })
    }
    const onCopy = () => telemetry.push("copy")
    const onMenu = (e: MouseEvent) => {
      e.preventDefault()
      telemetry.push("context_menu")
    }
    const onKeyDown = (e: KeyboardEvent) => ks.keydown(e)
    const onKeyUp = (e: KeyboardEvent) => {
      ks.keyup(e)
      if (e.key === "PrintScreen") telemetry.push("print_screen")
    }
    const minute = setInterval(() => {
      const w = ks.takeWindow()
      if (w)
        telemetry.push("keystroke_profile", {
          anomaly: w.anomaly,
          n: w.n,
          dwell_ms: w.dwellMs,
          flight_ms: w.flightMs,
        })
    }, 60_000)
    const heartbeat = setInterval(() => {
      telemetry.push("heartbeat", {
        answered: answersRef.current.filter((a) => a >= 0).length,
      })
      const ext = isExtendedScreen()
      if (ext && !extended) telemetry.push("multi_screen")
      extended = ext
    }, 30_000)
    document.addEventListener("fullscreenchange", onFs)
    document.addEventListener("visibilitychange", onVis)
    window.addEventListener("blur", onBlur)
    window.addEventListener("focus", onFocus)
    document.addEventListener("paste", onPaste)
    document.addEventListener("copy", onCopy)
    document.addEventListener("contextmenu", onMenu)
    document.addEventListener("keydown", onKeyDown, true)
    document.addEventListener("keyup", onKeyUp, true)
    return () => {
      clearInterval(minute)
      clearInterval(heartbeat)
      document.removeEventListener("fullscreenchange", onFs)
      document.removeEventListener("visibilitychange", onVis)
      window.removeEventListener("blur", onBlur)
      window.removeEventListener("focus", onFocus)
      document.removeEventListener("paste", onPaste)
      document.removeEventListener("copy", onCopy)
      document.removeEventListener("contextmenu", onMenu)
      document.removeEventListener("keydown", onKeyDown, true)
      document.removeEventListener("keyup", onKeyUp, true)
      unsubscribe()
    }
  }, [telemetry])

  // Bàn phím: A–D chọn và sang câu kế; ↑/↓ chuyển câu; Delete/Backspace bỏ chọn
  const onSheetKey = (e: React.KeyboardEvent) => {
    const k = e.key.toUpperCase()
    const opt = LETTERS.indexOf(k)
    if (opt >= 0 && opt < me.option_count && k.length === 1) {
      e.preventDefault()
      choose(current, opt)
      move(current + 1)
    } else if (e.key === "ArrowDown" || e.key === "ArrowRight") {
      e.preventDefault()
      move(current + 1)
    } else if (e.key === "ArrowUp" || e.key === "ArrowLeft") {
      e.preventDefault()
      move(current - 1)
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault()
      if (answersRef.current[current] >= 0)
        choose(current, answersRef.current[current])
    }
  }
  const move = (q: number) => {
    const i = Math.max(0, Math.min(me.question_count - 1, q))
    setCurrent(i)
    rows.current[i]?.scrollIntoView({ block: "nearest" })
  }

  const done = answers.filter((a) => a >= 0).length
  return (
    <main className="theme-paper flex h-svh flex-col bg-background text-foreground">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b bg-card px-5 py-3">
        <Wordmark compact />
        <div className="flex min-w-0 flex-col">
          <span className="truncate font-semibold">{me.exam_name}</span>
          <span className="text-sm text-muted-foreground">
            SBD <span className="font-mono">{me.candidate_code}</span> · Ghế{" "}
            {me.seat_label}
            {me.variant ? ` · Mã đề ${me.variant}` : ""}
          </span>
        </div>
        <div className="ml-auto flex items-center gap-5">
          <span
            className={cn(
              "flex items-center gap-1.5 text-sm",
              saved.ok && online ? "text-muted-foreground" : "text-sev-high"
            )}
            role="status"
            aria-live="polite"
          >
            {saved.ok && online ? <CloudCheckIcon /> : <CloudSlashIcon />}
            {saved.pending
              ? "Đang lưu…"
              : !saved.ok
                ? "Chưa lưu được — đang thử lại"
                : saved.at
                  ? `Đã lưu ${fmtTime(saved.at)}`
                  : "Chưa có thay đổi"}
          </span>
          <Countdown endsAt={me.ends_at} onExpire={submit} />
        </div>
      </header>

      <section
        className="flex-1 overflow-y-auto px-5 py-6"
        aria-label="Phiếu trả lời"
      >
        <div className="mx-auto flex max-w-5xl flex-col gap-4">
          <div className="flex items-baseline justify-between">
            <h1 className="text-xl font-semibold">Phiếu trả lời</h1>
            <span className="text-sm text-muted-foreground tabular-nums">
              {done}/{me.question_count} câu đã chọn
            </span>
          </div>
          <div
            ref={sheet}
            role="group"
            aria-label="Các câu hỏi — phím A–D chọn đáp án, mũi tên chuyển câu"
            tabIndex={-1}
            onKeyDown={onSheetKey}
            className="grid gap-x-8 gap-y-1 outline-none sm:grid-cols-2 lg:grid-cols-3"
          >
            {answers.map((a, q) => (
              <div
                key={q}
                ref={(el) => {
                  rows.current[q] = el
                }}
                className={cn(
                  "flex items-center gap-3 border border-transparent px-2 py-1.5",
                  q === current && "border-primary bg-primary/5"
                )}
              >
                <span className="w-8 text-right font-mono text-sm text-muted-foreground tabular-nums">
                  {q + 1}
                </span>
                <div
                  className="flex gap-1.5"
                  role="radiogroup"
                  aria-label={`Câu ${q + 1}`}
                >
                  {Array.from({ length: me.option_count }, (_, o) => (
                    <button
                      key={o}
                      type="button"
                      role="radio"
                      aria-checked={a === o}
                      onFocus={() => setCurrent(q)}
                      onClick={() => {
                        setCurrent(q)
                        choose(q, o)
                      }}
                      className={cn(
                        "size-9 border text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-ring",
                        a === o
                          ? "border-primary bg-primary text-primary-foreground"
                          : "bg-card hover:bg-accent"
                      )}
                    >
                      {LETTERS[o]}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      </section>

      <footer className="flex flex-wrap items-center gap-4 border-t bg-card px-5 py-3">
        <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          Phím tắt: <Kbd>A</Kbd>–<Kbd>{LETTERS[me.option_count - 1]}</Kbd> chọn
          đáp án · <Kbd>↑</Kbd> <Kbd>↓</Kbd> chuyển câu · <Kbd>Delete</Kbd> bỏ
          chọn
        </p>
        {!online && (
          <Badge variant="destructive">
            Mất kết nối — bài vẫn giữ trên máy, sẽ gửi khi có mạng
          </Badge>
        )}
        <Button
          className="ml-auto h-11 px-6"
          onClick={() => setConfirm(true)}
          disabled={submitting}
        >
          {submitting ? (
            <Spinner data-icon="inline-start" />
          ) : (
            <CheckCircleIcon data-icon="inline-start" />
          )}
          Nộp bài
        </Button>
      </footer>

      <AlertDialog open={confirm} onOpenChange={setConfirm}>
        <AlertDialogContent className="theme-paper">
          <AlertDialogHeader>
            <AlertDialogTitle>Nộp bài?</AlertDialogTitle>
            <AlertDialogDescription>
              Bạn đã chọn {done}/{me.question_count} câu
              {done < me.question_count
                ? `, còn ${me.question_count - done} câu bỏ trống`
                : ""}
              . Sau khi nộp sẽ không sửa được nữa.
            </AlertDialogDescription>
          </AlertDialogHeader>
          {submitError && (
            <p className="text-sm text-destructive">{submitError}</p>
          )}
          <AlertDialogFooter>
            <AlertDialogCancel>Làm tiếp</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => void submit()}
              disabled={submitting}
            >
              Nộp bài
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      {outOfFullscreen && (
        <div
          className="fixed inset-0 flex flex-col items-center justify-center gap-5 bg-background/95 p-6 text-center"
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="fs-title"
        >
          <WarningCircleIcon
            className="size-12 text-sev-high"
            weight="duotone"
          />
          <h2 id="fs-title" className="text-2xl font-semibold">
            Bạn đã rời chế độ toàn màn hình
          </h2>
          <p className="max-w-md text-muted-foreground">
            Việc này đã được ghi nhận cùng thời gian rời bài. Quay lại để tiếp
            tục làm bài; bài làm của bạn vẫn được giữ nguyên.
          </p>
          <Button
            size="lg"
            className="h-12 px-6"
            onClick={() =>
              void document.documentElement
                .requestFullscreen()
                .catch(() => setOutOfFullscreen(false))
            }
          >
            <ArrowsOutIcon data-icon="inline-start" />
            Quay lại toàn màn hình
          </Button>
        </div>
      )}
    </main>
  )
}

function Countdown({
  endsAt,
  onExpire,
}: {
  endsAt: string
  onExpire: () => void
}) {
  const now = useNow(1000)
  const left = (new Date(endsAt).getTime() - now) / 1000
  const fired = React.useRef(false)
  React.useEffect(() => {
    if (left <= 0 && !fired.current) {
      fired.current = true // hết giờ ⇒ tự nộp đúng một lần
      onExpire()
    }
  }, [left, onExpire])
  return (
    <span
      className={cn(
        "font-mono text-2xl tabular-nums",
        left < 300 && "text-sev-high"
      )}
      role="timer"
      aria-label="Thời gian còn lại"
    >
      {fmtClock(left)}
    </span>
  )
}
