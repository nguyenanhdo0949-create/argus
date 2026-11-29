/**
 * Máy khách API có kiểu (sinh từ OpenAPI của Core — `pnpm gen:api`).
 *
 * - Access token CHỈ nằm trong bộ nhớ (không localStorage) ⇒ XSS không đọc được token bền.
 * - Refresh token là cookie HttpOnly SameSite=Strict, path /api/v1/auth — Console gọi Core qua
 *   rewrite cùng nguồn gốc nên cookie tự đi kèm.
 * - 401 ⇒ thử refresh MỘT lần (gộp các yêu cầu đồng thời) rồi gửi lại; thất bại ⇒ đăng xuất.
 */
import createClient, { type Middleware } from "openapi-fetch"

import type { components, paths } from "./schema"

export type Schemas = components["schemas"]
export type TokenOut = Schemas["TokenOut"]
export type Me = Schemas["MeOut"]

/** Lỗi RFC 9457 (application/problem+json) từ Core */
export class ApiError extends Error {
  readonly status: number
  readonly title: string
  readonly detail: unknown

  constructor(status: number, title: string, detail: unknown) {
    super(typeof detail === "string" ? detail : title)
    this.status = status
    this.title = title
    this.detail = detail
  }
}

let accessToken: string | null = null
let refreshing: Promise<TokenOut | null> | null = null
let onSessionLost: (() => void) | null = null
let onTokenRefreshed: ((t: TokenOut) => void) | null = null

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function getAccessToken() {
  return accessToken
}

export function bindSessionHandlers(
  lost: () => void,
  refreshed: (t: TokenOut) => void
) {
  onSessionLost = lost
  onTokenRefreshed = refreshed
}

/** Làm mới access token bằng cookie refresh; gộp các lời gọi đồng thời thành một. */
export function refreshAccessToken(): Promise<TokenOut | null> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const r = await fetch("/api/v1/auth/refresh", {
          method: "POST",
          credentials: "same-origin",
        })
        if (!r.ok) return null
        const t = (await r.json()) as TokenOut
        accessToken = t.access_token
        onTokenRefreshed?.(t)
        return t
      } catch {
        return null
      } finally {
        setTimeout(() => {
          refreshing = null
        }, 0)
      }
    })()
  }
  return refreshing
}

const pending = new Map<string, Request>()

const auth: Middleware = {
  async onRequest({ request, id }) {
    if (accessToken)
      request.headers.set("Authorization", `Bearer ${accessToken}`)
    if (!request.url.includes("/api/v1/auth/")) pending.set(id, request.clone())
    return request
  },
  async onResponse({ response, id }) {
    const original = pending.get(id)
    pending.delete(id)
    if (response.status !== 401 || !original) return response
    const t = await refreshAccessToken()
    if (!t) {
      onSessionLost?.()
      return response
    }
    const retry = new Request(original, {
      headers: new Headers(original.headers),
    })
    retry.headers.set("Authorization", `Bearer ${t.access_token}`)
    return fetch(retry)
  },
  onError({ id }) {
    pending.delete(id)
  },
}

export const api = createClient<paths>({
  baseUrl: "",
  credentials: "same-origin",
})
api.use(auth)

type Result<T> = { data?: T; error?: unknown; response: Response }

/** Trả dữ liệu hoặc ném ApiError có thông điệp tiếng Việt từ Core. */
export async function unwrap<T>(p: Promise<Result<T>>): Promise<T> {
  const { data, error, response } = await p
  if (error !== undefined || !response.ok) {
    const e = (error ?? {}) as { title?: string; detail?: unknown }
    throw new ApiError(
      response.status,
      e.title ?? response.statusText,
      e.detail ?? e.title ?? "Yêu cầu thất bại"
    )
  }
  return data as T
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (typeof e.detail === "string") return e.detail
    if (Array.isArray(e.detail)) {
      return e.detail
        .map(
          (d: { loc?: unknown[]; msg?: string }) =>
            `${(d.loc ?? []).slice(1).join(".")}: ${d.msg ?? ""}`
        )
        .join("; ")
    }
    return e.title
  }
  if (e instanceof Error) return e.message
  return "Đã xảy ra lỗi không xác định"
}

/** Tải tệp nhị phân có xác thực (PDF biên bản, gói bằng chứng ZIP). */
export async function downloadFile(path: string, filename: string) {
  const doFetch = () =>
    fetch(path, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      credentials: "same-origin",
    })
  let r = await doFetch()
  if (r.status === 401 && (await refreshAccessToken())) r = await doFetch()
  if (!r.ok)
    throw new ApiError(
      r.status,
      r.statusText,
      `Không tải được tệp (${r.status})`
    )
  const blob = await r.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

/** Gửi multipart/form-data có xác thực (ảnh hiện trường, nhập Excel/CSV, ảnh đăng ký khuôn mặt). */
export async function postForm<T>(path: string, form: FormData): Promise<T> {
  const doFetch = () =>
    fetch(path, {
      method: "POST",
      body: form,
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      credentials: "same-origin",
    })
  let r = await doFetch()
  if (r.status === 401 && (await refreshAccessToken())) r = await doFetch()
  const body = r.headers.get("content-type")?.includes("json")
    ? await r.json()
    : null
  if (!r.ok)
    throw new ApiError(
      r.status,
      body?.title ?? r.statusText,
      body?.detail ?? `Yêu cầu thất bại (${r.status})`
    )
  return body as T
}
