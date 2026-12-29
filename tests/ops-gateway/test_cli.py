# tests/ops-gateway/test_cli.py
# ldops 子指令的流程測試（主機）：status、read、env check、audit、doctor（計畫與核准流程見 test_flow.py，外部服務見 test_service_cli.py）。
import json
import shlex
import stat

import pytest

from conftest import BASIC_HOST_OPS
from ldops_gateway.cli import main


@pytest.fixture
def env(project, tmp_path, monkeypatch):
    """設定網關的專案根目錄、狀態目錄，並準備放假程式的 bin/。"""
    monkeypatch.setenv("LDOPS_PROJECT_DIR", str(project))
    monkeypatch.setenv("LITTLEDUCK_OPS_STATE", str(tmp_path / "state"))
    monkeypatch.delenv("HCLOUD_TOKEN", raising=False)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    return {"bin": bin_dir, "state": tmp_path / "state", "tmp": tmp_path}


def fake_program(env, name, output="", exit_code=0):
    """在 bin/ 放假程式：參數逐行寫進 <name>.args，環境變數 HCLOUD_TOKEN 寫進 <name>.env，再印出 output。"""
    args_file = env["tmp"] / f"{name}.args"
    env_file = env["tmp"] / f"{name}.env"
    script = env["bin"] / name
    script.write_text(
        "#!/bin/sh\n"
        f"printf '%s\\n' \"$@\" > '{args_file}'\n"
        f"printf '%s' \"${{HCLOUD_TOKEN:-}}\" > '{env_file}'\n"
        f"printf '%s' {shlex.quote(output)}\n"
        f"exit {exit_code}\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return args_file


def audit_records(env):
    path = env["state"] / "audit.jsonl"
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# ---------- status ----------


def test_status_without_config_explains_how_to_enable(env, capsys):
    # Arrange：沒有設定檔
    # Act
    code = main(["status", "host-ops"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "未啟用" in out
    assert "host-ops.example.toml" in out
    assert "enabled = true" in out


def test_status_check_exit_code_reflects_enablement(env, write_config):
    # Arrange
    missing = main(["status", "host-ops", "--check"])
    write_config(BASIC_HOST_OPS)
    # Act
    enabled = main(["status", "host-ops", "--check"])
    # Assert
    assert missing == 1
    assert enabled == 0


def test_status_lists_available_and_disabled_hosts(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    # Act
    main(["status", "host-ops"])
    # Assert
    out = capsys.readouterr().out
    assert "已啟用" in out
    assert "可用：production" in out
    assert "停用：staging" in out


def test_status_reports_invalid_config(env, write_config, capsys):
    # Arrange
    write_config(
        'enabled = true\nproject = "myapp"\n[hosts.p]\nenabled = true\nssh = "root@1.2.3.4"\napp_dir = "/srv"\n'
    )
    # Act
    check = main(["status", "host-ops", "--check"])
    main(["status", "host-ops"])
    # Assert
    assert check == 1
    assert "設定有誤" in capsys.readouterr().out


def test_status_unknown_role(env, capsys):
    # Arrange / Act
    code = main(["status", "developer"])
    # Assert
    assert code == 2


def test_status_service_ops(env, write_config, capsys):
    # Arrange
    write_config(
        'enabled = true\nproject = "myapp"\n[services.github]\nenabled = true\nrepo = "acme/myapp"\n',
        role="service-ops",
    )
    # Act
    main(["status", "service-ops"])
    # Assert
    assert "可用：github" in capsys.readouterr().out


# ---------- read ----------


def test_read_refuses_backup_of_denied_file(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ssh_args = fake_program(env, "ssh", "DB_PASSWORD=hunter2\n")
    # Act
    code = main(["read", "production", "--", "cat", "/srv/myapp/.env.ldops-bak-p-20261229-120000-ab12"])
    # Assert
    assert code != 0
    assert not ssh_args.exists()
    assert audit_records(env)[-1]["decision"] == "refused"


def test_read_allows_backup_of_ordinary_file(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    fake_program(env, "ssh", "services:\n")
    # Act
    code = main(["read", "production", "--", "cat", "docker-compose.prod.yml.ldops-bak-p-20261229-120000-ab12"])
    # Assert
    assert code == 0
    assert "services:" in capsys.readouterr().out


def test_read_refused_when_not_enabled(env):
    # Arrange
    ssh_args = fake_program(env, "ssh", "up\n")
    # Act
    code = main(["read", "production", "--", "uptime"])
    # Assert
    assert code != 0
    assert not ssh_args.exists()


def test_read_runs_l0_with_compose_file_and_masks_output(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ssh_args = fake_program(env, "ssh", "api  Up\nDB_PASSWORD=hunter2\n")
    # Act
    code = main(["read", "production", "--", "docker", "compose", "ps"])
    # Assert
    out = capsys.readouterr().out
    args = ssh_args.read_text().splitlines()
    assert code == 0
    assert args[4] == "prod-app"
    assert args[-1] == "cd /srv/myapp && docker compose -f docker-compose.prod.yml ps"
    assert "api  Up" in out
    assert "hunter2" not in out
    records = audit_records(env)
    assert len(records) == 1
    assert records[0]["decision"] == "executed"
    assert records[0]["tier"] == "L0"
    assert records[0]["target"] == "production"


DENY_LINE = 'deny_paths = ["/srv/myapp/.env", "/etc/shadow", "~/.ssh"]\n'


def host_ops_with(extra):
    """在 production 主機的表格內（hetzner 子表之前）加入設定行。"""
    return BASIC_HOST_OPS.replace(DENY_LINE, DENY_LINE + extra + "\n")


def test_read_compose_brings_compose_env_variables(env, write_config, capsys):
    # Arrange
    write_config(host_ops_with('compose_env = { APP_IMAGE = "image.txt" }'))
    ssh_args = fake_program(env, "ssh", "api | started\n")
    # Act
    code = main(["read", "production", "--", "docker", "compose", "logs", "--tail", "50", "api"])
    # Assert
    remote = ssh_args.read_text().splitlines()[-1]
    assert code == 0
    assert remote == (
        "cd /srv/myapp && APP_IMAGE=$(cat -- image.txt) && export APP_IMAGE"
        " && docker compose -f docker-compose.prod.yml logs --tail 50 api"
    )
    assert audit_records(env)[0]["argv"][0] == "APP_IMAGE=<image.txt>"


def test_read_non_compose_command_has_no_variable_prefix(env, write_config, capsys):
    # Arrange
    write_config(host_ops_with('compose_env = { APP_IMAGE = "image.txt" }'))
    ssh_args = fake_program(env, "ssh", "ok\n")
    # Act
    main(["read", "production", "--", "df", "-h"])
    # Assert
    assert ssh_args.read_text().splitlines()[-1] == "cd /srv/myapp && df -h"


def test_read_reports_failure_when_variable_file_is_missing(env, write_config, capsys):
    # Arrange：遠端 cat 讀不到檔案，整串中止
    write_config(host_ops_with('compose_env = { APP_IMAGE = "image.txt" }'))
    fake_program(env, "ssh", "cat: image.txt: No such file or directory\n", exit_code=1)
    # Act
    code = main(["read", "production", "--", "docker", "compose", "ps"])
    # Assert
    out = capsys.readouterr().out
    assert code == 1
    assert "image.txt" in out


def test_read_masks_extra_names_and_ip_in_output_and_audit(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS + '\n[policy]\nextra_mask_names = ["ECPAY_HASH_IV"]\n')
    fake_program(env, "ssh", "ECPAY_HASH_IV=iv-value-123\nGET / from 203.0.113.45\n")
    # Act
    code = main(["read", "production", "--", "docker", "compose", "logs", "--tail", "5", "ECPAY_HASH_IV=iv-value-123"])
    # Assert
    out = capsys.readouterr().out
    audit = (env["state"] / "audit.jsonl").read_text(encoding="utf-8")
    assert code == 0
    assert "iv-value-123" not in out
    assert "iv-value-123" not in audit
    assert "203.0.113.‹masked›" in out
    assert "203.0.113.45" not in out


def test_read_refuses_l1_without_connecting(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ssh_args = fake_program(env, "ssh")
    # Act
    code = main(["read", "production", "--", "docker", "compose", "restart", "api"])
    # Assert
    err = capsys.readouterr().err
    assert code != 0
    assert "L1" in err
    assert "plan save" in err
    assert "ldops run" in err
    assert not ssh_args.exists()
    assert audit_records(env)[0]["decision"] == "refused"


def test_read_refuses_forbidden_and_audits(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ssh_args = fake_program(env, "ssh")
    # Act
    code = main(["read", "production", "--", "docker", "compose", "down", "-v"])
    # Assert
    assert code != 0
    assert "禁止" in capsys.readouterr().err
    assert not ssh_args.exists()
    assert audit_records(env)[0]["tier"] == "禁止"


def test_read_refuses_denied_path(env, write_config):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ssh_args = fake_program(env, "ssh")
    # Act
    code = main(["read", "production", "--", "cat", "/srv/myapp/.env"])
    # Assert
    assert code != 0
    assert not ssh_args.exists()


@pytest.mark.parametrize("target", ["staging", "nowhere"])
def test_read_refuses_disabled_or_unknown_host(env, write_config, target):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ssh_args = fake_program(env, "ssh")
    # Act
    code = main(["read", target, "--", "uptime"])
    # Assert
    assert code != 0
    assert not ssh_args.exists()


def test_read_requires_double_dash(env, write_config):
    # Arrange
    write_config(BASIC_HOST_OPS)
    # Act
    code = main(["read", "production", "uptime"])
    # Assert
    assert code == 2


def test_read_hcloud_describe_runs_locally_with_token(env, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    monkeypatch.setenv("HCLOUD_TOKEN", "fake-token-value")
    hcloud_args = fake_program(env, "hcloud", "ID: 1\nName: myapp-prod\n")
    ssh_args = fake_program(env, "ssh")
    # Act
    code = main(["read", "production", "--", "hcloud", "server", "describe"])
    # Assert
    assert code == 0
    assert hcloud_args.read_text().splitlines() == ["server", "describe", "myapp-prod"]
    assert (env["tmp"] / "hcloud.env").read_text() == "fake-token-value"
    assert not ssh_args.exists()
    assert "Name: myapp-prod" in capsys.readouterr().out


def test_read_hcloud_without_token_refused(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    hcloud_args = fake_program(env, "hcloud")
    # Act
    code = main(["read", "production", "--", "hcloud", "server", "describe"])
    # Assert
    assert code != 0
    assert "HCLOUD_TOKEN" in capsys.readouterr().err
    assert not hcloud_args.exists()


# ---------- env check ----------


def write_template(project, content):
    path = project / "deploy" / ".env.example"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_env_check_reports_missing_and_extra_names_without_values(env, project, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    write_template(project, "# 範本\nDATABASE_URL=postgres://localvalue\nEXPORT_BUCKET=\nexport FOO=templatevalue\n")
    ssh_args = fake_program(env, "ssh", "DATABASE_URL\nFOO\nLEGACY_FLAG\n")
    # Act
    code = main(["env", "check", "production"])
    # Assert
    out = capsys.readouterr().out
    remote = ssh_args.read_text().splitlines()[-1]
    assert code == 0
    assert "EXPORT_BUCKET" in out.split("主機缺少")[1].split("\n\n")[0]
    assert "LEGACY_FLAG" in out.split("只在主機")[1]
    assert "localvalue" not in out
    assert "templatevalue" not in out
    assert "sed -n" in remote
    assert "/srv/myapp/.env" in remote
    assert "cat " not in remote
    assert audit_records(env)[0]["subcommand"] == "env check"


def test_env_check_ignores_non_name_lines_from_host(env, project, write_config, capsys):
    # Arrange：主機回傳的內容就算夾雜值，也只取合法的變數名稱
    write_config(BASIC_HOST_OPS)
    write_template(project, "DATABASE_URL=\n")
    fake_program(env, "ssh", "DATABASE_URL\nsomething=leaked\n")
    # Act
    main(["env", "check", "production"])
    # Assert
    assert "leaked" not in capsys.readouterr().out


def test_env_check_requires_template_and_env_file(env, write_config, capsys):
    # Arrange
    write_config('enabled = true\nproject = "myapp"\n[hosts.p]\nenabled = true\nssh = "p"\napp_dir = "/srv/myapp"\n')
    # Act
    code = main(["env", "check", "p"])
    # Assert
    assert code != 0
    assert "env_template" in capsys.readouterr().err


def test_env_check_refused_when_disabled(env, write_config):
    # Arrange
    write_config('enabled = false\nproject = "myapp"\n')
    ssh_args = fake_program(env, "ssh")
    # Act
    code = main(["env", "check", "production"])
    # Assert
    assert code != 0
    assert not ssh_args.exists()


# ---------- audit ----------


def test_audit_prints_recorded_entries(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    fake_program(env, "ssh", "up\n")
    main(["read", "production", "--", "uptime"])
    capsys.readouterr()
    # Act
    code = main(["audit"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert json.loads(out.splitlines()[0])["argv"] == ["uptime"]


def test_audit_refused_when_not_enabled(env):
    # Arrange / Act
    code = main(["audit"])
    # Assert
    assert code != 0


# ---------- doctor ----------


def test_doctor_reports_unset_token_variable(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    fake_program(env, "ssh")
    fake_program(env, "hcloud")
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code != 0
    assert "HCLOUD_TOKEN" in out
    assert "未設定" in out


def test_doctor_passes_when_everything_is_ready(env, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    monkeypatch.setenv("HCLOUD_TOKEN", "fake-token-value")
    ssh_args = fake_program(env, "ssh")
    fake_program(env, "hcloud")
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "fake-token-value" not in out
    assert "BatchMode=yes" in ssh_args.read_text()


def test_doctor_reports_unreachable_ssh_alias(env, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    monkeypatch.setenv("HCLOUD_TOKEN", "x")
    fake_program(env, "ssh", exit_code=255)
    fake_program(env, "hcloud")
    # Act
    code = main(["doctor"])
    # Assert
    assert code != 0
    assert "prod-app" in capsys.readouterr().out


def test_doctor_warns_about_bypass_permissions(env, project, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    monkeypatch.setenv("HCLOUD_TOKEN", "x")
    fake_program(env, "ssh")
    fake_program(env, "hcloud")
    (project / ".claude").mkdir()
    (project / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"defaultMode": "bypassPermissions"}})
    )
    # Act
    main(["doctor"])
    # Assert
    assert "bypassPermissions" in capsys.readouterr().out


def ready_doctor(env, monkeypatch):
    monkeypatch.setenv("HCLOUD_TOKEN", "x")
    fake_program(env, "ssh")
    fake_program(env, "hcloud")


def write_settings(project, data, name="settings.json"):
    (project / ".claude").mkdir(exist_ok=True)
    (project / ".claude" / name).write_text(json.dumps(data))


def test_doctor_warns_when_approve_ask_rule_missing(env, project, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ready_doctor(env, monkeypatch)
    write_settings(project, {"permissions": {"ask": ["Bash(git push:*)"]}})
    # Act
    main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert "permissions.ask" in out
    assert "ldops approve" in out


def test_doctor_accepts_approve_ask_rule_in_local_settings(env, project, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    ready_doctor(env, monkeypatch)
    write_settings(project, {"permissions": {"ask": ["Bash(ldops approve:*)"]}}, name="settings.local.json")
    # Act
    main(["doctor"])
    # Assert
    assert "permissions.ask" not in capsys.readouterr().out


def test_doctor_fails_when_secrets_dir_inside_repository(env, project, write_config, monkeypatch, capsys):
    # Arrange
    inside = project / "secrets"
    inside.mkdir()
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{inside}"\n')
    ready_doctor(env, monkeypatch)
    # Act
    code = main(["doctor"])
    # Assert
    assert code != 0
    assert "repo 外" in capsys.readouterr().out


def test_doctor_checks_secrets_dir_and_file_permissions(env, write_config, monkeypatch, capsys):
    # Arrange
    secrets = env["tmp"] / "secrets"
    secrets.mkdir()
    env_file = secrets / "production.env"
    env_file.write_text("DB_PASSWORD=hunter2\n")
    env_file.chmod(0o644)
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n')
    ready_doctor(env, monkeypatch)
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "✓" in out and "秘密目錄" in out
    assert "600" in out
    assert "hunter2" not in out


def test_doctor_fails_when_secrets_dir_missing(env, write_config, monkeypatch, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{env["tmp"] / "nope"}"\n')
    ready_doctor(env, monkeypatch)
    # Act
    code = main(["doctor"])
    # Assert
    assert code != 0
    assert "秘密目錄" in capsys.readouterr().out


# ---------- doctor：秘密防護 ----------

KIT_SETTINGS = {
    "permissions": {
        "ask": ["Bash(ldops approve:*)"],
        "deny": ["Read(~/.ssh/**)", "Read(~/.config/littleduck/secrets/**)"],
    },
    "hooks": {
        "PreToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "guard-secrets.sh"}]},
            {
                "matcher": "Read|Grep|Glob|Edit|Write|NotebookEdit",
                "hooks": [{"type": "command", "command": "guard-secrets.sh"}],
            },
        ]
    },
}


def fake_ssh_with_identity(env, identity):
    """假 ssh：-G 時印出指定的 identityfile，其餘（BatchMode 連線檢查）直接成功。"""
    script = env["bin"] / "ssh"
    script.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = "-G" ]; then printf \'hostname prod\\nidentityfile %s\\n\' {shlex.quote(str(identity))}; fi\n'
        "exit 0\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)


def guarded_doctor(env, project, monkeypatch, settings=KIT_SETTINGS):
    """其他條件都就緒、HOME 指向暫存目錄的 doctor 環境。"""
    home = env["tmp"] / "home"
    (home / ".ssh").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    ready_doctor(env, monkeypatch)
    if settings is not None:
        write_settings(project, settings)
    return home


def test_doctor_warns_when_secret_guard_not_registered(env, project, write_config, monkeypatch, capsys):
    # Arrange：settings 只有 approve 的 ask 規則
    write_config(BASIC_HOST_OPS)
    guarded_doctor(env, project, monkeypatch, settings={"permissions": {"ask": ["Bash(ldops approve:*)"]}})
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "guard-secrets.sh" in out
    assert "install.sh agent-team-ops" in out


def test_doctor_accepts_secret_guard_in_local_settings(env, project, write_config, monkeypatch, capsys):
    # Arrange：規則寫在 settings.local.json
    write_config(BASIC_HOST_OPS)
    guarded_doctor(env, project, monkeypatch, settings=None)
    write_settings(project, KIT_SETTINGS, name="settings.local.json")
    # Act
    main(["doctor"])
    # Assert
    assert "guard-secrets.sh" not in capsys.readouterr().out


def test_doctor_warns_when_secrets_dir_outside_protected_location(env, project, write_config, monkeypatch, capsys):
    # Arrange：秘密目錄在 repo 外，但不在 ~/.config/littleduck/secrets/ 底下
    secrets = env["tmp"] / "srv-secrets"
    secrets.mkdir()
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n')
    guarded_doctor(env, project, monkeypatch)
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "permissions.deny" in out
    assert str(secrets) in out


def test_doctor_accepts_secrets_dir_in_protected_location(env, project, write_config, monkeypatch, capsys):
    # Arrange
    home = env["tmp"] / "home"
    secrets = home / ".config" / "littleduck" / "secrets" / "myapp"
    secrets.mkdir(parents=True)
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n')
    guarded_doctor(env, project, monkeypatch)
    # Act
    main(["doctor"])
    # Assert
    assert "permissions.deny" not in capsys.readouterr().out


def test_doctor_warns_about_key_without_passphrase(env, project, write_config, monkeypatch, capsys):
    # Arrange：ssh -G 解析出的金鑰可用空 passphrase 讀取
    write_config(BASIC_HOST_OPS)
    home = guarded_doctor(env, project, monkeypatch)
    key = home / ".ssh" / "ops_ed25519"
    key.write_text("-----BEGIN OPENSSH PRIVATE KEY-----\nSECRETKEYBODY\n")
    fake_ssh_with_identity(env, key)
    keygen_args = fake_program(env, "ssh-keygen", output="ssh-ed25519 AAAAPUBLIC", exit_code=0)
    # Act
    code = main(["doctor"])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    assert "passphrase" in out
    assert str(key) in out
    assert "SECRETKEYBODY" not in out
    assert "AAAAPUBLIC" not in out
    assert "-P" in keygen_args.read_text()


def test_doctor_accepts_key_with_passphrase(env, project, write_config, monkeypatch, capsys):
    # Arrange：空 passphrase 讀不出來（ssh-keygen 失敗）；不存在的預設金鑰不檢查
    write_config(BASIC_HOST_OPS)
    home = guarded_doctor(env, project, monkeypatch)
    key = home / ".ssh" / "ops_ed25519"
    key.write_text("encrypted")
    fake_ssh_with_identity(env, key)
    fake_program(env, "ssh-keygen", exit_code=1)
    # Act
    main(["doctor"])
    # Assert
    assert "passphrase" not in capsys.readouterr().out


# ---------- 未知子指令 ----------


def test_unknown_subcommand(env, capsys):
    # Arrange / Act
    code = main(["frobnicate"])
    # Assert
    assert code == 2


# ---------- 啟動檔 ----------


def test_launcher_runs_status_from_any_directory(project, tmp_path):
    # Arrange
    import os
    import subprocess

    from conftest import GATEWAY_DIR

    env_vars = {k: v for k, v in os.environ.items() if k not in {"CLAUDE_PROJECT_DIR"}}
    env_vars["LDOPS_PROJECT_DIR"] = str(project)
    # Act
    completed = subprocess.run(
        [str(GATEWAY_DIR / "bin" / "ldops"), "status", "host-ops"],
        cwd=tmp_path,
        env=env_vars,
        capture_output=True,
        text=True,
        check=False,
    )
    # Assert
    assert completed.returncode == 0
    assert "未啟用" in completed.stdout
