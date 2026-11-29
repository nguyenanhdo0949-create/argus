/**
 * Đa ngôn ngữ cho các màn hình THÍ SINH dùng (P3.2 — kiosk điểm danh, trang thi trên máy): tiếng Việt mặc định,
 * tiếng Anh cho thí sinh quốc tế. Console của cán bộ giữ tiếng Việt (ngôn ngữ nghiệp vụ, biên bản, quy chế — ADR-0024).
 *
 * Không thêm thư viện: mỗi màn hình một từ điển có kiểu — bản tiếng Anh phải đủ đúng các khóa của bản tiếng Việt
 * (`defineMessages` bắt lỗi lúc biên dịch). Tham số dạng `{ten}`.
 */
import * as React from "react"

export type Locale = "vi" | "en"
export const LOCALES: { value: Locale; label: string }[] = [
  { value: "vi", label: "Tiếng Việt" },
  { value: "en", label: "English" },
]

export type Messages<K extends string> = Record<Locale, Record<K, string>>

/** Khai báo từ điển: khóa lấy từ bản tiếng Việt, bản tiếng Anh thiếu/thừa khóa ⇒ lỗi kiểu. */
export function defineMessages<K extends string>(
  vi: Record<K, string>,
  en: Record<K, string>
): Messages<K> {
  return { vi, en }
}

export type Translate<K extends string> = (
  key: K,
  vars?: Record<string, string | number>
) => string

export function translator<K extends string>(
  messages: Messages<K>,
  locale: Locale
): Translate<K> {
  return (key, vars) => {
    let s = messages[locale][key]
    for (const [k, v] of Object.entries(vars ?? {}))
      s = s.replaceAll(`{${k}}`, String(v))
    return s
  }
}

/**
 * Hàm dịch theo ngôn ngữ đang chọn; đồng thời đặt `lang` của trang để trình đọc màn hình đọc đúng giọng
 * (trả lại `vi` khi rời màn hình).
 */
export function useTranslate<K extends string>(
  messages: Messages<K>,
  locale: Locale
): Translate<K> {
  React.useEffect(() => {
    document.documentElement.lang = locale
    return () => {
      document.documentElement.lang = "vi"
    }
  }, [locale])
  return React.useMemo(() => translator(messages, locale), [messages, locale])
}

const KEY = "argus.locale"
const listeners = new Set<() => void>()

function stored(): Locale {
  try {
    return window.localStorage.getItem(KEY) === "en" ? "en" : "vi"
  } catch {
    return "vi"
  }
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb)
  window.addEventListener("storage", cb)
  return () => {
    listeners.delete(cb)
    window.removeEventListener("storage", cb)
  }
}

/** Ngôn ngữ nhớ trên máy (trang thi của chính thí sinh). Kiosk dùng chung thì KHÔNG nhớ — xem trang kiosk. */
export function useStoredLocale(): [Locale, (l: Locale) => void] {
  const locale = React.useSyncExternalStore<Locale>(
    subscribe,
    stored,
    () => "vi"
  )
  const set = React.useCallback((l: Locale) => {
    try {
      window.localStorage.setItem(KEY, l)
    } catch {
      /* bộ nhớ bị chặn: chỉ đổi trong phiên */
    }
    listeners.forEach((f) => f())
  }, [])
  return [locale, set]
}
