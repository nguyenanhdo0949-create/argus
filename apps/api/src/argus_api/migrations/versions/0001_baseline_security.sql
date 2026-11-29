-- ARGUS baseline security (frozen): RLS, trigger, quyền, partition.

-- ── Cách ly đa tổ chức (Row-Level Security) ──
CREATE OR REPLACE FUNCTION argus_tenant_ok(row_org uuid) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(current_setting('app.is_platform', true), 'off') = 'on'
      OR row_org = NULLIF(current_setting('app.org_id', true), '')::uuid
$$;

ALTER TABLE accommodation ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON accommodation USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE analysis_run ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON analysis_run USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE app_user ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON app_user USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE appeal ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON appeal USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE audit_daily_root ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit_daily_root USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE audit_record ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON audit_record USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE camera_calibration ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON camera_calibration USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE candidate ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON candidate USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE check_in ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON check_in USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE collusion_finding ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON collusion_finding USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE consent ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON consent USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE custody_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON custody_log USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE data_key ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON data_key USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE deletion_certificate ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON deletion_certificate USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE detection_event ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON detection_event USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE device ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON device USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE edge_node ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON edge_node USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE evidence ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON evidence USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE exam ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON exam USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE exam_session ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON exam_session USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE face_template ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON face_template USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE incident ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON incident USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE incident_event ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON incident_event USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE integrity_report ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON integrity_report USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE job ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON job USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE permitted_absence ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON permitted_absence USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE policy_profile ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON policy_profile USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE proctor_assignment ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON proctor_assignment USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE refresh_token ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON refresh_token USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE response_sheet ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON response_sheet USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE retention_policy ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON retention_policy USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE review ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON review USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE role_grant ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON role_grant USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE room ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON room USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE room_allocation ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON room_allocation USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE seal ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON seal USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE seat ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON seat USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE seat_assignment ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON seat_assignment USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE signal_minute ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON signal_minute USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE site ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON site USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE telemetry ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON telemetry USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));
ALTER TABLE variant ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON variant USING (argus_tenant_ok(org_id)) WITH CHECK (argus_tenant_ok(org_id));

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
  IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (VALUES ('CHECK_IN','IN_PROGRESS'), ('DRAFT','CANCELLED'), ('DRAFT','SCHEDULED'), ('ENDED','SEALED'), ('IN_PROGRESS','ENDED'), ('IN_PROGRESS','PAUSED'), ('PAUSED','ENDED'), ('PAUSED','IN_PROGRESS'), ('SCHEDULED','CANCELLED'), ('SCHEDULED','CHECK_IN'), ('SCHEDULED','IN_PROGRESS'), ('SEALED','ARCHIVED')) THEN
    RAISE EXCEPTION 'Chuyển trạng thái ca thi không hợp lệ: % -> %', OLD.status, NEW.status USING ERRCODE = '23514';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER exam_session_status_guard BEFORE UPDATE OF status ON exam_session FOR EACH ROW EXECUTE FUNCTION argus_guard_session_status();

CREATE OR REPLACE FUNCTION argus_guard_incident_status() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.status IS DISTINCT FROM OLD.status AND (OLD.status, NEW.status) NOT IN (VALUES ('ACKNOWLEDGED','CONFIRMED'), ('ACKNOWLEDGED','DISMISSED'), ('ACKNOWLEDGED','ESCALATED'), ('ACKNOWLEDGED','MERGED'), ('APPEALED','OVERTURNED'), ('APPEALED','UPHELD'), ('CONFIRMED','DECIDED'), ('DECIDED','APPEALED'), ('DECIDED','CLOSED'), ('DISMISSED','CLOSED'), ('ESCALATED','CONFIRMED'), ('ESCALATED','DISMISSED'), ('OPEN','ACKNOWLEDGED'), ('OPEN','CONFIRMED'), ('OPEN','DISMISSED'), ('OPEN','ESCALATED'), ('OPEN','MERGED'), ('OVERTURNED','CLOSED'), ('UPHELD','CLOSED')) THEN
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
