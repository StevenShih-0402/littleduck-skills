# .claude/skills/ops-gateway/lib/ldops_gateway/services.py
# 外部服務目標（GitHub、GitLab、Woodpecker、Cloudflare、Jenkins、R2）：各服務以規則表分級，網關補上設定的範圍參數（自帶即拒絕），秘密值只能經 stdin 注入。
import os
import re
from collections.abc import Callable
from dataclasses import dataclass

from .config import ServiceConfig
from .runners import LocalRunner, Runner, RunResult
from .service_api import GITHUB_API, GITLAB_API, ApiPolicy
from .targets import Target
from .tiers import Classification, Tier, matches_extra_l2, parse_extra_l2, unmatched

SCOPE_FLAG = "flag"  # 以旗標補上範圍（例：--repo acme/myapp）
SCOPE_POSITIONAL = "positional"  # 以第一個位置參數補上範圍（woodpecker pipeline 系列）
SCOPE_NONE = "none"  # 不補範圍（api 改由端點檢查範圍，cf 由內建 client 帶 zone）

WOODPECKER_STDIN = "@/dev/stdin"
_WORD_RE = re.compile(r"^[a-z][a-z-]*$")


@dataclass(frozen=True)
class Rule:
    """一條服務指令規則：argv[1:] 以 words 開頭時套用。"""

    words: tuple[str, ...]
    tier: Tier
    reason: str
    scope: str = SCOPE_FLAG
    max_positionals: int | None = None  # words 之後 Agent 可帶的位置參數數量；None 為不限
    secret_setter: bool = False  # 可經 stdin 收秘密值
    min_positionals: int = 0  # 少於此數時不算唯讀（例：glab ci trace 不帶 job 會進互動選單），分級調為 L2
    missing_reason: str = ""  # 位置參數不足時的 L2 理由
    # 檢查位置參數會不會繞過範圍（例：PR URL 自帶 repo）；回傳空字串表示通過，否則為說明
    positional_check: Callable[[list[str]], str] | None = None
    # 此指令專用的帶值旗標；None 時用服務共用的表（同一個短旗標在不同子指令語意不同，例：glab 的 -p）
    value_options: tuple[str, ...] | None = None


def _r(words: str, tier: Tier, reason: str, **kwargs) -> Rule:
    return Rule(tuple(words.split()), tier, reason, **kwargs)


L0, L1, L2, FORBIDDEN = Tier.L0, Tier.L1, Tier.L2, Tier.FORBIDDEN


class ServiceTarget(Target):
    """以本機 CLI 操作的外部服務；子類別只提供規則表與旗標名稱。"""

    program = ""
    token_variable = ""  # CLI 讀取 token 的標準環境變數
    scope_flag = "--repo"
    scope_options: tuple[str, ...] = ()  # Agent 不能自帶的範圍旗標
    value_options: tuple[str, ...] = ()  # 帶值的旗標（計算位置參數時略過其值）
    secret_options: tuple[str, ...] = ()  # 秘密值旗標（只在 secret_setter 規則上檢查）
    rules: tuple[Rule, ...] = ()
    supported_note = ""  # 非空時，比對不到規則的指令視為不支援
    api_policy: ApiPolicy | None = None  # 有設定時，<program> api 改由它檢查範圍與分級
    builtin_client = False  # True 時由網關內建 client 執行，不需要外部 CLI

    def __init__(self, service: ServiceConfig, extra_l2: tuple[str, ...] = ()):
        self.service = service
        self.name = service.name
        self._extra_l2 = parse_extra_l2(extra_l2)

    # ---------- 分級 ----------

    def classify(self, argv: list[str]) -> Classification:
        rule = self.match(argv)
        if rule is not None and rule.tier is FORBIDDEN:
            return Classification(FORBIDDEN, rule.reason)
        if self._is_api(argv):
            result = self.api_policy.classify(argv, self.service)
        elif rule is None:
            result = unmatched(argv)
        elif len(self.positionals(argv, rule)) < rule.min_positionals:
            result = Classification(max(rule.tier, L2), rule.missing_reason)
        else:
            result = Classification(rule.tier, rule.reason)
        if result.tier < L2 and matches_extra_l2(self._extra_l2, argv):
            return Classification(L2, "符合設定檔 [policy] extra_l2，調為 L2")
        return result

    def match(self, argv: list[str]) -> Rule | None:
        if not argv or argv[0] != self.program:
            return None
        candidates = [r for r in self.rules if tuple(argv[1 : 1 + len(r.words)]) == r.words]
        return max(candidates, key=lambda r: len(r.words), default=None)

    # ---------- 範圍與歸屬 ----------

    def problem(self, argv: list[str]) -> str:
        if not argv or argv[0] != self.program:
            first = argv[0] if argv else "（空）"
            return f"「{first}」不屬於 {self.name}（{self.name} 的指令以 {self.program} 開頭）"
        option = next((o for o in self.scope_options if find_option(argv, (o,))[0]), None)
        if option:
            return f"範圍由設定檔決定（{self.service.scope}），不能自帶 {option}"
        if self._is_api(argv):
            return self.api_policy.problem(argv, self.service)
        rule = self.match(argv)
        if rule is None and self.supported_note:
            return self.supported_note
        if rule is not None and rule.secret_setter:
            # 秘密指令先檢查秘密值，多餘的位置參數才不會落到下方會列出參數內容的範圍訊息
            secret_problem = self.secret_value_problem(argv)
            if secret_problem:
                return secret_problem
        if rule is not None and rule.max_positionals is not None:
            extra = self.positionals(argv, rule)
            if len(extra) > rule.max_positionals:
                return f"範圍由設定檔決定（{self.service.scope}），不能自帶 repo 或多餘的位置參數：{' '.join(extra)}"
        if rule is not None and rule.positional_check is not None:
            note = rule.positional_check(self.positionals(argv, rule))
            if note:
                return f"範圍由設定檔決定（{self.service.scope}），{note}"
        return ""

    def _is_api(self, argv: list[str]) -> bool:
        return self.api_policy is not None and argv[1:2] == ["api"]

    def positionals(self, argv: list[str], rule: Rule) -> list[str]:
        value_options = self.value_options if rule.value_options is None else rule.value_options
        out, skip = [], False
        for token in argv[1 + len(rule.words) :]:
            if skip:
                skip = False
                continue
            if token.startswith("-"):
                skip = token in value_options
                continue
            out.append(token)
        return out

    def prepare(self, argv: list[str]) -> list[str]:
        rule = self.match(argv)
        style = rule.scope if rule is not None else self.unmatched_scope(argv)
        if style == SCOPE_NONE:
            return list(argv)
        index = 1 + (len(rule.words) if rule is not None else _leading_words(argv))
        insert = [self.scope_flag, self.service.scope] if style == SCOPE_FLAG else [self.service.scope]
        return argv[:index] + insert + argv[index:]

    def unmatched_scope(self, argv: list[str]) -> str:
        return SCOPE_NONE if argv[1:2] == ["api"] else SCOPE_FLAG

    # ---------- 秘密 ----------

    def accepts_stdin_secret(self, argv: list[str]) -> bool:
        rule = self.match(argv)
        return rule is not None and rule.secret_setter

    def secret_value_problem(self, argv: list[str]) -> str:
        rule = self.match(argv)
        if rule is None or not rule.secret_setter:
            return ""
        if rule.max_positionals is not None and len(self.positionals(argv, rule)) > rule.max_positionals:
            # 多出來的位置參數視為秘密值，訊息只說數量、不列出內容
            names = (
                "秘密名稱以 --name 指定，不能帶位置參數" if rule.max_positionals == 0 else "只能帶秘密名稱一個位置參數"
            )
            return f"{names}；秘密值一律以 stdin_secret 引用 services.env 的名稱"
        for option in self.secret_options:
            found, value = find_option(argv, (option,))
            if found and not self.allowed_secret_value(option, value):
                return f"{option} 不能帶秘密值；秘密一律以 stdin_secret 引用 services.env 的名稱"
        return ""

    def allowed_secret_value(self, option: str, value: str | None) -> bool:
        return False

    # ---------- 執行 ----------

    def environment(self) -> dict[str, str]:
        env = {}
        token_env = self.service.token_env
        if token_env and self.token_variable and os.environ.get(token_env):
            env[self.token_variable] = os.environ[token_env]
        return env

    def environment_for(self, argv: list[str]) -> dict[str, str]:
        """執行這個指令時帶入的環境變數；預設與 argv 無關。"""
        return self.environment()

    def preflight(self) -> str:
        missing = next((name for name in self.service.credential_envs if not os.environ.get(name)), None)
        if missing:
            return f"環境變數 {missing} 未設定（{self.name} 的憑證）"
        return ""

    def runner(self) -> Runner:
        return LocalRunner()

    def run(self, argv: list[str], stdin_data: bytes | None = None) -> tuple[RunResult, list[str]]:
        executed = self.prepare(argv)
        return self.runner().run(executed, extra_env=self.environment_for(argv), stdin_data=stdin_data), executed

    def digest_fields(self) -> dict:
        return {"name": self.name, "scope": self.service.scope, "token_env": self.service.token_env}


# 秘密指令專用的帶值旗標（依 gh、glab 1.135.0 的 --help）；只列確定帶值的旗標，布林旗標誤列會讓名稱被吃掉、值溜過
_GH_SECRET_SET_VALUE_OPTIONS = (
    "--app",
    "-a",
    "--body",
    "-b",
    "--env",
    "-e",
    "--env-file",
    "-f",
    "--repos",
    "-r",
    "--visibility",
    "-v",
)
_GLAB_VARIABLE_VALUE_OPTIONS = ("--description", "-d", "--scope", "-s", "--type", "-t", "--value", "-v")


def _no_url(positionals: list[str]) -> str:
    """PR URL 會以自己的 repo 蓋過網關補上的 --repo，一律不收。"""
    urls = [p for p in positionals if "://" in p]
    return f"不能以 URL 指定 PR：{' '.join(urls)}" if urls else ""


class GithubService(ServiceTarget):
    program = "gh"
    token_variable = "GH_TOKEN"
    scope_options = ("--repo", "-R", "--org", "-o", "--user", "-u")
    value_options = (
        "--limit",
        "-L",
        "--branch",
        "-b",
        "--workflow",
        "-w",
        "--json",
        "--env",
        "-e",
        "--app",
        "-a",
        "--state",
        "-s",
        "--search",
        "-S",
        "--label",
        "-l",
        "--author",
        "-A",
        "--assignee",
        "--base",
        "-B",
        "--head",
        "-H",
        "--jq",
        "-q",
        "--template",
        "-t",
        "--order",
        "-O",
    )
    secret_options = ("--body", "-b", "--env-file", "-f")
    api_policy = GITHUB_API
    rules = (
        _r("secret list", L0, "列出 secret 名稱（不含值）"),
        _r("variable list", L0, "列出 Actions 變數"),
        _r("run list", L0, "列出 workflow 執行紀錄"),
        _r("run view", L0, "檢視 workflow 執行結果"),
        _r("workflow list", L0, "列出 workflow"),
        _r("workflow view", L0, "檢視 workflow"),
        _r("pr list", L0, "列出 pull request", max_positionals=0, positional_check=_no_url),
        _r("pr view", L0, "檢視 pull request", max_positionals=1, positional_check=_no_url),
        _r("release list", L0, "列出 Release", max_positionals=0),
        _r("release view", L0, "檢視 Release", max_positionals=1),
        _r("workflow run", L1, "觸發 workflow_dispatch，可重複執行"),
        _r("run rerun", L1, "重新執行 workflow"),
        _r("run cancel", L1, "取消執行中的 workflow"),
        _r(
            "secret set",
            L2,
            "設定 secret 會改變 CI 設定",
            max_positionals=1,
            secret_setter=True,
            value_options=_GH_SECRET_SET_VALUE_OPTIONS,
        ),
        _r("secret delete", L2, "刪除 secret"),
        _r("variable set", L2, "設定 Actions 變數"),
        _r("variable delete", L2, "刪除 Actions 變數"),
        _r("repo delete", FORBIDDEN, "gh repo delete 會刪除整個 repository"),
        _r("repo archive", FORBIDDEN, "gh repo archive 會封存整個 repository"),
    )

    def environment(self) -> dict[str, str]:
        # GH_REPO 讓 gh api 這類不吃 --repo 的指令也以設定的 repo 為預設
        return {"GH_REPO": self.service.repo, **super().environment()}

    # ---------- extra_repos：--repo 只能選設定的 repo ----------

    def problem(self, argv: list[str]) -> str:
        chosen = self._repo_choice(argv)
        if chosen is None:
            return super().problem(argv)
        if not chosen:
            return f"範圍由設定檔決定，--repo／-R 只能是其中之一：{'、'.join(self.service.repos)}"
        return super().problem(_without_repo(argv))

    def classify(self, argv: list[str]) -> Classification:
        result = super().classify(_without_repo(argv) if self._repo_choice(argv) else argv)
        readonly = self._readonly_target(argv)
        if readonly and result.tier is not L0 and result.tier is not FORBIDDEN:
            return Classification(
                FORBIDDEN, f"{readonly} 設定為唯讀（readonly_repos），只允許 L0；此指令為 {result.tier.label}"
            )
        return result

    def secret_value_problem(self, argv: list[str]) -> str:
        # 已選定的 --repo 值不是秘密值，拿掉後再數位置參數
        return super().secret_value_problem(_without_repo(argv) if self._repo_choice(argv) else argv)

    def prepare(self, argv: list[str]) -> list[str]:
        # 已選定清單內的 repo 就照原樣執行，不再補主 repo
        return list(argv) if self._repo_choice(argv) else super().prepare(argv)

    def environment_for(self, argv: list[str]) -> dict[str, str]:
        return {**self.environment(), "GH_REPO": self._repo_choice(argv) or self.service.repo}

    def digest_fields(self) -> dict:
        fields = super().digest_fields()
        # 只在有設定時加入，未設定的服務雜湊與先前版本相同（既有核准不失效）
        if self.service.extra_repos:
            fields["extra_repos"] = list(self.service.extra_repos)
        if self.service.packages:
            fields["packages"] = list(self.service.packages)
        if self.service.readonly_repos:
            fields["readonly_repos"] = list(self.service.readonly_repos)
        return fields

    def _readonly_target(self, argv: list[str]) -> str:
        """指令的對象 repo 在 readonly_repos 內時回傳該 repo（設定中的寫法），否則回傳空字串。"""
        if not self.service.readonly_repos or argv[:1] != [self.program]:
            return ""
        if self._is_api(argv):
            chosen = _api_repo(self.api_policy, argv)
        else:
            chosen = self._repo_choice(argv) or self.service.repo
        return next((r for r in self.service.readonly_repos if r.lower() == chosen.lower()), "")

    def _repo_choice(self, argv: list[str]) -> str | None:
        """設定了 extra_repos 且 argv 帶 --repo／-R 時：值在清單內回傳該 repo，不合規回傳空字串；其餘回傳 None。"""
        if not self.service.extra_repos or argv[:1] != [self.program]:
            return None
        values = _repo_values(argv)
        if not values:
            return None
        if len(values) != 1 or not values[0]:
            return ""
        return next((r for r in self.service.repos if r.lower() == values[0].lower()), "")


class GitlabService(ServiceTarget):
    program = "glab"
    token_variable = "GITLAB_TOKEN"
    scope_options = ("--repo", "-R", "--group", "-g")
    value_options = (
        "--per-page",
        "-P",
        "--page",
        "-p",
        "--branch",
        "-b",
        "--scope",
        "-s",
        "--type",
        "-t",
        "--pipeline-id",
        "--output",
        "-F",
    )
    secret_options = ("--value", "-v")
    api_policy = GITLAB_API
    rules = (
        _r("variable list", L0, "列出 CI/CD 變數名稱"),
        _r("ci list", L0, "列出 pipeline"),
        _r("ci get", L0, "檢視 pipeline"),
        _r(
            "ci trace",
            L0,
            "讀取 job log（輸出經遮罩並截斷）",
            max_positionals=1,
            min_positionals=1,
            missing_reason="glab ci trace 需指定 job，不指定會進互動選單",
        ),
        _r("schedule list", L0, "列出 pipeline 排程"),
        _r("ci run", L1, "觸發 pipeline，可重複執行"),
        _r("ci retry", L1, "重新執行 job"),
        _r(
            "variable set",
            L2,
            "設定 CI/CD 變數",
            max_positionals=1,
            secret_setter=True,
            value_options=_GLAB_VARIABLE_VALUE_OPTIONS,
        ),
        _r(
            "variable update",
            L2,
            "更新 CI/CD 變數",
            max_positionals=1,
            secret_setter=True,
            value_options=_GLAB_VARIABLE_VALUE_OPTIONS,
        ),
        _r("variable delete", L2, "刪除 CI/CD 變數"),
        _r("repo delete", FORBIDDEN, "glab repo delete 會刪除整個專案"),
        _r("repo archive", FORBIDDEN, "glab repo archive 會封存整個專案"),
    )


class WoodpeckerService(ServiceTarget):
    program = "woodpecker-cli"
    token_variable = "WOODPECKER_TOKEN"
    scope_flag = "--repository"
    scope_options = ("--repository", "--repo")
    value_options = (
        "--name",
        "--value",
        "--event",
        "--image",
        "--format",
        "--output",
        "--branch",
        "--status",
        "--limit",
        "--before",
        "--after",
        "--param",
        "-p",
    )
    secret_options = ("--value",)
    rules = (
        _r("repo secret ls", L0, "列出 secret 名稱", max_positionals=0),
        _r("repo secret show", L0, "檢視 secret 設定（不含值）", max_positionals=0),
        _r("repo show", L0, "檢視 repository 設定", max_positionals=0, scope=SCOPE_POSITIONAL),
        _r("pipeline ls", L0, "列出 pipeline", max_positionals=0, scope=SCOPE_POSITIONAL),
        _r("pipeline last", L0, "檢視最新 pipeline", max_positionals=0, scope=SCOPE_POSITIONAL),
        _r("pipeline show", L0, "檢視 pipeline", max_positionals=1, scope=SCOPE_POSITIONAL),
        _r("pipeline ps", L0, "列出 pipeline 步驟", max_positionals=1, scope=SCOPE_POSITIONAL),
        _r("pipeline start", L1, "重新啟動 pipeline，可重複執行", max_positionals=1, scope=SCOPE_POSITIONAL),
        _r("pipeline stop", L1, "停止執行中的 pipeline", max_positionals=1, scope=SCOPE_POSITIONAL),
        _r("repo secret add", L2, "新增 secret", max_positionals=0, secret_setter=True),
        _r("repo secret update", L2, "更新 secret", max_positionals=0, secret_setter=True),
        _r("repo secret rm", L2, "刪除 secret", max_positionals=0),
        _r("repo rm", FORBIDDEN, "woodpecker-cli repo rm 會移除整個 repository"),
        _r("pipeline purge", FORBIDDEN, "pipeline purge 會永久刪除 pipeline 紀錄"),
    )

    def unmatched_scope(self, argv: list[str]) -> str:
        # 不認得的指令不知道範圍要放哪裡，不補（一律 L2，由 user 逐步核准）
        return SCOPE_NONE

    def accepts_stdin_secret(self, argv: list[str]) -> bool:
        # woodpecker-cli 沒有 stdin 選項，以 --value @/dev/stdin 讀取
        return super().accepts_stdin_secret(argv) and find_option(argv, ("--value",))[1] == WOODPECKER_STDIN

    def allowed_secret_value(self, option: str, value: str | None) -> bool:
        return value == WOODPECKER_STDIN


class CloudflareService(ServiceTarget):
    """Cloudflare：由網關內建 client 執行（不經外部 CLI），zone 由設定決定。"""

    program = "cf"
    builtin_client = True
    scope_options = ("--zone", "--zone-id")
    rules = (
        _r("dns list", L0, "列出 DNS 記錄", scope=SCOPE_NONE),
        _r("dns create", L2, "新增 DNS 記錄", scope=SCOPE_NONE),
        _r("dns delete", L2, "刪除 DNS 記錄", scope=SCOPE_NONE),
        _r("zone delete", FORBIDDEN, "刪除 zone 會移除整個網域的設定", scope=SCOPE_NONE),
    )
    supported_note = "cf 只支援 dns list、dns create、dns delete"

    def environment(self) -> dict[str, str]:
        return {}

    def run(self, argv: list[str], stdin_data: bytes | None = None) -> tuple[RunResult, list[str]]:
        from .cloudflare import CloudflareRunner

        token = os.environ.get(self.service.token_env, "")
        return CloudflareRunner(self.service.zone, token).run(argv), list(argv)


class JenkinsService(ServiceTarget):
    """Jenkins：由網關內建 REST client 執行（不需要 Java），只能碰設定的 jobs；伺服器網址由設定決定。"""

    program = "jk"
    builtin_client = True
    scope_options = ("--url", "--server")
    value_options = ("--param",)
    rules = (
        _r("job list", L0, "列出設定的 job 與最新 build", scope=SCOPE_NONE, max_positionals=0),
        _r(
            "build list",
            L0,
            "列出 job 的 build",
            scope=SCOPE_NONE,
            max_positionals=1,
            min_positionals=1,
            missing_reason="jk build list 需指定 job",
        ),
        _r(
            "build show",
            L0,
            "檢視 build 結果",
            scope=SCOPE_NONE,
            max_positionals=2,
            min_positionals=1,
            missing_reason="jk build show 需指定 job",
        ),
        _r(
            "build log",
            L0,
            "讀取 console log（輸出經遮罩並截斷）",
            scope=SCOPE_NONE,
            max_positionals=2,
            min_positionals=2,
            missing_reason="jk build log 需指定 job 與 build 編號（或 last）",
        ),
        _r(
            "build trigger",
            L1,
            "觸發 job，可重複執行",
            scope=SCOPE_NONE,
            max_positionals=1,
            min_positionals=1,
            missing_reason="jk build trigger 需指定 job",
        ),
        _r(
            "build stop",
            L2,
            "停止執行中的 build",
            scope=SCOPE_NONE,
            max_positionals=2,
            min_positionals=2,
            missing_reason="jk build stop 需指定 job 與 build 編號",
        ),
        _r("job delete", FORBIDDEN, "刪除 job 會移除整個 job 與建置紀錄", scope=SCOPE_NONE),
    )
    supported_note = "jk 只支援 job list、build list|show|log|trigger|stop（credentials 不提供）"

    def problem(self, argv: list[str]) -> str:
        problem = super().problem(argv)
        rule = self.match(argv)
        if problem or rule is None or rule.tier is FORBIDDEN:
            return problem
        positionals = self.positionals(argv, rule)
        if positionals and positionals[0] not in self.service.jobs:
            return f"範圍由設定檔決定，job 只能是 {'、'.join(self.service.jobs)}：{positionals[0]}"
        build = positionals[1] if len(positionals) > 1 else "last"
        if not (build == "last" or build.isdigit()):
            return f"build 只能是編號或 last：{build}"
        return ""

    def environment(self) -> dict[str, str]:
        return {}

    def run(self, argv: list[str], stdin_data: bytes | None = None) -> tuple[RunResult, list[str]]:
        from .jenkins import JenkinsRunner

        user = os.environ.get(self.service.user_env, "")
        token = os.environ.get(self.service.token_env, "")
        return JenkinsRunner(self.service.url, self.service.jobs, user, token).run(argv), list(argv)

    def digest_fields(self) -> dict:
        return {**super().digest_fields(), "jobs": list(self.service.jobs), "user_env": self.service.user_env}


R2_REMOTE = "ldops_r2"  # 只存在於環境變數的 rclone remote（不讀使用者的 rclone.conf）
_R2_ENV_PREFIX = "RCLONE_CONFIG_LDOPS_R2_"
_R2_VALUE_OPTIONS = ("--max-depth", "--include", "--exclude")
# 列表類（L0）指令可帶的旗標；其他旗標會讓分級調為 L2
_R2_READ_OPTIONS = frozenset(
    {*_R2_VALUE_OPTIONS, "-R", "--recursive", "--human-readable", "--files-only", "--dirs-only", "--json"}
)
# 沒有指定路徑就會作用在整個 bucket 的指令
_R2_WHOLE_BUCKET = ("delete", "rmdir", "rmdirs")


class R2Service(ServiceTarget):
    """Cloudflare R2：以 rclone 操作設定的 bucket；remote 由網關以環境變數組出，Agent 只寫 bucket 內的相對路徑。"""

    program = "rclone"
    scope_options = ("--config",)
    value_options = _R2_VALUE_OPTIONS
    rules = (
        _r("ls", L0, "列出物件", scope=SCOPE_NONE, max_positionals=1),
        _r("lsl", L0, "列出物件與大小、時間", scope=SCOPE_NONE, max_positionals=1),
        _r("lsf", L0, "列出物件名稱", scope=SCOPE_NONE, max_positionals=1),
        _r("lsjson", L0, "以 JSON 列出物件", scope=SCOPE_NONE, max_positionals=1),
        _r("size", L0, "計算物件數量與總大小", scope=SCOPE_NONE, max_positionals=1),
        _r(
            "deletefile",
            L2,
            "刪除單一物件",
            scope=SCOPE_NONE,
            max_positionals=1,
            min_positionals=1,
            missing_reason="rclone deletefile 需指定物件路徑",
        ),
        _r(
            "delete",
            L2,
            "刪除路徑下的物件",
            scope=SCOPE_NONE,
            max_positionals=1,
            min_positionals=1,
            missing_reason="rclone delete 需指定路徑",
        ),
        _r("purge", FORBIDDEN, "rclone purge 會刪除整個路徑與其下所有物件", scope=SCOPE_NONE),
    )

    def classify(self, argv: list[str]) -> Classification:
        sub = argv[1] if argv[:1] == [self.program] and len(argv) > 1 else ""
        if sub in _R2_WHOLE_BUCKET and all(_is_bucket_root(p) for p in self._paths(argv)):
            return Classification(FORBIDDEN, f"rclone {sub} 沒有指定路徑，會作用在整個 bucket（{self.service.bucket}）")
        result = super().classify(argv)
        option = self._non_read_option(argv)
        if result.tier is L0 and option:
            return Classification(L2, f"rclone {sub} 帶了非唯讀旗標 {option}")
        return result

    def problem(self, argv: list[str]) -> str:
        problem = super().problem(argv)
        if problem:
            return problem
        if len(argv) < 2:
            return "rclone 需要子指令（例：rclone lsl db/）"
        option = next((t for t in argv[2:] if t.startswith("--s3-")), None)
        if option:
            return f"範圍由設定檔決定（{self.service.bucket}），不能自帶 {option.split('=', 1)[0]}"
        bad = next((p for p in self._paths(argv) if not _is_bucket_path(p)), None)
        if bad is not None:
            return f"範圍由設定檔決定，路徑只能是 bucket（{self.service.bucket}）內的相對路徑：{bad}"
        return ""

    def prepare(self, argv: list[str]) -> list[str]:
        out, skip, replaced = list(argv[:2]), False, False
        for token in argv[2:]:
            if skip:
                skip = False
                out.append(token)
            elif token.startswith("-"):
                skip = token in self.value_options
                out.append(token)
            else:
                out.append(self._remote_path(token))
                replaced = True
        if not replaced and self.match(argv) is not None:
            out.insert(2, self._remote_path(""))
        return out

    def environment(self) -> dict[str, str]:
        service = self.service
        return {
            "RCLONE_CONFIG": "/dev/null",
            f"{_R2_ENV_PREFIX}TYPE": "s3",
            f"{_R2_ENV_PREFIX}PROVIDER": "Cloudflare",
            f"{_R2_ENV_PREFIX}ENDPOINT": f"https://{service.account_id}.r2.cloudflarestorage.com",
            f"{_R2_ENV_PREFIX}ACCESS_KEY_ID": os.environ.get(service.access_key_env, ""),
            f"{_R2_ENV_PREFIX}SECRET_ACCESS_KEY": os.environ.get(service.secret_key_env, ""),
        }

    def digest_fields(self) -> dict:
        service = self.service
        return {
            "name": self.name,
            "scope": service.bucket,
            "account_id": service.account_id,
            "access_key_env": service.access_key_env,
            "secret_key_env": service.secret_key_env,
        }

    def _paths(self, argv: list[str]) -> list[str]:
        out, skip = [], False
        for token in argv[2:]:
            if skip:
                skip = False
            elif token.startswith("-"):
                skip = token in self.value_options
            else:
                out.append(token)
        return out

    def _non_read_option(self, argv: list[str]) -> str:
        skip = False
        for token in argv[2:]:
            if skip:
                skip = False
                continue
            if token.startswith("-"):
                name = token.split("=", 1)[0]
                if name not in _R2_READ_OPTIONS:
                    return name
                skip = token in self.value_options
        return ""

    def _remote_path(self, path: str) -> str:
        base = f"{R2_REMOTE}:{self.service.bucket}"
        return base if _is_bucket_root(path) else f"{base}/{path}"


def _is_bucket_root(path: str) -> bool:
    return path.strip("/") in ("", ".")


def _is_bucket_path(path: str) -> bool:
    """bucket 內的相對路徑：不含 remote（:）、不以 / 開頭、沒有 .. 區段。"""
    return ":" not in path and not path.startswith("/") and ".." not in path.split("/")


SERVICE_CLASSES: dict[str, type[ServiceTarget]] = {
    "github": GithubService,
    "gitlab": GitlabService,
    "woodpecker": WoodpeckerService,
    "cloudflare": CloudflareService,
    "jenkins": JenkinsService,
    "r2": R2Service,
}

# 需要外部 CLI 的服務（doctor 檢查用）；cloudflare 與 jenkins 用網關內建的 client
SERVICE_PROGRAMS = {name: cls.program for name, cls in SERVICE_CLASSES.items() if not cls.builtin_client}
# 會存放 secret 的服務（secret check 用）與列出名稱的唯讀指令
SECRET_LIST_COMMANDS = {
    "github": ["gh", "secret", "list"],
    "gitlab": ["glab", "variable", "list"],
    "woodpecker": ["woodpecker-cli", "repo", "secret", "ls"],
}


def service_target(service: ServiceConfig, extra_l2: tuple[str, ...] = ()) -> ServiceTarget:
    return SERVICE_CLASSES[service.name](service, extra_l2)


def find_option(argv: list[str], names: tuple[str, ...]) -> tuple[bool, str | None]:
    """argv 是否帶某個旗標，以及它的值（支援 --x v、--x=v、-xv 寫法）。"""
    for i, token in enumerate(argv):
        if token == "--":
            break
        for name in names:
            if token == name:
                return True, argv[i + 1] if i + 1 < len(argv) else None
            if name.startswith("--") and token.startswith(name + "="):
                return True, token[len(name) + 1 :]
            if not name.startswith("--") and not token.startswith("--") and token.startswith(name) and len(token) > 2:
                return True, token[len(name) :]
    return False, None


def _repo_values(argv: list[str]) -> list[str | None]:
    """argv 中每一個 --repo／-R 的值（--repo x、--repo=x、-R x、-Rx）；沒帶值時為 None。"""
    values: list[str | None] = []
    for i, token in enumerate(argv):
        if token == "--":
            break
        if token in ("--repo", "-R"):
            values.append(argv[i + 1] if i + 1 < len(argv) else None)
        elif token.startswith("--repo="):
            values.append(token[len("--repo=") :])
        elif token.startswith("-R") and len(token) > 2:
            values.append(token[2:])
    return values


def _api_repo(policy: ApiPolicy, argv: list[str]) -> str:
    """gh api 端點 repos/<owner>/<name>/… 指向的 repo；不是 repo 端點時回傳空字串。"""
    positionals = policy.parse(argv).positionals
    if len(positionals) != 1:
        return ""
    parts = positionals[0].split("?", 1)[0].lstrip("/").split("/")
    return "/".join(parts[1:3]) if len(parts) >= 3 and parts[0].lower() == "repos" else ""


def _without_repo(argv: list[str]) -> list[str]:
    """去掉 --repo／-R 與它的值（分級與範圍檢查改看其餘參數）。"""
    out, skip = [], False
    for token in argv:
        if skip:
            skip = False
        elif token in ("--repo", "-R"):
            skip = True
        elif not (token.startswith("--repo=") or (token.startswith("-R") and len(token) > 2)):
            out.append(token)
    return out


def _leading_words(argv: list[str]) -> int:
    count = 0
    for token in argv[1:3]:
        if not _WORD_RE.match(token):
            break
        count += 1
    return count
