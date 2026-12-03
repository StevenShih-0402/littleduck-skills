# tests/ops-gateway/test_masking.py
# 輸出遮罩：fixture 裡的每種秘密都不得出現在遮罩後的輸出，一般內容保留；過長輸出只留頭尾。
from pathlib import Path

import pytest

from ldops_gateway.masking import MASK, Masker

# 平台 token 在執行時才組出來，避免 repo 內出現 token 形狀的字串觸發推送時的秘密掃描
GHP = "ghp" + "_" + "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
GHPAT = "github" + "_pat_" + "11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz"
GLPAT = "glpat" + "-" + "AbCdEfGhIjKlMnOpQrSt"
SK = "sk" + "_live_" + "0123456789abcdef"
FIXTURE = (
    (Path(__file__).parent / "fixtures" / "secrets.log")
    .read_text(encoding="utf-8")
    .replace("__GHP__", GHP)
    .replace("__GHPAT__", GHPAT)
    .replace("__GLPAT__", GLPAT)
    .replace("__SK__", SK)
)

SECRETS = [
    "s3cret",
    "eyJhbGciOi.eyJzdWIi.sig",
    GHP,
    GHPAT,
    GLPAT,
    SK,
    "tok-987654321",
    "hunter2",
    "abc123@o0.ingest.example.com",
    "r3dispass",
    "ops-team@example.com",
    "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.SflKxwRJSMeKKF2QT4fwpM",
    "privatekeymaterial",
    "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQ",
]


@pytest.mark.parametrize("secret", SECRETS)
def test_fixture_secret_is_masked(secret):
    # Arrange
    masker = Masker()
    # Act
    masked = masker.mask(FIXTURE)
    # Assert
    assert secret not in masked


def test_masked_output_keeps_ordinary_content():
    # Arrange
    masker = Masker()
    # Act
    masked = masker.mask(FIXTURE)
    # Assert
    assert MASK in masked
    assert "healthy, 12 workers, port 8000" in masked
    assert "DATABASE_URL=" in masked
    assert '"user": "alice"' in masked


def test_private_key_block_replaced_whole():
    # Arrange
    masker = Masker()
    # Act
    masked = masker.mask(FIXTURE)
    # Assert
    assert "BEGIN OPENSSH PRIVATE KEY" not in masked
    assert "END OPENSSH PRIVATE KEY" not in masked


def test_unterminated_private_key_masked_to_end():
    # Arrange：輸出被截斷，只有 BEGIN 沒有 END
    text = "before\n-----BEGIN RSA PRIVATE KEY-----\nMIIEpAIBAAKCAQEAsecretbody\n"
    # Act
    masked = Masker().mask(text)
    # Assert
    assert "secretbody" not in masked
    assert masked.startswith("before\n")


def test_long_output_keeps_head_and_tail():
    # Arrange
    text = "\n".join(f"line {i}" for i in range(1, 1001))
    # Act
    masked = Masker().mask(text)
    lines = masked.splitlines()
    # Assert
    assert len(lines) <= 201
    assert lines[0] == "line 1"
    assert lines[-1] == "line 1000"
    assert any("省略 800 行" in line for line in lines)


def test_short_output_not_truncated():
    # Arrange
    text = "\n".join(f"line {i}" for i in range(1, 201))
    # Act
    masked = Masker().mask(text)
    # Assert
    assert masked.splitlines() == text.splitlines()


def test_mask_is_idempotent():
    # Arrange
    masker = Masker()
    once = masker.mask(FIXTURE)
    # Act
    twice = masker.mask(once)
    # Assert
    assert twice == once
