## Thay đổi gì, vì sao

<!-- Một đoạn ngắn: vấn đề, cách giải quyết, số liệu đo nếu có. Liên kết issue: "Đóng #123". -->

## Loại thay đổi

- [ ] Tính năng mới
- [ ] Sửa lỗi
- [ ] Hiệu năng
- [ ] Tài liệu
- [ ] Hạ tầng / CI / phụ thuộc

## Đã kiểm thử

<!-- Lệnh đã chạy và kết quả, ví dụ: `uv run just test` 151 passed; `uv run just e2e` 12 passed. -->

## Checklist (Definition of Done — CONTRIBUTING.md §5)

- [ ] CI xanh; mọi `noqa`/`type: ignore`/`nosec` mới đều có lý do trên cùng dòng
- [ ] Có test cho hành vi mới / test tái hiện lỗi đã sửa
- [ ] Tài liệu cập nhật (`docs/`, ADR nếu là quyết định kiến trúc, `CHANGELOG.md`)
- [ ] Giao diện: kiểm ở 1440/768/390, trạng thái tải/trống/lỗi, tương phản AA (nếu có thay đổi giao diện)
- [ ] Không có dữ liệu cá nhân thật, bí mật hay tệp `.env` trong commit
- [ ] Migration chạy được trên CSDL đang có dữ liệu (nếu có migration)

## Ảnh chụp (nếu thay đổi giao diện)

<!-- Dùng dữ liệu tổng hợp (seed/showcase), không dùng ảnh người thật. -->
