# .claude/skills/ops-gateway/lib/ldops_gateway/jenkins.py
# Jenkins 內建 client：把 jk job|build … 的 argv 轉成 Jenkins REST 請求（標準庫 urllib），只碰設定的 job；帳號與 token 只放在 Basic 認證 header。
import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime

from .runners import Runner, RunResult

SUPPORTED = "jk 只支援 job list、build list|show|log|trigger|stop"
_BUILD_LIST_LIMIT = 20


class JenkinsError(Exception):
    """API 失敗；訊息不含帳號與 token。"""


class UsageError(JenkinsError):
    pass


class JenkinsRunner(Runner):
    """執行 jk 指令。API base 可由 LDOPS_JENKINS_API 覆寫（只給測試指向本機假伺服器）。"""

    def __init__(self, url: str, jobs: tuple[str, ...], user: str, token: str, timeout: float = 30):
        super().__init__(timeout)
        self._base = os.environ.get("LDOPS_JENKINS_API", url).rstrip("/")
        self._jobs = jobs
        self._user = user
        self._token = token

    def build(self, argv: list[str]) -> list[str]:
        return list(argv)

    def run(self, argv, extra_env=None, stdin_data=None) -> RunResult:
        started = time.monotonic()
        try:
            command = _parse(argv, self._jobs)
            if not (self._user and self._token):
                raise JenkinsError("沒有 Jenkins 帳號或 token（設定的 user_env／token_env 未設定）")
            code, output = self._dispatch(command)
        except UsageError as exc:
            code, output = 2, f"{exc}\n"
        except JenkinsError as exc:
            code, output = 1, f"Jenkins API 失敗：{exc}\n"
        return RunResult(code, output, int((time.monotonic() - started) * 1000))

    # ---------- 子指令 ----------

    def _dispatch(self, command: "_Command") -> tuple[int, str]:
        handler = {
            ("job", "list"): self._job_list,
            ("build", "list"): self._build_list,
            ("build", "show"): self._build_show,
            ("build", "log"): self._build_log,
            ("build", "trigger"): self._build_trigger,
            ("build", "stop"): self._build_stop,
        }[command.words]
        return 0, handler(command)

    def _job_list(self, command: "_Command") -> str:
        lines = []
        for job in self._jobs:
            data = self._json(
                f"{_job_path(job)}/api/json", {"tree": "name,lastBuild[number,result,building,timestamp]"}
            )
            last = data.get("lastBuild")
            lines.append(f"{job}  {_build_line(last)}" if last else f"{job}  尚無 build")
        return "\n".join(lines) + "\n"

    def _build_list(self, command: "_Command") -> str:
        tree = f"builds[number,result,building,timestamp,duration]{{0,{_BUILD_LIST_LIMIT}}}"
        data = self._json(f"{_job_path(command.job)}/api/json", {"tree": tree})
        builds = data.get("builds") or []
        return "".join(_build_line(b) + "\n" for b in builds) or "尚無 build\n"

    def _build_show(self, command: "_Command") -> str:
        tree = "number,result,building,timestamp,duration"
        data = self._json(f"{_job_path(command.job)}/{command.build}/api/json", {"tree": tree})
        return _build_line(data) + "\n"

    def _build_log(self, command: "_Command") -> str:
        return self._request("GET", f"{_job_path(command.job)}/{command.build}/consoleText")[0]

    def _build_trigger(self, command: "_Command") -> str:
        endpoint = "buildWithParameters" if command.params else "build"
        body = urllib.parse.urlencode(command.params).encode() if command.params else b""
        _, headers = self._request("POST", f"{_job_path(command.job)}/{endpoint}", body=body)
        location = headers.get("Location", "")
        return f"已排入佇列：{location}\n" if location else "已送出觸發\n"

    def _build_stop(self, command: "_Command") -> str:
        self._request("POST", f"{_job_path(command.job)}/{command.build}/stop", body=b"")
        return f"已送出停止：{command.job} #{command.build}\n"

    # ---------- HTTP ----------

    def _json(self, path: str, query: dict) -> dict:
        text, _ = self._request("GET", path, query=query)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise JenkinsError("回應不是 JSON") from exc
        return data if isinstance(data, dict) else {}

    def _request(self, method: str, path: str, query: dict | None = None, body: bytes | None = None):
        url = f"{self._base}/{path}" + (f"?{urllib.parse.urlencode(query)}" if query else "")
        credentials = base64.b64encode(f"{self._user}:{self._token}".encode()).decode()
        headers = {"Authorization": f"Basic {credentials}"}
        if body is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return response.read().decode("utf-8", errors="replace"), dict(response.headers)
        except urllib.error.HTTPError as exc:
            hint = "，請確認 user_env／token_env 的帳號對這個 job 有權限" if exc.code in (401, 403) else ""
            raise JenkinsError(f"{method} {path} 回應 {exc.code}{hint}") from None
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise JenkinsError(f"無法連線 Jenkins：{reason}") from None


class _Command:
    """解析後的 jk 指令。"""

    def __init__(self, words: tuple[str, str], job: str = "", build: str = "", params: list | None = None):
        self.words = words
        self.job = job
        self.build = build
        self.params = params or []


_POSITIONALS = {
    ("job", "list"): (0, 0),
    ("build", "list"): (1, 1),
    ("build", "show"): (1, 2),
    ("build", "log"): (2, 2),
    ("build", "trigger"): (1, 1),
    ("build", "stop"): (2, 2),
}


def _parse(argv: list[str], jobs: tuple[str, ...]) -> _Command:
    words = tuple(argv[1:3])
    if argv[:1] != ["jk"] or words not in _POSITIONALS:
        raise UsageError(SUPPORTED)
    positionals, params, rest = [], [], argv[3:]
    i = 0
    while i < len(rest):
        token = rest[i]
        if token == "--param" and words == ("build", "trigger") and i + 1 < len(rest):
            key, sep, value = rest[i + 1].partition("=")
            if not sep or not key:
                raise UsageError(f"--param 必須是 KEY=VALUE：{rest[i + 1]}")
            params.append((key, value))
            i += 2
            continue
        if token.startswith("-"):
            raise UsageError(f"jk {' '.join(words)} 不支援 {token}")
        positionals.append(token)
        i += 1
    low, high = _POSITIONALS[words]
    if not low <= len(positionals) <= high:
        raise UsageError(f"jk {' '.join(words)} 的參數數量不對")
    job = positionals[0] if positionals else ""
    if job and job not in jobs:
        raise UsageError(f"job {job} 不在設定的 jobs 內（{'、'.join(jobs)}）")
    build = positionals[1] if len(positionals) > 1 else "last"
    if not (build == "last" or build.isdigit()):
        raise UsageError(f"build 只能是編號或 last：{build}")
    return _Command(words, job, "lastBuild" if build == "last" else build, params)


def _job_path(job: str) -> str:
    """folder/name → job/folder/job/name（每段 URL encode）。"""
    return "/".join(f"job/{urllib.parse.quote(segment, safe='')}" for segment in job.split("/"))


def _build_line(build: dict) -> str:
    status = build.get("result") or ("執行中" if build.get("building") else "-")
    parts = [f"#{build.get('number')}", status]
    if build.get("timestamp"):
        moment = datetime.fromtimestamp(build["timestamp"] / 1000, UTC)
        parts.append(moment.strftime("%Y-%m-%dT%H:%M:%SZ"))
    if "duration" in build and not build.get("building"):
        parts.append(f"{int(build['duration']) // 1000}s")
    return "  ".join(parts)
