"""Khởi tạo tổ chức/người dùng/Edge trực tiếp trong CSDL (dùng cho CLI và kiểm thử)."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import timedelta

from argus_contracts import Role
from sqlalchemy import select

from argus_api.container import Container
from argus_api.db.models import AppUser, EdgeNode, Organization, RoleGrant, Room, Site
from argus_api.modules.admin import temp_password
from argus_api.modules.common import utcnow
from argus_api.security.tokens import new_activation_code


async def create_org(c: Container, code: str, name: str) -> Organization:
    async with c.db.session(owner=True) as s:
        org = await s.scalar(select(Organization).where(Organization.code == code.upper()))
        if org is None:
            org = Organization(code=code.upper(), name=name)
            s.add(org)
            await s.flush()
            await c.audit.append(
                s,
                org_id=org.id,
                actor_type="system",
                actor_id="cli",
                action="org.created",
                data={"code": org.code},
            )
        return org


async def create_user(
    c: Container,
    org_id: uuid.UUID,
    username: str,
    full_name: str,
    roles: list[Role],
    password: str | None = None,
    attributes: Mapping[str, object] | None = None,
    must_change: bool | None = None,
) -> tuple[AppUser, str]:
    pw = password or temp_password()
    async with c.db.session(owner=True) as s:
        user = await s.scalar(
            select(AppUser).where(AppUser.org_id == org_id, AppUser.username == username.lower())
        )
        if user is None:
            user = AppUser(
                org_id=org_id,
                username=username.lower(),
                full_name=full_name,
                password_hash=c.passwords.hash(pw),
                must_change_password=(password is None) if must_change is None else must_change,
                attributes=dict(attributes or {}),
            )
            s.add(user)
            await s.flush()
            for role in roles:
                s.add(RoleGrant(org_id=org_id, user_id=user.id, role=role.value, scope_type="org"))
            await c.audit.append(
                s,
                org_id=org_id,
                actor_type="system",
                actor_id="cli",
                action="user.created",
                target_type="app_user",
                target_id=user.id,
                data={"username": user.username, "roles": [r.value for r in roles]},
            )
        return user, pw


async def create_edge(
    c: Container, org_id: uuid.UUID, site_id: uuid.UUID, name: str, room_ids: list[uuid.UUID]
) -> tuple[EdgeNode, str]:
    code, code_hash = new_activation_code()
    async with c.db.session(owner=True) as s:
        node = await s.scalar(
            select(EdgeNode).where(EdgeNode.org_id == org_id, EdgeNode.name == name)
        )
        if node is None:
            node = EdgeNode(org_id=org_id, site_id=site_id, name=name)
            s.add(node)
        node.status, node.activation_code_hash, node.activation_expires_at = (
            "PENDING",
            code_hash,
            utcnow() + timedelta(hours=24),
        )
        node.api_key_hash = None
        await s.flush()
        for rid in room_ids:
            room = await s.get(Room, rid)
            if room:
                room.edge_node_id = node.id
        await c.audit.append(
            s,
            org_id=org_id,
            actor_type="system",
            actor_id="cli",
            action="edge.created",
            target_type="edge_node",
            target_id=node.id,
        )
        return node, code


async def first_site(c: Container, org_id: uuid.UUID) -> Site | None:
    async with c.db.session(owner=True) as s:
        return await s.scalar(
            select(Site).where(Site.org_id == org_id).order_by(Site.code).limit(1)
        )
