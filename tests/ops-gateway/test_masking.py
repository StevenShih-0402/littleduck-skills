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


# ---------- extra_mask_names ----------

EXTRA_TEXT = 'ECPAY_HASH_IV=abc123\n{"ECPAY_MERCHANT_ID": "3002607"}\nECPAY_MERCHANT_ID: 3002607\n'


def test_extra_mask_names_hide_values_and_keep_names():
    # Arrange
    masker = Masker.with_extra_names(("ECPAY_HASH_IV", "ECPAY_MERCHANT_ID"))
    # Act
    out = masker.mask(EXTRA_TEXT)
    # Assert
    assert "abc123" not in out
    assert "3002607" not in out
    assert f"ECPAY_HASH_IV={MASK}" in out
    assert f'"ECPAY_MERCHANT_ID": {MASK}' in out


def test_names_not_listed_are_not_masked():
    # Arrange
    masker = Masker()
    # Act
    out = masker.mask(EXTRA_TEXT)
    # Assert
    assert "abc123" in out
    assert "3002607" in out


def test_extra_mask_names_also_apply_to_single_values():
    # Arrange
    masker = Masker.with_extra_names(("ECPAY_HASH_IV",))
    # Act
    value = masker.mask_value("ECPAY_HASH_IV=abc123")
    # Assert
    assert value == f"ECPAY_HASH_IV={MASK}"


# ---------- IP ----------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("client=203.0.113.45 path=/", f"client=203.0.113.{MASK} path=/"),
        ("10.0.0.1, 192.168.1.254", f"10.0.0.{MASK}, 192.168.1.{MASK}"),
        ("from 2001:db8:85a3:8d3:1319:8a2e:370:7348 ok", f"from 2001:db8:85a3:{MASK} ok"),
        ("from 2001:db8:85a3::8a2e:370:7334 ok", f"from 2001:db8:85a3:{MASK} ok"),
        ("from fe80::1 ok", f"from fe80::{MASK} ok"),
        ("from ::1 ok", f"from ::{MASK} ok"),
        ("mapped ::ffff:198.51.100.7", f"mapped ::ffff:198.51.100.{MASK}"),
    ],
)
def test_ip_addresses_keep_only_the_network_part(text, expected):
    # Act
    out = Masker().mask_output(text)
    # Assert
    assert out == expected


@pytest.mark.parametrize(
    "text",
    [
        "at 12:34:56 done",
        "2026-12-05T10:00:00+08:00",
        "image ghcr.io/acme/api:0.1.0-9f18489",
        "version 1.2.3",
        "version 1.2.3.4.5",
        "mac aa:bb:cc:dd:ee:ff",
        "999.1.1.1",
        "std::vector",
    ],
)
def test_non_ip_text_is_kept(text):
    # Act / Assert
    assert Masker().mask_output(text) == text


def test_ip_kept_in_gateway_text_and_audit_values():
    # Arrange：計畫內容與稽核 argv 要保留完整 IP，核准時才看得到要寫入的值
    masker = Masker()
    # Act
    shown = masker.mask("cf dns create --type A --content 203.0.113.5")
    value = masker.mask_value("203.0.113.5")
    # Assert
    assert shown == "cf dns create --type A --content 203.0.113.5"
    assert value == "203.0.113.5"


def test_secrets_are_masked_in_both_output_and_gateway_text():
    # Arrange
    masker = Masker()
    # Act / Assert
    assert "hunter2" not in masker.mask("DB_PASSWORD=hunter2")
    assert "hunter2" not in masker.mask_output("DB_PASSWORD=hunter2")
