# ARGUS — lệnh phát triển dùng chung cho Windows và Linux.
#   uv run just            # liệt kê lệnh
#   uv run just ci         # mọi cổng chất lượng như CI (trừ build image)
# `just` có sẵn trong nhóm dev của uv (gói rust-just) ⇒ không cần cài riêng.
# Mỗi dòng của một lệnh chạy riêng trong shell (PowerShell trên Windows, sh trên Linux) ⇒ không dùng `cd`/`&&`,
# đổi thư mục bằng cờ của công cụ (`uv --directory`, `pnpm --dir`).

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

core_src := "apps/api/src packages/contracts/src packages/optimizer/src packages/analytics/src packages/watermark/src apps/exam-agent/src"
edge_src := "packages/vision-core/src packages/audio-core/src packages/rf-core/src apps/edge-agent/src"
dev_compose := "infra/compose/dev.yml"
docs_tool := "uv tool run --with-requirements docs/requirements.txt --from mkdocs mkdocs"

# Liệt kê lệnh
default:
    @just --list --unsorted

# Cài môi trường: Core (uv workspace), Edge (môi trường riêng), Console (pnpm), hook git
setup:
    uv sync
    uv sync --directory apps/edge-agent
    pnpm --dir apps/web install
    uv run pre-commit install

# Bật hạ tầng dev: PostgreSQL (RLS), Valkey, NATS, S3, MediaMTX, Mailpit
up:
    docker compose -f {{dev_compose}} up -d --wait

# Tắt hạ tầng dev (giữ dữ liệu)
down:
    docker compose -f {{dev_compose}} down

# Core API dev (http://127.0.0.1:8000) — cần `just up`
api:
    uv run argus serve --port 8000

# Console dev (http://127.0.0.1:3000)
web:
    pnpm --dir apps/web dev

# Định dạng mã (sửa tại chỗ)
fmt:
    uv run ruff format .
    uv run ruff check --fix .
    pnpm --dir apps/web format

# Lint, không sửa
lint:
    uv run ruff format --check .
    uv run ruff check .
    pnpm --dir apps/web lint

# Kiểu Python (mypy strict) — Core và Edge kiểm riêng
typecheck-py:
    uv run mypy {{core_src}}
    uv run mypy {{edge_src}}

# Kiểu toàn bộ (Python + TypeScript)
typecheck: typecheck-py
    pnpm --dir apps/web typecheck

# Kiểm thử Core: đơn vị + thuộc tính + tích hợp (tích hợp tự bỏ qua nếu chưa `just up`)
test *args:
    uv run pytest -q {{args}}

# Kiểm thử Core, chỉ đơn vị (không cần hạ tầng)
test-unit:
    uv run pytest -q -m "not integration"

# Kiểm thử Edge (môi trường riêng)
test-edge:
    uv run --directory apps/edge-agent pytest -q

# Kiểm thử ML (môi trường riêng, có torch — không chạy trong CI)
test-ml:
    uv run --directory ml pytest -q

# Kiểm thử đầu-cuối Console bằng Playwright (tự bật API + web trên cổng riêng; cần `just up`)
e2e *args:
    pnpm --dir apps/web test:e2e {{args}}

# Build Console production
build-web:
    pnpm --dir apps/web build

# Build trang tài liệu (site/), dừng nếu có cảnh báo
docs:
    {{docs_tool}} build --strict

# Xem trang tài liệu (http://127.0.0.1:8077)
docs-serve:
    {{docs_tool}} serve -a 127.0.0.1:8077

# Quét bảo mật như job security của CI: phụ thuộc Python/web, SAST
audit:
    uv export --frozen --no-dev --no-emit-workspace --no-emit-local --format requirements-txt -q -o var/audit-core.txt
    uv export --frozen --no-dev --no-emit-workspace --no-emit-local --format requirements-txt -q --project apps/edge-agent -o var/audit-edge.txt
    uv run pip-audit --progress-spinner off --disable-pip -r var/audit-core.txt
    uv run pip-audit --progress-spinner off --disable-pip -r var/audit-edge.txt
    uv run bandit -q -r apps/api/src apps/edge-agent/src apps/exam-agent/src packages -x "*/tests/*" -ll
    pnpm --dir apps/web audit --prod --audit-level high

# Mọi cổng chất lượng như CI (trừ build image và quét bằng docker)
ci: lint typecheck test test-edge build-web docs

# Chạy mọi hook pre-commit trên toàn bộ mã
precommit:
    uv run pre-commit run --all-files

# Đo bộ tối ưu lập kế hoạch thi (CP-SAT) — docs/evaluation/optimizer.md
bench-optimizer n="3000" seed="2":
    uv run python scripts/bench_optimizer.py --candidates {{n}} --seed {{seed}} --out var/bench/opt-{{n}}.json

# SBOM + quét image (cần đã build image cục bộ) — docs/security/supply-chain.md
supply-chain:
    bash scripts/supply-chain.sh sbom
    bash scripts/supply-chain.sh scan

# Video demo tự động (Console thật, dữ liệu tổng hợp) → dist/demo/argus-demo.mp4 — cần `just up`
demo-video:
    pnpm --dir apps/web exec playwright test -c playwright.demo.config.ts
    uv run --directory apps/edge-agent python ../../scripts/make_demo_video.py

# Dựng dữ liệu trình diễn (CSDL riêng argus_show) và phục vụ API trình diễn
showcase:
    uv run python scripts/showcase.py --serve
