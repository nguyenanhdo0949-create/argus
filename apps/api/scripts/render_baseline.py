"""Sinh (một lần) file SQL nền của migration 0001 từ model — sau đó file được ĐÓNG BĂNG.

Mọi thay đổi model về sau phải đi kèm migration mới (alembic revision --autogenerate), không
sửa file nền. Kiểm thử `test_schema_matches_models` phát hiện mọi độ lệch giữa model và CSDL.

    uv run python apps/api/scripts/render_baseline.py
"""

from __future__ import annotations

from pathlib import Path

import argus_api.db.models  # noqa: F401 — nạp toàn bộ model
from argus_api.db.base import Base
from argus_api.domain.state_machines import INCIDENT_ACTIONS, SESSION_ACTIONS, allowed_pairs
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

OUT = Path(__file__).resolve().parent.parent / "src" / "argus_api" / "migrations" / "versions"

#: Bảng có org_id → bật Row-Level Security
RLS_EXEMPT = {"organization", "model_version", "outbox"}


def render_tables() -> str:
    dialect = postgresql.dialect()
    parts = ["-- ARGUS baseline schema (frozen). Sinh bởi apps/api/scripts/render_baseline.py\n"]
    for table in Base.metadata.sorted_tables:
        parts.append(str(CreateTable(table).compile(dialect=dialect)).strip() + ";\n")
        for idx in sorted(table.indexes, key=lambda i: i.name or ""):
            parts.append(str(CreateIndex(idx).compile(dialect=dialect)).strip() + ";\n")
    return "\n".join(parts)


def _values(pairs: set[tuple[str, str]]) -> str:
    return ", ".join(f"('{a}','{b}')" for a, b in sorted(pairs))


def render_security() -> str:
    org_tables = sorted(
        t.name for t in Base.metadata.sorted_tables if "org_id" in t.c and t.name not in RLS_EXEMPT
    )
    rls = "\n".join(
        f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;\n"
        f"CREATE POLICY tenant_isolation ON {t} USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));"
        for t in org_tables
    )
    return f"""-- ARGUS baseline security (frozen): RLS, trigger, quyền, partition.

-- ── Cách ly đa tổ chức (Row-Level Security) ──
CREATE OR REPLACE FUNCTION argus_tenant_ok(row_org uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('app.is_platform', true), 'off') = 'on'
      OR row_org = NULLIF(current_setting('app.org_id', true), '')::uuid
$$;

{rls}

ALTER TABLE organization ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON organization USING (argus_tenant_ok(id)) WITH CHECK (argus_tenant_ok(id));
ALTER TABLE outbox ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON outbox USING (org_id IS NULL OR argus_tenant_ok(org_id)) WITH CHECK (org_id IS NULL OR argus_tenant_ok(org_id));

-- ── Bảng chỉ cho phép thêm (append-only): nhật ký kiểm toán, chuỗi lưu giữ bằng chứng ──
CREATE OR REPLACE FUNCTION argus_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'Bảng % chỉ cho phép thêm mới (append-only)', TG_TABLE_NAME USING ERRCODE = '42501';
END $$;
CREATE TRIGGER audit_record_append_only BEFORE UPDATE OR DELETE ON audit_record FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
CREATE TRIGGER custody_log_append_only BEFORE UPDATE OR DELETE ON custody_log FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();
CREATE TRIGGER audit_daily_root_append_only BEFORE UPDATE OR DELETE ON audit_daily_root FOR EACH ROW EXECUTE FUNCTION argus_forbid_mutation();

-- ── Máy trạng thái kiểm tra lại tại CSDL (phòng thủ 2 lớp) ──
CREATE OR REPLACE FUNCTION argus_guard_session_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (VALUES {_values(allowed_pairs(SESSION_ACTIONS))}) THEN
    RAISE EXCEPTION 'Chuyển trạng thái ca thi không hợp lệ: % -> %', OLD.status, NEW.status USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER exam_session_status_guard BEFORE UPDATE OF status ON exam_session FOR EACH ROW EXECUTE FUNCTION argus_guard_session_status();

CREATE OR REPLACE FUNCTION argus_guard_incident_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (VALUES {_values(allowed_pairs(INCIDENT_ACTIONS))}) THEN
    RAISE EXCEPTION 'Chuyển trạng thái vụ việc không hợp lệ: % -> %', OLD.status, NEW.status USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER incident_status_guard BEFORE UPDATE OF status ON incident FOR EACH ROW EXECUTE FUNCTION argus_guard_incident_status();

-- ── Đồng bộ khung giờ ca thi xuống các bảng phân công (để ràng buộc EXCLUDE luôn đúng) ──
CREATE OR REPLACE FUNCTION argus_sync_session_window() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE room_allocation SET time_window = NEW.time_window WHERE session_id = NEW.id;
  UPDATE seat_assignment SET time_window = NEW.time_window WHERE session_id = NEW.id;
  UPDATE proctor_assignment SET time_window = NEW.time_window WHERE session_id = NEW.id;
  RETURN NEW;
END $$;
CREATE TRIGGER exam_session_window_sync AFTER UPDATE OF starts_at, ends_at ON exam_session
  FOR EACH ROW WHEN (OLD.starts_at IS DISTINCT FROM NEW.starts_at OR OLD.ends_at IS DISTINCT FROM NEW.ends_at)
  EXECUTE FUNCTION argus_sync_session_window();

-- ── Partition theo tháng cho detection_event ──
CREATE OR REPLACE FUNCTION argus_ensure_event_partitions(months_ahead int DEFAULT 3) RETURNS int LANGUAGE plpgsql AS $$
DECLARE
  start_month date := date_trunc('month', now() - interval '1 month')::date;
  i int; s date; e date; pname text; created int := 0;
BEGIN
  FOR i IN 0..(months_ahead + 1) LOOP
    s := (start_month + make_interval(months => i))::date;
    e := (s + interval '1 month')::date;
    pname := format('detection_event_%s', to_char(s, 'YYYYMM'));
    IF to_regclass(pname) IS NULL THEN
      EXECUTE format('CREATE TABLE %I PARTITION OF detection_event FOR VALUES FROM (%L) TO (%L)', pname, s, e);
      created := created + 1;
    END IF;
  END LOOP;
  RETURN created;
END $$;
SELECT argus_ensure_event_partitions(3);
CREATE TABLE IF NOT EXISTS detection_event_default PARTITION OF detection_event DEFAULT;

-- ── Quyền của tài khoản ứng dụng (RLS luôn áp dụng) ──
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'argus_app') THEN
    GRANT USAGE ON SCHEMA public TO argus_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO argus_app;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO argus_app;
    REVOKE UPDATE, DELETE, TRUNCATE ON audit_record, audit_daily_root, custody_log FROM argus_app;
    REVOKE ALL ON alembic_version FROM argus_app;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO argus_app;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO argus_app;
  END IF;
END $$;
"""


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "0001_baseline_tables.sql").write_text(render_tables(), "utf-8")
    (OUT / "0001_baseline_security.sql").write_text(render_security(), "utf-8")
    print(f"Đã ghi {OUT / '0001_baseline_tables.sql'} và 0001_baseline_security.sql")
