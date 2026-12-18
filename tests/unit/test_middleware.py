from __future__ import annotations

import pytest

from app.core.middleware import host_name, resolve_request_id


@pytest.mark.parametrize("candidate", ["abcd1234", "client-req_0001", "A" * 64])
def test_valid_request_ids_are_kept(candidate: str) -> None:
    assert resolve_request_id(candidate) == candidate


@pytest.mark.parametrize(
    "candidate",
    [None, "", "short", "A" * 65, "abc\r\nSet-Cookie: x=1", "abc def ghi", "../../etc/passwd"],
)
def test_invalid_request_ids_are_replaced(candidate: str | None) -> None:
    generated = resolve_request_id(candidate)
    assert generated != candidate
    assert len(generated) == 32
    assert generated.isalnum()


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("127.0.0.1:8765", "127.0.0.1"),
        ("LocalHost", "localhost"),
        ("[::1]:8765", "::1"),
        ("[::1]", "::1"),
        ("[broken", ""),
        ("", ""),
    ],
)
def test_host_name(header: str, expected: str) -> None:
    assert host_name(header) == expected
