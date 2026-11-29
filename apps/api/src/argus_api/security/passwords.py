"""Băm mật khẩu Argon2id (RFC 9106) + chính sách mật khẩu theo NIST SP 800-63B."""

from __future__ import annotations

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

#: Danh sách ngắn mật khẩu phổ biến/đã lộ (kiểm tra offline — không gọi dịch vụ ngoài)
_COMMON = frozenset(
    {
        "123456",
        "12345678",
        "123456789",
        "1234567890",
        "password",
        "password1",
        "qwerty",
        "qwerty123",
        "admin",
        "admin123",
        "admin@123",
        "abc123",
        "111111",
        "000000",
        "iloveyou",
        "matkhau",
        "matkhau123",
        "123123",
        "123321",
        "654321",
        "1q2w3e4r",
        "zaq12wsx",
        "letmein",
        "welcome",
        "monkey",
        "dragon",
        "sunshine",
        "football",
        "baseball",
        "changeme",
        "argus",
        "argus123",
        "proctoring",
        "giamthi",
    }
)
MIN_LENGTH = 10
#: Từ gốc phổ biến — chặn kiểu "admin12345", "Matkhau@2026"
_COMMON_WORDS = frozenset(
    {
        "admin",
        "password",
        "passw0rd",
        "matkhau",
        "qwerty",
        "abc",
        "iloveyou",
        "welcome",
        "letmein",
        "argus",
        "proctoring",
        "giamthi",
        "khaothi",
        "sinhvien",
        "hocsinh",
        "user",
        "test",
        "changeme",
        "default",
    }
)


class PasswordService:
    def __init__(self, time_cost: int = 3, memory_kib: int = 65536) -> None:
        self._ph = PasswordHasher(time_cost=time_cost, memory_cost=memory_kib, parallelism=2)
        # Băm giả dùng để cân bằng thời gian khi tài khoản không tồn tại (chống dò tài khoản)
        self._dummy = self._ph.hash("argus-timing-equalizer")

    def hash(self, password: str) -> str:
        return self._ph.hash(password)

    def verify(self, password_hash: str | None, password: str) -> bool:
        try:
            return (
                self._ph.verify(password_hash or self._dummy, password)
                and password_hash is not None
            )
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        return self._ph.check_needs_rehash(password_hash)

    @staticmethod
    def policy_errors(password: str, username: str = "") -> list[str]:
        errors: list[str] = []
        if len(password) < MIN_LENGTH:
            errors.append(f"Mật khẩu phải có ít nhất {MIN_LENGTH} ký tự")
        lowered = password.lower()
        base = lowered.strip("0123456789!@#$%^&*._-+= ")
        if lowered in _COMMON or base in _COMMON_WORDS or base in _COMMON:
            errors.append("Mật khẩu quá phổ biến (từ thông dụng + số/ký tự), dễ bị đoán")
        if username and username.lower() in password.lower():
            errors.append("Mật khẩu không được chứa tên đăng nhập")
        if len(set(password)) < 4:
            errors.append("Mật khẩu quá đơn điệu")
        return errors
