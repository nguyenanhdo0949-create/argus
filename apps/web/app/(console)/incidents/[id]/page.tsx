"use client"

import { ArrowLeftIcon } from "@phosphor-icons/react"
import { useParams } from "next/navigation"

import { IncidentWorkspace } from "@/components/incident/incident-workspace"
import { LinkButton } from "@/components/link-button"

export default function IncidentPage() {
  const { id } = useParams<{ id: string }>()
  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col">
      <div className="px-4 pt-4 lg:px-6">
        <LinkButton variant="ghost" size="sm" href="/incidents">
          <ArrowLeftIcon data-icon="inline-start" />
          Danh sách vụ việc
        </LinkButton>
      </div>
      <IncidentWorkspace id={id} />
    </div>
  )
}
