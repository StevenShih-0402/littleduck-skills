# tests/ops-gateway/test_cloudflare.py
# Cloudflare 內建 client：對本機假 API 做 list／create／delete（含以條件刪除），token 只在 header、不在輸出；未設 token 時不發請求。
import pytest

from fake_cloudflare import FakeCloudflare
from ldops_gateway.cloudflare import CloudflareRunner

TOKEN = "cf-token-secret-value"


@pytest.fixture
def api(monkeypatch):
    fake = FakeCloudflare("example.com", TOKEN).start()
    monkeypatch.setenv("LDOPS_CLOUDFLARE_API", fake.url)
    yield fake
    fake.stop()


def runner(token=TOKEN):
    return CloudflareRunner("example.com", token)


def test_list_prints_records_as_table(api):
    # Arrange
    api.add(type="A", name="www.example.com", content="192.0.2.10")
    # Act
    result = runner().run(["cf", "dns", "list"])
    # Assert
    assert result.exit_code == 0
    assert "www.example.com" in result.output and "192.0.2.10" in result.output
    assert TOKEN not in result.output


def test_create_then_delete_by_match(api):
    # Arrange
    create = ["cf", "dns", "create", "--type", "A", "--name", "test", "--content", "192.0.2.1", "--ttl", "120"]
    # Act
    created = runner().run(create)
    present = runner().run(["cf", "dns", "list", "--name", "test", "--type", "A"])
    deleted = runner().run(["cf", "dns", "delete", "--name", "test", "--type", "A"])
    absent = runner().run(["cf", "dns", "list", "--name", "test", "--absent"])
    # Assert
    assert created.exit_code == 0 and present.exit_code == 0
    assert deleted.exit_code == 0 and absent.exit_code == 0
    assert api.records == {}
    post = next(r for r in api.requests if r["method"] == "POST")
    assert post["body"] == {"type": "A", "name": "test.example.com", "content": "192.0.2.1", "ttl": 120}
    assert all(r["auth"] == f"Bearer {TOKEN}" for r in api.requests)


def test_filtered_list_without_match_fails(api):
    # Arrange / Act
    result = runner().run(["cf", "dns", "list", "--name", "missing"])
    # Assert
    assert result.exit_code == 1


def test_delete_by_id(api):
    # Arrange
    record_id = api.add(type="TXT", name="t.example.com", content="hello")
    # Act
    result = runner().run(["cf", "dns", "delete", record_id])
    # Assert
    assert result.exit_code == 0
    assert record_id not in api.records


def test_ambiguous_delete_refused(api):
    # Arrange
    api.add(type="A", name="dup.example.com", content="192.0.2.1")
    api.add(type="A", name="dup.example.com", content="192.0.2.2")
    # Act
    result = runner().run(["cf", "dns", "delete", "--name", "dup", "--type", "A"])
    # Assert
    assert result.exit_code == 1
    assert len(api.records) == 2


def test_missing_token_sends_no_request(api):
    # Arrange / Act
    result = runner(token="").run(["cf", "dns", "list"])
    # Assert
    assert result.exit_code != 0
    assert api.requests == []


def test_api_error_reported_without_token(api):
    # Arrange / Act
    result = runner(token="wrong-token").run(["cf", "dns", "list"])
    # Assert
    assert result.exit_code == 1
    assert "Authentication error" in result.output
    assert "wrong-token" not in result.output
