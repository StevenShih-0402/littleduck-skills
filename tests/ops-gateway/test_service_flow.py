# tests/ops-gateway/test_service_flow.py
# service-ops 的計畫 → 核准 → 執行流程：計畫綁定角色、stdin_secret 只經 stdin 送出且不留在任何輸出與紀錄、秘密改值後核准失效、Cloudflare 新增再刪除。
import json
import re
import textwrap

import pytest

from conftest import BASIC_HOST_OPS
from fake_cloudflare import FakeCloudflare
from ldops_gateway.cli import main
from service_fakes import FakeServices

SECRET_VALUE = "s3cr3t-value-9f2"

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

SAME_SECRET_TWO_SERVICES = """
role = "service-ops"

[[steps]]
id = "gh"
target = "github"
tier = "L2"
command = ["gh", "secret", "set", "DEPLOY_KEY"]
stdin_secret = "DEPLOY_KEY"
diff = "新增 secret DEPLOY_KEY（只列名稱）"
verify = ["gh", "secret", "list"]
rollback = ["gh", "secret", "delete", "DEPLOY_KEY"]

[[steps]]
id = "wp"
target = "woodpecker"
tier = "L2"
command = ["woodpecker-cli", "repo", "secret", "add", "--name", "DEPLOY_KEY", "--value", "@/dev/stdin"]
stdin_secret = "DEPLOY_KEY"
diff = "新增 secret DEPLOY_KEY（只列名稱）"
verify = ["woodpecker-cli", "repo", "secret", "ls"]
rollback = ["woodpecker-cli", "repo", "secret", "rm", "--name", "DEPLOY_KEY"]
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
    (secrets / "services.env").write_text(f"DEPLOY_KEY={SECRET_VALUE}\n")
    write_config(SERVICE_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n', role="service-ops")
    return {"state": state, "tmp": tmp_path, "secrets": secrets, "fakes": FakeServices(bin_dir, tmp_path)}


def save(env, text, capsys):
    path = env["tmp"] / "plan.toml"
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    code = main(["plan", "save", str(path)])
    captured = capsys.readouterr()
    match = re.search(r"(p-\d{8}-\d{6}-[0-9a-f]{4})", captured.out)
    return code, (match.group(1) if match else None), captured


def state_text(env):
    """狀態目錄內所有檔案的內容（稽核、計畫、核准）。"""
    return "\n".join(p.read_text(encoding="utf-8") for p in env["state"].rglob("*") if p.is_file())


# ---------- 角色 ----------


def test_existing_host_plan_without_role_still_saved(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    text = '[[steps]]\nid = "s1"\ntarget = "production"\ncommand = ["docker", "compose", "restart", "api"]\n'
    # Act
    code, plan_id, _ = save(env, text, capsys)
    # Assert
    assert code == 0 and plan_id


def test_mixed_targets_rejected(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS)
    text = """
    role = "service-ops"
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "ps"]
    """
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code != 0 and plan_id is None
    assert "s1" in captured.err and "production" in captured.err


def test_disabled_service_rejected(env, capsys):
    # Arrange
    text = """
    role = "service-ops"
    [[steps]]
    id = "s1"
    target = "gitlab"
    command = ["glab", "variable", "list"]
    """
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "gitlab" in captured.err


def test_service_plan_without_role_is_treated_as_host_plan(env, capsys):
    # Arrange：沒寫 role 就是 host-ops，而 host-ops 沒有啟用
    text = '[[steps]]\nid = "s1"\ntarget = "github"\ncommand = ["gh", "secret", "list"]\n'
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "host-ops" in captured.err


def test_role_disabled_after_save(env, write_config, capsys):
    # Arrange
    code, plan_id, _ = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    assert code == 0
    write_config('enabled = false\nproject = "myapp"\n', role="service-ops")
    # Act
    approve = main(["approve", plan_id, "--step", "gh"])
    run = main(["run", plan_id])
    # Assert
    assert approve != 0 and run != 0
    assert env["fakes"].calls() == []


# ---------- 收件檢查 ----------


def test_unknown_secret_name_rejected(env, capsys):
    # Arrange
    text = SAME_SECRET_TWO_SERVICES.replace('stdin_secret = "DEPLOY_KEY"', 'stdin_secret = "MISSING_KEY"', 1)
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "MISSING_KEY" in captured.err
    assert SECRET_VALUE not in captured.err + captured.out


def test_literal_value_in_argv_rejected(env, capsys):
    # Arrange
    text = """
    role = "service-ops"
    [[steps]]
    id = "s1"
    target = "github"
    tier = "L2"
    command = ["gh", "secret", "set", "DEPLOY_KEY", "--body", "abc"]
    diff = "x"
    verify = ["gh", "secret", "list"]
    rollback = "none"
    rollback_note = "x"
    """
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "s1" in captured.err and "stdin_secret" in captured.err


GITLAB_ENABLED = SERVICE_OPS.replace(
    "[services.gitlab]\nenabled = false", '[services.gitlab]\nenabled = true\nrepo = "acme/group/myapp"'
)

GITLAB_SECRET_STEP = """
role = "service-ops"

[[steps]]
id = "s1"
target = "gitlab"
tier = "L2"
command = {command}
stdin_secret = "DEPLOY_KEY"
diff = "設定變數 DEPLOY_KEY（只列名稱）"
verify = ["glab", "variable", "list"]
rollback = {rollback}
"""

# 不在 services.env 的字面值，確保「不回顯」不是靠遮罩規則達成
LITERAL = "plain-literal-7c1"


@pytest.mark.parametrize(
    "command, rollback",
    [
        (f'["glab", "variable", "set", "DEPLOY_KEY", "{LITERAL}"]', '["glab", "variable", "delete", "DEPLOY_KEY"]'),
        ('["glab", "variable", "set", "DEPLOY_KEY"]', f'["glab", "variable", "update", "DEPLOY_KEY", "{LITERAL}"]'),
    ],
)
def test_positional_secret_value_in_plan_rejected_without_echo(env, write_config, capsys, command, rollback):
    # Arrange
    write_config(GITLAB_ENABLED + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    text = GITLAB_SECRET_STEP.format(command=command, rollback=rollback)
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert plan_id is None
    assert "s1" in captured.err and "stdin_secret" in captured.err
    assert LITERAL not in captured.out + captured.err
    assert LITERAL not in state_text(env)


def test_gitlab_variable_name_only_runs_value_through_stdin(env, write_config, capsys):
    # Arrange
    write_config(GITLAB_ENABLED + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    text = GITLAB_SECRET_STEP.format(
        command='["glab", "variable", "set", "DEPLOY_KEY", "--masked", "--description", "deploy key"]',
        rollback='["glab", "variable", "delete", "DEPLOY_KEY"]',
    )
    code, plan_id, _ = save(env, text, capsys)
    assert code == 0
    assert main(["approve", plan_id, "--step", "s1"]) == 0
    capsys.readouterr()
    # Act
    run = main(["run", plan_id])
    captured = capsys.readouterr()
    # Assert
    assert run == 0
    glab_set = next(c for c in env["fakes"].calls() if c["argv"][:2] == ["variable", "set"])
    assert glab_set["argv"] == [
        "variable",
        "set",
        "--repo",
        "acme/group/myapp",
        "DEPLOY_KEY",
        "--masked",
        "--description",
        "deploy key",
    ]
    assert glab_set["stdin"] == SECRET_VALUE
    assert SECRET_VALUE not in captured.out + captured.err
    assert SECRET_VALUE not in state_text(env)


def test_stdin_secret_on_non_secret_command_rejected(env, capsys):
    # Arrange
    text = """
    role = "service-ops"
    [[steps]]
    id = "s1"
    target = "github"
    tier = "L2"
    command = ["gh", "api", "repos/acme/myapp/hooks", "--input", "-"]
    stdin_secret = "DEPLOY_KEY"
    diff = "x"
    verify = ["gh", "secret", "list"]
    rollback = "none"
    rollback_note = "x"
    """
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "stdin_secret" in captured.err


def test_stdin_secret_in_host_plan_rejected(env, write_config, capsys):
    # Arrange
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n')
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "ps"]
    stdin_secret = "DEPLOY_KEY"
    """
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "stdin_secret" in captured.err


def test_self_provided_scope_in_plan_rejected(env, capsys):
    # Arrange
    text = """
    role = "service-ops"
    [[steps]]
    id = "s1"
    target = "github"
    command = ["gh", "secret", "list", "--repo", "other/repo"]
    """
    # Act
    code, _, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert "--repo" in captured.err


# ---------- 執行 ----------


def test_same_secret_to_two_services_never_exposed(env, capsys):
    # Arrange
    code, plan_id, saved = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    assert code == 0
    assert main(["approve", plan_id, "--step", "gh"]) == 0
    assert main(["approve", plan_id, "--step", "wp"]) == 0
    capsys.readouterr()
    # Act
    run = main(["run", plan_id])
    shown = main(["plan", "show", plan_id])
    captured = capsys.readouterr()
    # Assert
    assert run == 0 and shown == 0
    calls = env["fakes"].calls()
    gh_set = next(c for c in calls if c["argv"][:2] == ["secret", "set"])
    wp_add = next(c for c in calls if c["argv"][:3] == ["repo", "secret", "add"])
    assert gh_set["argv"] == ["secret", "set", "--repo", "acme/myapp", "DEPLOY_KEY"]
    assert gh_set["stdin"] == SECRET_VALUE
    assert wp_add["stdin"] == SECRET_VALUE
    assert "--repository" in wp_add["argv"]
    assert all(SECRET_VALUE not in " ".join(c["argv"]) for c in calls)
    assert SECRET_VALUE not in saved.out + saved.err + captured.out + captured.err
    assert SECRET_VALUE not in state_text(env)


def test_echoed_secret_is_masked_in_output_and_audit(env, capsys):
    # Arrange：假 gh 把值回顯出來
    env["fakes"].respond("gh", ["secret", "set"], f"set {SECRET_VALUE}\n")
    _, plan_id, _ = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    main(["approve", plan_id, "--step", "gh"])
    capsys.readouterr()
    # Act
    main(["run", plan_id, "--step", "gh"])
    captured = capsys.readouterr()
    # Assert
    assert SECRET_VALUE not in captured.out
    assert "‹masked›" in captured.out
    assert SECRET_VALUE not in state_text(env)


def test_secret_changed_after_approval_refused(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    main(["approve", plan_id, "--step", "gh"])
    (env["secrets"] / "services.env").write_text("DEPLOY_KEY=another-value\n")
    # Act
    run = main(["run", plan_id, "--step", "gh"])
    # Assert
    assert run != 0
    assert "內容" in capsys.readouterr().err
    assert env["fakes"].calls() == []


# ---------- 多行值與格式錯誤（SDP-232）----------

MULTILINE_FIRST = "untrusted comment: fake-key"
MULTILINE_SECOND = "RWQfake-second-line-7c1"

MULTILINE_STEP = """
role = "service-ops"

[[steps]]
id = "gh"
target = "github"
tier = "L2"
command = ["gh", "secret", "set", "MINISIGN_SECRET_KEY"]
stdin_secret = "MINISIGN_SECRET_KEY"
diff = "新增 secret MINISIGN_SECRET_KEY（只列名稱）"
verify = ["gh", "secret", "list"]
rollback = ["gh", "secret", "delete", "MINISIGN_SECRET_KEY"]
"""


def test_malformed_services_env_rejects_plan_save(env, capsys):
    # Arrange：沒加引號的值換行，第二行變成無法解析的續行
    (env["secrets"] / "services.env").write_text(f"DEPLOY_KEY={SECRET_VALUE}\nleftover-line-x\n")
    # Act
    code, plan_id, captured = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    # Assert
    assert code != 0 and plan_id is None
    assert "services.env" in captured.err and "第 2 行" in captured.err
    assert SECRET_VALUE not in captured.out + captured.err
    assert "leftover-line-x" not in captured.out + captured.err
    assert not list(env["state"].rglob("p-*"))


def test_services_env_broken_after_approval_refuses_run(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    assert main(["approve", plan_id, "--step", "gh"]) == 0
    (env["secrets"] / "services.env").write_text(f'DEPLOY_KEY="{SECRET_VALUE}\nno-closing-quote\n')
    capsys.readouterr()
    # Act
    run = main(["run", plan_id, "--step", "gh"])
    captured = capsys.readouterr()
    # Assert
    assert run != 0
    assert env["fakes"].calls() == []
    assert SECRET_VALUE not in captured.out + captured.err


def test_multiline_secret_sent_whole_and_each_line_masked(env, capsys):
    # Arrange：假 gh 只回顯金鑰的第二行
    (env["secrets"] / "services.env").write_text(
        f'DEPLOY_KEY={SECRET_VALUE}\nMINISIGN_SECRET_KEY="{MULTILINE_FIRST}\n{MULTILINE_SECOND}"\n'
    )
    env["fakes"].respond("gh", ["secret", "set"], f"stored {MULTILINE_SECOND}\n")
    code, plan_id, _ = save(env, MULTILINE_STEP, capsys)
    assert code == 0
    assert main(["approve", plan_id, "--step", "gh"]) == 0
    capsys.readouterr()
    # Act
    run = main(["run", plan_id, "--step", "gh"])
    captured = capsys.readouterr()
    # Assert
    assert run == 0
    gh_set = next(c for c in env["fakes"].calls() if c["argv"][:2] == ["secret", "set"])
    assert gh_set["stdin"] == f"{MULTILINE_FIRST}\n{MULTILINE_SECOND}"
    for line in (MULTILINE_FIRST, MULTILINE_SECOND):
        assert line not in captured.out + captured.err
        assert line not in state_text(env)
    assert "‹masked›" in captured.out


def test_failed_verify_rolls_back_service_step(env, capsys):
    # Arrange
    env["fakes"].respond("gh", ["secret", "list"], "", exit_code=1)
    _, plan_id, _ = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    main(["approve", plan_id, "--step", "gh"])
    main(["approve", plan_id, "--step", "wp"])
    # Act
    run = main(["run", plan_id])
    # Assert
    assert run != 0
    argvs = [c["argv"][:2] for c in env["fakes"].calls()]
    assert ["secret", "delete"] in argvs
    assert not any(c["argv"][:3] == ["repo", "secret", "add"] for c in env["fakes"].calls())


def test_cloudflare_record_added_then_deleted(env, monkeypatch, capsys):
    # Arrange
    api = FakeCloudflare("example.com", "cf-token-value").start()
    monkeypatch.setenv("LDOPS_CLOUDFLARE_API", api.url)
    text = """
    role = "service-ops"

    [[steps]]
    id = "add"
    target = "cloudflare"
    tier = "L2"
    command = ["cf", "dns", "create", "--type", "TXT", "--name", "ldops-test", "--content", "hello"]
    diff = "新增 TXT ldops-test.example.com"
    verify = ["cf", "dns", "list", "--name", "ldops-test", "--type", "TXT"]
    rollback = ["cf", "dns", "delete", "--name", "ldops-test", "--type", "TXT"]

    [[steps]]
    id = "del"
    target = "cloudflare"
    tier = "L2"
    command = ["cf", "dns", "delete", "--name", "ldops-test", "--type", "TXT"]
    diff = "刪除 TXT ldops-test.example.com"
    verify = ["cf", "dns", "list", "--name", "ldops-test", "--absent"]
    rollback = ["cf", "dns", "create", "--type", "TXT", "--name", "ldops-test", "--content", "hello"]
    """
    try:
        code, plan_id, _ = save(env, text, capsys)
        main(["approve", plan_id, "--step", "add"])
        main(["approve", plan_id, "--step", "del"])
        # Act
        run = main(["run", plan_id])
    finally:
        api.stop()
    # Assert
    assert code == 0 and run == 0
    methods = [r["method"] for r in api.requests if "dns_records" in r["path"]]
    assert "POST" in methods and "DELETE" in methods
    assert api.records == {}
    assert "cf-token-value" not in state_text(env)


def test_cloudflare_failed_verify_triggers_rollback(env, monkeypatch, capsys):
    # Arrange：verify 查的名稱與新增的不同，一定失敗
    api = FakeCloudflare("example.com", "cf-token-value").start()
    monkeypatch.setenv("LDOPS_CLOUDFLARE_API", api.url)
    text = """
    role = "service-ops"
    [[steps]]
    id = "add"
    target = "cloudflare"
    tier = "L2"
    command = ["cf", "dns", "create", "--type", "TXT", "--name", "ldops-test", "--content", "hello"]
    diff = "新增 TXT"
    verify = ["cf", "dns", "list", "--name", "wrong-name"]
    rollback = ["cf", "dns", "delete", "--name", "ldops-test", "--type", "TXT"]
    """
    try:
        _, plan_id, _ = save(env, text, capsys)
        main(["approve", plan_id, "--step", "add"])
        # Act
        run = main(["run", plan_id])
    finally:
        api.stop()
    # Assert
    assert run != 0
    assert api.records == {}


def test_audit_of_service_run_records_role(env, capsys):
    # Arrange
    _, plan_id, _ = save(env, SAME_SECRET_TWO_SERVICES, capsys)
    main(["approve", plan_id, "--step", "gh"])
    # Act
    main(["run", plan_id, "--step", "gh"])
    # Assert
    records = [json.loads(line) for line in (env["state"] / "audit.jsonl").read_text().splitlines()]
    runs = [r for r in records if r["subcommand"] == "run"]
    assert runs and all(r["role"] == "service-ops" for r in runs)


def test_dns_plan_shows_and_audits_full_ip(env, monkeypatch, capsys):
    # Arrange：核准 DNS 變更時要看得到完整 IP，IP 遮罩只用於指令輸出
    text = """
    role = "service-ops"

    [[steps]]
    id = "a"
    target = "cloudflare"
    tier = "L2"
    command = ["cf", "dns", "create", "--type", "A", "--name", "api", "--content", "203.0.113.5"]
    diff = "新增 A api.example.com → 203.0.113.5"
    verify = ["cf", "dns", "list", "--name", "api", "--type", "A"]
    rollback = ["cf", "dns", "delete", "--name", "api", "--type", "A"]
    """
    api = FakeCloudflare("example.com", "cf-token-value").start()
    monkeypatch.setenv("LDOPS_CLOUDFLARE_API", api.url)
    try:
        _, plan_id, _ = save(env, text, capsys)
        # Act
        show = main(["plan", "show", plan_id])
        shown = capsys.readouterr().out
        main(["approve", plan_id, "--step", "a"])
        main(["run", plan_id])
    finally:
        api.stop()
    # Assert
    audit = (env["state"] / "audit.jsonl").read_text(encoding="utf-8")
    step_argv = [json.loads(line)["argv"] for line in audit.splitlines() if json.loads(line).get("step_id") == "a"]
    assert show == 0
    assert "--content 203.0.113.5" in shown
    assert any("203.0.113.5" in argv for argv in step_argv)


# ---------- api 端點範圍（SDP-230） ----------

API_STEP = """
role = "service-ops"

[[steps]]
id = "s1"
target = "{target}"
tier = "L2"
command = {command}
diff = "x"
verify = {verify}
rollback = "none"
rollback_note = "x"
"""


@pytest.mark.parametrize(
    "target, command, verify",
    [
        ("github", '["gh", "api", "user"]', '["gh", "secret", "list"]'),
        ("github", '["gh", "api", "graphql", "-f", "query=x"]', '["gh", "secret", "list"]'),
        ("gitlab", '["glab", "api", "projects/:fullpath"]', '["glab", "variable", "list"]'),
    ],
)
def test_plan_with_api_outside_scope_rejected(env, write_config, capsys, target, command, verify):
    # Arrange
    config = SERVICE_OPS.replace(
        "[services.gitlab]\nenabled = false", '[services.gitlab]\nenabled = true\nrepo = "acme/myapp"'
    )
    write_config(config + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    text = API_STEP.format(target=target, command=command, verify=verify)
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code != 0
    assert plan_id is None
    assert "s1" in captured.err and "api" in captured.err


def test_plan_with_in_scope_api_write_saved_as_l2(env, capsys):
    # Arrange
    text = API_STEP.format(
        target="github",
        command='["gh", "api", "repos/acme/myapp/hooks", "-X", "POST"]',
        verify='["gh", "secret", "list"]',
    )
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code == 0
    assert plan_id is not None
    assert "L2" in captured.out


# ---------- jenkins ----------

JENKINS_SECTION = """
[services.jenkins]
enabled = true
url = "https://ci.example.com"
jobs = ["mygo-production"]
user_env = "JENKINS_USER"
token_env = "JENKINS_TOKEN"
"""


@pytest.fixture
def jenkins(env, monkeypatch, write_config):
    from fake_jenkins import FakeJenkins

    fake = FakeJenkins("ops-bot", "jenkins-token-value").start()
    monkeypatch.setenv("LDOPS_JENKINS_API", fake.url)
    monkeypatch.setenv("JENKINS_USER", "ops-bot")
    monkeypatch.setenv("JENKINS_TOKEN", "jenkins-token-value")
    secrets = env["secrets"]
    write_config(
        SERVICE_OPS + JENKINS_SECTION + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n', role="service-ops"
    )
    yield fake
    fake.stop()


def test_jenkins_log_read_is_masked_and_audited(env, jenkins, capsys):
    # Arrange
    jenkins.respond("GET", "/job/mygo-production/lastBuild/consoleText", "deploy ok\npassword=hunter2\n")
    # Act
    code = main(["read", "jenkins", "--", "jk", "build", "log", "mygo-production", "last"])
    out = capsys.readouterr().out
    # Assert
    assert code == 0
    assert "deploy ok" in out and "hunter2" not in out
    assert "jk build log mygo-production last" in state_text(env).replace('", "', " ")
    assert "jenkins-token-value" not in state_text(env)


def test_jenkins_trigger_refused_by_read(env, jenkins, capsys):
    # Arrange / Act
    code = main(["read", "jenkins", "--", "jk", "build", "trigger", "mygo-production"])
    # Assert
    assert code != 0
    assert jenkins.requests == []


def test_jenkins_trigger_runs_after_approval(env, jenkins, capsys):
    # Arrange
    jenkins.respond(
        "POST", "/job/mygo-production/buildWithParameters", status=201, headers={"Location": "https://ci/queue/7/"}
    )
    jenkins.respond("GET", "/job/mygo-production/lastBuild/api/json", {"number": 8, "building": True})
    text = """
    role = "service-ops"

    [[steps]]
    id = "deploy"
    target = "jenkins"
    tier = "L1"
    command = ["jk", "build", "trigger", "mygo-production", "--param", "IMAGE_TAG=1.3.0"]
    verify = ["jk", "build", "show", "mygo-production", "last"]
    """
    code, plan_id, _ = save(env, text, capsys)
    main(["approve", plan_id, "--tier", "L1"])
    # Act
    run = main(["run", plan_id])
    # Assert
    assert code == 0 and run == 0
    posts = [r for r in jenkins.requests if r["method"] == "POST"]
    assert [p["body"] for p in posts] == ["IMAGE_TAG=1.3.0"]
    assert "jenkins-token-value" not in state_text(env)


def test_jenkins_job_outside_list_rejected_by_plan_save(env, jenkins, capsys):
    # Arrange
    text = """
    role = "service-ops"

    [[steps]]
    id = "deploy"
    target = "jenkins"
    tier = "L1"
    command = ["jk", "build", "trigger", "other-job"]
    verify = ["jk", "job", "list"]
    """
    # Act
    code, plan_id, captured = save(env, text, capsys)
    # Assert
    assert code != 0 and plan_id is None
    assert "mygo-production" in captured.out + captured.err


# ---------- github：唯讀 repo ----------

READONLY_GITHUB = """
[services.github]
enabled = true
repo = "acme/myapp"
extra_repos = ["acme/myapp-releases"]
readonly_repos = ["acme/myapp-releases"]
"""

READONLY_SECRET_STEP = """
role = "service-ops"

[[steps]]
id = "ro"
target = "github"
tier = "L2"
command = ["gh", "secret", "set", "DEPLOY_KEY", "--repo", "acme/myapp-releases"]
stdin_secret = "DEPLOY_KEY"
diff = "新增 secret DEPLOY_KEY（只列名稱）"
verify = ["gh", "secret", "list"]
rollback = ["gh", "secret", "delete", "DEPLOY_KEY"]
"""


@pytest.fixture
def readonly_env(env, write_config):
    config = SERVICE_OPS.replace('[services.github]\nenabled = true\nrepo = "acme/myapp"\n', READONLY_GITHUB)
    write_config(config + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    return env


def test_read_on_readonly_repo_runs_l0_and_refuses_l1(readonly_env, capsys):
    # Arrange
    fakes = readonly_env["fakes"]
    # Act
    read_code = main(["read", "github", "--", "gh", "release", "list", "--repo", "acme/myapp-releases"])
    capsys.readouterr()
    trigger_code = main(["read", "github", "--", "gh", "workflow", "run", "deploy.yml", "-R", "acme/myapp-releases"])
    trigger_out = capsys.readouterr()
    # Assert
    assert read_code == 0
    assert [c["argv"] for c in fakes.calls()] == [["release", "list", "--repo", "acme/myapp-releases"]]
    assert trigger_code != 0
    assert "acme/myapp-releases" in trigger_out.err
    assert len(fakes.calls()) == 1


def test_plan_with_change_on_readonly_repo_rejected(readonly_env, capsys):
    # Arrange / Act
    code, plan_id, captured = save(readonly_env, READONLY_SECRET_STEP, capsys)
    # Assert
    assert code != 0
    assert plan_id is None
    assert "ro" in captured.err and "acme/myapp-releases" in captured.err


def test_secret_set_on_writable_extra_repo_saved_as_l2(env, write_config, capsys):
    # Arrange
    github = '[services.github]\nenabled = true\nrepo = "acme/myapp"\nextra_repos = ["acme/myapp-releases"]\n'
    config = SERVICE_OPS.replace('[services.github]\nenabled = true\nrepo = "acme/myapp"\n', github)
    write_config(config + f'\n[secrets]\nsource = "dir"\npath = "{env["secrets"]}"\n', role="service-ops")
    # Act
    code, plan_id, captured = save(env, READONLY_SECRET_STEP, capsys)
    # Assert
    assert code == 0
    assert plan_id is not None
    assert "L2" in captured.out
