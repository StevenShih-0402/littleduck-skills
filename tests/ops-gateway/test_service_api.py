# tests/ops-gateway/test_service_api.py
# gh api／glab api 的範圍與分級：越界端點、placeholder、--hostname 拒絕；白名單端點只帶唯讀旗標時 L0，其餘 L2。
import pytest

from ldops_gateway.config import ServiceConfig
from ldops_gateway.service_api import GITHUB_API, GITLAB_API
from ldops_gateway.tiers import Tier

GH_REPO = "acme/myapp"
GL_REPO = "acme/group/myapp"


def gh(*args):
    return ["gh", "api", *args]


def glab(*args):
    return ["glab", "api", *args]


# ---------- 範圍：拒絕 ----------


@pytest.mark.parametrize(
    "argv",
    [
        gh("repos/acme/myapp", "--hostname", "evil.example"),
        gh("--hostname=evil.example", "repos/acme/myapp"),
        gh(),
        gh("repos/acme/myapp", "repos/acme/myapp/hooks"),
        gh("repos/{owner}/{repo}"),
        gh("graphql", "-f", "query={viewer{login}}"),
        gh("user"),
        gh("repos/other/repo"),
        gh("repos/acme/myapp-other"),
        gh("/repos/acme/myappx/hooks"),
    ],
)
def test_github_endpoint_outside_scope_is_a_problem(argv):
    # Arrange / Act
    problem = GITHUB_API.problem(argv, GH_REPO)
    # Assert
    assert problem


@pytest.mark.parametrize(
    "argv",
    [
        glab("projects/:fullpath/pipeline_schedules"),
        glab("projects/:id"),
        glab("projects/12345/pipeline_schedules"),
        glab("projects/acme%2Fgroup%2Fother"),
        glab("projects/acme/group/myapp"),
        glab("graphql"),
        glab("projects/acme%2Fgroup%2Fmyapp", "--hostname", "evil.example"),
    ],
)
def test_gitlab_endpoint_outside_scope_is_a_problem(argv):
    # Arrange / Act
    problem = GITLAB_API.problem(argv, GL_REPO)
    # Assert
    assert problem


def test_problem_names_the_configured_repo():
    # Arrange / Act
    problem = GITHUB_API.problem(gh("repos/other/repo"), GH_REPO)
    # Assert
    assert GH_REPO in problem


# ---------- 範圍：接受 ----------


@pytest.mark.parametrize(
    "policy, argv, repo",
    [
        (GITHUB_API, gh("repos/acme/myapp"), GH_REPO),
        (GITHUB_API, gh("/repos/acme/myapp/hooks"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp?per_page=5"), GH_REPO),
        (GITHUB_API, gh("repos/Acme/MyApp/vulnerability-alerts"), GH_REPO),
        (GITLAB_API, glab("projects/acme%2Fgroup%2Fmyapp/pipeline_schedules"), GL_REPO),
        (GITLAB_API, glab("projects/acme%2fgroup%2fmyapp"), GL_REPO),
    ],
)
def test_endpoint_inside_scope_has_no_problem(policy, argv, repo):
    # Arrange / Act / Assert
    assert policy.problem(argv, repo) == ""


# ---------- 分級 ----------


@pytest.mark.parametrize(
    "policy, argv, repo",
    [
        (GITHUB_API, gh("repos/acme/myapp"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--jq", ".security_and_analysis"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp/vulnerability-alerts", "-i"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp/automated-security-fixes", "-X", "GET"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp/automated-security-fixes", "--method=get"), GH_REPO),
        (GITLAB_API, glab("projects/acme%2Fgroup%2Fmyapp/pipeline_schedules", "--paginate"), GL_REPO),
        (GITLAB_API, glab("projects/acme%2Fgroup%2Fmyapp", "--output", "json"), GL_REPO),
    ],
)
def test_allowlisted_read_is_l0(policy, argv, repo):
    # Arrange / Act
    result = policy.classify(argv, repo)
    # Assert
    assert result.tier is Tier.L0


@pytest.mark.parametrize(
    "policy, argv, repo",
    [
        (GITHUB_API, gh("repos/acme/myapp/vulnerability-alerts", "-X", "PUT"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--method=POST"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "-XDELETE"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "-f", "name=x"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "-F", "private=true"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--raw-field", "a=b"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--field=a=b"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--input", "-"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "-H", "X-HTTP-Method-Override: DELETE"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--verbose"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp", "--some-new-flag"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp/hooks"), GH_REPO),
        (GITHUB_API, gh("repos/acme/myapp/vulnerability-alerts/extra"), GH_REPO),
        (GITLAB_API, glab("projects/acme%2Fgroup%2Fmyapp/pipeline_schedules", "-X", "POST"), GL_REPO),
        (GITLAB_API, glab("projects/acme%2Fgroup%2Fmyapp", "--form", "a=@-"), GL_REPO),
        (GITLAB_API, glab("projects/acme%2Fgroup%2Fmyapp/variables"), GL_REPO),
    ],
)
def test_write_option_or_unlisted_endpoint_is_l2(policy, argv, repo):
    # Arrange / Act
    result = policy.classify(argv, repo)
    # Assert
    assert result.tier is Tier.L2


def test_out_of_scope_endpoint_never_l0():
    # Arrange / Act
    result = GITHUB_API.classify(gh("repos/other/repo"), GH_REPO)
    # Assert
    assert result.tier is Tier.L2


# ---------- 多 repo 與 GHCR package ----------

MULTI = ServiceConfig(
    name="github",
    enabled=True,
    repo="acme/code_city",
    extra_repos=("acme/code_city-releases",),
    packages=("acme/myapp", "acme/myapp/worker"),
)


def test_extra_repo_endpoint_is_accepted_and_l0():
    # Arrange
    argv = gh("repos/acme/code_city-releases/vulnerability-alerts")
    # Act
    problem = GITHUB_API.problem(argv, MULTI)
    result = GITHUB_API.classify(argv, MULTI)
    # Assert
    assert problem == ""
    assert result.tier is Tier.L0


@pytest.mark.parametrize(
    "argv",
    [
        gh("users/acme/packages/container/myapp"),
        gh("users/acme/packages/container/myapp/versions", "--paginate"),
        gh("orgs/acme/packages/container/myapp/versions/123", "--jq", ".metadata"),
        gh("/users/Acme/packages/container/myapp%2fworker/versions"),
        gh("users/acme/packages/container/myapp/versions?per_page=100", "-X", "GET"),
    ],
)
def test_listed_package_reads_are_l0(argv):
    # Arrange / Act
    problem = GITHUB_API.problem(argv, MULTI)
    result = GITHUB_API.classify(argv, MULTI)
    # Assert
    assert problem == ""
    assert result.tier is Tier.L0


@pytest.mark.parametrize(
    "argv",
    [
        gh("-X", "DELETE", "orgs/acme/packages/container/myapp/versions/123"),
        gh("users/acme/packages/container/myapp/versions/123", "--method=DELETE"),
        gh("users/acme/packages/container/myapp/restore", "-X", "POST"),
        gh("users/acme/packages/container/myapp/versions/123", "-X", "DELETE", "-f", "a=b"),
    ],
)
def test_package_changes_are_l2(argv):
    # Arrange / Act
    result = GITHUB_API.classify(argv, MULTI)
    # Assert
    assert result.tier is Tier.L2


@pytest.mark.parametrize(
    "argv",
    [
        gh("-X", "DELETE", "users/acme/packages/container/myapp"),
        gh("orgs/acme/packages/container/myapp%2Fworker", "--method", "delete"),
    ],
)
def test_deleting_a_whole_package_is_forbidden(argv):
    # Arrange / Act
    result = GITHUB_API.classify(argv, MULTI)
    # Assert
    assert result.tier is Tier.FORBIDDEN


@pytest.mark.parametrize(
    "argv",
    [
        gh("users/acme/packages/container/other/versions"),
        gh("users/evil/packages/container/myapp/versions"),
        gh("users/acme/packages/npm/myapp/versions"),
        gh("user/packages/container/myapp/versions"),
    ],
)
def test_unlisted_package_is_a_problem(argv):
    # Arrange / Act
    problem = GITHUB_API.problem(argv, MULTI)
    # Assert
    assert "acme/myapp" in problem


def test_packages_not_configured_keep_refusing_package_endpoints():
    # Arrange
    argv = gh("users/acme/packages/container/myapp/versions")
    # Act
    problem = GITHUB_API.problem(argv, GH_REPO)
    # Assert
    assert problem


# ---------- Release 端點 ----------


@pytest.mark.parametrize(
    "argv",
    [
        gh("repos/acme/myapp/releases", "--paginate"),
        gh("repos/acme/myapp/releases/latest"),
        gh("repos/acme/myapp/releases/123"),
        gh("repos/acme/myapp/releases/123/assets"),
        gh("repos/acme/myapp/releases/tags/v1.0.0", "--jq", ".assets"),
        gh("repos/acme/myapp/releases?per_page=5", "-X", "GET"),
    ],
)
def test_release_endpoints_are_l0(argv):
    # Arrange / Act
    result = GITHUB_API.classify(argv, GH_REPO)
    # Assert
    assert result.tier is Tier.L0


@pytest.mark.parametrize(
    "argv",
    [
        gh("-X", "POST", "repos/acme/myapp/releases", "-f", "tag_name=v1.0.1"),
        gh("repos/acme/myapp/releases/123", "-X", "DELETE"),
        gh("repos/acme/myapp/releases/latest/extra"),
        gh("repos/acme/myapp/releases/tags/v1/extra"),
        gh("repos/acme/myapp/releases/abc"),
    ],
)
def test_release_writes_or_other_paths_are_l2(argv):
    # Arrange / Act
    result = GITHUB_API.classify(argv, GH_REPO)
    # Assert
    assert result.tier is Tier.L2
