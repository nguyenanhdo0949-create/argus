# Đóng góp cho ARGUS

Cảm ơn bạn quan tâm. Tài liệu này nói cách dựng môi trường, quy ước nhánh và commit, các cổng chất lượng và tiêu chí
"hoàn thành" của một thay đổi.

## 1. Môi trường

| Công cụ | Phiên bản | Dùng cho |
|---|---|---|
| Python + [uv](https://docs.astral.sh/uv/) | 3.12, uv 0.13.9 | Core, Edge, ML, công cụ (`just`, `pre-commit`, `mypy` nằm trong nhóm dev) |
| Node.js + pnpm | 24, pnpm 12 | Console `apps/web` |
| Docker + Compose | Engine 29, Compose v2 | Hạ tầng dev, image, công cụ quét |
| Git | ≥ 2.40 | — |

```bash
uv run just setup      # cài môi trường Core, Edge, Console và hook git
uv run just up         # PostgreSQL (RLS), Valkey, NATS, S3, MediaMTX, Mailpit
uv run just api        # Core API dev  → http://127.0.0.1:8000
uv run just web        # Console dev   → http://127.0.0.1:3000
uv run just            # danh sách mọi lệnh
```

Dữ liệu trình diễn (tổ chức, kỳ thi, vụ việc giả lập) nằm trong `apps/api/src/argus_api/seed.py`; dựng CSDL trình diễn
riêng bằng `uv run just showcase`.

## 2. Quy ước nhánh (trunk-based)

- `main` luôn build được và xanh CI; không commit thẳng lên `main`.
- Nhánh ngắn theo loại thay đổi: `feat/<chủ-đề>`, `fix/<chủ-đề>`, `docs/<chủ-đề>`, `perf/<chủ-đề>`… sống vài ngày,
  gộp bằng pull request.
- Pull request nhỏ, một mục đích; thay đổi lớn tách thành nhiều PR nối tiếp.
- Phát hành bằng thẻ `vMAJOR.MINOR.PATCH` (SemVer) trên `main`; ghi `CHANGELOG.md` theo Keep a Changelog.

## 3. Quy ước commit

[Conventional Commits](https://www.conventionalcommits.org/vi/v1.0.0/) — hook `commit-msg` kiểm tra:

```
<loại>(<phạm vi>): <mô tả ngắn, tiếng Việt được>

<thân: vì sao thay đổi, số liệu đo nếu có>
```

Loại: `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `chore`, `style`, `build`, `ci`, `revert`. Ví dụ:
`perf(optimizer): phân công giám thị 3.000 thí sinh tối ưu trong 0,3 s`.

## 4. Cổng chất lượng

| Lệnh | Kiểm tra |
|---|---|
| `uv run just lint` | ruff format + ruff check (Python), ESLint (Console) |
| `uv run just typecheck` | mypy **strict** cho Core và Edge, `tsc --noEmit` |
| `uv run just test` | Core: đơn vị + thuộc tính (Hypothesis) + tích hợp trên PostgreSQL/S3 thật (cần `just up`) |
| `uv run just test-edge` | Edge Agent |
| `uv run just test-ml` | ML (có torch, không chạy trong CI) |
| `uv run just e2e` | Playwright: luồng đầu-cuối Console, trợ năng (axe), hồi quy hình ảnh |
| `uv run just audit` | pip-audit, Bandit, pnpm audit |
| `uv run just docs` | trang tài liệu `mkdocs build --strict` |
| `uv run just ci` | gần như toàn bộ CI trên máy |

CI (`.github/workflows/ci.yml`) chạy các cổng trên cho mọi pull request, kèm gitleaks toàn lịch sử, actionlint, Trivy
cấu hình và build image.

## 5. Định nghĩa Hoàn thành (Definition of Done)

Một thay đổi được gộp khi:

1. CI xanh; không thêm `type: ignore`/`noqa`/`nosec` nếu không kèm lý do ngay trên dòng đó.
2. Hành vi mới có test; lỗi được sửa có test tái hiện lỗi đó trước.
3. Không giảm độ phủ kiểm thử của lớp domain (mục tiêu ≥ 80%, đo bằng `uv run pytest --cov`).
4. Tài liệu cập nhật cùng PR: hướng dẫn trong `docs/`, ADR mới nếu là quyết định kiến trúc (`docs/adr/`), dòng
   trong `CHANGELOG.md`.
5. Thay đổi giao diện: kiểm ở ba độ rộng (1440/768/390), có trạng thái tải/trống/lỗi, đạt tương phản WCAG AA,
   tôn trọng `prefers-reduced-motion`; e2e và ảnh chuẩn được cập nhật có chủ đích.
6. Số liệu hiệu năng/độ chính xác nêu trong tài liệu phải có lệnh tái lập.
7. Migration CSDL chạy được trên CSDL đang có dữ liệu; không sửa migration đã phát hành.

## 6. Dữ liệu cá nhân và bí mật

- **Không bao giờ commit** ảnh/video/âm thanh người thật, mẫu khuôn mặt, CSDL, tệp `.env`, khóa riêng, mật khẩu.
  `.gitignore` đã chặn các thư mục thường gặp; gitleaks chạy ở pre-commit và CI.
- Test và tài liệu dùng dữ liệu tổng hợp (ARGUS-SYNTH, `seed.py`) hoặc bộ dữ liệu công khai có giấy phép phù hợp.
- Thu thập dữ liệu thật chỉ theo `docs/data/protocol.md`: có văn bản cho phép và đồng ý của từng người tham gia.

## 7. Báo lỗ hổng bảo mật

Không mở issue công khai — xem `SECURITY.md` ở thư mục gốc (trên trang tài liệu: Bảo mật → Chính sách báo lỗ hổng).

## 8. Giấy phép

ARGUS phát hành theo giấy phép AGPL-3.0 (tệp `LICENSE`). Đóng góp của bạn được phát hành theo cùng giấy phép.
