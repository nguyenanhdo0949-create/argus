"use client"

/**
 * Kiosk điểm danh tại cửa phòng thi: số báo danh (hoặc quét mã QR trên CCCD) → 3 ảnh (thẳng, trái, phải) → Core
 * xác thực 1:1 (SFace) + kiểm tra sống chủ động (hướng mặt thay đổi đúng chiều) → hiện phòng và ghế.
 * Camera chỉ bật ở bước quét/chụp và tắt ngay sau đó. Ảnh không lưu lại trên thiết bị. Mã QR CCCD: chỉ giữ số CCCD.
 */
import {
  ArrowLeftIcon,
  BackspaceIcon,
  CheckCircleIcon,
  QrCodeIcon,
  UserFocusIcon,
  WarningCircleIcon,
} from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { useParams, usePathname, useRouter } from "next/navigation"
import * as React from "react"

import { Wordmark } from "@/components/brand/wordmark"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { api, errorMessage, postForm, unwrap } from "@/lib/api/client"
import { maskNationalId, parseCccdQr } from "@/lib/cccd"
import { useAuth } from "@/lib/auth"
import { cn } from "@/lib/utils"

type Step = "code" | "scan" | "capture" | "sending" | "result"
type Result = {
  decision: string
  candidate_name: string | null
  candidate_code: string
  room_code: string | null
  seat_label: string | null
  match_score: number | null
  liveness_passed: boolean | null
  reasons: string[]
}

const POSES = [
  { key: "frame_center", label: "Nhìn thẳng vào camera" },
  { key: "frame_left", label: "Quay mặt sang TRÁI của bạn" },
  { key: "frame_right", label: "Quay mặt sang PHẢI của bạn" },
] as const

export default function KioskPage() {
  const { status, can } = useAuth()
  const router = useRouter()
  const pathname = usePathname()
  React.useEffect(() => {
    if (status === "anonymous")
      router.replace(`/login?next=${encodeURIComponent(pathname)}`)
  }, [status, pathname, router])
  if (status !== "authenticated")
    return <div className="theme-paper min-h-svh bg-background" />
  if (!can("checkin.operate")) {
    return (
      <main className="theme-paper flex min-h-svh items-center justify-center bg-background p-8 text-center text-foreground">
        <p className="max-w-md text-lg">
          Tài khoản này không có quyền vận hành kiosk điểm danh.
        </p>
      </main>
    )
  }
  return <Kiosk />
}

function Kiosk() {
  const { sessionId } = useParams<{ sessionId: string }>()
  const session = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions/{session_id}", {
          params: { path: { session_id: sessionId } },
        })
      ),
  })
  const [step, setStep] = React.useState<Step>("code")
  const [code, setCode] = React.useState("")
  const [nationalId, setNationalId] = React.useState<string | null>(null)
  const [result, setResult] = React.useState<Result | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  const reset = React.useCallback(() => {
    setStep("code")
    setCode("")
    setNationalId(null)
    setResult(null)
    setError(null)
  }, [])

  React.useEffect(() => {
    if (step !== "result") return
    const t = setTimeout(reset, 10_000)
    return () => clearTimeout(t)
  }, [step, reset])

  async function submit(frames: Record<string, Blob>) {
    setStep("sending")
    const f = new FormData()
    if (nationalId) f.append("national_id", nationalId)
    else f.append("candidate_code", code.trim().toUpperCase())
    for (const [k, b] of Object.entries(frames)) f.append(k, b, `${k}.jpg`)
    try {
      setResult(
        await postForm<Result>(`/api/v1/sessions/${sessionId}/check-in`, f)
      )
    } catch (e) {
      setError(errorMessage(e))
    }
    setStep("result")
  }

  return (
    <main className="theme-paper flex min-h-svh flex-col bg-background text-foreground">
      <header className="flex items-center gap-4 border-b px-8 py-5">
        <Wordmark />
        <span className="ml-auto text-right text-base text-muted-foreground">
          {session.data
            ? `${session.data.exam_name} — ca ${session.data.code}`
            : "Đang tải ca thi…"}
        </span>
      </header>
      <section className="flex flex-1 items-center justify-center px-6 py-10">
        {step === "code" && (
          <CodeStep
            code={code}
            setCode={setCode}
            onNext={() => code.trim().length >= 2 && setStep("capture")}
            onScan={() => setStep("scan")}
          />
        )}
        {step === "scan" && (
          <ScanStep
            onBack={reset}
            onFound={(id) => {
              setNationalId(id)
              setStep("capture")
            }}
          />
        )}
        {step === "capture" && (
          <div className="flex flex-col items-center gap-4">
            {nationalId && (
              <p className="text-lg text-muted-foreground">
                CCCD{" "}
                <span className="font-mono text-foreground">
                  {maskNationalId(nationalId)}
                </span>
              </p>
            )}
            <CaptureStep onBack={reset} onDone={submit} />
          </div>
        )}
        {step === "sending" && (
          <div className="flex flex-col items-center gap-4 text-xl">
            <Spinner className="size-10" />
            Đang xác thực…
          </div>
        )}
        {step === "result" && (
          <ResultStep result={result} error={error} onDone={reset} />
        )}
      </section>
      <footer className="border-t px-8 py-4 text-sm text-muted-foreground">
        Ảnh chỉ dùng để xác thực danh tính cho kỳ thi này, không lưu trên máy
        kiosk. Nếu gặp khó khăn, vui lòng gặp giám thị.
      </footer>
    </main>
  )
}

function CodeStep({
  code,
  setCode,
  onNext,
  onScan,
}: {
  code: string
  setCode: (v: string) => void
  onNext: () => void
  onScan: () => void
}) {
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9"]
  return (
    <div className="flex w-full max-w-md flex-col gap-6">
      <div className="flex flex-col gap-2">
        <h1 className="font-heading text-4xl font-semibold tracking-tight">
          Nhập số báo danh
        </h1>
        <p className="text-lg text-muted-foreground">
          Sau đó nhìn vào camera để điểm danh bằng khuôn mặt.
        </p>
      </div>
      <input
        value={code}
        onChange={(e) =>
          setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, ""))
        }
        onKeyDown={(e) => e.key === "Enter" && onNext()}
        inputMode="text"
        autoFocus
        aria-label="Số báo danh"
        className="h-20 w-full rounded-lg border bg-card px-5 text-center font-mono text-4xl tracking-[0.2em] outline-none focus-visible:ring-4 focus-visible:ring-ring/40"
      />
      <div className="grid grid-cols-3 gap-3">
        {keys.map((k) => (
          <KeyButton key={k} onClick={() => setCode(code + k)}>
            {k}
          </KeyButton>
        ))}
        <KeyButton
          onClick={() => setCode(code.slice(0, -1))}
          aria-label="Xóa ký tự"
        >
          <BackspaceIcon weight="bold" className="size-7" />
        </KeyButton>
        <KeyButton onClick={() => setCode(code + "0")}>0</KeyButton>
        <KeyButton
          onClick={onNext}
          disabled={code.trim().length < 2}
          className="bg-primary text-primary-foreground hover:bg-primary/90"
        >
          Tiếp
        </KeyButton>
      </div>
      <Button
        variant="outline"
        size="lg"
        className="h-16 text-lg"
        onClick={onScan}
      >
        <QrCodeIcon weight="bold" data-icon="inline-start" />
        Quét mã QR trên CCCD
      </Button>
    </div>
  )
}

type Detector = {
  detect: (src: CanvasImageSource) => Promise<{ rawValue: string }[]>
}

/** Quét mã QR trên CCCD: BarcodeDetector (nếu trình duyệt có) hoặc jsQR; chỉ giữ số CCCD. */
function ScanStep({
  onBack,
  onFound,
}: {
  onBack: () => void
  onFound: (nationalId: string) => void
}) {
  const video = React.useRef<HTMLVideoElement>(null)
  const [hint, setHint] = React.useState<string | null>(null)
  const done = React.useRef(false)
  // Hàm gọi lại có thể đổi mỗi lần cha render ⇒ sự kiện hiệu ứng, không mở lại camera
  const found = React.useEffectEvent((id: string) => onFound(id))

  React.useEffect(() => {
    let stream: MediaStream | null = null
    let timer: ReturnType<typeof setTimeout> | null = null
    let stopped = false
    const canvas = document.createElement("canvas")
    const ctx = canvas.getContext("2d", { willReadFrequently: true })
    const Native = (
      globalThis as {
        BarcodeDetector?: new (o: { formats: string[] }) => Detector
      }
    ).BarcodeDetector
    const native = Native ? new Native({ formats: ["qr_code"] }) : null
    let jsqr:
      | ((
          d: Uint8ClampedArray,
          w: number,
          h: number
        ) => { data: string } | null)
      | null = null

    const read = async (): Promise<string | null> => {
      const v = video.current
      if (!v || v.readyState < 2) return null
      if (native) {
        try {
          const codes = await native.detect(v)
          return codes[0]?.rawValue ?? null
        } catch {
          /* trình duyệt có API nhưng không hỗ trợ định dạng ⇒ dùng jsQR */
        }
      }
      if (!ctx) return null
      const scale = Math.min(1, 800 / (v.videoWidth || 800))
      canvas.width = Math.round((v.videoWidth || 800) * scale)
      canvas.height = Math.round((v.videoHeight || 600) * scale)
      ctx.drawImage(v, 0, 0, canvas.width, canvas.height)
      jsqr ??= (await import("jsqr")).default
      const img = ctx.getImageData(0, 0, canvas.width, canvas.height)
      return jsqr(img.data, img.width, img.height)?.data ?? null
    }

    const tick = async () => {
      if (stopped || done.current) return
      const text = await read()
      if (text) {
        const scan = parseCccdQr(text)
        if (scan) {
          done.current = true
          found(scan.nationalId) // họ tên/ngày sinh/địa chỉ trong mã bị bỏ tại đây
          return
        }
        setHint("Mã QR này không phải mã trên CCCD gắn chip.")
      }
      timer = setTimeout(tick, 250)
    }

    navigator.mediaDevices
      ?.getUserMedia({
        video: { facingMode: "environment", width: 1280, height: 720 },
        audio: false,
      })
      .then((s) => {
        if (stopped) return s.getTracks().forEach((t) => t.stop())
        stream = s
        if (video.current) video.current.srcObject = s
        void tick()
      })
      .catch(() =>
        setHint("Không mở được camera — dùng bàn phím nhập số báo danh.")
      )
    return () => {
      stopped = true
      if (timer) clearTimeout(timer)
      stream?.getTracks().forEach((t) => t.stop()) // tắt camera ngay khi rời bước quét
    }
  }, [])

  return (
    <div className="flex w-full max-w-2xl flex-col items-center gap-5">
      <h1 className="font-heading text-4xl font-semibold tracking-tight">
        Đưa mã QR trên CCCD vào khung
      </h1>
      <div className="relative aspect-video w-full overflow-hidden rounded-lg border bg-black">
        <video
          ref={video}
          autoPlay
          muted
          playsInline
          className="size-full object-cover"
          aria-label="Hình từ camera để quét mã QR"
        />
        <div
          className="pointer-events-none absolute inset-[18%] rounded-lg border-4 border-white/80"
          aria-hidden
        />
      </div>
      <p className="text-center text-base text-muted-foreground" role="status">
        {hint ??
          "Chỉ đọc số CCCD; họ tên, ngày sinh, địa chỉ trong mã được bỏ ngay trên máy này."}
      </p>
      <Button
        variant="ghost"
        size="lg"
        className="h-14 text-lg"
        onClick={onBack}
      >
        <ArrowLeftIcon data-icon="inline-start" />
        Quay lại nhập số báo danh
      </Button>
    </div>
  )
}

function KeyButton({ className, ...props }: React.ComponentProps<"button">) {
  return (
    <button
      type="button"
      className={cn(
        "flex h-20 items-center justify-center rounded-lg border bg-card text-3xl font-medium transition-transform focus-visible:ring-4 focus-visible:ring-ring/40 focus-visible:outline-none active:scale-[0.98] disabled:opacity-40",
        className
      )}
      {...props}
    />
  )
}

function CaptureStep({
  onBack,
  onDone,
}: {
  onBack: () => void
  onDone: (frames: Record<string, Blob>) => void
}) {
  const video = React.useRef<HTMLVideoElement>(null)
  const [pose, setPose] = React.useState(0)
  const [count, setCount] = React.useState(3)
  const [error, setError] = React.useState<string | null>(null)
  const frames = React.useRef<Record<string, Blob>>({})

  React.useEffect(() => {
    let stream: MediaStream | null = null
    navigator.mediaDevices
      ?.getUserMedia({
        video: { width: 1280, height: 720, facingMode: "user" },
        audio: false,
      })
      .then((s) => {
        stream = s
        if (video.current) video.current.srcObject = s
      })
      .catch((e: Error) => setError(`Không mở được camera: ${e.message}`))
    return () => stream?.getTracks().forEach((t) => t.stop())
  }, [])

  React.useEffect(() => {
    if (error) return
    if (count > 0) {
      const t = setTimeout(() => setCount((c) => c - 1), 1000)
      return () => clearTimeout(t)
    }
    const v = video.current
    if (!v || !v.videoWidth) {
      const t = setTimeout(() => setCount(1), 500)
      return () => clearTimeout(t)
    }
    const c = document.createElement("canvas")
    c.width = v.videoWidth
    c.height = v.videoHeight
    c.getContext("2d")?.drawImage(v, 0, 0) // khung KHÔNG lật gương — đúng quy ước liveness của Core
    c.toBlob(
      (b) => {
        if (!b) return
        frames.current[POSES[pose].key] = b
        if (pose < POSES.length - 1) {
          setPose(pose + 1)
          setCount(2)
        } else onDone(frames.current)
      },
      "image/jpeg",
      0.9
    )
  }, [count, pose, error, onDone])

  return (
    <div className="flex w-full max-w-3xl flex-col items-center gap-6">
      <h1
        className="text-center font-heading text-4xl font-semibold tracking-tight"
        aria-live="assertive"
      >
        {POSES[pose].label}
      </h1>
      <ol className="flex gap-3" aria-label="Tiến độ chụp">
        {POSES.map((p, i) => (
          <li
            key={p.key}
            className={cn(
              "h-2 w-16 rounded-sm",
              i < pose ? "bg-ok" : i === pose ? "bg-foreground" : "bg-border"
            )}
          >
            <span className="sr-only">{p.label}</span>
          </li>
        ))}
      </ol>
      <div className="relative aspect-video w-full overflow-hidden rounded-lg border bg-black">
        {error ? (
          <p className="flex size-full items-center justify-center p-6 text-center text-lg text-white">
            {error}
          </p>
        ) : (
          <video
            ref={video}
            autoPlay
            muted
            playsInline
            className="size-full -scale-x-100 object-cover"
            aria-label="Hình từ camera kiosk"
          />
        )}
        <div
          className="pointer-events-none absolute inset-0 flex items-center justify-center"
          aria-hidden
        >
          <div className="aspect-[3/4] h-3/4 rounded-[45%] border-4 border-white/70" />
        </div>
        {!error && count > 0 && (
          <span className="absolute top-4 right-4 flex size-16 items-center justify-center rounded-lg bg-white/90 font-mono text-4xl text-black tabular-nums">
            {count}
          </span>
        )}
      </div>
      <Button
        variant="ghost"
        size="lg"
        onClick={onBack}
        className="h-14 px-6 text-lg"
      >
        <ArrowLeftIcon weight="bold" data-icon="inline-start" />
        Nhập lại số báo danh
      </Button>
    </div>
  )
}

function ResultStep({
  result,
  error,
  onDone,
}: {
  result: Result | null
  error: string | null
  onDone: () => void
}) {
  const ok = result?.decision === "ACCEPTED"
  const review = result?.decision === "MANUAL_REVIEW"
  return (
    <div className="flex w-full max-w-xl flex-col items-center gap-6 text-center">
      {ok ? (
        <CheckCircleIcon
          weight="fill"
          className="size-20 text-ok"
          aria-hidden
        />
      ) : review ? (
        <UserFocusIcon
          weight="fill"
          className="size-20 text-sev-medium"
          aria-hidden
        />
      ) : (
        <WarningCircleIcon
          weight="fill"
          className="size-20 text-sev-critical"
          aria-hidden
        />
      )}
      <h1 className="font-heading text-4xl font-semibold tracking-tight">
        {ok
          ? "Điểm danh thành công"
          : review
            ? "Cần giám thị xác nhận"
            : "Chưa điểm danh được"}
      </h1>
      {result?.candidate_name && (
        <p className="text-2xl">
          {result.candidate_name}{" "}
          <span className="font-mono text-muted-foreground">
            {result.candidate_code}
          </span>
        </p>
      )}
      {ok && result?.seat_label && (
        <div className="flex w-full justify-center gap-4">
          <div className="flex flex-1 flex-col gap-1 rounded-lg border bg-card p-6">
            <span className="text-base text-muted-foreground">Phòng</span>
            <span className="font-mono text-5xl font-semibold">
              {result.room_code}
            </span>
          </div>
          <div className="flex flex-1 flex-col gap-1 rounded-lg border bg-card p-6">
            <span className="text-base text-muted-foreground">Ghế</span>
            <span className="font-mono text-5xl font-semibold">
              {result.seat_label}
            </span>
          </div>
        </div>
      )}
      {(error || (!ok && result?.reasons.length)) && (
        <ul className="flex flex-col gap-1 text-lg text-muted-foreground">
          {error ? (
            <li>{error}</li>
          ) : (
            result?.reasons.map((r) => <li key={r}>{r}</li>)
          )}
        </ul>
      )}
      {!ok && (
        <p className="text-lg">
          Vui lòng gặp giám thị tại cửa phòng để được hỗ trợ.
        </p>
      )}
      <Button size="lg" onClick={onDone} className="h-14 px-8 text-lg">
        Người tiếp theo
      </Button>
    </div>
  )
}
