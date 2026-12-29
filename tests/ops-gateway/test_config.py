# tests/ops-gateway/test_config.py
# 設定檔載入與驗證：啟用判定、逐台開關、fail closed、設定檔不放秘密。
import re
import tomllib
from pathlib import Path

import pytest

from conftest import BASIC_HOST_OPS
from ldops_gateway.config import ConfigError, ConfigNotFound, load_role_config
from ldops_gateway.tiers import Tier, TierClassifier


def test_missing_config_raises_not_found(project):
    # Arrange：沒有 ops/host-ops.toml
    # Act / Assert
    with pytest.raises(ConfigNotFound):
        load_role_config(project, "host-ops")


def test_disabled_config_loads_as_disabled(project, write_config):
    # Arrange
    write_config('enabled = false\nproject = "myapp"\n')
    # Act
    config = load_role_config(project, "host-ops")
    # Assert
    assert config.enabled is False


def test_enabled_config_separates_enabled_and_disabled_hosts(project, write_config):
    # Arrange
    write_config(BASIC_HOST_OPS)
    # Act
    config = load_role_config(project, "host-ops")
    # Assert
    assert config.enabled is True
    assert config.project == "myapp"
    assert [h.name for h in config.enabled_hosts()] == ["production"]
    assert config.get_host("staging").enabled is False


def test_production_host_fields_are_loaded(project, write_config):
    # Arrange
    write_config(BASIC_HOST_OPS)
    # Act
    host = load_role_config(project, "host-ops").get_host("production")
    # Assert
    assert host.ssh == "prod-app"
    assert host.app_dir == "/srv/myapp"
    assert host.hetzner.server == "myapp-prod"
    assert host.hetzner.snapshot_before_l2 is False


def test_invalid_toml_raises_config_error(project, write_config):
    # Arrange
    write_config("enabled = true\nproject = \n")
    # Act / Assert
    with pytest.raises(ConfigError, match="TOML"):
        load_role_config(project, "host-ops")


@pytest.mark.parametrize("missing", ["ssh", "app_dir"])
def test_enabled_host_missing_required_field_fails_closed(project, write_config, missing):
    # Arrange
    lines = [
        "enabled = true",
        'project = "myapp"',
        "[hosts.production]",
        "enabled = true",
        'ssh = "prod-app"',
        'app_dir = "/srv/myapp"',
    ]
    write_config("\n".join(line for line in lines if not line.startswith(missing)))
    # Act / Assert
    with pytest.raises(ConfigError, match=missing):
        load_role_config(project, "host-ops")


def test_disabled_host_is_not_validated(project, write_config):
    # Arrange：停用的主機缺欄位不影響整份設定
    write_config('enabled = true\nproject = "myapp"\n[hosts.staging]\nenabled = false\n')
    # Act
    config = load_role_config(project, "host-ops")
    # Assert
    assert config.enabled_hosts() == []


@pytest.mark.parametrize(
    "ssh",
    [
        "root@203.0.113.5",
        "203.0.113.5",
        "2001:db8::1",
        "/home/me/.ssh/key",
        "-oProxyCommand=x",
    ],
)
def test_ssh_must_be_an_alias(project, write_config, ssh):
    # Arrange
    write_config(
        f'enabled = true\nproject = "myapp"\n[hosts.production]\nenabled = true\nssh = "{ssh}"\napp_dir = "/srv/myapp"\n'
    )
    # Act / Assert
    with pytest.raises(ConfigError, match="ssh"):
        load_role_config(project, "host-ops")


@pytest.mark.parametrize("name", ["My App", "../escape", "", "a/b"])
def test_project_name_restricted(project, write_config, name):
    # Arrange
    write_config(f'enabled = true\nproject = "{name}"\n')
    # Act / Assert
    with pytest.raises(ConfigError, match="project"):
        load_role_config(project, "host-ops")


def test_relative_app_dir_rejected(project, write_config):
    # Arrange
    write_config('enabled = true\nproject = "myapp"\n[hosts.p]\nenabled = true\nssh = "p"\napp_dir = "srv/myapp"\n')
    # Act / Assert
    with pytest.raises(ConfigError, match="app_dir"):
        load_role_config(project, "host-ops")


def test_unknown_role_rejected(project):
    # Arrange / Act / Assert
    with pytest.raises(ConfigError, match="角色"):
        load_role_config(project, "developer")


def test_service_ops_lists_enabled_services(project, write_config):
    # Arrange
    write_config(
        'enabled = true\nproject = "myapp"\n[services.github]\nenabled = true\nrepo = "acme/myapp"\n'
        "[services.gitlab]\nenabled = false\n",
        role="service-ops",
    )
    # Act
    config = load_role_config(project, "service-ops")
    # Assert
    assert config.target_states() == {"github": True, "gitlab": False}


SERVICES = """
enabled = true
project = "myapp"

[services.github]
enabled = true
repo = "acme/myapp"

[services.gitlab]
enabled = true
repo = "acme/group/myapp"
token_env = "GITLAB_TOKEN"

[services.cloudflare]
enabled = true
zone = "example.com"
token_env = "CLOUDFLARE_API_TOKEN"

[services.woodpecker]
enabled = true
repo = "acme/myapp"
"""


def test_four_services_parsed_with_scope(project, write_config):
    # Arrange
    write_config(SERVICES, role="service-ops")
    # Act
    config = load_role_config(project, "service-ops")
    # Assert
    assert config.get_service("github").repo == "acme/myapp"
    assert config.get_service("gitlab").token_env == "GITLAB_TOKEN"
    assert config.get_service("cloudflare").zone == "example.com"
    assert [s.name for s in config.enabled_services()] == ["github", "gitlab", "cloudflare", "woodpecker"]


@pytest.mark.parametrize(
    "body, field",
    [
        ("[services.github]\nenabled = true\n", "services.github.repo"),
        ('[services.github]\nenabled = true\nrepo = "not a repo"\n', "services.github.repo"),
        ('[services.cloudflare]\nenabled = true\ntoken_env = "CF"\n', "services.cloudflare.zone"),
        ('[services.cloudflare]\nenabled = true\nzone = "example.com"\n', "services.cloudflare.token_env"),
        (
            '[services.cloudflare]\nenabled = true\nzone = "example.com"\ntoken_env = "abc123-not-a-name"\n',
            "services.cloudflare.token_env",
        ),
        ("[services.jira]\nenabled = true\n", "services.jira"),
    ],
)
def test_invalid_service_config_rejected(project, write_config, body, field):
    # Arrange
    write_config('enabled = true\nproject = "myapp"\n' + body, role="service-ops")
    # Act / Assert
    with pytest.raises(ConfigError, match=re.escape(field)):
        load_role_config(project, "service-ops")


def test_disabled_service_skips_validation(project, write_config):
    # Arrange
    write_config('enabled = true\nproject = "myapp"\n[services.github]\nenabled = false\n', role="service-ops")
    # Act
    config = load_role_config(project, "service-ops")
    # Assert
    assert config.enabled_services() == []


def test_host_named_like_a_service_rejected(project, write_config):
    # Arrange
    write_config('enabled = true\nproject = "myapp"\n[hosts.github]\nenabled = true\nssh = "gh"\napp_dir = "/srv"\n')
    # Act / Assert
    with pytest.raises(ConfigError, match="hosts.github"):
        load_role_config(project, "host-ops")


# ---------- kit 的範例設定檔 ----------

EXAMPLE = Path(__file__).resolve().parents[2] / "agent-team-ops" / "ops" / "host-ops.example.toml"


def test_example_config_loads_once_enabled(project):
    # Arrange：照文件把範例複製成正式檔並設 enabled = true
    text = EXAMPLE.read_text(encoding="utf-8").replace("enabled = false                    #", "enabled = true #", 1)
    (project / "ops" / "host-ops.toml").write_text(text, encoding="utf-8")
    # Act
    config = load_role_config(project, "host-ops")
    host = config.get_host("production")
    # Assert
    assert config.enabled is True
    assert host.hetzner.snapshot_before_l2 is False
    assert host.env_file in host.deny_paths
    assert "~/.ssh" in host.deny_paths


def test_example_denies_git_directory_of_app_dir(project):
    # Arrange
    text = EXAMPLE.read_text(encoding="utf-8").replace("enabled = false                    #", "enabled = true #", 1)
    (project / "ops" / "host-ops.toml").write_text(text, encoding="utf-8")
    host = load_role_config(project, "host-ops").get_host("production")
    # Act
    git_config = TierClassifier(host).classify(["cat", "/srv/myapp/.git/config"])
    compose = TierClassifier(host).classify(["cat", "/srv/myapp/docker-compose.prod.yml"])
    # Assert
    assert git_config.tier is Tier.L2
    assert compose.tier is Tier.L0


def test_example_optional_fields_load_when_uncommented(project):
    # Arrange：範例中註解掉的選填欄位，取消註解後要能被載入
    text = EXAMPLE.read_text(encoding="utf-8").replace("enabled = false                    #", "enabled = true #", 1)
    for name in ("compose_env", "containers", "extra_mask_names"):
        text = text.replace(f"# {name} =", f"{name} =")
    (project / "ops" / "host-ops.toml").write_text(text, encoding="utf-8")
    # Act
    config = load_role_config(project, "host-ops")
    host = config.get_host("production")
    # Assert
    assert dict(host.compose_env) == {"APP_IMAGE": "image.txt"}
    assert host.containers == ("myapp-api", "myapp-worker")
    assert config.extra_mask_names == ("PAYMENT_HASH_IV",)


def test_example_config_is_disabled_by_default(project):
    # Arrange
    (project / "ops" / "host-ops.toml").write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    # Act
    config = load_role_config(project, "host-ops")
    # Assert
    assert config.enabled is False


def test_example_config_holds_no_secrets():
    # Arrange
    text = EXAMPLE.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    # Act
    ips = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)
    # Assert：只允許健康檢查用的本機回環位址
    assert set(ips) <= {"127.0.0.1"}
    assert "@" not in text
    assert not re.search(r"(ghp_|github_pat_|glpat-|sk_live_|BEGIN .*PRIVATE KEY)", text)
    assert data["secrets"]["source"] == "dir"
    assert not data["secrets"]["path"].startswith(("/srv", "./", "deploy"))


SERVICE_EXAMPLE = EXAMPLE.with_name("service-ops.example.toml")


def test_service_example_disabled_and_parses(project):
    # Arrange
    (project / "ops" / "service-ops.toml").write_text(SERVICE_EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    # Act
    config = load_role_config(project, "service-ops")
    # Assert
    assert config.enabled is False
    assert {s.name for s in config.services} == {"github", "gitlab", "cloudflare", "woodpecker", "jenkins", "r2"}
    assert not config.get_service("jenkins").enabled and not config.get_service("r2").enabled
    assert config.secrets.source == "dir"


def test_service_example_loads_once_everything_is_enabled(project):
    # Arrange：照文件啟用角色與六個服務
    text = SERVICE_EXAMPLE.read_text(encoding="utf-8").replace("enabled = false", "enabled = true")
    (project / "ops" / "service-ops.toml").write_text(text, encoding="utf-8")
    # Act
    config = load_role_config(project, "service-ops")
    # Assert
    assert [s.name for s in config.enabled_services()] == [
        "github",
        "gitlab",
        "cloudflare",
        "woodpecker",
        "jenkins",
        "r2",
    ]
    assert config.get_service("jenkins").jobs == ("myapp-ci", "deploy/myapp-production")
    assert config.get_service("cloudflare").token_env == "CLOUDFLARE_API_TOKEN"


def test_service_example_holds_no_secrets():
    # Arrange
    text = SERVICE_EXAMPLE.read_text(encoding="utf-8")
    # Act
    ips = re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)
    # Assert
    assert ips == []
    assert "@" not in text
    assert not re.search(r"(ghp_|github_pat_|glpat-|sk_live_|BEGIN .*PRIVATE KEY)", text)


# ---------- compose_env／containers／extra_mask_names ----------

DENY_LINE = 'deny_paths = ["/srv/myapp/.env", "/etc/shadow", "~/.ssh"]\n'


def with_production(extra: str) -> str:
    """在 production 主機的表格內（hetzner 子表之前）加入設定行。"""
    return BASIC_HOST_OPS.replace(DENY_LINE, DENY_LINE + extra + "\n")


def test_compose_env_loads_names_and_files(project, write_config):
    # Arrange
    write_config(with_production('compose_env = { LITTLEDUCK_API_IMAGE = "image.txt", APP_TAG = "deploy/tag.txt" }'))
    # Act
    host = load_role_config(project, "host-ops").get_host("production")
    # Assert
    assert dict(host.compose_env) == {"LITTLEDUCK_API_IMAGE": "image.txt", "APP_TAG": "deploy/tag.txt"}


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ('{ DB_PASSWORD = "pw.txt" }', "compose_env.DB_PASSWORD"),
        ('{ API_KEY_FILE = "k.txt" }', "compose_env.API_KEY_FILE"),
        ('{ GH_TOKEN = "t.txt" }', "compose_env.GH_TOKEN"),
        ('{ lower_case = "image.txt" }', "compose_env.lower_case"),
        ('{ APP_IMAGE = "../other/image.txt" }', "compose_env.APP_IMAGE"),
        ('{ APP_IMAGE = "~/image.txt" }', "compose_env.APP_IMAGE"),
        ('{ APP_IMAGE = "/etc/image.txt" }', "compose_env.APP_IMAGE"),
        ('{ APP_IMAGE = "." }', "compose_env.APP_IMAGE"),
        ('{ APP_IMAGE = ".env" }', "compose_env.APP_IMAGE"),
        ("{ APP_IMAGE = 3 }", "compose_env.APP_IMAGE"),
        ('"image.txt"', "compose_env"),
    ],
)
def test_invalid_compose_env_rejected(project, write_config, entry, message):
    # Arrange
    write_config(with_production(f"compose_env = {entry}"))
    # Act / Assert
    with pytest.raises(ConfigError, match=re.escape(f"hosts.production.{message}")):
        load_role_config(project, "host-ops")


def test_compose_env_absolute_path_inside_app_dir_accepted(project, write_config):
    # Arrange
    write_config(with_production('compose_env = { APP_IMAGE = "/srv/myapp/image.txt" }'))
    # Act
    host = load_role_config(project, "host-ops").get_host("production")
    # Assert
    assert dict(host.compose_env) == {"APP_IMAGE": "/srv/myapp/image.txt"}


def test_containers_list_loads(project, write_config):
    # Arrange
    write_config(with_production('containers = ["littleduck-api-staging", "app_worker.1"]'))
    # Act
    host = load_role_config(project, "host-ops").get_host("production")
    # Assert
    assert host.containers == ("littleduck-api-staging", "app_worker.1")


@pytest.mark.parametrize("value", ['["has space"]', '["-f"]', "[3]", '"api"', '[""]'])
def test_invalid_containers_rejected(project, write_config, value):
    # Arrange
    write_config(with_production(f"containers = {value}"))
    # Act / Assert
    with pytest.raises(ConfigError, match=re.escape("hosts.production.containers")):
        load_role_config(project, "host-ops")


@pytest.mark.parametrize(("role", "body"), [("host-ops", BASIC_HOST_OPS), ("service-ops", SERVICES)])
def test_extra_mask_names_load_for_both_roles(project, write_config, role, body):
    # Arrange
    write_config(body + '\n[policy]\nextra_mask_names = ["ECPAY_HASH_IV", "ECPAY_MERCHANT_ID"]\n', role=role)
    # Act
    config = load_role_config(project, role)
    # Assert
    assert config.extra_mask_names == ("ECPAY_HASH_IV", "ECPAY_MERCHANT_ID")


@pytest.mark.parametrize("value", ['["a b"]', '"ECPAY_HASH_IV"', "[1]", '["1ABC"]', '[""]'])
def test_invalid_extra_mask_names_rejected(project, write_config, value):
    # Arrange
    write_config(BASIC_HOST_OPS + f"\n[policy]\nextra_mask_names = {value}\n")
    # Act / Assert
    with pytest.raises(ConfigError, match=re.escape("policy.extra_mask_names")):
        load_role_config(project, "host-ops")


# ---------- 新服務：jenkins、r2 與 github 的 extra_repos／packages ----------

NEW_SERVICES = """
enabled = true
project = "myapp"

[services.github]
enabled = true
repo = "acme/code_city"
extra_repos = ["acme/code_city-releases"]
packages = ["acme/myapp", "acme/myapp/worker"]

[services.jenkins]
enabled = true
url = "https://ci.example.com/jenkins/"
jobs = ["mygo-ci", "deploy/mygo-production"]
user_env = "JENKINS_USER"
token_env = "JENKINS_TOKEN"

[services.r2]
enabled = true
bucket = "site-backup"
account_id = "0123456789abcdef0123456789abcdef"
access_key_env = "R2_ACCESS_KEY_ID"
secret_key_env = "R2_SECRET_ACCESS_KEY"
"""


def test_new_services_load_with_scope_and_credentials(project, write_config):
    # Arrange
    write_config(NEW_SERVICES, role="service-ops")
    # Act
    config = load_role_config(project, "service-ops")
    github, jenkins, r2 = (config.get_service(n) for n in ("github", "jenkins", "r2"))
    # Assert
    assert github.repos == ("acme/code_city", "acme/code_city-releases")
    assert github.packages == ("acme/myapp", "acme/myapp/worker")
    assert (jenkins.scope, jenkins.jobs) == ("https://ci.example.com/jenkins", ("mygo-ci", "deploy/mygo-production"))
    assert jenkins.credential_envs == ("JENKINS_TOKEN", "JENKINS_USER")
    assert (r2.scope, r2.account_id) == ("site-backup", "0123456789abcdef0123456789abcdef")
    assert r2.credential_envs == ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")


JENKINS_OK = (
    'url = "https://ci.example.com"\njobs = ["mygo-ci"]\nuser_env = "JENKINS_USER"\ntoken_env = "JENKINS_TOKEN"\n'
)
R2_OK = (
    'bucket = "site-backup"\naccount_id = "0123456789abcdef0123456789abcdef"\n'
    'access_key_env = "R2_ACCESS_KEY_ID"\nsecret_key_env = "R2_SECRET_ACCESS_KEY"\n'
)


def _drop(body: str, field: str) -> str:
    return "".join(line + "\n" for line in body.splitlines() if not line.startswith(field + " "))


@pytest.mark.parametrize(
    "body, field",
    [
        ("[services.jenkins]\nenabled = true\n" + _drop(JENKINS_OK, "token_env"), "services.jenkins.token_env"),
        ("[services.jenkins]\nenabled = true\n" + _drop(JENKINS_OK, "user_env"), "services.jenkins.user_env"),
        ("[services.jenkins]\nenabled = true\n" + _drop(JENKINS_OK, "jobs"), "services.jenkins.jobs"),
        (
            "[services.jenkins]\nenabled = true\n" + JENKINS_OK.replace("https://", "http://"),
            "services.jenkins.url",
        ),
        (
            "[services.jenkins]\nenabled = true\n" + JENKINS_OK.replace('["mygo-ci"]', '["../admin"]'),
            "services.jenkins.jobs",
        ),
        ("[services.r2]\nenabled = true\n" + _drop(R2_OK, "account_id"), "services.r2.account_id"),
        ("[services.r2]\nenabled = true\n" + _drop(R2_OK, "secret_key_env"), "services.r2.secret_key_env"),
        (
            "[services.r2]\nenabled = true\n" + R2_OK.replace('"R2_SECRET_ACCESS_KEY"', '"abc123-secret-value"'),
            "services.r2.secret_key_env",
        ),
        ("[services.r2]\nenabled = true\n" + R2_OK.replace('"site-backup"', '"Bad_Bucket"'), "services.r2.bucket"),
        (
            '[services.github]\nenabled = true\nrepo = "acme/myapp"\nextra_repos = ["not a repo"]\n',
            "services.github.extra_repos",
        ),
        (
            '[services.github]\nenabled = true\nrepo = "acme/myapp"\npackages = ["myapp"]\n',
            "services.github.packages",
        ),
    ],
)
def test_invalid_new_service_fields_rejected(project, write_config, body, field):
    # Arrange
    write_config('enabled = true\nproject = "myapp"\n' + body, role="service-ops")
    # Act / Assert
    with pytest.raises(ConfigError, match=re.escape(field)):
        load_role_config(project, "service-ops")


@pytest.mark.parametrize("name", ["jenkins", "r2"])
def test_host_cannot_take_a_new_service_name(project, write_config, name):
    # Arrange
    write_config(f'enabled = true\nproject = "myapp"\n[hosts.{name}]\nenabled = true\nssh = "x"\napp_dir = "/srv/x"\n')
    # Act / Assert
    with pytest.raises(ConfigError, match="主機不能與外部服務同名"):
        load_role_config(project, "host-ops")


def test_github_without_extras_keeps_single_repo(project, write_config):
    # Arrange
    write_config(SERVICES, role="service-ops")
    # Act
    github = load_role_config(project, "service-ops").get_service("github")
    # Assert
    assert (github.repos, github.packages) == (("acme/myapp",), ())


# ---------- github：readonly_repos ----------

READONLY_BASE = 'enabled = true\nproject = "myapp"\n[services.github]\nenabled = true\nrepo = "acme/code_city"\nextra_repos = ["acme/code_city-releases"]\n'


@pytest.mark.parametrize("value", ['["acme/code_city-releases"]', '["Acme/Code_City-Releases"]', '["acme/code_city"]'])
def test_readonly_repos_listed_in_repos_load(project, write_config, value):
    # Arrange
    write_config(READONLY_BASE + f"readonly_repos = {value}\n", role="service-ops")
    # Act
    github = load_role_config(project, "service-ops").get_service("github")
    # Assert
    assert len(github.readonly_repos) == 1


@pytest.mark.parametrize("value", ['["acme/other"]', '["not a repo"]', '"acme/code_city-releases"'])
def test_invalid_readonly_repos_rejected(project, write_config, value):
    # Arrange
    write_config(READONLY_BASE + f"readonly_repos = {value}\n", role="service-ops")
    # Act / Assert
    with pytest.raises(ConfigError, match=re.escape("services.github.readonly_repos")):
        load_role_config(project, "service-ops")
