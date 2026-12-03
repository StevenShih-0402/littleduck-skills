# tests/ops-gateway/test_audit.py
# 稽核紀錄：每次執行或拒絕各寫一筆 JSONL，只存輸出雜湊、不存秘密，預設放在 repo 外的狀態目錄。
import hashlib
import json

from ldops_gateway.audit import AuditEntry, AuditLog, default_state_dir


def make_entry(**overrides):
    values = {
        "project": "myapp",
        "role": "host-ops",
        "subcommand": "read",
        "target": "production",
        "argv": ["docker", "compose", "ps"],
        "tier": "L0",
        "decision": "executed",
        "exit_code": 0,
        "duration_ms": 12,
        "raw_output": "NAME   STATUS\napi    Up\n",
        "reason": "",
    }
    values.update(overrides)
    return AuditEntry(**values)


def test_executed_entry_is_written_with_output_hash(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    entry = make_entry()
    # Act
    log.append(entry)
    # Assert
    lines = (tmp_path / "state" / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[0])
    assert len(lines) == 1
    assert record["role"] == "host-ops"
    assert record["target"] == "production"
    assert record["tier"] == "L0"
    assert record["argv"] == ["docker", "compose", "ps"]
    assert record["exit"] == 0
    assert record["out_sha256"] == hashlib.sha256(entry.raw_output.encode()).hexdigest()
    assert "ts" in record


def test_refusal_is_written_without_exit_code(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    # Act
    log.append(
        make_entry(
            argv=["docker", "compose", "down", "-v"],
            tier="禁止",
            decision="refused",
            exit_code=None,
            raw_output=None,
            reason="會刪除資料 volume",
        )
    )
    # Assert
    record = json.loads((tmp_path / "state" / "audit.jsonl").read_text(encoding="utf-8"))
    assert record["decision"] == "refused"
    assert record["exit"] is None
    assert record["out_sha256"] is None


def test_no_secret_or_raw_output_in_audit(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    # Act
    log.append(make_entry(argv=["echo", "PASSWORD=hunter2"], raw_output="PASSWORD=hunter2\n"))
    # Assert
    content = (tmp_path / "state" / "audit.jsonl").read_text(encoding="utf-8")
    assert "hunter2" not in content


def test_entries_append_and_read_back(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    log.append(make_entry(target="production"))
    log.append(make_entry(target="staging"))
    # Act
    records = log.read()
    # Assert
    assert [r["target"] for r in records] == ["production", "staging"]


def test_state_files_are_private(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    # Act
    log.append(make_entry())
    # Assert
    assert ((tmp_path / "state").stat().st_mode & 0o777) == 0o700
    assert ((tmp_path / "state" / "audit.jsonl").stat().st_mode & 0o777) == 0o600


def test_default_state_dir_is_outside_project(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.delenv("LITTLEDUCK_OPS_STATE", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    # Act
    state = default_state_dir("myapp")
    # Assert
    assert state == tmp_path / "home" / ".local" / "state" / "littleduck-ops" / "myapp"


def test_env_overrides_state_dir(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.setenv("LITTLEDUCK_OPS_STATE", str(tmp_path / "custom"))
    # Act
    state = default_state_dir("myapp")
    # Assert
    assert state == tmp_path / "custom"


def test_plan_fields_are_written_when_given(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    entry = make_entry(subcommand="approve", plan_id="p-20261203-1", step_id="s2", approval_sha256="ab" * 32)
    # Act
    log.append(entry)
    # Assert
    record = log.read()[0]
    assert record["plan_id"] == "p-20261203-1"
    assert record["step_id"] == "s2"
    assert record["approval_sha256"] == "ab" * 32


def test_plan_fields_default_to_null(tmp_path):
    # Arrange
    log = AuditLog(tmp_path / "state")
    # Act
    log.append(make_entry())
    # Assert
    record = log.read()[0]
    assert record["plan_id"] is None
    assert record["step_id"] is None
    assert record["approval_sha256"] is None
