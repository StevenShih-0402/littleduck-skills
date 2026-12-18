# .claude/skills/ops-gateway/lib/ldops_gateway/service_api.py
# gh api／glab api 的範圍與分級（策略物件）：端點必須落在設定的 repo（或 GHCR package）底下，否則拒絕；白名單端點只帶唯讀旗標時為 L0，刪除整個 package 為禁止，其餘 L2。
import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

from .config import ServiceConfig
from .tiers import Classification, Tier

_METHOD_OPTIONS = ("-X", "--method")


@dataclass(frozen=True)
class ParsedApi:
    """api 之後的參數拆成端點（位置參數）與旗標。"""

    positionals: tuple[str, ...]
    options: tuple[tuple[str, str | None], ...]  # (旗標名稱, 值)；不帶值的旗標值為 None


@dataclass(frozen=True)
class ApiScope:
    """一個允許的端點前綴與它的唯讀白名單。"""

    prefix: str  # 例：repos/acme/myapp、users/acme/packages/container/myapp
    readable: tuple[str, ...]  # 前綴之後的尾段（正規表示式，整段比對）；"" 代表前綴本身
    forbid_root_delete: bool = False  # 對前綴本身 DELETE 為禁止（例：刪除整個 package）


# 設定的 repo 與 package → 允許的端點前綴
ScopeSource = Callable[[tuple[str, ...], tuple[str, ...]], list[ApiScope]]


@dataclass(frozen=True)
class ApiPolicy:
    """一個服務 api 指令的規則：允許的端點前綴、placeholder 辨識與旗標分類。"""

    program: str
    scopes: ScopeSource
    placeholder: re.Pattern  # 端點區段符合即視為 placeholder
    value_options: frozenset[str]  # 會吃下一個參數當值的旗標（用來正確找出端點）
    read_options: frozenset[str]  # 唯讀旗標；-X／--method 另外檢查只能是 GET
    case_insensitive: bool = False  # GitHub 的 owner／repo 不分大小寫

    # ---------- 解析 ----------

    def parse(self, argv: list[str]) -> ParsedApi:
        positionals, options = [], []
        tokens = argv[2:]
        i = 0
        while i < len(tokens):
            token = tokens[i]
            i += 1
            if token == "--":
                positionals.extend(tokens[i:])
                break
            if not token.startswith("-") or token == "-":
                positionals.append(token)
                continue
            if token.startswith("--") and "=" in token:
                name, value = token.split("=", 1)
            elif not token.startswith("--") and len(token) > 2 and token[:2] in self.value_options:
                name, value = token[:2], token[2:]
            elif token in self.value_options:
                name, value = token, tokens[i] if i < len(tokens) else None
                i += 1
            else:
                name, value = token, None
            options.append((name, value))
        return ParsedApi(tuple(positionals), tuple(options))

    # ---------- 範圍 ----------

    def problem(self, argv: list[str], scope: ServiceConfig | str) -> str:
        """範圍問題（非空即拒絕）：自帶 --hostname、端點不唯一、placeholder 或 graphql、不在設定的範圍底下。

        scope 為服務設定（含 extra_repos 與 packages），或單一 repo 字串。
        """
        parsed = self.parse(argv)
        if any(name == "--hostname" for name, _ in parsed.options):
            return f"{self.program} api 不能自帶 --hostname，主機由 CLI 登入狀態決定"
        if len(parsed.positionals) != 1:
            return f"{self.program} api 必須剛好帶一個端點"
        scopes = self._scopes(scope)
        path = self._path(parsed.positionals[0])
        if path.split("/", 1)[0] == "graphql" or any(self.placeholder.search(s) for s in path.split("/")):
            return f"{self.program} api 不能使用 graphql 或 placeholder，端點要寫出設定的 repo：{scopes[0].prefix}"
        if self._locate(path, scopes) is None:
            allowed = "、".join(s.prefix for s in scopes)
            return f"範圍由設定檔決定（{_scope_names(scope)}），{self.program} api 的端點必須在 {allowed} 底下"
        return ""

    def _scopes(self, scope: ServiceConfig | str) -> list[ApiScope]:
        if isinstance(scope, str):
            return self.scopes((scope,), ())
        return self.scopes(scope.repos, scope.packages)

    def _path(self, endpoint: str) -> str:
        return endpoint.split("?", 1)[0].lstrip("/")

    def _locate(self, path: str, scopes: list[ApiScope]) -> tuple[ApiScope, str] | None:
        """端點落在某個前綴底下時回傳 (該前綴, 前綴之後的尾段)；"" 為前綴本身。都不在時回傳 None。"""
        candidate = re.sub(r"%2f", "%2F", path, flags=re.IGNORECASE)
        if self.case_insensitive:
            candidate = candidate.lower()
        for scope in scopes:
            prefix = scope.prefix.lower() if self.case_insensitive else scope.prefix
            if candidate == prefix:
                return scope, ""
            if candidate.startswith(prefix + "/"):
                return scope, path[len(prefix) + 1 :].strip("/")
        return None

    # ---------- 分級 ----------

    def classify(self, argv: list[str], scope: ServiceConfig | str) -> Classification:
        problem = self.problem(argv, scope)
        if problem:
            return Classification(Tier.L2, problem)
        parsed = self.parse(argv)
        located = self._locate(self._path(parsed.positionals[0]), self._scopes(scope))
        api_scope, tail = located
        method, write_option = "GET", ""
        for name, value in parsed.options:
            if name in _METHOD_OPTIONS:
                method = (value or "").upper()
            elif name not in self.read_options and not write_option:
                write_option = name
        if method == "DELETE" and tail == "" and api_scope.forbid_root_delete:
            return Classification(Tier.FORBIDDEN, f"刪除整個 package（{api_scope.prefix}）會移除所有版本")
        if method != "GET":
            return Classification(Tier.L2, f"{self.program} api 的 method 不是 GET")
        if write_option:
            return Classification(Tier.L2, f"{self.program} api 帶了非唯讀旗標 {write_option}")
        if not any(re.fullmatch(pattern, tail) for pattern in api_scope.readable):
            return Classification(Tier.L2, f"{self.program} api 的端點不在唯讀白名單內")
        return Classification(Tier.L0, f"{self.program} api 唯讀白名單端點（GET）")


def _scope_names(scope: ServiceConfig | str) -> str:
    if isinstance(scope, str):
        return scope
    return "、".join((*scope.repos, *scope.packages))


# repos/<repo> 之後的唯讀白名單：repo 本身、安全設定與 Release
_GITHUB_REPO_READABLE = (
    "",
    "vulnerability-alerts",
    "automated-security-fixes",
    "releases",
    "releases/latest",
    r"releases/[0-9]+",
    r"releases/[0-9]+/assets",
    r"releases/tags/[^/]+",
)


def _github_scopes(repos: tuple[str, ...], packages: tuple[str, ...]) -> list[ApiScope]:
    scopes = [ApiScope(f"repos/{repo}", _GITHUB_REPO_READABLE) for repo in repos]
    for package in packages:
        owner, name = package.split("/", 1)
        for kind in ("users", "orgs"):
            scopes.append(
                ApiScope(
                    f"{kind}/{owner}/packages/container/{quote(name, safe='')}",
                    ("", "versions", r"versions/[0-9]+"),
                    forbid_root_delete=True,
                )
            )
    return scopes


def _gitlab_scopes(repos: tuple[str, ...], packages: tuple[str, ...]) -> list[ApiScope]:
    return [ApiScope(f"projects/{quote(repo, safe='')}", ("", "pipeline_schedules")) for repo in repos]


GITHUB_API = ApiPolicy(
    program="gh",
    scopes=_github_scopes,
    placeholder=re.compile(r"[{}]"),
    value_options=frozenset(
        {"-X", "--method", "-f", "--raw-field", "-F", "--field", "-H", "--header", "--hostname", "--input"}
        | {"-q", "--jq", "-t", "--template", "-p", "--preview", "--cache"}
    ),
    read_options=frozenset({"-q", "--jq", "-t", "--template", "--paginate", "-i", "--include", "--silent", "--cache"}),
    case_insensitive=True,
)

GITLAB_API = ApiPolicy(
    program="glab",
    scopes=_gitlab_scopes,
    placeholder=re.compile(r"^:"),
    value_options=frozenset(
        {"-X", "--method", "-f", "--raw-field", "-F", "--field", "--form", "-H", "--header", "--hostname", "--input"}
        | {"--output", "--placeholder"}
    ),
    read_options=frozenset({"--paginate", "-i", "--include", "--silent", "--output"}),
)
