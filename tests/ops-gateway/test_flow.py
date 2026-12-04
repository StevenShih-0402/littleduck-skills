# tests/ops-gateway/test_flow.py
# 計畫 → 核准 → 執行的流程測試：以 PATH 上的假 ssh／hcloud 驗證核准失效條件、執行順序、驗證失敗回滾、快照與秘密不外流。
import hashlib
import json
import re
import stat
import textwrap

import pytest

from conftest import BASIC_HOST_OPS
from ldops_gateway.cli import main

COMPOSE = "services:\n  api:\n    image: myapp:1.2.0\n"
SECRET_VALUE = "hunter2"

FAKE_SSH = """#!/usr/bin/env python3
import json, pathlib, sys
log = pathlib.Path({log!r})
log.mkdir(exist_ok=True)
remote = sys.argv[-1]
data = sys.stdin.buffer.read()
rules_file = pathlib.Path({rules!r})
rules = json.loads(rules_file.read_text()) if rules_file.exists() else []
code, out = 0, ""
for rule in rules:
    if rule["match"] in remote:
        code, out = rule["exit"], rule.get("output", "")
        break
n = len(list(log.glob("call-*.json")))
(log / f"call-{{n:03d}}.json").write_text(json.dumps({{"remote": remote, "stdin": data.decode("utf-8", "replace")}}))
sys.stdout.write(out)
sys.exit(code)
"""

FAKE_HCLOUD = """#!/bin/sh
printf '%s\\n' "$*" >> {log!r}
exit {exit_code}
"""


@pytest.fixture
def env(project, tmp_path, monkeypatch, write_config):
    """啟用 host-ops，準備 repo 內 compose 檔、repo 外秘密目錄，以及假的 ssh。"""
    state = tmp_path / "state"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("LDOPS_PROJECT_DIR", str(project))
    monkeypatch.setenv("LITTLEDUCK_OPS_STATE", str(state))
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.delenv("HCLOUD_TOKEN", raising=False)
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "production.env").write_text(f"DB_PASSWORD={SECRET_VALUE}\nEXPORT_BUCKET=exports\n")
    (project / "deploy").mkdir()
    (project / "deploy" / "docker-compose.prod.yml").write_text(COMPOSE)
    (project / "scripts").mkdir()
    (project / "scripts" / "migrate.sh").write_text("#!/bin/sh\necho migrate\n")
    calls = tmp_path / "ssh-calls"
    rules = tmp_path / "ssh-rules.json"
    ssh = bin_dir / "ssh"
    ssh.write_text(FAKE_SSH.format(log=str(calls), rules=str(rules)))
    ssh.chmod(ssh.stat().st_mode | stat.S_IEXEC)

    def configure(snapshot=False):
        text = BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n'
        if snapshot:
            text = text.replace("snapshot_before_l2 = false", "snapshot_before_l2 = true")
        write_config(text)

    configure()
    return {
        "project": project,
        "state": state,
        "tmp": tmp_path,
        "bin": bin_dir,
        "secrets": secrets,
        "calls": calls,
        "rules": rules,
        "configure": configure,
    }


def ssh_rules(env, *rules):
    env["rules"].write_text(json.dumps([{"match": m, "exit": c, "output": o} for m, c, o in rules]))


def ssh_calls(env):
    if not env["calls"].exists():
        return []
    return [json.loads(p.read_text()) for p in sorted(env["calls"].glob("call-*.json"))]


def audit_text(env):
    path = env["state"] / "audit.jsonl"
    return path.read_text(encoding="utf-8") if path.exists() else ""


def save(env, text, capsys):
    path = env["tmp"] / "plan.toml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    code = main(["plan", "save", str(path)])
    captured = capsys.readouterr()
    match = re.search(r"(p-\d{8}-\d{6}-[0-9a-f]{4})", captured.out)
    return code, (match.group(1) if match else None), captured


HEALTH = '["curl", "-fsS", "http://127.0.0.1:8000/health"]'

FIRST_DEPLOY = f"""
[[steps]]
id = "s1"
target = "production"
tier = "L1"
command = ["mkdir", "-p", "data"]
why = "建立資料目錄"

[[steps]]
id = "s2"
target = "production"
tier = "L2"
action = "put"
src = "deploy/docker-compose.prod.yml"
dest = "docker-compose.prod.yml"
diff = "新檔：api 服務"
verify = ["ls", "docker-compose.prod.yml"]
rollback = "restore"

[[steps]]
id = "s3"
target = "production"
tier = "L2"
action = "env-push"
diff = "新增 DB_PASSWORD、EXPORT_BUCKET"
verify = ["docker", "compose", "ps"]
rollback = "restore"

[[steps]]
id = "s4"
target = "production"
tier = "L1"
command = ["docker", "compose", "up", "-d"]
verify = {HEALTH}
rollback = ["docker", "compose", "stop"]
"""


def approve_all(plan_id, *l2_steps):
    assert main(["approve", plan_id, "--tier", "L1"]) == 0
    for step in l2_steps:
        assert main(["approve", plan_id, "--step", step]) == 0


# ---------- plan save／show ----------


def test_plan_save_stores_plan_with_stricter_tier(env, capsys):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    tier = "L0"
    command = ["docker", "compose", "restart", "api"]
    """
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code == 0
    assert plan_id
    assert "s1  L1" in captured.out
    assert (env["state"] / "plans" / f"{plan_id}.toml").is_file()
    assert '"decision": "saved"' in audit_text(env)


def test_plan_save_rejects_forbidden_step_and_stores_nothing(env, capsys):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "down", "-v"]
    """
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert plan_id is None
    assert "禁止" in captured.err
    assert not (env["state"] / "plans").exists() or not list((env["state"] / "plans").iterdir())
    assert '"decision": "refused"' in audit_text(env)


def test_plan_save_refused_when_not_enabled(env, write_config, capsys):
    # Arrange
    write_config('enabled = false\nproject = "myapp"\n')
    # Act
    code, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    # Assert
    assert code != 0
    assert plan_id is None


def test_plan_show_lists_tiers_and_approval_state(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    main(["approve", plan_id, "--tier", "L1"])
    capsys.readouterr()
    # Act
    code = main(["plan", "show", plan_id])
    # Assert
    out = capsys.readouterr().out
    assert code == 0
    s1 = out[out.index("- s1") : out.index("- s2")]
    s2 = out[out.index("- s2") : out.index("- s3")]
    assert "已核准" in s1
    assert "未核准" in s2
    assert SECRET_VALUE not in out


def test_plan_show_lists_action_list_rollback_step_by_step(env, capsys):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    action = "put"
    src = "deploy/docker-compose.prod.yml"
    dest = "docker-compose.prod.yml"
    diff = "api 改用 1.3.0"
    verify = ["ls", "docker-compose.prod.yml"]
    rollback = ["restore", ["docker", "compose", "up", "-d"]]
    """
    _, plan_id, _ = save(env, text, capsys)
    # Act
    code = main(["plan", "show", plan_id])
    # Assert
    out = capsys.readouterr().out
    rollback = next(line for line in out.splitlines() if "rollback：" in line)
    assert code == 0
    assert rollback.index("還原上傳前的備份") < rollback.index("docker compose up -d")


@pytest.mark.parametrize("plan_id", ["../../etc/passwd", "p-20991231-000000-dead"])
def test_plan_show_rejects_bad_or_unknown_id(env, plan_id, capsys):
    # Act
    code = main(["plan", "show", plan_id])
    # Assert
    assert code != 0


# ---------- approve ----------


def test_approve_l1_batch_does_not_approve_l2(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    # Act
    code = main(["approve", plan_id, "--tier", "L1"])
    # Assert
    assert code == 0
    approvals = json.loads((env["state"] / "approvals" / f"{plan_id}.json").read_text())["steps"]
    assert set(approvals) == {"s1", "s4"}


def test_approve_l2_batch_refused(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    # Act
    code = main(["approve", plan_id, "--tier", "L2"])
    # Assert
    assert code != 0
    assert "逐步" in capsys.readouterr().err


def test_approve_l0_step_refused(env, capsys):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "ps"]
    """
    _, plan_id, _ = save(env, text, capsys)
    # Act
    code = main(["approve", plan_id, "--step", "s1"])
    # Assert
    assert code != 0


def test_approve_is_audited_with_hash(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    # Act
    main(["approve", plan_id, "--step", "s2"])
    # Assert
    records = [json.loads(line) for line in audit_text(env).splitlines()]
    approval = next(r for r in records if r["subcommand"] == "approve")
    assert approval["plan_id"] == plan_id
    assert approval["step_id"] == "s2"
    assert re.fullmatch(r"[0-9a-f]{64}", approval["approval_sha256"])


# ---------- run：核准失效條件 ----------


def test_run_refuses_unapproved_step_and_stops(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    main(["approve", plan_id, "--tier", "L1"])
    # Act
    code = main(["run", plan_id])
    # Assert
    err = capsys.readouterr().err
    assert code != 0
    assert "s2" in err and "尚未核准" in err
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert len(remotes) == 1 and "mkdir" in remotes[0]


def test_run_refuses_after_plan_changed(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2", "s3")
    stored = env["state"] / "plans" / f"{plan_id}.toml"
    stored.write_text(stored.read_text().replace('["mkdir", "-p", "data"]', '["mkdir", "-p", "other"]'))
    # Act
    code = main(["run", plan_id, "--step", "s1"])
    # Assert
    assert code != 0
    assert "改動" in capsys.readouterr().err
    assert ssh_calls(env) == []


def test_run_refuses_after_source_file_changed(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2", "s3")
    (env["project"] / "deploy" / "docker-compose.prod.yml").write_text(COMPOSE + "  evil: {}\n")
    # Act
    code = main(["put", plan_id, "s2"])
    # Assert
    assert code != 0
    assert ssh_calls(env) == []


def test_run_refuses_expired_approval(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id)
    path = env["state"] / "approvals" / f"{plan_id}.json"
    data = json.loads(path.read_text())
    for record in data["steps"].values():
        record["expires_at"] = record["approved_at"] - 1
    path.write_text(json.dumps(data))
    # Act
    code = main(["run", plan_id, "--step", "s1"])
    # Assert
    assert code != 0
    assert "過期" in capsys.readouterr().err
    assert ssh_calls(env) == []


def test_same_approval_cannot_be_used_twice(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id)
    assert main(["run", plan_id, "--step", "s1"]) == 0
    capsys.readouterr()
    # Act
    code = main(["run", plan_id, "--step", "s1"])
    # Assert
    assert code != 0
    assert "用兩次" in capsys.readouterr().err
    assert len(ssh_calls(env)) == 1


def test_script_changed_after_approval_is_not_executed(env, capsys):
    # Arrange
    script = env["project"] / "scripts" / "migrate.sh"
    digest = hashlib.sha256(script.read_bytes()).hexdigest()
    text = f"""
    [[steps]]
    id = "s1"
    target = "production"
    script = "scripts/migrate.sh"
    script_sha256 = "{digest}"
    diff = "遷移"
    verify = ["docker", "compose", "ps"]
    rollback = "none"
    rollback_note = "不可逆"
    """
    _, plan_id, _ = save(env, text, capsys)
    main(["approve", plan_id, "--step", "s1"])
    script.write_text("#!/bin/sh\nrm -rf /\n")
    # Act
    code = main(["run", plan_id])
    # Assert
    assert code != 0
    assert "雜湊" in capsys.readouterr().err
    assert ssh_calls(env) == []


def test_script_step_sends_script_through_stdin(env, capsys):
    # Arrange
    script = env["project"] / "scripts" / "migrate.sh"
    digest = hashlib.sha256(script.read_bytes()).hexdigest()
    text = f"""
    [[steps]]
    id = "s1"
    target = "production"
    script = "scripts/migrate.sh"
    script_sha256 = "{digest}"
    args = ["--yes"]
    diff = "遷移"
    verify = ["docker", "compose", "ps"]
    rollback = "none"
    rollback_note = "不可逆"
    """
    _, plan_id, _ = save(env, text, capsys)
    main(["approve", plan_id, "--step", "s1"])
    # Act
    code = main(["run", plan_id])
    # Assert
    assert code == 0
    first = ssh_calls(env)[0]
    assert first["remote"].endswith("bash -s -- --yes")
    assert first["stdin"] == "#!/bin/sh\necho migrate\n"


# ---------- run：首次佈署、驗證失敗、put／env-push ----------


def test_first_deployment_runs_all_steps_in_order(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2", "s3")
    # Act
    code = main(["run", plan_id])
    # Assert
    out = capsys.readouterr().out
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert code == 0
    assert "mkdir -p data" in remotes[0]
    assert "ldops-put /srv/myapp/docker-compose.prod.yml" in remotes[1]
    assert "ls docker-compose.prod.yml" in remotes[2]
    assert "sed -n" in remotes[3]
    assert "ldops-put /srv/myapp/.env" in remotes[4]
    assert "docker compose -f docker-compose.prod.yml up -d" in remotes[6]
    assert "curl -fsS http://127.0.0.1:8000/health" in remotes[7]
    assert "完成：4 個步驟" in out


def test_put_uploads_content_through_stdin_with_backup(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2")
    # Act
    code = main(["put", plan_id, "s2"])
    # Assert
    upload = ssh_calls(env)[0]
    assert code == 0
    assert upload["stdin"] == COMPOSE
    assert "services:" not in upload["remote"]
    assert f".ldops-bak-{plan_id}" in upload["remote"]


def test_put_subcommand_refuses_other_actions(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s3")
    # Act
    code = main(["put", plan_id, "s3"])
    # Assert
    assert code != 0
    assert ssh_calls(env) == []


def test_env_push_output_and_audit_contain_names_only(env, capsys):
    # Arrange
    ssh_rules(env, ("sed -n", 0, "DB_PASSWORD\nOLD_NAME\n"))
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s3")
    # Act
    code = main(["env", "push", plan_id, "s3"])
    # Assert
    captured = capsys.readouterr()
    upload = ssh_calls(env)[1]
    assert code == 0
    assert "EXPORT_BUCKET" in captured.out
    assert "OLD_NAME" in captured.out
    assert SECRET_VALUE not in captured.out + captured.err
    assert SECRET_VALUE not in audit_text(env)
    assert SECRET_VALUE not in upload["remote"]
    assert SECRET_VALUE in upload["stdin"]
    assert "umask 077" in upload["remote"] and "chmod 600" in upload["remote"]


def test_failed_health_check_rolls_back_this_run_in_reverse_and_stops(env, capsys):
    # Arrange
    ssh_rules(env, ("curl -fsS", 7, "connection refused\n"))
    text = (
        FIRST_DEPLOY
        + """
    [[steps]]
    id = "s5"
    target = "production"
    tier = "L1"
    command = ["docker", "compose", "restart", "worker"]
    """
    )
    _, plan_id, _ = save(env, text, capsys)
    approve_all(plan_id, "s2", "s3")
    # Act
    code = main(["run", plan_id])
    # Assert：s4 回滾 → s3 還原 .env → s2 還原 compose；s1 沒有 rollback；s5 不執行
    out = capsys.readouterr().out
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert code != 0
    assert "驗證失敗" in out
    assert "docker compose -f docker-compose.prod.yml stop" in remotes[-3]
    assert "ldops-restore /srv/myapp/.env" in remotes[-2]
    assert "ldops-restore /srv/myapp/docker-compose.prod.yml" in remotes[-1]
    assert not any("restart worker" in r for r in remotes)
    records = [json.loads(line) for line in audit_text(env).splitlines()]
    rolled_back = [r["step_id"] for r in records if r["subcommand"] == "rollback"]
    assert rolled_back == ["s4", "s3", "s2"]


ROUTINE_DEPLOY = f"""
[[steps]]
id = "s1"
target = "production"
tier = "L2"
action = "put"
src = "deploy/docker-compose.prod.yml"
dest = "docker-compose.prod.yml"
diff = "api 映像 1.2.0 → 1.3.0"
verify = ["ls", "docker-compose.prod.yml"]
rollback = ["restore", ["docker", "compose", "up", "-d"]]

[[steps]]
id = "s2"
target = "production"
tier = "L1"
command = ["docker", "compose", "up", "-d"]
verify = {HEALTH}
"""


def test_routine_deploy_failure_returns_to_previous_version(env, capsys):
    # Arrange
    ssh_rules(env, ("curl -fsS", 7, "502\n"))
    _, plan_id, _ = save(env, ROUTINE_DEPLOY, capsys)
    approve_all(plan_id, "s1")
    # Act
    code = main(["run", plan_id])
    # Assert：還原舊 compose 後重新 up -d
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert code != 0
    assert "ldops-restore /srv/myapp/docker-compose.prod.yml" in remotes[-2]
    assert "docker compose -f docker-compose.prod.yml up -d" in remotes[-1]


def test_refused_step_does_not_roll_back_completed_steps(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, ROUTINE_DEPLOY, capsys)
    main(["approve", plan_id, "--step", "s1"])
    # Act：s2（L1）未核准
    code = main(["run", plan_id])
    # Assert
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert code != 0
    assert not any("ldops-restore" in r for r in remotes)


def test_failed_put_restores_backup(env, capsys):
    # Arrange
    ssh_rules(env, ("ls docker-compose.prod.yml", 2, "No such file\n"))
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2")
    # Act
    code = main(["put", plan_id, "s2"])
    # Assert
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert code != 0
    assert "ldops-restore /srv/myapp/docker-compose.prod.yml" in remotes[-1]


# ---------- 快照 ----------


def hcloud(env, exit_code=0):
    log = env["tmp"] / "hcloud.log"
    script = env["bin"] / "hcloud"
    script.write_text(FAKE_HCLOUD.format(log=str(log), exit_code=exit_code))
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return log


def test_snapshot_taken_once_before_first_l2_step(env, monkeypatch, capsys):
    # Arrange
    env["configure"](snapshot=True)
    monkeypatch.setenv("HCLOUD_TOKEN", "token-value")
    log = hcloud(env)
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2", "s3")
    # Act
    code = main(["run", plan_id])
    # Assert
    assert code == 0
    lines = log.read_text().splitlines()
    assert lines == [f"server create-image --type snapshot --description ldops {plan_id} s2 myapp-prod"]


def test_no_snapshot_when_disabled(env, capsys):
    # Arrange
    log = hcloud(env)
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2", "s3")
    # Act
    main(["run", plan_id])
    # Assert
    assert not log.exists()


def test_failed_snapshot_stops_before_l2(env, monkeypatch, capsys):
    # Arrange
    env["configure"](snapshot=True)
    monkeypatch.setenv("HCLOUD_TOKEN", "token-value")
    hcloud(env, exit_code=1)
    _, plan_id, _ = save(env, FIRST_DEPLOY, capsys)
    approve_all(plan_id, "s2", "s3")
    # Act
    code = main(["run", plan_id])
    # Assert
    remotes = [c["remote"] for c in ssh_calls(env)]
    assert code != 0
    assert len(remotes) == 1 and "mkdir" in remotes[0]


# ---------- 用法 ----------


@pytest.mark.parametrize("argv", [["run"], ["run", "../x"], ["run", "p-1", "--force"], ["put", "p-1"]])
def test_run_usage_errors(env, argv):
    # Act / Assert
    assert main(argv) == 2


# ---------- compose_env：compose 指令帶入主機檔案的變數 ----------

DENY_LINE = 'deny_paths = ["/srv/myapp/.env", "/etc/shadow", "~/.ssh"]\n'
COMPOSE_ENV_LINE = 'compose_env = { APP_IMAGE = "image.txt" }\n'

REBUILD = """
[[steps]]
id = "s1"
target = "production"
tier = "L1"
command = ["docker", "compose", "-f", "other.yml", "up", "-d", "api"]
verify = ["df", "-h"]
rollback = ["docker", "compose", "restart", "api"]
"""


def enable_compose_env(env, write_config, line=COMPOSE_ENV_LINE):
    secrets = f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n'
    write_config(BASIC_HOST_OPS.replace(DENY_LINE, DENY_LINE + line) + secrets)


def test_compose_step_with_compose_env_runs_at_l1_with_variable_prefix(env, write_config, capsys):
    # Arrange
    enable_compose_env(env, write_config)
    _, plan_id, captured = save(env, REBUILD, capsys)
    approve_all(plan_id)
    # Act
    code = main(["run", plan_id])
    # Assert
    rebuild, verify = (c["remote"] for c in ssh_calls(env))
    assert "s1  L1" in captured.out
    assert code == 0
    assert rebuild == (
        "cd /srv/myapp && APP_IMAGE=$(cat -- image.txt) && export APP_IMAGE"
        " && docker compose -f docker-compose.prod.yml up -d api"
    )
    assert verify == "cd /srv/myapp && df -h"


def test_compose_env_names_file_in_audit_without_value(env, write_config, capsys):
    # Arrange
    enable_compose_env(env, write_config)
    ssh_rules(env, ("docker compose", 0, "started ghcr.io/acme/api:9.9.9\n"))
    _, plan_id, _ = save(env, REBUILD, capsys)
    approve_all(plan_id)
    # Act
    main(["run", plan_id])
    # Assert
    executed = [r for r in map(json.loads, audit_text(env).splitlines()) if r.get("subcommand") == "run"]
    step_argv = next(r["argv"] for r in executed if "compose" in r["argv"])
    assert step_argv[:3] == ["APP_IMAGE=<image.txt>", "docker", "compose"]


def test_env_prefixed_compose_command_is_l2_without_compose_file(env, write_config, capsys):
    # Arrange
    enable_compose_env(env, write_config)
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["env", "APP_IMAGE=x", "docker", "compose", "up", "-d", "api"]
    diff = "x"
    verify = ["df", "-h"]
    rollback = "none"
    rollback_note = "測試"
    """
    _, plan_id, captured = save(env, text, capsys)
    approve_all_l2 = main(["approve", plan_id, "--step", "s1"])
    # Act
    main(["run", plan_id])
    # Assert
    remote = ssh_calls(env)[0]["remote"]
    assert "s1  L2" in captured.out
    assert approve_all_l2 == 0
    assert remote == "cd /srv/myapp && env APP_IMAGE=x docker compose up -d api"


def test_run_refuses_after_compose_env_changed(env, write_config, capsys):
    # Arrange
    enable_compose_env(env, write_config)
    _, plan_id, _ = save(env, REBUILD, capsys)
    approve_all(plan_id)
    enable_compose_env(env, write_config, 'compose_env = { APP_IMAGE = "deploy/image.txt" }\n')
    # Act
    code = main(["run", plan_id])
    # Assert
    assert code != 0
    assert ssh_calls(env) == []


def test_plan_show_lists_compose_env_sources_without_values(env, write_config, capsys):
    # Arrange
    enable_compose_env(env, write_config)
    _, plan_id, _ = save(env, REBUILD, capsys)
    # Act
    code = main(["plan", "show", plan_id])
    # Assert
    lines = capsys.readouterr().out.splitlines()
    what = next(line for line in lines if "做什麼：" in line)
    verify = next(line for line in lines if "verify：" in line)
    rollback = next(line for line in lines if "rollback：" in line)
    assert code == 0
    assert "APP_IMAGE ← image.txt" in what
    assert "APP_IMAGE" not in verify
    assert "APP_IMAGE ← image.txt" in rollback


def test_config_update_with_compose_env_runs_end_to_end(env, write_config, capsys):
    # Arrange：SDP-226 的重現情境——推 .env 後以 L1 重建 api，再跑健康檢查
    enable_compose_env(env, write_config)
    text = f"""
    [[steps]]
    id = "s1"
    target = "production"
    tier = "L2"
    action = "env-push"
    diff = "新增 EXPORT_BUCKET（只列名稱）"
    verify = ["docker", "compose", "ps"]
    rollback = ["restore", ["docker", "compose", "up", "-d", "api"]]

    [[steps]]
    id = "s2"
    target = "production"
    tier = "L1"
    command = ["docker", "compose", "up", "-d", "api"]
    verify = {HEALTH}
    """
    _, plan_id, captured = save(env, text, capsys)
    show = main(["plan", "show", plan_id])
    shown = capsys.readouterr().out
    approve_all(plan_id, "s1")
    # Act
    code = main(["run", plan_id])
    # Assert
    remotes = [c["remote"] for c in ssh_calls(env)]
    prefix = "APP_IMAGE=$(cat -- image.txt) && export APP_IMAGE && docker compose -f docker-compose.prod.yml"
    assert "s1  L2" in captured.out and "s2  L1" in captured.out
    assert show == 0
    assert "APP_IMAGE ← image.txt" in shown
    assert code == 0
    assert any(f"{prefix} ps" in r for r in remotes)
    assert any(f"{prefix} up -d api" in r for r in remotes)
    assert remotes[-1] == "cd /srv/myapp && curl -fsS http://127.0.0.1:8000/health"
