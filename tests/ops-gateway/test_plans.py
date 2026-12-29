# tests/ops-gateway/test_plans.py
# 計畫：解析與收件檢查（重新分級取嚴、禁止步驟、L2 必要欄位、路徑與雜湊規則）、步驟雜湊與計畫存檔。
import hashlib
import textwrap

import pytest

from conftest import BASIC_HOST_OPS
from ldops_gateway.config import load_role_config
from ldops_gateway.plans import PlanError, PlanStore, PlanValidator, is_plan_id
from ldops_gateway.tiers import Tier

COMPOSE = "services:\n  api:\n    image: myapp:1.2.0\n"
SCRIPT = "#!/bin/sh\necho migrate\n"


@pytest.fixture
def setup(project, tmp_path, write_config):
    """啟用 host-ops、建立 repo 內的 compose 檔與腳本、repo 外的秘密目錄。"""
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "production.env").write_text("DB_PASSWORD=hunter2\nEXPORT_BUCKET=b\n")
    (project / "deploy").mkdir()
    (project / "deploy" / "docker-compose.prod.yml").write_text(COMPOSE)
    (project / "scripts").mkdir()
    (project / "scripts" / "migrate.sh").write_text(SCRIPT)
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{secrets}"\n')
    config = load_role_config(project, "host-ops")
    return {"config": config, "project": project, "secrets": secrets, "validator": PlanValidator(config, project)}


def plan(text):
    return textwrap.dedent(text)


L2_PUT = """
[[steps]]
id = "s2"
target = "production"
action = "put"
src = "deploy/docker-compose.prod.yml"
dest = "docker-compose.prod.yml"
diff = "新檔：api 服務"
verify = ["ls", "docker-compose.prod.yml"]
rollback = "restore"
why = "首次佈署"
"""


def build(setup, text, plan_id="p-20261203-120000-ab12"):
    return setup["validator"].build(plan_id, plan(text))


def problems(setup, text):
    with pytest.raises(PlanError) as exc:
        build(setup, text)
    return "\n".join(exc.value.problems)


# ---------- 分級 ----------


def test_declared_tier_is_raised_to_gateway_tier(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    tier = "L0"
    command = ["docker", "compose", "restart", "api"]
    """
    # Act
    result = build(setup, text)
    # Assert
    assert result.step("s1").tier is Tier.L1


def test_declared_tier_stricter_than_rule_is_kept(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    tier = "L2"
    command = ["docker", "compose", "pull"]
    diff = "拉新映像"
    verify = ["docker", "compose", "ps"]
    rollback = "none"
    rollback_note = "pull 不改變執行中的容器"
    """
    # Act
    result = build(setup, text)
    # Assert
    assert result.step("s1").tier is Tier.L2


def test_put_and_env_push_are_l2(setup):
    # Arrange
    text = (
        L2_PUT
        + """
    [[steps]]
    id = "s3"
    target = "production"
    action = "env-push"
    diff = "新增 EXPORT_BUCKET"
    verify = ["docker", "compose", "ps"]
    rollback = "restore"
    """
    )
    # Act
    result = build(setup, text)
    # Assert
    assert result.step("s2").tier is Tier.L2
    assert result.step("s3").tier is Tier.L2


def test_script_step_is_at_least_l2(setup):
    # Arrange
    digest = hashlib.sha256(SCRIPT.encode()).hexdigest()
    text = f"""
    [[steps]]
    id = "s1"
    target = "production"
    tier = "L1"
    script = "scripts/migrate.sh"
    script_sha256 = "{digest}"
    diff = "執行遷移"
    verify = ["docker", "compose", "ps"]
    rollback = "none"
    rollback_note = "遷移不可逆，已備份資料庫"
    """
    # Act
    result = build(setup, text)
    # Assert
    assert result.step("s1").tier is Tier.L2


# ---------- 拒收 ----------


def test_forbidden_step_rejects_whole_plan(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "down", "-v"]
    """
    # Act
    message = problems(setup, text)
    # Assert
    assert "s1" in message
    assert "禁止" in message


def test_disabled_host_rejected(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "staging"
    command = ["docker", "compose", "ps"]
    """
    # Act
    message = problems(setup, text)
    # Assert
    assert "staging" in message


@pytest.mark.parametrize("missing", ["diff", "verify", "rollback"])
def test_l2_step_missing_required_field_rejected(setup, missing):
    # Arrange
    text = "\n".join(line for line in L2_PUT.splitlines() if not line.startswith(f"{missing} ="))
    # Act
    message = problems(setup, text)
    # Assert
    assert "s2" in message
    assert missing in message


def test_rollback_none_requires_note(setup):
    # Arrange
    text = L2_PUT.replace('rollback = "restore"', 'rollback = "none"')
    # Act
    message = problems(setup, text)
    # Assert
    assert "rollback_note" in message


def test_verify_must_be_l0(setup):
    # Arrange
    text = L2_PUT.replace('verify = ["ls", "docker-compose.prod.yml"]', 'verify = ["docker", "compose", "restart"]')
    # Act
    message = problems(setup, text)
    # Assert
    assert "verify" in message
    assert "L0" in message


def test_forbidden_rollback_rejected(setup):
    # Arrange
    text = L2_PUT.replace('rollback = "restore"', 'rollback = ["docker", "compose", "down", "-v"]')
    # Act
    message = problems(setup, text)
    # Assert
    assert "rollback" in message
    assert "禁止" in message


def test_restore_rollback_only_for_file_steps(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "up", "-d"]
    rollback = "restore"
    """
    # Act
    message = problems(setup, text)
    # Assert
    assert "restore" in message


@pytest.mark.parametrize(
    "src,dest",
    [
        ("../outside.yml", "docker-compose.prod.yml"),
        ("deploy/docker-compose.prod.yml", "/etc/ssh/sshd_config"),
        ("deploy/docker-compose.prod.yml", "../other/compose.yml"),
        ("deploy/docker-compose.prod.yml", ".env"),
        ("deploy/docker-compose.prod.yml", ".env.ldops-bak-p-20261229-120000-ab12"),
        ("deploy/missing.yml", "docker-compose.prod.yml"),
    ],
)
def test_put_paths_must_stay_inside_project_and_app_dir(setup, src, dest):
    # Arrange
    text = L2_PUT.replace('src = "deploy/docker-compose.prod.yml"', f'src = "{src}"').replace(
        'dest = "docker-compose.prod.yml"', f'dest = "{dest}"'
    )
    # Act
    message = problems(setup, text)
    # Assert
    assert "s2" in message


def test_secrets_inside_repository_rejected(setup, write_config):
    # Arrange
    inside = setup["project"] / "secrets"
    inside.mkdir()
    (inside / "production.env").write_text("A=1\n")
    write_config(BASIC_HOST_OPS + f'\n[secrets]\nsource = "dir"\npath = "{inside}"\n')
    validator = PlanValidator(load_role_config(setup["project"], "host-ops"), setup["project"])
    text = """
    [[steps]]
    id = "s3"
    target = "production"
    action = "env-push"
    diff = "x"
    verify = ["docker", "compose", "ps"]
    rollback = "restore"
    """
    # Act
    with pytest.raises(PlanError) as exc:
        validator.build("p-1", plan(text))
    # Assert
    assert "repo 外" in "\n".join(exc.value.problems)


def test_script_hash_mismatch_rejected(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    script = "scripts/migrate.sh"
    script_sha256 = "0000000000000000000000000000000000000000000000000000000000000000"
    diff = "x"
    verify = ["docker", "compose", "ps"]
    rollback = "none"
    rollback_note = "不可逆"
    """
    # Act
    message = problems(setup, text)
    # Assert
    assert "雜湊" in message


def test_all_problems_are_reported_together(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["mkfs.ext4", "/dev/sda1"]

    [[steps]]
    id = "s2"
    target = "staging"
    command = ["uptime"]
    """
    # Act
    message = problems(setup, text)
    # Assert
    assert "s1" in message
    assert "s2" in message


@pytest.mark.parametrize(
    "text",
    [
        "not toml = = =",
        "",
        '[[steps]]\nid = "s1"\ntarget = "production"\n',
        '[[steps]]\nid = "s1"\ntarget = "production"\ncommand = ["uptime"]\n[[steps]]\nid = "s1"\ntarget = "production"\ncommand = ["df"]\n',
        '[[steps]]\nid = "s1"\ntarget = "production"\naction = "teleport"\n',
    ],
)
def test_malformed_plans_rejected(setup, text):
    # Act / Assert
    with pytest.raises(PlanError):
        setup["validator"].build("p-1", text)


# ---------- 雜湊 ----------


def test_same_content_same_digest(setup):
    # Arrange
    first = build(setup, L2_PUT)
    second = build(setup, L2_PUT)
    # Act / Assert
    assert setup["validator"].digest(first, first.step("s2")) == setup["validator"].digest(second, second.step("s2"))


def test_changed_step_field_changes_digest(setup):
    # Arrange
    before = build(setup, L2_PUT)
    after = build(setup, L2_PUT.replace('why = "首次佈署"', 'why = "改過"'))
    # Act / Assert
    assert setup["validator"].digest(before, before.step("s2")) != setup["validator"].digest(after, after.step("s2"))


def test_changed_source_file_changes_digest(setup):
    # Arrange
    validator = setup["validator"]
    before = build(setup, L2_PUT)
    digest_before = validator.digest(before, before.step("s2"))
    (setup["project"] / "deploy" / "docker-compose.prod.yml").write_text(COMPOSE + "  worker: {}\n")
    # Act
    after = build(setup, L2_PUT)
    # Assert
    assert validator.digest(after, after.step("s2")) != digest_before


def test_changed_secret_value_changes_digest(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s3"
    target = "production"
    action = "env-push"
    diff = "x"
    verify = ["docker", "compose", "ps"]
    rollback = "restore"
    """
    validator = setup["validator"]
    before = build(setup, text)
    digest_before = validator.digest(before, before.step("s3"))
    (setup["secrets"] / "production.env").write_text("DB_PASSWORD=changed\nEXPORT_BUCKET=b\n")
    # Act
    after = build(setup, text)
    # Assert
    assert validator.digest(after, after.step("s3")) != digest_before


# ---------- 存檔 ----------


def test_store_saves_and_loads_plan_text(tmp_path):
    # Arrange
    store = PlanStore(tmp_path / "state")
    # Act
    plan_id = store.save(L2_PUT)
    # Assert
    assert is_plan_id(plan_id)
    assert store.load_text(plan_id) == L2_PUT
    assert (tmp_path / "state" / "plans" / f"{plan_id}.toml").stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("bad", ["../x", "p-", "P-1", "p-1/../../x", "r-1"])
def test_invalid_plan_ids(bad):
    # Act / Assert
    assert not is_plan_id(bad)


def test_loading_unknown_plan_fails(tmp_path):
    # Arrange
    store = PlanStore(tmp_path / "state")
    # Act / Assert
    with pytest.raises(PlanError):
        store.load_text("p-20261203-000000-0000")


# ---------- rollback 動作清單 ----------


def test_rollback_sequence_of_restore_and_argv_accepted(setup):
    # Arrange
    text = L2_PUT.replace('rollback = "restore"', 'rollback = ["restore", ["docker", "compose", "up", "-d"]]')
    # Act
    result = build(setup, text)
    # Assert
    assert result.step("s2").rollback_actions == ["restore", ["docker", "compose", "up", "-d"]]


@pytest.mark.parametrize(
    "rollback,expected",
    [
        ('["restore", ["docker", "compose", "down", "-v"]]', "禁止"),
        ('["restore", "reboot"]', "rollback"),
        ('[["docker", "compose", "up", "-d"], []]', "rollback"),
    ],
)
def test_invalid_rollback_sequences_rejected(setup, rollback, expected):
    # Arrange
    text = L2_PUT.replace('rollback = "restore"', f"rollback = {rollback}")
    # Act
    message = problems(setup, text)
    # Assert
    assert expected in message


def test_restore_in_sequence_only_for_file_steps(setup):
    # Arrange
    text = """
    [[steps]]
    id = "s1"
    target = "production"
    command = ["docker", "compose", "up", "-d"]
    rollback = ["restore", ["docker", "compose", "up", "-d"]]
    """
    # Act
    message = problems(setup, text)
    # Assert
    assert "restore" in message


# ---------- compose_env 與雜湊 ----------

REBUILD = """
[[steps]]
id = "s1"
target = "production"
command = ["docker", "compose", "up", "-d", "api"]
"""
DENY_LINE = 'deny_paths = ["/srv/myapp/.env", "/etc/shadow", "~/.ssh"]\n'


def validator_for(project, write_config, extra=""):
    write_config(BASIC_HOST_OPS.replace(DENY_LINE, DENY_LINE + extra + "\n"))
    return PlanValidator(load_role_config(project, "host-ops"), project)


def rebuild_digest(validator):
    built = validator.build("p-20261205-120000-ab12", plan(REBUILD))
    return validator.digest(built, built.step("s1"))


def test_digest_without_compose_env_matches_previous_version(project, write_config):
    # Arrange：雜湊值以加入 compose_env 之前的版本計算，確保既有核准不因升級失效
    validator = validator_for(project, write_config)
    # Act
    digest = rebuild_digest(validator)
    # Assert
    assert digest == "b94a0f5339961233cf1dfa29c93460680168a5b22759f0828f6e07c586a3dad8"


def test_changed_compose_env_changes_digest(project, write_config):
    # Arrange
    before = rebuild_digest(validator_for(project, write_config, 'compose_env = { APP_IMAGE = "image.txt" }'))
    # Act
    after = rebuild_digest(validator_for(project, write_config, 'compose_env = { APP_IMAGE = "deploy/image.txt" }'))
    # Assert
    assert before != after
