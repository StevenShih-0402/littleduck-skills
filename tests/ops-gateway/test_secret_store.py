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
