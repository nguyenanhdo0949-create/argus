import os
import uuid

import pyotp
import pytest
from argus_api.errors import Unauthorized
from argus_api.security import totp
from argus_api.security.authz import Grant, Perm, Principal
from argus_api.security.crypto import KeyRing, normalize_identifier
from argus_api.security.passwords import PasswordService
from argus_api.security.signing import Signer, verify_signature
from argus_api.security.tokens import TokenService, hash_token, new_activation_code, new_api_key
from argus_contracts import Role

FAST = PasswordService(time_cost=1, memory_kib=8192)


def test_password_hash_and_verify() -> None:
    h = FAST.hash("Mat-khau-rat-dai-2026")
    assert FAST.verify(h, "Mat-khau-rat-dai-2026")
    assert not FAST.verify(h, "sai-mat-khau")
    assert not FAST.verify(None, "bat-ky")  # tài khoản không tồn tại vẫn tốn thời gian băm


def test_password_policy() -> None:
    assert FAST.policy_errors("admin123")
    assert FAST.policy_errors("short")
    assert FAST.policy_errors("nguyenvana-2026", username="nguyenvana")
    assert FAST.policy_errors("Bai-Thi-An-Toan-2026") == []


def test_tokens_roundtrip_and_type_check() -> None:
    svc = TokenService("x" * 40, access_ttl_s=60, mfa_ttl_s=60, media_ttl_s=60)
    uid, org, fam = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    tok = svc.issue_access(
        user_id=uid, org_id=org, username="gt01", grants=[], family_id=fam, mfa=True
    )
    claims = svc.decode(tok, "access")
    assert claims["sub"] == str(uid)
    assert claims["amr"] == ["pwd", "otp"]
    with pytest.raises(Unauthorized):
        svc.decode(tok, "mfa")
    with pytest.raises(Unauthorized):
        TokenService("y" * 40, access_ttl_s=60, mfa_ttl_s=60, media_ttl_s=60).decode(tok, "access")


def test_expired_token_rejected() -> None:
    svc = TokenService("x" * 40, access_ttl_s=-10, mfa_ttl_s=60, media_ttl_s=60)
    tok = svc.issue_access(
        user_id=uuid.uuid4(),
        org_id=uuid.uuid4(),
        username="u",
        grants=[],
        family_id=uuid.uuid4(),
        mfa=False,
    )
    with pytest.raises(Unauthorized):
        svc.decode(tok, "access")


def test_api_key_and_activation_code_format() -> None:
    key, prefix, digest = new_api_key("edge")
    assert key.startswith("edge_")
    assert key.startswith(prefix)
    assert digest == hash_token(key)
    code, code_hash = new_activation_code()
    assert len(code) == 14
    assert code.count("-") == 2
    assert code_hash == hash_token(code)


def test_ed25519_sign_verify() -> None:
    s = Signer(os.urandom(32))
    sig = s.sign(b"merkle-root")
    assert verify_signature(s.public_raw, sig, b"merkle-root")
    assert not verify_signature(s.public_raw, sig, b"merkle-root-tampered")
    assert "BEGIN PUBLIC KEY" in s.public_pem()


def test_totp_verify() -> None:
    secret = totp.new_secret()
    assert totp.verify(secret, pyotp.TOTP(secret).now())
    assert not totp.verify(secret, "000000") or pyotp.TOTP(secret).now() == "000000"
    assert not totp.verify(secret, "12ab56")


def test_blind_index_is_deterministic_per_org_and_normalized() -> None:
    kr = KeyRing(os.urandom(32))
    org1, org2 = uuid.uuid4(), uuid.uuid4()
    assert kr.blind_index(org1, "079 203 001 234") == kr.blind_index(org1, "079203001234")
    assert kr.blind_index(org1, "079203001234") != kr.blind_index(org2, "079203001234")
    assert normalize_identifier(" AbC 12 ") == "abc12"


def test_dek_wrap_unwrap_binds_context() -> None:
    kr = KeyRing(os.urandom(32))
    org = uuid.uuid4()
    dek = os.urandom(32)
    wrapped = kr._wrap(org, "pii", 1, dek)
    assert kr._unwrap(org, "pii", 1, wrapped) == dek
    from argus_api.security.crypto import CryptoError

    with pytest.raises(CryptoError):
        kr._unwrap(org, "biometric", 1, wrapped)  # đổi lớp dữ liệu ⇒ AAD khác ⇒ thất bại


def test_principal_rbac_and_proctor_is_contextual() -> None:
    org = uuid.uuid4()
    proctor = Principal(
        kind="user", org_id=org, user_id=uuid.uuid4(), grants=(Grant(Role.PROCTOR),)
    )
    assert proctor.has(Perm.LIVE_VIEW)
    assert not proctor.org_wide(Perm.LIVE_VIEW)  # giám thị chỉ xem phòng được phân công
    assert not proctor.has(Perm.INCIDENT_DECIDE)
    chief = Principal(
        kind="user", org_id=org, user_id=uuid.uuid4(), grants=(Grant(Role.CHIEF_PROCTOR),)
    )
    assert chief.org_wide(Perm.LIVE_VIEW)
    site = uuid.uuid4()
    site_chief = Principal(
        kind="user",
        org_id=org,
        user_id=uuid.uuid4(),
        grants=(Grant(Role.CHIEF_PROCTOR, "site", site),),
    )
    assert not site_chief.org_wide(Perm.LIVE_VIEW)
    assert site_chief.site_scopes(Perm.LIVE_VIEW) == {site}
    admin = Principal(
        kind="user", org_id=org, user_id=uuid.uuid4(), grants=(Grant(Role.ORG_ADMIN),)
    )
    assert not admin.has(Perm.LIVE_VIEW)  # quản trị hệ thống KHÔNG xem camera thí sinh (tách quyền)
