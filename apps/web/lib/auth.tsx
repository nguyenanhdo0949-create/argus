"use client"

import { useQueryClient } from "@tanstack/react-query"
import * as React from "react"

import {
  ApiError,
  api,
  bindSessionHandlers,
  refreshAccessToken,
  setAccessToken,
  unwrap,
  type Me,
  type TokenOut,
} from "@/lib/api/client"

type Status = "loading" | "anonymous" | "authenticated"

type LoginResult = { kind: "ok" } | { kind: "mfa"; mfaToken: string }

type AuthContextValue = {
  status: Status
  user: Me | null
  can: (perm: string) => boolean
  login: (
    org: string,
    username: string,
    password: string
  ) => Promise<LoginResult>
  verifyMfa: (mfaToken: string, code: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = React.createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = React.useState<Status>("loading")
  const [user, setUser] = React.useState<Me | null>(null)
  const timer = React.useRef<ReturnType<typeof setTimeout> | null>(null)
  const qc = useQueryClient()

  const schedule = React.useCallback((expiresIn: number) => {
    if (timer.current) clearTimeout(timer.current)
    const ms = Math.max(15_000, (expiresIn - 60) * 1000)
    timer.current = setTimeout(() => void refreshAccessToken(), ms)
  }, [])

  const accept = React.useCallback(
    (t: TokenOut) => {
      setAccessToken(t.access_token)
      setUser(t.user)
      setStatus("authenticated")
      schedule(t.expires_in)
    },
    [schedule]
  )

  const clear = React.useCallback(() => {
    if (timer.current) clearTimeout(timer.current)
    setAccessToken(null)
    setUser(null)
    setStatus("anonymous")
    qc.clear()
  }, [qc])

  React.useEffect(() => {
    bindSessionHandlers(clear, accept)
    let alive = true
    void refreshAccessToken().then((t) => {
      if (!alive) return
      if (t) accept(t)
      else setStatus("anonymous")
    })
    return () => {
      alive = false
      if (timer.current) clearTimeout(timer.current)
    }
  }, [accept, clear])

  const value = React.useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      can: (perm) => !!user?.permissions.includes(perm),
      async login(org, username, password) {
        const res = await unwrap(
          api.POST("/api/v1/auth/login", {
            body: { org_code: org, username, password },
          })
        )
        if ("mfa_required" in res)
          return { kind: "mfa", mfaToken: res.mfa_token }
        accept(res)
        return { kind: "ok" }
      },
      async verifyMfa(mfaToken, code) {
        accept(
          await unwrap(
            api.POST("/api/v1/auth/mfa/verify", {
              body: { mfa_token: mfaToken, code },
            })
          )
        )
      },
      async logout() {
        try {
          await api.POST("/api/v1/auth/logout")
        } catch (e) {
          if (!(e instanceof ApiError)) throw e
        }
        clear()
      },
    }),
    [status, user, accept, clear]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = React.useContext(AuthContext)
  if (!ctx) throw new Error("useAuth phải nằm trong AuthProvider")
  return ctx
}
