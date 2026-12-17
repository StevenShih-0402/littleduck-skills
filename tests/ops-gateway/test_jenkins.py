# tests/ops-gateway/test_jenkins.py
# Jenkins 內建 client：jk 指令轉成 REST 請求（folder job、lastBuild、參數化觸發），以 Basic 認證帶 token，輸出與錯誤訊息不含 token。
import urllib.parse

import pytest

from fake_jenkins import FakeJenkins
from ldops_gateway.jenkins import JenkinsRunner

USER, TOKEN = "ops-bot", "jenkins-token-123"
JOBS = ("mygo-ci", "deploy/mygo-production")


@pytest.fixture
def jenkins(monkeypatch):
    fake = FakeJenkins(USER, TOKEN).start()
    monkeypatch.setenv("LDOPS_JENKINS_API", fake.url)
    yield fake
    fake.stop()


def run(argv, token=TOKEN):
    return JenkinsRunner("https://ci.example.com", JOBS, USER, token).run(argv)


def test_job_list_reads_each_configured_job(jenkins):
    # Arrange
    last = {"number": 12, "result": "SUCCESS", "building": False, "timestamp": 1765965600000}
    jenkins.respond("GET", "/job/mygo-ci/api/json", {"name": "mygo-ci", "lastBuild": last})
    jenkins.respond("GET", "/job/deploy/job/mygo-production/api/json", {"name": "mygo-production", "lastBuild": None})
    # Act
    result = run(["jk", "job", "list"])
    # Assert
    assert result.exit_code == 0
    assert [r["path"] for r in jenkins.requests] == [
        "/job/mygo-ci/api/json",
        "/job/deploy/job/mygo-production/api/json",
    ]
    assert "mygo-ci  #12  SUCCESS  2025-12-17T10:00:00Z" in result.output
    assert "deploy/mygo-production  尚無 build" in result.output


def test_build_log_of_last_build(jenkins):
    # Arrange
    jenkins.respond("GET", "/job/mygo-ci/lastBuild/consoleText", "Started by user\nFinished: SUCCESS\n")
    # Act
    result = run(["jk", "build", "log", "mygo-ci", "last"])
    # Assert
    assert result.exit_code == 0
    assert result.output == "Started by user\nFinished: SUCCESS\n"


def test_build_show_by_number(jenkins):
    # Arrange
    build = {"number": 7, "result": None, "building": True, "timestamp": 1765965600000, "duration": 0}
    jenkins.respond("GET", "/job/deploy/job/mygo-production/7/api/json", build)
    # Act
    result = run(["jk", "build", "show", "deploy/mygo-production", "7"])
    # Assert
    assert result.exit_code == 0
    assert "#7  執行中" in result.output


def test_build_list_shows_recent_builds(jenkins):
    # Arrange
    builds = [{"number": 3, "result": "FAILURE", "building": False, "timestamp": 1765965600000, "duration": 61000}]
    jenkins.respond("GET", "/job/mygo-ci/api/json", {"builds": builds})
    # Act
    result = run(["jk", "build", "list", "mygo-ci"])
    # Assert
    assert "#3  FAILURE  2025-12-17T10:00:00Z  61s" in result.output
    assert "builds[number" in urllib.parse.unquote(jenkins.requests[0]["query"])


def test_trigger_with_parameters_posts_form(jenkins):
    # Arrange
    location = "https://ci.example.com/queue/item/42/"
    path = "/job/deploy/job/mygo-production/buildWithParameters"
    jenkins.respond("POST", path, status=201, headers={"Location": location})
    # Act
    result = run(["jk", "build", "trigger", "deploy/mygo-production", "--param", "IMAGE_TAG=1.3.0"])
    # Assert
    assert result.exit_code == 0
    assert jenkins.requests[0]["body"] == "IMAGE_TAG=1.3.0"
    assert location in result.output
    assert TOKEN not in result.output


def test_trigger_without_parameters_posts_build(jenkins):
    # Arrange
    jenkins.respond("POST", "/job/mygo-ci/build", status=201, headers={"Location": "q"})
    # Act
    result = run(["jk", "build", "trigger", "mygo-ci"])
    # Assert
    assert result.exit_code == 0
    assert jenkins.requests[0]["path"] == "/job/mygo-ci/build"


def test_stop_posts_to_build(jenkins):
    # Arrange
    jenkins.respond("POST", "/job/mygo-ci/12/stop", status=200)
    # Act
    result = run(["jk", "build", "stop", "mygo-ci", "12"])
    # Assert
    assert result.exit_code == 0
    assert jenkins.requests[0]["method"] == "POST"


def test_missing_token_sends_nothing(jenkins):
    # Arrange / Act
    result = run(["jk", "job", "list"], token="")
    # Assert
    assert result.exit_code != 0
    assert jenkins.requests == []


def test_forbidden_reply_hints_permissions_without_token(jenkins):
    # Arrange
    jenkins.respond("POST", "/job/mygo-ci/build", status=403)
    # Act
    result = run(["jk", "build", "trigger", "mygo-ci"])
    # Assert
    assert result.exit_code == 1
    assert "403" in result.output and "權限" in result.output
    assert TOKEN not in result.output


@pytest.mark.parametrize(
    "argv",
    [
        ["jk", "build", "trigger", "mygo-ci", "--param", "NOVALUE"],
        ["jk", "build", "log", "other-job", "last"],
        ["jk", "build", "show", "mygo-ci", "abc"],
        ["jk", "credential", "list"],
    ],
)
def test_bad_arguments_are_usage_errors(jenkins, argv):
    # Arrange / Act
    result = run(argv)
    # Assert
    assert result.exit_code == 2
    assert jenkins.requests == []
