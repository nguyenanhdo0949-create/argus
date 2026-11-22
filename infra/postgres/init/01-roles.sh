#!/bin/sh
# Tạo vai trò ứng dụng (bị ràng buộc bởi Row-Level Security) và CSDL kiểm thử.
# argus_owner: sở hữu bảng, chạy migration (bỏ qua RLS vì là owner).
# argus_app:   tài khoản ứng dụng dùng khi phục vụ request — RLS luôn được áp dụng.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'argus_app') THEN
    CREATE ROLE argus_app LOGIN PASSWORD '${ARGUS_APP_PASSWORD}' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
END
\$\$;
GRANT CONNECT ON DATABASE argus TO argus_app;
CREATE DATABASE argus_test OWNER argus_owner;
GRANT CONNECT ON DATABASE argus_test TO argus_app;
EOSQL
