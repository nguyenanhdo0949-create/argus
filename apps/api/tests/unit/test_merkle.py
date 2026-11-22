import hashlib

from argus_api.domain.merkle import (
    inclusion_proof,
    leaf_hash,
    merkle_root,
    node_hash,
    verify_inclusion,
)
from hypothesis import given, settings
from hypothesis import strategies as st


def test_empty_and_single_leaf() -> None:
    assert merkle_root([]) == hashlib.sha256(b"").digest()
    assert merkle_root([b"a"]) == leaf_hash(b"a")


def test_three_leaves_matches_rfc_definition() -> None:
    a, b, c = b"a", b"b", b"c"
    expected = node_hash(node_hash(leaf_hash(a), leaf_hash(b)), leaf_hash(c))
    assert merkle_root([a, b, c]) == expected


def test_leaf_and_node_domains_are_separated() -> None:
    # Một "lá" có nội dung bằng hai băm con ghép lại KHÔNG được trùng gốc của cây 2 lá
    a, b = leaf_hash(b"x"), leaf_hash(b"y")
    assert merkle_root([a + b]) != merkle_root([b"x", b"y"])


@settings(max_examples=60, deadline=None)
@given(st.lists(st.binary(min_size=1, max_size=40), min_size=1, max_size=40), st.data())
def test_every_leaf_has_valid_inclusion_proof(leaves: list[bytes], data: st.DataObject) -> None:
    root = merkle_root(leaves)
    idx = data.draw(st.integers(min_value=0, max_value=len(leaves) - 1))
    proof = inclusion_proof(idx, leaves)
    assert verify_inclusion(leaves[idx], idx, len(leaves), proof, root)


@settings(max_examples=40, deadline=None)
@given(st.lists(st.binary(min_size=1, max_size=20), min_size=2, max_size=30), st.data())
def test_tampered_leaf_fails_verification(leaves: list[bytes], data: st.DataObject) -> None:
    root = merkle_root(leaves)
    idx = data.draw(st.integers(min_value=0, max_value=len(leaves) - 1))
    proof = inclusion_proof(idx, leaves)
    assert not verify_inclusion(leaves[idx] + b"!", idx, len(leaves), proof, root)
    # Lưu ý: tree_size KHÔNG được tự suy từ bằng chứng — theo RFC 9162 nó phải được xác thực
    # cùng gốc (ARGUS ký root ‖ leaf_count ‖ session_id), nên không kiểm tra "đổi tree_size" ở đây.


def test_root_changes_when_leaf_added_or_reordered() -> None:
    leaves = [b"clip-1", b"clip-2", b"clip-3"]
    assert merkle_root(leaves) != merkle_root([*leaves, b"clip-4"])
    assert merkle_root(leaves) != merkle_root(list(reversed(leaves)))
