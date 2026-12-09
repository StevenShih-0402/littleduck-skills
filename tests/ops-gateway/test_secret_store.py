# tests/ops-gateway/test_secret_store.py
# services.env 的讀取：名稱清單不帶值、取單一值、找不到檔案或名稱時的錯誤不洩漏內容。
import pytest

from ldops_gateway.secret_store import SecretStore, SecretStoreError

CONTENT = """# 外部服務共用的秘密
DEPLOY_KEY=plain-value-1
export QUOTED="double quoted value"
SINGLE='single quoted'

EMPTY=
"""


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "services.env"
    path.write_text(CONTENT, encoding="utf-8")
    return SecretStore(path)


def test_names_lists_every_variable(store):
    # Arrange / Act
    names = store.names()
    # Assert
    assert names == {"DEPLOY_KEY", "QUOTED", "SINGLE", "EMPTY"}


def test_value_strips_quotes(store):
    # Arrange / Act / Assert
    assert store.value("DEPLOY_KEY") == "plain-value-1"
    assert store.value("QUOTED") == "double quoted value"
    assert store.value("SINGLE") == "single quoted"


def test_missing_name_error_has_no_value(store):
    # Arrange / Act
    with pytest.raises(SecretStoreError) as exc:
        store.value("NOPE")
    # Assert
    assert "NOPE" in str(exc.value)
    assert "plain-value-1" not in str(exc.value)


def test_missing_file_reports_path_only(tmp_path):
    # Arrange
    store = SecretStore(tmp_path / "services.env")
    # Act
    with pytest.raises(SecretStoreError) as exc:
        store.names()
    # Assert
    assert "services.env" in str(exc.value)


def test_digest_changes_with_value(tmp_path):
    # Arrange
    path = tmp_path / "services.env"
    path.write_text("DEPLOY_KEY=one\n", encoding="utf-8")
    before = SecretStore(path).digest("DEPLOY_KEY")
    path.write_text("DEPLOY_KEY=two\n", encoding="utf-8")
    # Act
    after = SecretStore(path).digest("DEPLOY_KEY")
    # Assert
    assert before != after
    assert "one" not in before and "two" not in after


# ---- 多行值與格式錯誤（SDP-232）----


def _store(tmp_path, content, newline="\n"):
    path = tmp_path / "services.env"
    path.write_bytes(content.replace("\n", newline).encode("utf-8"))
    return SecretStore(path)


def test_double_quoted_value_spans_lines(tmp_path):
    # Arrange
    store = _store(tmp_path, 'export KEY="untrusted comment: key\nRWQ-second-line"\nAFTER=next\n')
    # Act
    value = store.value("KEY")
    # Assert
    assert value == "untrusted comment: key\nRWQ-second-line"
    assert store.value("AFTER") == "next"


def test_comment_after_closing_quote_is_accepted(tmp_path):
    # Arrange
    store = _store(tmp_path, 'KEY="line-one\nline-two"  # 金鑰\n')
    # Act / Assert
    assert store.value("KEY") == "line-one\nline-two"


def test_backslash_n_is_kept_literally(tmp_path):
    # Arrange
    store = _store(tmp_path, 'B=line-one\\nline-two\nQ="line-one\\nline-two"\n')
    # Act / Assert
    assert store.value("B") == "line-one\\nline-two"
    assert len(store.value("B")) == 18
    assert store.value("Q") == "line-one\\nline-two"


def test_crlf_multiline_value_joined_with_lf(tmp_path):
    # Arrange
    store = _store(tmp_path, 'KEY="line-one\nline-two"\nNEXT=ok\n', newline="\r\n")
    # Act / Assert
    assert store.value("KEY") == "line-one\nline-two"
    assert store.value("NEXT") == "ok"


@pytest.mark.parametrize(
    ("content", "line"),
    [
        ("OK=fine\nC=line-one\nline-two\n", 3),
        ('OK=fine\nA="line-one\nline-two\n', 2),
        ('KEY="line-one\nline-two" trailing-junk\n', 2),
        ("OK=fine\nstray words here\nLATER=zzz-later\n", 2),
    ],
    ids=["dangling-continuation", "unclosed-quote", "text-after-quote", "garbage-line"],
)
def test_malformed_file_reports_line_without_values(tmp_path, content, line):
    # Arrange
    store = _store(tmp_path, content)
    # Act
    with pytest.raises(SecretStoreError) as exc:
        store.names()
    # Assert
    message = str(exc.value)
    assert "services.env" in message
    assert f"第 {line} 行" in message
    for fragment in ("fine", "line-one", "line-two", "trailing-junk", "stray", "zzz-later"):
        assert fragment not in message


def test_malformed_file_refuses_value_of_valid_name(tmp_path):
    # Arrange
    store = _store(tmp_path, "GOOD=ok\nC=line-one\nline-two\n")
    # Act / Assert
    with pytest.raises(SecretStoreError):
        store.value("GOOD")
