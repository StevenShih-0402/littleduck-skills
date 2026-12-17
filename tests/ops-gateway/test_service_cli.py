# tests/ops-gateway/test_service_cli.py
# 外部服務的子指令流程：read 對服務目標（補範圍、拒絕停用服務與自帶範圍）、secret check（只比名稱）、status、doctor。
import json

import pytest

from fake_cloudflare import FakeCloudflare
from ldops_gateway.cli import main
from service_fakes import FakeServices

SECRET_VALUE = "s3cr3t-value"

SERVICE_OPS = """
enabled = true
project = "myapp"

[services.github]
enabled = true
repo = "acme/myapp"

[services.gitlab]
enabled = false

[services.cloudflare]
enabled = true
zone = "example.com"
token_env = "CF_TOKEN"

[services.woodpecker]
enabled = true
repo = "acme/myapp"
"""


@pytest.fixture
def env(project, tmp_path, monkeypatch, write_config):
    state = tmp_path / "state"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("LDOPS_PROJECT_DIR", str(project))
    monkeypatch.setenv("LITTLEDUCK_OPS_STATE", str(state))
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.setenv("CF_TOKEN", "cf-token-value")
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "services.env").write_text(f"DEPLOY_KEY={SECRET_VALUE}\nSENTRY_DSN=https://k@sentry.example/1\n")
    write_config(SERVICE_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n', role="service-ops")
    return {"state": state, "secrets": secrets, "fakes": FakeServices(bin_dir, tmp_path), "bin": bin_dir}


def audit_text(env):
    path = env["state"] / "audit.jsonl"
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def audit_records(env):
    return [json.loads(line) for line in audit_text(env).splitlines()]


# ---------- read ----------


def test_read_runs_service_l0_with_scope(env, capsys):
    # Arrange
    env["fakes"].respond("gh", ["secret", "list"], "DEPLOY_KEY\tUpdated 2026-12-01\n")
    # Act
    code = main(["read", "github", "--", "gh", "secret", "list"])
    # Assert
    assert code == 0
    assert "DEPLOY_KEY" in capsys.readouterr().out
    call = env["fakes"].calls()[0]
    assert call["argv"] == ["secret", "list", "--repo", "acme/myapp"]
    record = audit_records(env)[-1]
    assert record["role"] == "service-ops" and record["target"] == "github" and record["tier"] == "L0"


def test_read_disabled_service_refused(env, capsys):
    # Arrange / Act
    code = main(["read", "gitlab", "--", "glab", "variable", "list"])
    # Assert
    assert code != 0
    assert env["fakes"].calls() == []
    assert audit_records(env)[-1]["decision"] == "refused"


def test_read_refuses_self_provided_scope(env, capsys):
    # Arrange / Act
    code = main(["read", "github", "--", "gh", "secret", "list", "--repo", "other/repo"])
    # Assert
    assert code != 0
    assert "設定檔" in capsys.readouterr().err
    assert env["fakes"].calls() == []


def test_read_refuses_command_of_another_service(env, capsys):
    # Arrange / Act
    code = main(["read", "github", "--", "woodpecker-cli", "repo", "secret", "ls"])
    # Assert
    assert code != 0
    assert env["fakes"].calls() == []


def test_read_refuses_service_change(env, capsys):
    # Arrange / Act
    code = main(["read", "github", "--", "gh", "secret", "set", "DEPLOY_KEY"])
    # Assert
    assert code != 0
    assert "L2" in capsys.readouterr().err
    assert env["fakes"].calls() == []


def test_read_refused_when_service_ops_not_enabled(env, write_config):
    # Arrange
    write_config('enabled = false\nproject = "myapp"\n', role="service-ops")
    # Act
    code = main(["read", "github", "--", "gh", "secret", "list"])
    # Assert
    assert code != 0
    assert env["fakes"].calls() == []


def test_read_cloudflare_uses_builtin_client(env, monkeypatch, capsys):
    # Arrange
    api = FakeCloudflare("example.com", "cf-token-value").start()
    monkeypatch.setenv("LDOPS_CLOUDFLARE_API", api.url)
    api.add(type="A", name="www.example.com", content="192.0.2.10")
    try:
        # Act
        code = main(["read", "cloudflare", "--", "cf", "dns", "list"])
    finally:
        api.stop()
    # Assert
    assert code == 0
    assert "www.example.com" in capsys.readouterr().out
    assert "cf-token-value" not in audit_text(env)


def test_read_cloudflare_without_token_refused(env, monkeypatch, capsys):
    # Arrange
    monkeypatch.delenv("CF_TOKEN")
    # Act
    code = main(["read", "cloudflare", "--", "cf", "dns", "list"])
    # Assert
    assert code != 0
    assert "CF_TOKEN" in capsys.readouterr().err


# ---------- secret check ----------


def test_secret_check_reports_missing_names_without_values(env, capsys):
    # Arrange：GitHub 已有 DEPLOY_KEY，Woodpecker 沒有，Woodpecker 另有一個 OLD_KEY
    env["fakes"].respond("gh", ["secret", "list"], "DEPLOY_KEY\tUpdated 2026-12-01\n")
    env["fakes"].respond("woodpecker-cli", ["secret", "ls"], "OLD_KEY \nEvents: [push]\nImages: <any>\n")
    # Act
    code = main(["secret", "check"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "woodpecker" in out and "DEPLOY_KEY" in out and "OLD_KEY" in out
    assert SECRET_VALUE not in out
    assert SECRET_VALUE not in audit_text(env)
    assert "https://k@sentry" not in out


def test_secret_check_woodpecker_names_are_case_insensitive(env, capsys):
    # Arrange：Woodpecker 會把名稱存成小寫
    env["fakes"].respond("gh", ["secret", "list"], "DEPLOY_KEY\tUpdated\nSENTRY_DSN\tUpdated\n")
    env["fakes"].respond("woodpecker-cli", ["secret", "ls"], "deploy_key\nsentry_dsn\n")
    # Act
    code = main(["secret", "check", "woodpecker"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "缺少：無" in out and "只在服務上：無" in out


def test_secret_check_single_service(env, capsys):
    # Arrange
    env["fakes"].respond("gh", ["secret", "list"], "DEPLOY_KEY\tUpdated\nSENTRY_DSN\tUpdated\n")
    # Act
    code = main(["secret", "check", "github"])
    # Assert
    assert code == 0
    assert {c["program"] for c in env["fakes"].calls()} == {"gh"}
    assert "缺少：無" in capsys.readouterr().out


def test_secret_check_without_secrets_config(env, write_config, capsys):
    # Arrange
    write_config(SERVICE_OPS, role="service-ops")
    # Act
    code = main(["secret", "check"])
    # Assert
    assert code != 0
    assert 'source = "dir"' in capsys.readouterr().err


def test_secret_check_refuses_malformed_services_env(env, capsys):
    # Arrange：SENTRY_DSN 沒加引號就換行，留下無法解析的續行
    (env["secrets"] / "services.env").write_text(f"DEPLOY_KEY={SECRET_VALUE}\nSENTRY_DSN=part-one\npart-two\n")
    # Act
    code = main(["secret", "check"])
    captured = capsys.readouterr()
    # Assert
    assert code != 0
    assert "services.env" in captured.err and "第 3 行" in captured.err
    assert "DEPLOY_KEY" not in captured.out
    assert env["fakes"].calls() == []
    for value in (SECRET_VALUE, "part-one", "part-two"):
        assert value not in captured.out + captured.err


# ---------- status ／ doctor ----------


def test_status_lists_services(env, capsys):
    # Arrange / Act
    main(["status", "service-ops"])
    # Assert
    out = capsys.readouterr().out
    assert "可用：github、cloudflare、woodpecker" in out
    assert "停用：gitlab" in out


def test_doctor_reports_missing_service_cli(env, capsys):
    # Arrange：woodpecker-cli 不在 PATH，gitlab 停用所以不檢查 glab
    (env["bin"] / "woodpecker-cli").unlink()
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code != 0
    assert "✗ woodpecker：找得到 woodpecker-cli" in out
    assert "✓ github：找得到 gh" in out
    assert "glab" not in out


def test_doctor_reports_unset_service_token(env, monkeypatch, capsys):
    # Arrange
    monkeypatch.delenv("CF_TOKEN")
    # Act
    code = main(["doctor"])
    # Assert
    assert code != 0
    assert "CF_TOKEN 未設定" in capsys.readouterr().out


def test_doctor_fails_on_unclosed_quote_in_services_env(env, capsys):
    # Arrange
    (env["secrets"] / "services.env").write_text(f'DEPLOY_KEY="{SECRET_VALUE}\nstill-open\n')
    # Act
    code = main(["doctor"])
    out = capsys.readouterr().out
    # Assert
    assert code != 0
    assert "✗ services.env 第 1 行" in out
    assert SECRET_VALUE not in out and "still-open" not in out


def test_doctor_accepts_multiline_value(env, capsys):
    # Arrange
    (env["secrets"] / "services.env").write_text(f'DEPLOY_KEY={SECRET_VALUE}\nKEY="line-one\nline-two"\n')
    # Act
    main(["doctor"])
    out = capsys.readouterr().out
    # Assert
    assert "✓ services.env 格式正確（2 個名稱）" in out
    assert "line-one" not in out and SECRET_VALUE not in out


def test_doctor_reports_services_env_not_created(env, capsys):
    # Arrange
    (env["secrets"] / "services.env").unlink()
    # Act
    main(["doctor"])
    out = capsys.readouterr().out
    # Assert
    assert "尚未建立" in out and "services.env" in out
    assert "格式正確" not in out


# ---------- audit ----------


def test_audit_defaults_to_enabled_service_ops(env, capsys):
    # Arrange：只啟用 service-ops，先留一筆 read 紀錄
    env["fakes"].respond("gh", ["secret", "list"], "DEPLOY_KEY\n")
    main(["read", "github", "--", "gh", "secret", "list"])
    capsys.readouterr()
    # Act
    code = main(["audit"])
    # Assert
    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert json.loads(lines[0])["role"] == "service-ops"


def test_audit_without_role_lists_both_enabled_roles(env, write_config, capsys):
    # Arrange：兩個角色都啟用、同一個專案（共用狀態目錄）
    write_config(
        'enabled = true\nproject = "myapp"\n[hosts.production]\nenabled = true\nssh = "prod-app"\napp_dir = "/srv/myapp"\n'
    )
    env["fakes"].respond("gh", ["secret", "list"], "DEPLOY_KEY\n")
    main(["read", "github", "--", "gh", "secret", "list"])
    main(["read", "production", "--", "docker", "compose", "down"])  # 被拒絕也會留紀錄
    capsys.readouterr()
    # Act
    code = main(["audit"])
    only_host = main(["audit", "--role", "host-ops"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0 and only_host == 0
    roles = [json.loads(line)["role"] for line in out.splitlines()]
    assert roles == ["service-ops", "host-ops", "host-ops"]


# ---------- read：job log、API 範圍（SDP-230） ----------

JOB_LOG_TOKEN = "glpat-ABCDEFGHIJ0123456789"


@pytest.fixture
def gitlab_env(env, write_config):
    config = SERVICE_OPS.replace(
        "[services.gitlab]\nenabled = false", '[services.gitlab]\nenabled = true\nrepo = "acme/group/myapp"'
    )
    write_config(config + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    return env


def test_read_ci_trace_runs_with_scope_and_masks_log(gitlab_env, capsys):
    # Arrange
    log = f"Running e2e\nexport DEPLOY_TOKEN={JOB_LOG_TOKEN}\n42 passed\n"
    gitlab_env["fakes"].respond("glab", ["ci", "trace"], log)
    # Act
    code = main(["read", "gitlab", "--", "glab", "ci", "trace", "224356863"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "42 passed" in out
    assert JOB_LOG_TOKEN not in out
    assert JOB_LOG_TOKEN not in audit_text(gitlab_env)
    assert gitlab_env["fakes"].calls()[0]["argv"] == ["ci", "trace", "--repo", "acme/group/myapp", "224356863"]


def test_read_ci_trace_without_job_refused(gitlab_env, capsys):
    # Arrange / Act
    code = main(["read", "gitlab", "--", "glab", "ci", "trace"])
    # Assert
    assert code != 0
    assert "L2" in capsys.readouterr().err
    assert gitlab_env["fakes"].calls() == []


def test_read_allowlisted_api_runs_without_added_scope(env, capsys):
    # Arrange
    env["fakes"].respond("gh", ["api"], "")
    # Act
    code = main(["read", "github", "--", "gh", "api", "repos/acme/myapp/vulnerability-alerts"])
    # Assert
    assert code == 0
    call = env["fakes"].calls()[0]
    assert call["argv"] == ["api", "repos/acme/myapp/vulnerability-alerts"]
    assert call["env"]["GH_REPO"] == "acme/myapp"
    assert audit_records(env)[-1]["tier"] == "L0"


def test_read_api_outside_scope_refused(env, capsys):
    # Arrange / Act
    code = main(["read", "github", "--", "gh", "api", "repos/other/repo"])
    # Assert
    assert code != 0
    assert "acme/myapp" in capsys.readouterr().err
    assert env["fakes"].calls() == []
    assert audit_records(env)[-1]["decision"] == "refused"


def test_read_api_write_refused_as_l2(env, capsys):
    # Arrange / Act
    code = main(["read", "github", "--", "gh", "api", "repos/acme/myapp", "-X", "PATCH"])
    # Assert
    assert code != 0
    assert "L2" in capsys.readouterr().err
    assert env["fakes"].calls() == []


def test_read_refuses_positional_secret_value_without_echo(env, write_config, capsys):
    # Arrange：值不在 services.env，確保「不回顯」不是靠遮罩規則達成
    literal = "plain-literal-7c1"
    config = SERVICE_OPS.replace(
        "[services.gitlab]\nenabled = false", '[services.gitlab]\nenabled = true\nrepo = "acme/group/myapp"'
    )
    write_config(config + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    # Act
    code = main(["read", "gitlab", "--", "glab", "variable", "set", "DEPLOY_KEY", literal])
    captured = capsys.readouterr()
    # Assert
    assert code != 0
    assert "stdin_secret" in captured.err
    assert literal not in captured.out + captured.err
    assert env["fakes"].calls() == []


# ---------- doctor：jenkins 與 r2 ----------

NEW_SERVICES = """
[services.jenkins]
enabled = true
url = "https://ci.example.com"
jobs = ["mygo-ci"]
user_env = "JENKINS_USER"
token_env = "JENKINS_TOKEN"

[services.r2]
enabled = true
bucket = "site-backup"
account_id = "0123456789abcdef0123456789abcdef"
access_key_env = "R2_ACCESS_KEY_ID"
secret_key_env = "R2_SECRET_ACCESS_KEY"
"""


@pytest.fixture
def new_services(env, monkeypatch, write_config):
    for name, value in (("JENKINS_USER", "u"), ("JENKINS_TOKEN", "t"), ("R2_ACCESS_KEY_ID", "k")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "s")
    secrets = env["secrets"]
    write_config(SERVICE_OPS + NEW_SERVICES + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n', role="service-ops")
    rclone = env["bin"] / "rclone"
    rclone.write_text("#!/bin/sh\necho 'rclone v1.68.2'\n")
    rclone.chmod(0o755)
    return env


def test_doctor_checks_rclone_for_r2(new_services, capsys):
    # Arrange
    (new_services["bin"] / "rclone").unlink()
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code != 0
    assert "✗ r2：找得到 rclone" in out


def test_doctor_reports_jenkins_builtin_client_without_java(new_services, capsys):
    # Arrange / Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "✓ jenkins：使用網關內建的 API client" in out
    assert "✓ jenkins：環境變數 JENKINS_USER 已設定" in out
    assert "✓ r2：找得到 rclone（rclone v1.68.2）" in out
    assert "java" not in out.lower()


def test_doctor_reports_each_unset_credential(new_services, monkeypatch, capsys):
    # Arrange
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY")
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code != 0
    assert "✗ r2：環境變數 R2_SECRET_ACCESS_KEY 未設定" in out
    assert "✓ r2：環境變數 R2_ACCESS_KEY_ID 已設定" in out
