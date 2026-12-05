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
