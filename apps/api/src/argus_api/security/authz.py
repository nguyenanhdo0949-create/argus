"""Phân quyền: RBAC (vai trò → quyền) + ABAC (phạm vi điểm thi, khung giờ phân công).

Ma trận tương ứng Phần VII.2 của kế hoạch. Quyền "theo ngữ cảnh" (xem trực tiếp, xử lý cảnh
báo) còn phải qua kiểm tra ABAC tại `argus_api.services.access`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from argus_contracts import Role


class Perm(StrEnum):
    ORG_MANAGE = "org.manage"
    USER_MANAGE = "user.manage"
    DEVICE_MANAGE = "device.manage"
    POLICY_MANAGE = "policy.manage"
    RETENTION_MANAGE = "retention.manage"
    EXAM_PLAN = "exam.plan"
    EXAM_READ = "exam.read"
    CANDIDATE_MANAGE = "candidate.manage"
    CANDIDATE_READ = "candidate.read"
    BIOMETRIC_ENROLL = "biometric.enroll"
    CHECKIN_OPERATE = "checkin.operate"
    SESSION_OPERATE = "session.operate"
    SESSION_SEAL = "session.seal"
    LIVE_VIEW = "live.view"
    ALERT_HANDLE = "alert.handle"
    INCIDENT_READ = "incident.read"
    INCIDENT_COSIGN = "incident.cosign"
    INCIDENT_DECIDE = "incident.decide"
    APPEAL_DECIDE = "appeal.decide"
    EVIDENCE_VIEW = "evidence.view"
    EVIDENCE_EXPORT = "evidence.export"
    ANALYTICS_RUN = "analytics.run"
    REPORT_EXPORT = "report.export"
    AUDIT_READ = "audit.read"
    AUDIT_VERIFY = "audit.verify"
    DSR_MANAGE = "privacy.dsr"  # xử lý yêu cầu của chủ thể dữ liệu (xuất, xóa/ẩn danh)


P = Perm
ROLE_PERMS: dict[Role, frozenset[Perm]] = {
    Role.ORG_ADMIN: frozenset(
        {
            P.ORG_MANAGE,
            P.DSR_MANAGE,
            P.USER_MANAGE,
            P.DEVICE_MANAGE,
            P.POLICY_MANAGE,
            P.RETENTION_MANAGE,
            P.AUDIT_READ,
            P.EXAM_READ,
        }
    ),
    Role.EXAM_COORDINATOR: frozenset(
        {
            P.EXAM_PLAN,
            P.EXAM_READ,
            P.CANDIDATE_MANAGE,
            P.CANDIDATE_READ,
            P.BIOMETRIC_ENROLL,
            P.ANALYTICS_RUN,
            P.REPORT_EXPORT,
            P.INCIDENT_READ,
            P.POLICY_MANAGE,
        }
    ),
    Role.CHIEF_PROCTOR: frozenset(
        {
            P.EXAM_READ,
            P.CANDIDATE_READ,
            P.CHECKIN_OPERATE,
            P.SESSION_OPERATE,
            P.SESSION_SEAL,
            P.LIVE_VIEW,
            P.ALERT_HANDLE,
            P.INCIDENT_READ,
            P.INCIDENT_COSIGN,
            P.EVIDENCE_VIEW,
            P.EVIDENCE_EXPORT,
            P.REPORT_EXPORT,
        }
    ),
    Role.PROCTOR: frozenset(
        {
            P.EXAM_READ,
            P.CANDIDATE_READ,
            P.CHECKIN_OPERATE,
            P.SESSION_OPERATE,
            P.LIVE_VIEW,
            P.ALERT_HANDLE,
            P.INCIDENT_READ,
            P.EVIDENCE_VIEW,
        }
    ),
    Role.REVIEWER: frozenset(
        {
            P.EXAM_READ,
            P.INCIDENT_READ,
            P.EVIDENCE_VIEW,
            P.EVIDENCE_EXPORT,
            P.INCIDENT_DECIDE,
            P.APPEAL_DECIDE,
            P.REPORT_EXPORT,
            P.ANALYTICS_RUN,
        }
    ),
    Role.AUDITOR: frozenset({P.AUDIT_READ, P.AUDIT_VERIFY, P.EXAM_READ, P.INCIDENT_READ}),
}

#: Quyền cần thêm kiểm tra ngữ cảnh phòng/khung giờ khi người dùng chỉ là PROCTOR
CONTEXTUAL_PERMS = frozenset(
    {
        P.LIVE_VIEW,
        P.ALERT_HANDLE,
        P.CHECKIN_OPERATE,
        P.SESSION_OPERATE,
        P.EVIDENCE_VIEW,
        P.INCIDENT_READ,
    }
)


@dataclass(frozen=True, slots=True)
class Grant:
    role: Role
    scope_type: Literal["org", "site"] = "org"
    scope_id: uuid.UUID | None = None

    def to_claim(self) -> dict[str, Any]:
        return {
            "r": self.role.value,
            "t": self.scope_type,
            "s": str(self.scope_id) if self.scope_id else None,
        }

    @classmethod
    def from_claim(cls, c: dict[str, Any]) -> Grant:
        return cls(Role(c["r"]), c.get("t", "org"), uuid.UUID(c["s"]) if c.get("s") else None)


@dataclass(frozen=True, slots=True)
class Principal:
    kind: Literal["user", "edge", "system"]
    org_id: uuid.UUID
    user_id: uuid.UUID | None = None
    username: str = ""
    grants: tuple[Grant, ...] = ()
    edge_node_id: uuid.UUID | None = None
    mfa: bool = False
    ip: str | None = None
    family_id: uuid.UUID | None = None
    restrictions: tuple[str, ...] = ()
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def actor_id(self) -> str:
        return str(self.user_id or self.edge_node_id or "system")

    @property
    def roles(self) -> frozenset[Role]:
        return frozenset(g.role for g in self.grants)

    def has(self, perm: Perm) -> bool:
        return any(perm in ROLE_PERMS[g.role] for g in self.grants)

    def has_role(self, role: Role) -> bool:
        return role in self.roles

    def org_wide(self, perm: Perm) -> bool:
        """Có quyền trên toàn tổ chức (không cần kiểm tra phòng/khung giờ)?"""
        for g in self.grants:
            if perm not in ROLE_PERMS[g.role] or g.scope_type != "org":
                continue
            if g.role is Role.PROCTOR and perm in CONTEXTUAL_PERMS:
                continue  # giám thị luôn bị giới hạn theo phân công
            return True
        return False

    def site_scopes(self, perm: Perm) -> frozenset[uuid.UUID]:
        return frozenset(
            g.scope_id
            for g in self.grants
            if g.scope_type == "site"
            and g.scope_id
            and perm in ROLE_PERMS[g.role]
            and g.role is not Role.PROCTOR
        )
