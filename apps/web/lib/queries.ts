"use client"

/** Truy vấn dùng chung (khóa cache ổn định để realtime làm mới đúng chỗ). */
import { useQuery } from "@tanstack/react-query"

import { api, unwrap, type Schemas } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"

export type Incident = Schemas["IncidentOut"]
export type Session = Schemas["SessionOut"]

export type PlanSeat = {
  seat_assignment_id: string
  seat_id: string
  label: string
  row: number
  col: number
  x_m: number
  y_m: number
  candidate_id: string
  candidate_code: string
  candidate_name: string
  class_group: string | null
  variant: string | null
  status: "ASSIGNED" | "CHECKED_IN" | "ABSENT" | "CANCELLED"
}
export type PlanRoom = {
  room_id: string
  code: string
  name: string
  seats: PlanSeat[]
}
export type SeatPlan = { session_id: string; rooms: PlanRoom[] }

export function useLiveSessions() {
  const { can } = useAuth()
  return useQuery({
    queryKey: ["sessions", "live"],
    queryFn: async () => {
      const all = await unwrap(api.GET("/api/v1/sessions"))
      return all.filter(
        (s) =>
          s.status === "IN_PROGRESS" ||
          s.status === "PAUSED" ||
          s.status === "CHECK_IN"
      )
    },
    enabled: can("exam.read"),
    refetchInterval: 60_000,
  })
}

export function useSeatPlan(sessionId: string | undefined) {
  return useQuery({
    queryKey: ["seat-plan", sessionId],
    queryFn: async () =>
      (await unwrap(
        api.GET("/api/v1/sessions/{session_id}/seat-plan", {
          params: { path: { session_id: sessionId! } },
        })
      )) as unknown as SeatPlan,
    enabled: !!sessionId,
    staleTime: 60_000,
  })
}

export function useActiveIncidents(sessionId?: string) {
  const { can } = useAuth()
  return useQuery({
    queryKey: ["incidents", "active", sessionId ?? "all"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/incidents", {
          params: {
            query: {
              active_only: true,
              limit: 500,
              ...(sessionId ? { session_id: sessionId } : {}),
            },
          },
        })
      ),
    enabled: can("incident.read"),
    refetchInterval: 30_000,
  })
}

export function useEdgeNodes() {
  const { can } = useAuth()
  return useQuery({
    queryKey: ["edge-nodes"],
    queryFn: () => unwrap(api.GET("/api/v1/edge-nodes")),
    enabled: can("device.manage"),
    refetchInterval: 20_000,
  })
}
