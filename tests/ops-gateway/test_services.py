# tests/ops-gateway/test_services.py
# 外部服務目標：四個服務的分級、指令歸屬、範圍參數由網關補上（自帶即拒絕）、秘密值選項與 stdin 秘密的適用範圍、extra_l2 只能調嚴。
import pytest

from ldops_gateway.config import ServiceConfig
from ldops_gateway.services import service_target
from ldops_gateway.tiers import Tier

GITHUB = ServiceConfig(name="github", enabled=True, repo="acme/myapp")
GITLAB = ServiceConfig(name="gitlab", enabled=True, repo="acme/group/myapp")
WOODPECKER = ServiceConfig(name="woodpecker", enabled=True, repo="acme/myapp")
CLOUDFLARE = ServiceConfig(name="cloudflare", enabled=True, zone="example.com", token_env="CF_TOKEN")


def target(config, extra_l2=()):
    return service_target(config, extra_l2)


# ---------- 分級 ----------


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "secret", "list"]),
        (GITHUB, ["gh", "run", "list", "--limit", "5"]),
        (GITLAB, ["glab", "variable", "list"]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "ls"]),
        (WOODPECKER, ["woodpecker-cli", "pipeline", "show", "12"]),
        (CLOUDFLARE, ["cf", "dns", "list"]),
    ],
)
def test_service_read_only_commands_are_l0(config, argv):
    # Arrange / Act
    result = target(config).classify(argv)
    # Assert
    assert result.tier is Tier.L0


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "workflow", "run", "deploy.yml"]),
        (GITLAB, ["glab", "ci", "retry", "123"]),
        (WOODPECKER, ["woodpecker-cli", "pipeline", "start", "12"]),
    ],
)
def test_service_operations_are_l1(config, argv):
    # Arrange / Act / Assert
    assert target(config).classify(argv).tier is Tier.L1


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "secret", "set", "DEPLOY_KEY"]),
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY"]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "add", "--name", "DEPLOY_KEY"]),
        (CLOUDFLARE, ["cf", "dns", "create", "--type", "A", "--name", "test", "--content", "192.0.2.1"]),
        (CLOUDFLARE, ["cf", "dns", "delete", "0123abcd"]),
    ],
)
def test_service_changes_are_l2(config, argv):
    # Arrange / Act / Assert
    assert target(config).classify(argv).tier is Tier.L2


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "repo", "delete"]),
        (GITLAB, ["glab", "repo", "delete"]),
        (WOODPECKER, ["woodpecker-cli", "repo", "rm"]),
        (CLOUDFLARE, ["cf", "zone", "delete"]),
    ],
)
def test_service_forbidden_commands(config, argv):
    # Arrange / Act / Assert
    assert target(config).classify(argv).tier is Tier.FORBIDDEN


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITLAB, ["glab", "ci", "trace", "224356863"]),
        (GITLAB, ["glab", "ci", "trace", "lint", "-p", "99"]),
        (GITLAB, ["glab", "ci", "trace", "--pipeline-id", "99", "lint"]),
        (GITLAB, ["glab", "schedule", "list"]),
        (GITHUB, ["gh", "pr", "list"]),
        (GITHUB, ["gh", "pr", "list", "--state", "open", "--search", "author:app/dependabot"]),
        (GITHUB, ["gh", "pr", "view", "42"]),
        (GITHUB, ["gh", "pr", "view", "feature/x", "--json", "title"]),
        (GITHUB, ["gh", "run", "view", "123", "--log"]),
    ],
)
def test_ci_logs_schedules_and_pull_requests_are_l0(config, argv):
    # Arrange
    service = target(config)
    # Act
    problem = service.problem(argv)
    result = service.classify(argv)
    # Assert
    assert problem == ""
    assert result.tier is Tier.L0


def test_ci_trace_without_job_is_l2():
    # Arrange
    service = target(GITLAB)
    # Act
    result = service.classify(["glab", "ci", "trace"])
    # Assert
    assert service.problem(["glab", "ci", "trace"]) == ""
    assert result.tier is Tier.L2
    assert "job" in result.reason


def test_ci_trace_with_two_jobs_is_a_problem():
    # Arrange / Act
    problem = target(GITLAB).problem(["glab", "ci", "trace", "1", "2"])
    # Assert
    assert "設定檔" in problem


def test_ci_trace_gets_scope_before_job():
    # Arrange / Act
    argv = target(GITLAB).prepare(["glab", "ci", "trace", "224356863"])
    # Assert
    assert argv == ["glab", "ci", "trace", "--repo", "acme/group/myapp", "224356863"]


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "pr", "view", "https://github.com/other/repo/pull/1"],
        ["gh", "pr", "list", "https://github.com/other/repo"],
    ],
)
def test_pull_request_url_is_a_problem(argv):
    # Arrange / Act
    problem = target(GITHUB).problem(argv)
    # Assert
    assert "設定檔" in problem


def test_unknown_subcommand_defaults_to_l2():
    # Arrange / Act
    result = target(GITHUB).classify(["gh", "repo", "edit", "--visibility", "public"])
    # Assert
    assert result.tier is Tier.L2


def test_api_write_inside_scope_is_l2():
    # Arrange / Act
    result = target(GITHUB).classify(["gh", "api", "repos/acme/myapp", "-X", "DELETE"])
    # Assert
    assert result.tier is Tier.L2


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "api", "repos/acme/myapp/vulnerability-alerts"]),
        (GITLAB, ["glab", "api", "projects/acme%2Fgroup%2Fmyapp/pipeline_schedules"]),
    ],
)
def test_allowlisted_api_read_is_l0_without_added_scope(config, argv):
    # Arrange
    service = target(config)
    # Act
    problem = service.problem(argv)
    result = service.classify(argv)
    prepared = service.prepare(argv)
    # Assert
    assert problem == ""
    assert result.tier is Tier.L0
    assert prepared == argv


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "api", "repos/other/repo"]),
        (GITHUB, ["gh", "api", "user"]),
        (GITLAB, ["glab", "api", "projects/:fullpath"]),
    ],
)
def test_api_outside_scope_is_a_problem(config, argv):
    # Arrange / Act
    problem = target(config).problem(argv)
    # Assert
    assert "api" in problem


def test_extra_l2_tightens_allowlisted_api_read():
    # Arrange
    strict = target(GITHUB, extra_l2=("gh api",))
    # Act
    result = strict.classify(["gh", "api", "repos/acme/myapp/vulnerability-alerts"])
    # Assert
    assert result.tier is Tier.L2


def test_extra_l2_only_tightens():
    # Arrange
    strict = target(GITHUB, extra_l2=("gh secret list",))
    # Act / Assert
    assert strict.classify(["gh", "secret", "list"]).tier is Tier.L2
    assert target(GITHUB, extra_l2=("gh repo delete",)).classify(["gh", "repo", "delete"]).tier is Tier.FORBIDDEN


# ---------- 指令歸屬與範圍 ----------


def test_scope_added_for_github():
    # Arrange / Act
    argv = target(GITHUB).prepare(["gh", "secret", "list"])
    # Assert
    assert argv == ["gh", "secret", "list", "--repo", "acme/myapp"]


def test_scope_added_before_positionals():
    # Arrange / Act
    argv = target(GITHUB).prepare(["gh", "secret", "set", "DEPLOY_KEY"])
    # Assert
    assert argv == ["gh", "secret", "set", "--repo", "acme/myapp", "DEPLOY_KEY"]


def test_woodpecker_secret_uses_repository_flag():
    # Arrange / Act
    argv = target(WOODPECKER).prepare(["woodpecker-cli", "repo", "secret", "ls"])
    # Assert
    assert argv == ["woodpecker-cli", "repo", "secret", "ls", "--repository", "acme/myapp"]


def test_woodpecker_pipeline_gets_repo_as_first_positional():
    # Arrange / Act
    argv = target(WOODPECKER).prepare(["woodpecker-cli", "pipeline", "show", "12"])
    # Assert
    assert argv == ["woodpecker-cli", "pipeline", "show", "acme/myapp", "12"]


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "secret", "list", "--repo", "other/repo"]),
        (GITHUB, ["gh", "secret", "list", "-R", "other/repo"]),
        (GITHUB, ["gh", "secret", "set", "X", "--org", "acme"]),
        (GITLAB, ["glab", "variable", "list", "--repo=other/repo"]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "ls", "--repository", "other/repo"]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "ls", "other/repo"]),
        (WOODPECKER, ["woodpecker-cli", "pipeline", "ls", "other/repo"]),
        (CLOUDFLARE, ["cf", "dns", "list", "--zone", "other.com"]),
    ],
)
def test_self_provided_scope_is_a_problem(config, argv):
    # Arrange / Act
    problem = target(config).problem(argv)
    # Assert
    assert problem


def test_command_for_wrong_service_is_a_problem():
    # Arrange / Act
    problem = target(GITHUB).problem(["woodpecker-cli", "repo", "secret", "ls"])
    # Assert
    assert "github" in problem


def test_valid_command_has_no_problem():
    # Arrange / Act / Assert
    assert target(GITHUB).problem(["gh", "secret", "set", "DEPLOY_KEY"]) == ""


def test_unsupported_cloudflare_command_is_a_problem():
    # Arrange / Act / Assert
    assert target(CLOUDFLARE).problem(["cf", "firewall", "list"])


# ---------- 秘密值 ----------


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITHUB, ["gh", "secret", "set", "DEPLOY_KEY", "--body", "abc"]),
        (GITHUB, ["gh", "secret", "set", "DEPLOY_KEY", "-babc"]),
        (GITHUB, ["gh", "secret", "set", "--env-file", ".env"]),
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY", "--value=abc"]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "add", "--name", "K", "--value", "abc"]),
    ],
)
def test_literal_secret_value_is_a_problem(config, argv):
    # Arrange / Act
    problem = target(config).secret_value_problem(argv)
    # Assert
    assert "stdin_secret" in problem


POSITIONAL_SECRET = "s3cr3t-value"


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY", POSITIONAL_SECRET]),
        (GITLAB, ["glab", "variable", "update", "DEPLOY_KEY", POSITIONAL_SECRET]),
        (GITHUB, ["gh", "secret", "set", "DEPLOY_KEY", POSITIONAL_SECRET]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "add", "--name", "K", POSITIONAL_SECRET]),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "update", "--name", "K", POSITIONAL_SECRET]),
        # -p 是 --protected（布林），不能把名稱當成它的值吃掉
        (GITLAB, ["glab", "variable", "set", "-p", "DEPLOY_KEY", POSITIONAL_SECRET]),
    ],
)
def test_positional_secret_value_is_refused_without_echo(config, argv):
    # Arrange
    service = target(config)
    # Act
    problems = [service.problem(argv), service.secret_value_problem(argv)]
    # Assert
    for problem in problems:
        assert "stdin_secret" in problem
        assert POSITIONAL_SECRET not in problem


@pytest.mark.parametrize(
    "config, argv",
    [
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY"]),
        (GITLAB, ["glab", "variable", "update", "DEPLOY_KEY", "--masked"]),
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY", "-p", "--masked"]),
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY", "-d", "deploy key", "-s", "prod", "-t", "file", "--masked"]),
        (GITLAB, ["glab", "variable", "set", "DEPLOY_KEY", "--description=deploy key", "--raw"]),
        (GITHUB, ["gh", "secret", "set", "DEPLOY_KEY", "--env", "prod"]),
        (GITHUB, ["gh", "secret", "set", "DEPLOY_KEY", "-a", "dependabot", "-e", "prod"]),
    ],
)
def test_secret_name_only_has_no_problem(config, argv):
    # Arrange
    service = target(config)
    # Act / Assert
    assert service.problem(argv) == ""
    assert service.secret_value_problem(argv) == ""


def test_shared_page_flag_still_takes_a_value_for_queries():
    # Arrange：共用表的 -p 仍是 --page，查詢指令的計數不受秘密指令專用表影響
    argv = ["glab", "ci", "trace", "lint", "-p", "99"]
    # Act
    classification = target(GITLAB).classify(argv)
    # Assert
    assert target(GITLAB).problem(argv) == ""
    assert classification.tier is Tier.L0


def test_woodpecker_stdin_value_is_allowed():
    # Arrange
    argv = ["woodpecker-cli", "repo", "secret", "add", "--name", "K", "--value", "@/dev/stdin"]
    # Act / Assert
    assert target(WOODPECKER).secret_value_problem(argv) == ""
    assert target(WOODPECKER).accepts_stdin_secret(argv)


@pytest.mark.parametrize(
    "config, argv, accepted",
    [
        (GITHUB, ["gh", "secret", "set", "K"], True),
        (GITHUB, ["gh", "api", "repos/x/y", "--input", "-"], False),
        (GITLAB, ["glab", "variable", "update", "K"], True),
        (WOODPECKER, ["woodpecker-cli", "repo", "secret", "add", "--name", "K"], False),
        (CLOUDFLARE, ["cf", "dns", "list"], False),
    ],
)
def test_stdin_secret_only_for_secret_setting_commands(config, argv, accepted):
    # Arrange / Act / Assert
    assert target(config).accepts_stdin_secret(argv) is accepted


# ---------- 憑證 ----------


def test_token_env_mapped_to_cli_variable(monkeypatch):
    # Arrange
    monkeypatch.setenv("MY_GH", "tok-123")
    config = ServiceConfig(name="github", enabled=True, repo="acme/myapp", token_env="MY_GH")
    # Act
    env = service_target(config).environment()
    # Assert
    assert env == {"GH_REPO": "acme/myapp", "GH_TOKEN": "tok-123"}


def test_missing_token_reported_by_preflight(monkeypatch):
    # Arrange
    monkeypatch.delenv("CF_TOKEN", raising=False)
    # Act
    problem = target(CLOUDFLARE).preflight()
    # Assert
    assert "CF_TOKEN" in problem


# ---------- github：extra_repos ----------

MULTI_REPO = ServiceConfig(name="github", enabled=True, repo="acme/code_city", extra_repos=("acme/code_city-releases",))


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "run", "list", "--repo", "acme/code_city-releases"],
        ["gh", "run", "list", "-R", "acme/code_city-releases"],
        ["gh", "run", "list", "--repo=acme/code_city-releases"],
        ["gh", "pr", "list", "-R", "acme/code_city"],
    ],
)
def test_listed_repo_is_kept_and_not_added_again(argv):
    # Arrange
    service = target(MULTI_REPO)
    # Act
    problem = service.problem(argv)
    tier = service.classify(argv).tier
    prepared = service.prepare(argv)
    # Assert
    assert problem == ""
    assert tier is Tier.L0
    assert prepared == argv


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "run", "list", "-R", "acme/other"],
        ["gh", "run", "list", "--repo", "acme/code_city-releases", "--repo", "acme/other"],
        ["gh", "run", "list", "--repo"],
    ],
)
def test_repo_outside_the_list_is_a_problem(argv):
    # Arrange / Act
    problem = target(MULTI_REPO).problem(argv)
    # Assert
    assert "acme/code_city-releases" in problem


def test_default_repo_still_added_with_extra_repos():
    # Arrange / Act
    argv = target(MULTI_REPO).prepare(["gh", "run", "list"])
    # Assert
    assert argv == ["gh", "run", "list", "--repo", "acme/code_city"]


def test_repo_flag_still_refused_without_extra_repos():
    # Arrange / Act
    problem = target(GITHUB).problem(["gh", "run", "list", "--repo", "acme/myapp"])
    # Assert
    assert problem


def test_selected_repo_becomes_gh_repo(monkeypatch):
    # Arrange
    monkeypatch.delenv("GH_TOKEN", raising=False)
    service = target(MULTI_REPO)
    # Act
    selected = service.environment_for(["gh", "run", "list", "-R", "acme/code_city-releases"])
    default = service.environment_for(["gh", "run", "list"])
    # Assert
    assert selected["GH_REPO"] == "acme/code_city-releases"
    assert default["GH_REPO"] == "acme/code_city"


def test_extra_l2_applies_to_extra_repo():
    # Arrange
    service = target(MULTI_REPO, extra_l2=("gh run list *",))
    # Act
    result = service.classify(["gh", "run", "list", "--repo", "acme/code_city-releases"])
    # Assert
    assert result.tier is Tier.L2


# ---------- jenkins ----------

JENKINS = ServiceConfig(
    name="jenkins",
    enabled=True,
    url="https://ci.example.com",
    jobs=("mygo-ci", "deploy/mygo-production"),
    user_env="JENKINS_USER",
    token_env="JENKINS_TOKEN",
)


@pytest.mark.parametrize(
    "argv, tier",
    [
        (["jk", "job", "list"], Tier.L0),
        (["jk", "build", "list", "mygo-ci"], Tier.L0),
        (["jk", "build", "show", "mygo-ci"], Tier.L0),
        (["jk", "build", "show", "deploy/mygo-production", "last"], Tier.L0),
        (["jk", "build", "log", "mygo-ci", "12"], Tier.L0),
        (["jk", "build", "log", "mygo-ci"], Tier.L2),
        (["jk", "build", "trigger", "mygo-ci"], Tier.L1),
        (["jk", "build", "trigger", "deploy/mygo-production", "--param", "IMAGE_TAG=1.3.0"], Tier.L1),
        (["jk", "build", "stop", "mygo-ci", "12"], Tier.L2),
        (["jk", "job", "delete", "mygo-ci"], Tier.FORBIDDEN),
    ],
)
def test_jenkins_commands_are_tiered(argv, tier):
    # Arrange / Act
    result = target(JENKINS).classify(argv)
    # Assert
    assert result.tier is tier


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["jk", "build", "list", "other-job"], "mygo-ci"),
        (["jk", "build", "trigger", "../mygo-ci"], "mygo-ci"),
        (["jk", "build", "show", "mygo-ci", "abc"], "last"),
        (["jk", "build", "log", "mygo-ci", "1", "2"], "多餘"),
        (["jk", "credential", "list"], "jk 只支援"),
        (["jk", "job", "list", "--url", "https://evil.example"], "--url"),
        (["gh", "run", "list"], "jk"),
    ],
)
def test_jenkins_scope_problems(argv, expected):
    # Arrange / Act
    problem = target(JENKINS).problem(argv)
    # Assert
    assert expected in problem


def test_jenkins_command_runs_as_given():
    # Arrange
    argv = ["jk", "build", "trigger", "mygo-ci", "--param", "A=1"]
    # Act
    problem = target(JENKINS).problem(argv)
    prepared = target(JENKINS).prepare(argv)
    # Assert
    assert problem == ""
    assert prepared == argv


def test_jenkins_preflight_requires_user_and_token(monkeypatch):
    # Arrange
    monkeypatch.setenv("JENKINS_TOKEN", "t")
    monkeypatch.delenv("JENKINS_USER", raising=False)
    # Act
    missing = target(JENKINS).preflight()
    # Assert
    assert "JENKINS_USER" in missing


def test_extra_l2_tightens_jenkins_read():
    # Arrange / Act
    result = target(JENKINS, extra_l2=("jk build log *",)).classify(["jk", "build", "log", "mygo-ci", "last"])
    # Assert
    assert result.tier is Tier.L2


# ---------- r2（rclone） ----------

R2 = ServiceConfig(
    name="r2",
    enabled=True,
    bucket="site-backup",
    account_id="0123456789abcdef0123456789abcdef",
    access_key_env="R2_ACCESS_KEY_ID",
    secret_key_env="R2_SECRET_ACCESS_KEY",
)


@pytest.mark.parametrize(
    "argv, prepared",
    [
        (["rclone", "lsl", "db/"], ["rclone", "lsl", "ldops_r2:site-backup/db/"]),
        (["rclone", "ls"], ["rclone", "ls", "ldops_r2:site-backup"]),
        (["rclone", "size", ".", "--max-depth", "1"], ["rclone", "size", "ldops_r2:site-backup", "--max-depth", "1"]),
        (
            ["rclone", "lsf", "--include", "*.gz", "db"],
            ["rclone", "lsf", "--include", "*.gz", "ldops_r2:site-backup/db"],
        ),
        (["rclone", "deletefile", "db/a.sql.gz"], ["rclone", "deletefile", "ldops_r2:site-backup/db/a.sql.gz"]),
    ],
)
def test_r2_paths_are_placed_inside_the_bucket(argv, prepared):
    # Arrange
    service = target(R2)
    # Act
    problem = service.problem(argv)
    result = service.prepare(argv)
    # Assert
    assert problem == ""
    assert result == prepared


@pytest.mark.parametrize(
    "argv, tier",
    [
        (["rclone", "ls", "db/"], Tier.L0),
        (["rclone", "lsl"], Tier.L0),
        (["rclone", "lsf", "db/", "-R", "--files-only"], Tier.L0),
        (["rclone", "lsjson", "db/", "--max-depth", "2"], Tier.L0),
        (["rclone", "size", "db/", "--json"], Tier.L0),
        (["rclone", "lsl", "db/", "--drive-shared-with-me"], Tier.L2),
        (["rclone", "ls", "db/", "-vv"], Tier.L2),
        (["rclone", "deletefile", "db/2026-12-01.sql.gz"], Tier.L2),
        (["rclone", "delete", "db/2025/"], Tier.L2),
        (["rclone", "deletefile"], Tier.L2),
        (["rclone", "rmdir", "db/empty"], Tier.L2),
        (["rclone", "copy", "a", "b"], Tier.L2),
        (["rclone", "purge", "db"], Tier.FORBIDDEN),
        (["rclone", "delete"], Tier.FORBIDDEN),
        (["rclone", "delete", "."], Tier.FORBIDDEN),
        (["rclone", "rmdirs"], Tier.FORBIDDEN),
    ],
)
def test_r2_commands_are_tiered(argv, tier):
    # Arrange / Act
    result = target(R2).classify(argv)
    # Assert
    assert result.tier is tier


@pytest.mark.parametrize(
    "argv",
    [
        ["rclone", "ls", "other:bucket"],
        ["rclone", "ls", ":s3,endpoint=evil.example:bucket"],
        ["rclone", "ls", "../other"],
        ["rclone", "ls", "db/../../other"],
        ["rclone", "ls", "/etc"],
        ["rclone", "ls", "db/", "--config", "/tmp/rclone.conf"],
        ["rclone", "ls", "db/", "--config=/tmp/rclone.conf"],
        ["rclone", "ls", "db/", "--s3-endpoint", "https://evil.example"],
        ["rclone", "ls", "db/", "--s3-endpoint=https://evil.example"],
        ["rclone"],
        ["gh", "run", "list"],
    ],
)
def test_r2_escapes_from_the_bucket_are_problems(argv):
    # Arrange / Act
    problem = target(R2).problem(argv)
    # Assert
    assert problem


def test_r2_remote_comes_only_from_environment(monkeypatch):
    # Arrange
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "key-id-1")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "secret-key-2")
    # Act
    env = target(R2).environment_for(["rclone", "ls", "db/"])
    # Assert
    assert env == {
        "RCLONE_CONFIG": "/dev/null",
        "RCLONE_CONFIG_LDOPS_R2_TYPE": "s3",
        "RCLONE_CONFIG_LDOPS_R2_PROVIDER": "Cloudflare",
        "RCLONE_CONFIG_LDOPS_R2_ENDPOINT": "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com",
        "RCLONE_CONFIG_LDOPS_R2_ACCESS_KEY_ID": "key-id-1",
        "RCLONE_CONFIG_LDOPS_R2_SECRET_ACCESS_KEY": "secret-key-2",
    }


def test_r2_preflight_requires_both_keys(monkeypatch):
    # Arrange
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "key-id-1")
    monkeypatch.delenv("R2_SECRET_ACCESS_KEY", raising=False)
    # Act
    missing = target(R2).preflight()
    # Assert
    assert "R2_SECRET_ACCESS_KEY" in missing


# ---------- github：gh release ----------


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "release", "list"],
        ["gh", "release", "list", "--limit", "5", "--order", "desc"],
        ["gh", "release", "list", "-O", "asc", "--exclude-drafts"],
        ["gh", "release", "view"],
        ["gh", "release", "view", "v1.2.0", "--json", "assets"],
    ],
)
def test_release_reads_are_l0_with_scope_added(argv):
    # Arrange
    service = target(GITHUB)
    # Act
    problem = service.problem(argv)
    result = service.classify(argv)
    prepared = service.prepare(argv)
    # Assert
    assert problem == ""
    assert result.tier is Tier.L0
    assert prepared[:5] == ["gh", "release", argv[2], "--repo", "acme/myapp"]


def test_release_list_with_extra_positional_is_a_problem():
    # Arrange / Act
    problem = target(GITHUB).problem(["gh", "release", "list", "other"])
    # Assert
    assert "other" in problem


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "release", "download", "v1.2.0"],
        ["gh", "release", "delete", "v1.2.0"],
        ["gh", "release", "create", "v1.3.0"],
    ],
)
def test_other_release_commands_are_l2(argv):
    # Arrange / Act
    result = target(GITHUB).classify(argv)
    # Assert
    assert result.tier is Tier.L2


def test_extra_l2_tightens_release_list():
    # Arrange
    service = target(GITHUB, extra_l2=("gh release list",))
    # Act
    result = service.classify(["gh", "release", "list"])
    # Assert
    assert result.tier is Tier.L2


def test_release_list_on_extra_repo_runs_there():
    # Arrange
    service = target(MULTI_REPO)
    argv = ["gh", "release", "list", "--repo", "acme/code_city-releases", "--limit", "5"]
    # Act
    result = service.classify(argv)
    prepared = service.prepare(argv)
    # Assert
    assert result.tier is Tier.L0
    assert prepared == argv


# ---------- github：readonly_repos ----------

READONLY = ServiceConfig(
    name="github",
    enabled=True,
    repo="acme/code_city",
    extra_repos=("acme/code_city-releases",),
    readonly_repos=("acme/code_city-releases",),
    packages=("acme/myapp",),
)
RO = "acme/code_city-releases"


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "release", "view", "--repo", RO],
        ["gh", "run", "list", "-R", RO],
        ["gh", "secret", "list", "--repo=" + RO],
        ["gh", "api", "repos/acme/code_city-releases/releases"],
        ["gh", "api", "repos/Acme/Code_City-Releases/releases/latest"],
    ],
)
def test_readonly_repo_keeps_l0(argv):
    # Arrange / Act
    result = target(READONLY).classify(argv)
    # Assert
    assert result.tier is Tier.L0


@pytest.mark.parametrize(
    "argv",
    [
        ["gh", "secret", "set", "DEPLOY_KEY", "--repo", RO],
        ["gh", "workflow", "run", "deploy.yml", "-R", RO],
        ["gh", "run", "rerun", "123", "--repo", "Acme/Code_City-Releases"],
        ["gh", "release", "delete", "v1.0.0", "--repo", RO],
        ["gh", "api", "-X", "DELETE", "repos/acme/code_city-releases/releases/1"],
        ["gh", "api", "repos/acme/code_city-releases/hooks"],
    ],
)
def test_non_l0_on_readonly_repo_is_forbidden(argv):
    # Arrange / Act
    result = target(READONLY).classify(argv)
    # Assert
    assert result.tier is Tier.FORBIDDEN
    assert RO in result.reason


def test_extra_l2_read_on_readonly_repo_is_forbidden():
    # Arrange
    service = target(READONLY, extra_l2=("gh run list *",))
    # Act
    result = service.classify(["gh", "run", "list", "--repo", RO])
    # Assert
    assert result.tier is Tier.FORBIDDEN


@pytest.mark.parametrize(
    "argv, tier",
    [
        (["gh", "workflow", "run", "deploy.yml"], Tier.L1),
        (["gh", "workflow", "run", "deploy.yml", "--repo", "acme/code_city"], Tier.L1),
        (["gh", "secret", "set", "DEPLOY_KEY"], Tier.L2),
        (["gh", "api", "-X", "DELETE", "users/acme/packages/container/myapp/versions/1"], Tier.L2),
    ],
)
def test_writable_repos_and_packages_are_unaffected(argv, tier):
    # Arrange / Act
    result = target(READONLY).classify(argv)
    # Assert
    assert result.tier is tier


def test_readonly_main_repo_forbids_default_target():
    # Arrange
    config = ServiceConfig(name="github", enabled=True, repo="acme/myapp", readonly_repos=("acme/myapp",))
    service = target(config)
    # Act
    trigger = service.classify(["gh", "workflow", "run", "deploy.yml"])
    read = service.classify(["gh", "run", "list"])
    # Assert
    assert trigger.tier is Tier.FORBIDDEN
    assert read.tier is Tier.L0


def test_digest_changes_only_when_readonly_repos_set():
    # Arrange
    plain = target(MULTI_REPO)
    same = target(ServiceConfig(name="github", enabled=True, repo="acme/code_city", extra_repos=(RO,)))
    readonly = target(
        ServiceConfig(name="github", enabled=True, repo="acme/code_city", extra_repos=(RO,), readonly_repos=(RO,))
    )
    # Act / Assert
    assert plain.digest_fields() == same.digest_fields()
    assert readonly.digest_fields() != plain.digest_fields()


def test_selected_repo_is_not_taken_as_secret_value():
    # Arrange
    service = target(MULTI_REPO)
    # Act
    named = service.secret_value_problem(["gh", "secret", "set", "DEPLOY_KEY", "--repo", "acme/code_city-releases"])
    valued = service.secret_value_problem(
        ["gh", "secret", "set", "DEPLOY_KEY", "plain-value", "-R", "acme/code_city-releases"]
    )
    # Assert
    assert named == ""
    assert "stdin_secret" in valued
