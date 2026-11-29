"use client"

import {
  CameraIcon,
  FileArrowUpIcon,
  PlusIcon,
  TrashIcon,
  UploadSimpleIcon,
  UserFocusIcon,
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
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Separator } from "@/components/ui/separator"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import {
  api,
  errorMessage,
  getAccessToken,
  postForm,
  unwrap,
  type Schemas,
} from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { cn } from "@/lib/utils"

type Candidate = Schemas["CandidateOut"]
type ImportReport = Schemas["ImportReport"]

export default function CandidatesPage() {
  const { can } = useAuth()
  const [q, setQ] = React.useState("")
  const [debounced, setDebounced] = React.useState("")
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250)
    return () => clearTimeout(t)
  }, [q])
  const list = useQuery({
    queryKey: ["candidates", debounced],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/candidates", {
          params: { query: { q: debounced || undefined, limit: 500 } },
        })
      ),
  })
  const [create, setCreate] = React.useState(false)
  const [importing, setImporting] = React.useState(false)
  const [current, setCurrent] = React.useState<Candidate | null>(null)

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Thí sinh"
        description="Họ tên và số CCCD được mã hóa trong cơ sở dữ liệu; tìm theo CCCD dùng chỉ mục mù (không giải mã hàng loạt)."
        actions={
          can("candidate.manage") && (
            <>
              <Button variant="outline" onClick={() => setImporting(true)}>
                <FileArrowUpIcon data-icon="inline-start" />
                Nhập từ Excel/CSV
              </Button>
              <Button onClick={() => setCreate(true)}>
                <PlusIcon data-icon="inline-start" />
                Thêm thí sinh
              </Button>
            </>
          )
        }
      />
      <Input
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Tìm theo số báo danh hoặc họ tên"
        className="max-w-sm"
        aria-label="Tìm thí sinh"
      />
      <div className="border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32">Số báo danh</TableHead>
              <TableHead>Họ tên</TableHead>
              <TableHead className="w-32">Lớp</TableHead>
              <TableHead className="w-40">Khuôn mặt</TableHead>
              <TableHead>Đồng ý</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.isLoading && (
              <TableRow>
                <TableCell colSpan={5}>
                  <Skeleton className="h-5" />
                </TableCell>
              </TableRow>
            )}
            {(list.data ?? []).map((c) => (
              <TableRow
                key={c.id}
                tabIndex={0}
                className="cursor-pointer"
                onClick={() => setCurrent(c)}
                onKeyDown={(e) => e.key === "Enter" && setCurrent(c)}
              >
                <TableCell className="font-mono">{c.code}</TableCell>
                <TableCell className="font-medium">{c.full_name}</TableCell>
                <TableCell>{c.class_group ?? "—"}</TableCell>
                <TableCell>
                  {c.has_template ? (
                    <Badge variant="ok">Đã đăng ký</Badge>
                  ) : (
                    <Badge variant="outline">Chưa</Badge>
                  )}
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {(c.consents ?? [])
                    .map((x) => CONSENT_LABEL[x] ?? x)
                    .join(", ") || "—"}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <CreateDialog open={create} onOpenChange={setCreate} />
      <ImportDialog open={importing} onOpenChange={setImporting} />
      <CandidateSheet candidate={current} onClose={() => setCurrent(null)} />
    </div>
  )
}

const CONSENT_LABEL: Record<string, string> = {
  BIOMETRIC_VERIFICATION: "Sinh trắc học",
  VIDEO_MONITORING: "Ghi hình",
  AUDIO_MONITORING: "Ghi âm",
}

function CreateDialog({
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
        api.POST("/api/v1/candidates", {
          body: {
            code: String(f.get("code")).trim(),
            full_name: String(f.get("name")).trim(),
            class_group: String(f.get("group") || "").trim() || null,
            national_id: String(f.get("nid") || "").trim() || null,
            dob: String(f.get("dob") || "") || null,
          },
        })
      ),
    onSuccess: (c) => {
      toast.success(`Đã thêm thí sinh ${c.code}.`)
      void qc.invalidateQueries({ queryKey: ["candidates"] })
      onOpenChange(false)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Thêm thí sinh</DialogTitle>
          <DialogDescription>
            Thông tin định danh được mã hóa phong bì AES-256-GCM trước khi lưu.
          </DialogDescription>
        </DialogHeader>
        <form
          id="cand-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <div className="grid grid-cols-[9rem_1fr] gap-3">
              <Field>
                <FieldLabel htmlFor="code">Số báo danh</FieldLabel>
                <Input id="code" name="code" required className="font-mono" />
              </Field>
              <Field>
                <FieldLabel htmlFor="name">Họ tên</FieldLabel>
                <Input id="name" name="name" required />
              </Field>
            </div>
            <div className="grid grid-cols-3 gap-3">
              <Field>
                <FieldLabel htmlFor="group">Lớp</FieldLabel>
                <Input id="group" name="group" />
              </Field>
              <Field>
                <FieldLabel htmlFor="dob">Ngày sinh</FieldLabel>
                <Input id="dob" name="dob" type="date" />
              </Field>
              <Field>
                <FieldLabel htmlFor="nid">Số CCCD</FieldLabel>
                <Input
                  id="nid"
                  name="nid"
                  inputMode="numeric"
                  pattern="\d{9}|\d{12}"
                />
              </Field>
            </div>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="cand-form" disabled={m.isPending}>
            Thêm thí sinh
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function ImportDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
}) {
  const qc = useQueryClient()
  const [file, setFile] = React.useState<File | null>(null)
  const [report, setReport] = React.useState<ImportReport | null>(null)
  const run = useMutation({
    mutationFn: (dry: boolean) => {
      const f = new FormData()
      f.append("file", file!)
      return postForm<ImportReport>(
        `/api/v1/candidates/import?dry_run=${dry}`,
        f
      )
    },
    onSuccess: (r) => {
      setReport(r)
      if (!r.dry_run) {
        toast.success(
          `Đã nhập: ${r.created} mới, ${r.updated} cập nhật, ${r.skipped} bỏ qua.`
        )
        void qc.invalidateQueries({ queryKey: ["candidates"] })
      }
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const close = (v: boolean) => {
    onOpenChange(v)
    if (!v) {
      setFile(null)
      setReport(null)
    }
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>Nhập thí sinh từ Excel/CSV</DialogTitle>
          <DialogDescription>
            Cột nhận diện: số báo danh, họ tên, lớp, ngày sinh, CCCD (chấp nhận
            tên cột tiếng Việt hoặc tiếng Anh). Bước 1 chỉ kiểm tra, chưa ghi.
          </DialogDescription>
        </DialogHeader>
        <Field>
          <FieldLabel htmlFor="file">Tệp</FieldLabel>
          <Input
            id="file"
            type="file"
            accept=".csv,.xlsx"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null)
              setReport(null)
            }}
          />
          <FieldDescription>Tối đa 10 MB.</FieldDescription>
        </Field>
        {report && (
          <Alert variant={report.errors.length ? "destructive" : "default"}>
            <AlertTitle>
              {report.dry_run ? "Kết quả kiểm tra" : "Đã nhập"}:{" "}
              {report.total_rows} dòng — {report.created} mới, {report.updated}{" "}
              cập nhật, {report.skipped} bỏ qua
            </AlertTitle>
            {report.errors.length > 0 && (
              <AlertDescription>
                <ul className="max-h-40 overflow-auto text-xs">
                  {report.errors.slice(0, 50).map((e, i) => (
                    <li key={i}>
                      Dòng {e.row}, cột {e.field}: {e.message}
                    </li>
                  ))}
                </ul>
              </AlertDescription>
            )}
          </Alert>
        )}
        <DialogFooter>
          <Button
            variant="outline"
            disabled={!file || run.isPending}
            onClick={() => run.mutate(true)}
          >
            Kiểm tra tệp
          </Button>
          <Button
            disabled={!file || !report?.dry_run || run.isPending}
            onClick={() => run.mutate(false)}
          >
            {run.isPending && <Spinner data-icon="inline-start" />}
            <UploadSimpleIcon data-icon="inline-start" />
            Nhập dữ liệu
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function CandidateSheet({
  candidate,
  onClose,
}: {
  candidate: Candidate | null
  onClose: () => void
}) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const texts = useQuery({
    queryKey: ["consent-texts"],
    queryFn: async () =>
      (await unwrap(
        api.GET("/api/v1/candidates/consent-texts/current")
      )) as Record<string, { version: string; text: string }>,
    staleTime: Infinity,
  })
  const [thumb, setThumb] = React.useState<string | null>(null)
  const refresh = () => void qc.invalidateQueries({ queryKey: ["candidates"] })

  React.useEffect(() => {
    let url: string | null = null
    let alive = true
    if (candidate?.has_template && can("biometric.enroll")) {
      fetch(`/api/v1/candidates/${candidate.id}/thumbnail`, {
        headers: { Authorization: `Bearer ${getAccessToken() ?? ""}` },
      })
        .then((r) => (r.ok ? r.blob() : null))
        .then((b) => {
          if (b && alive) {
            url = URL.createObjectURL(b)
            setThumb(url)
          }
        })
        .catch(() => undefined)
    }
    return () => {
      alive = false
      if (url) URL.revokeObjectURL(url)
      setThumb(null)
    }
  }, [candidate, can])

  const consent = useMutation({
    mutationFn: (v: {
      purpose:
        "BIOMETRIC_VERIFICATION" | "VIDEO_MONITORING" | "AUDIO_MONITORING"
      granted: boolean
    }) =>
      unwrap(
        api.POST("/api/v1/candidates/{candidate_id}/consents", {
          params: { path: { candidate_id: candidate!.id } },
          body: {
            ...v,
            text_version: texts.data?.[v.purpose]?.version ?? "v1",
          },
        })
      ),
    onSuccess: (_, v) => {
      toast.success(
        v.granted
          ? "Đã ghi nhận đồng ý (kèm phiên bản văn bản)."
          : "Đã ghi nhận rút lại đồng ý — mẫu sinh trắc (nếu có) đã bị xóa."
      )
      refresh()
      onClose()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const enroll = useMutation({
    mutationFn: (shot: { image: Blob; left?: Blob; right?: Blob }) => {
      const f = new FormData()
      f.append("image", shot.image, "face.jpg")
      // Chụp webcam: kèm hai khung quay đầu để Core kiểm liveness chủ động
      if (shot.left && shot.right) {
        f.append("frame_left", shot.left, "left.jpg")
        f.append("frame_right", shot.right, "right.jpg")
      }
      return postForm<{
        quality: number
        face_px: number
        yaw_deg: number
        liveness_passed?: boolean | null
      }>(`/api/v1/candidates/${candidate!.id}/enrollment`, f)
    },
    onSuccess: (r) => {
      toast.success(
        `Đã đăng ký khuôn mặt${r.liveness_passed ? " (đạt liveness)" : ""} — chất lượng ${(r.quality * 100).toFixed(0)}%, mặt ${r.face_px}px, lệch ${r.yaw_deg.toFixed(0)}°.`
      )
      refresh()
      onClose()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const fileRef = React.useRef<HTMLInputElement>(null)
  const [capture, setCapture] = React.useState(false)

  return (
    <Sheet open={!!candidate} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="flex w-full flex-col gap-0 overflow-auto sm:max-w-lg">
        {candidate && (
          <>
            <SheetHeader className="border-b">
              <SheetTitle>{candidate.full_name}</SheetTitle>
              <SheetDescription className="font-mono">
                {candidate.code}
              </SheetDescription>
            </SheetHeader>
            <div className="flex flex-col gap-5 p-4">
              <section className="flex flex-col gap-2">
                <h3 className="text-sm font-semibold">
                  Đồng ý xử lý dữ liệu cá nhân
                </h3>
                <p className="text-xs text-muted-foreground">
                  Theo Luật Bảo vệ dữ liệu cá nhân 2025: thu thập sinh trắc chỉ
                  khi có đồng ý rõ ràng, có thể rút lại bất cứ lúc nào.
                </p>
                {(["BIOMETRIC_VERIFICATION", "VIDEO_MONITORING"] as const).map(
                  (p) => {
                    const granted = (candidate.consents ?? []).includes(p)
                    return (
                      <div key={p} className="flex flex-col gap-2 border p-3">
                        <div className="flex items-center gap-2">
                          <span className="text-sm font-medium">
                            {CONSENT_LABEL[p]}
                          </span>
                          {granted ? (
                            <Badge variant="ok">Đã đồng ý</Badge>
                          ) : (
                            <Badge variant="outline">Chưa</Badge>
                          )}
                        </div>
                        <p className="text-xs text-muted-foreground">
                          {texts.data?.[p]?.text}
                        </p>
                        {can("biometric.enroll") && (
                          <Button
                            size="sm"
                            variant={granted ? "outline" : "secondary"}
                            className="self-start"
                            disabled={consent.isPending}
                            onClick={() =>
                              consent.mutate({ purpose: p, granted: !granted })
                            }
                          >
                            {granted ? "Ghi nhận rút lại" : "Ghi nhận đồng ý"}
                          </Button>
                        )}
                      </div>
                    )
                  }
                )}
              </section>
              <Separator />
              <section className="flex flex-col gap-3">
                <h3 className="text-sm font-semibold">Mẫu khuôn mặt</h3>
                {thumb ? (
                  // eslint-disable-next-line @next/next/no-img-element -- ảnh thu nhỏ 112px từ API có xác thực
                  <img
                    src={thumb}
                    alt={`Ảnh đăng ký của ${candidate.full_name}`}
                    className="size-28 border object-cover"
                  />
                ) : (
                  <p className="text-sm text-muted-foreground">
                    {candidate.has_template
                      ? "Đã có mẫu (ảnh thu nhỏ cần quyền đăng ký sinh trắc)."
                      : "Chưa đăng ký."}
                  </p>
                )}
                {can("biometric.enroll") &&
                (candidate.consents ?? []).includes(
                  "BIOMETRIC_VERIFICATION"
                ) ? (
                  <div className="flex flex-wrap gap-2">
                    <input
                      ref={fileRef}
                      type="file"
                      accept="image/jpeg,image/png"
                      className="sr-only"
                      tabIndex={-1}
                      aria-label="Chọn ảnh khuôn mặt để đăng ký"
                      onChange={(e) => {
                        const f = e.target.files?.[0]
                        if (f) enroll.mutate({ image: f })
                        e.target.value = ""
                      }}
                    />
                    <Button
                      variant="outline"
                      disabled={enroll.isPending}
                      onClick={() => fileRef.current?.click()}
                    >
                      {enroll.isPending ? (
                        <Spinner data-icon="inline-start" />
                      ) : (
                        <UserFocusIcon data-icon="inline-start" />
                      )}
                      Tải ảnh chân dung
                    </Button>
                    <Button variant="outline" onClick={() => setCapture(true)}>
                      <CameraIcon data-icon="inline-start" />
                      Chụp từ camera
                    </Button>
                    {candidate.has_template && (
                      <Button
                        variant="ghost"
                        onClick={() =>
                          consent.mutate({
                            purpose: "BIOMETRIC_VERIFICATION",
                            granted: false,
                          })
                        }
                      >
                        <TrashIcon data-icon="inline-start" />
                        Xóa mẫu
                      </Button>
                    )}
                  </div>
                ) : (
                  can("biometric.enroll") && (
                    <p className="text-xs text-muted-foreground">
                      Cần ghi nhận đồng ý sinh trắc học trước khi đăng ký khuôn
                      mặt.
                    </p>
                  )
                )}
                <p className="text-xs text-muted-foreground">
                  Ảnh chính diện, đủ sáng, mặt ≥ 160 px. Hệ thống từ chối ảnh
                  chất lượng thấp và chỉ lưu đặc trưng đã mã hóa.
                </p>
              </section>
            </div>
            <CaptureDialog
              open={capture}
              onOpenChange={setCapture}
              onCapture={(shot) => enroll.mutate(shot)}
            />
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}

/** Ba khung theo hiệu lệnh — Core kiểm liveness chủ động (ảnh in/màn hình không quay đầu được). */
const STEPS = [
  { key: "center", label: "Nhìn thẳng vào camera" },
  { key: "left", label: "Quay mặt sang TRÁI (bên trái của thí sinh)" },
  { key: "right", label: "Quay mặt sang PHẢI (bên phải của thí sinh)" },
] as const

/** Chụp ảnh từ webcam — chỉ bật khi người vận hành bấm mở hộp thoại; tắt ngay khi đóng. */
function CaptureDialog({
  open,
  onOpenChange,
  onCapture,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  onCapture: (shot: { image: Blob; left: Blob; right: Blob }) => void
}) {
  const video = React.useRef<HTMLVideoElement>(null)
  const [error, setError] = React.useState<string | null>(null)
  const [shots, setShots] = React.useState<Blob[]>([])
  React.useEffect(() => {
    if (!open) return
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
      .catch((e: Error) => setError(e.message))
    return () => stream?.getTracks().forEach((t) => t.stop())
  }, [open])
  const close = (o: boolean) => {
    setError(null)
    setShots([])
    onOpenChange(o)
  }
  const step = STEPS[Math.min(shots.length, STEPS.length - 1)]
  const shoot = () => {
    const v = video.current
    if (!v || !v.videoWidth) return
    const c = document.createElement("canvas")
    c.width = v.videoWidth
    c.height = v.videoHeight
    c.getContext("2d")?.drawImage(v, 0, 0)
    c.toBlob(
      (b) => {
        if (!b) return
        const next = [...shots, b]
        if (next.length < STEPS.length) {
          setShots(next)
          return
        }
        onCapture({ image: next[0], left: next[1], right: next[2] })
        close(false)
      },
      "image/jpeg",
      0.92
    )
  }
  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Chụp ảnh đăng ký</DialogTitle>
          <DialogDescription>
            Bỏ khẩu trang và kính râm. Chụp ba khung theo hiệu lệnh để kiểm tra
            người thật (ảnh in hoặc ảnh trên màn hình không quay đầu được).
          </DialogDescription>
        </DialogHeader>
        {error ? (
          <Alert variant="destructive">
            <AlertDescription>Không mở được camera: {error}</AlertDescription>
          </Alert>
        ) : (
          <>
            <ol
              className="grid grid-cols-3 gap-2 text-xs"
              aria-label="Các bước chụp"
            >
              {STEPS.map((st, i) => (
                <li
                  key={st.key}
                  aria-current={i === shots.length ? "step" : undefined}
                  className={cn(
                    "border px-2 py-1.5",
                    i < shots.length && "border-ok text-ok",
                    i === shots.length && "border-primary text-foreground",
                    i > shots.length && "text-muted-foreground"
                  )}
                >
                  {i + 1}. {st.label}
                  {i < shots.length && " — đã chụp"}
                </li>
              ))}
            </ol>
            <video
              ref={video}
              autoPlay
              playsInline
              muted
              className="aspect-video w-full bg-black object-contain"
            />
            <p className="text-sm font-medium" aria-live="polite">
              Bước {shots.length + 1}/{STEPS.length}: {step.label}
            </p>
          </>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={() => close(false)}>
            Hủy
          </Button>
          {shots.length > 0 && (
            <Button variant="outline" onClick={() => setShots([])}>
              Chụp lại từ đầu
            </Button>
          )}
          <Button onClick={shoot} disabled={!!error}>
            <CameraIcon data-icon="inline-start" />
            {shots.length < STEPS.length - 1
              ? `Chụp khung ${shots.length + 1}/${STEPS.length}`
              : "Chụp và đăng ký"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
