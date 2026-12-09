# .claude/skills/ops-gateway/hooks/guard_secrets.py
# guard-secrets.sh 的判斷邏輯：依工具類型檢查檔案路徑或 Bash 指令，碰到秘密路徑或 ssh 類程式就以 exit 2 拒絕。
"""全專案秘密防護 hook。

規則（詳見 docs/ops-agents.md）：
- 檔案工具（Read、Grep、Glob、Edit、Write、NotebookEdit）：目標路徑在 ~/.ssh/ 或
  ~/.config/littleduck/secrets/ 底下、或檔名是 services.env 時拒絕；Grep／Glob 的搜尋根目錄
  是這些目錄的上層時也拒絕。路徑會展開 ~、相對路徑以 hook JSON 的 cwd 為準，並解析 symlink。
- Bash：任一片段在指令位置執行 ssh、scp、sftp、rsync、ssh-add（含包裝指令與 bash -c 內）時拒絕；
  片段文字引用秘密路徑時也拒絕。以 ldops 開頭的片段不檢查。

這是工具層的防護，擋不住刻意混淆的寫法；真正讓金鑰本身拿不到的是 passphrase + ssh-agent。
"""

import json
import os
import re
import shlex
import sys
from pathlib import Path

REMOTE_PROGRAMS = frozenset({"ssh", "scp", "sftp", "rsync", "ssh-add"})
# 包裝指令：後面接的才是真正執行的程式，所以整段剩下的字都要檢查
WRAPPERS = frozenset(
    {
        "env",
        "command",
        "exec",
        "sudo",
        "doas",
        "nohup",
        "time",
        "nice",
        "ionice",
        "timeout",
        "xargs",
        "stdbuf",
        "setsid",
        "builtin",
    }
)
SHELLS = frozenset({"bash", "sh", "zsh", "dash", "ksh"})
# 出現在指令位置但不是程式的關鍵字，略過看下一個字
KEYWORDS = frozenset({"{", "}", "!", "if", "then", "else", "elif", "do", "while", "until", "case"})
SEPARATOR_CHARS = set(";&|()`\n")
FILE_TOOLS = frozenset({"Read", "Edit", "Write", "MultiEdit", "NotebookEdit"})
SEARCH_TOOLS = frozenset({"Grep", "Glob"})
ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
GATEWAY_SUFFIX = ".claude/skills/ops-gateway/bin/ldops"
SECRET_FILE_NAME = "services.env"


class Denied(Exception):
    """拒絕本次工具呼叫，訊息回饋給 Agent。"""


class SecretPaths:
    """受保護的秘密目錄，以目前的 HOME 解析。"""

    def __init__(self, home: Path):
        self.home = home
        self.dirs = [home / ".ssh", home / ".config" / "littleduck" / "secrets"]
        self.resolved = [_resolve(d) for d in self.dirs]
        home_text = re.escape(str(home))
        self._text_patterns = [
            re.compile(r"(~|\$HOME|\$\{HOME\}|" + home_text + r"|/root|/home/[^/\s]+)/\.ssh(/|\b|$)"),
            re.compile(r"\.config/littleduck/secrets"),
            re.compile(re.escape(SECRET_FILE_NAME)),
        ]

    def contains(self, path: Path) -> bool:
        return path.name == SECRET_FILE_NAME or any(_is_within(path, d) for d in self.resolved)

    def is_ancestor_of_secret(self, path: Path) -> bool:
        return any(_is_within(d, path) for d in self.resolved)

    def mentioned_in(self, text: str) -> bool:
        return any(p.search(text) for p in self._text_patterns)


def _resolve(path: Path) -> Path:
    return Path(os.path.realpath(path))


def _is_within(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


class FileToolGuard:
    """檢查檔案工具的目標路徑。"""

    def __init__(self, secrets: SecretPaths, cwd: Path):
        self._secrets = secrets
        self._cwd = cwd

    def check(self, tool: str, tool_input: dict) -> None:
        if tool in FILE_TOOLS:
            for key in ("file_path", "notebook_path"):
                if tool_input.get(key):
                    self._check_target(str(tool_input[key]))
        elif tool in SEARCH_TOOLS:
            self._check_search(tool, tool_input)

    def _absolute(self, raw: str) -> Path:
        path = Path(os.path.expanduser(raw))
        if not path.is_absolute():
            path = self._cwd / path
        return _resolve(path)

    def _check_target(self, raw: str) -> None:
        if self._secrets.contains(self._absolute(raw)):
            raise Denied(f"{raw} 是受保護的秘密路徑")

    def _check_search(self, tool: str, tool_input: dict) -> None:
        root = self._absolute(str(tool_input.get("path") or "."))
        roots = [root]
        pattern = str(tool_input.get("pattern") or "") if tool == "Glob" else ""
        glob_filter = str(tool_input.get("glob") or "")
        for text in (pattern, glob_filter):
            if SECRET_FILE_NAME in text:
                raise Denied(f"不能搜尋 {SECRET_FILE_NAME}")
        if pattern.startswith(("/", "~")):
            roots.append(self._absolute(_static_prefix(pattern)))
        for candidate in roots:
            if self._secrets.contains(candidate) or self._secrets.is_ancestor_of_secret(candidate):
                raise Denied(f"{tool} 的搜尋範圍涵蓋受保護的秘密目錄（{candidate}）")


def _static_prefix(pattern: str) -> str:
    """glob 樣式中不含萬用字元的開頭目錄。"""
    parts = []
    for part in pattern.split("/"):
        if any(ch in part for ch in "*?[{"):
            break
        parts.append(part)
    return "/".join(parts) or "/"


class BashGuard:
    """把 Bash 指令拆成片段，檢查每段的程式與引用的路徑。"""

    def __init__(self, secrets: SecretPaths):
        self._secrets = secrets

    def check(self, command: str) -> None:
        for segment in self._segments(command):
            self._check_segment(segment)

    def _segments(self, command: str) -> list[list[str]]:
        try:
            tokens = self._tokenize(command)
        except ValueError:
            return self._fallback_segments(command)
        segments: list[list[str]] = [[]]
        for token in tokens:
            if token and set(token) <= SEPARATOR_CHARS:
                segments.append([])
            else:
                segments[-1].append(token)
        return [s for s in segments if s]

    @staticmethod
    def _tokenize(command: str) -> list[str]:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()`\n")
        lexer.whitespace = " \t\r"
        lexer.wordchars += "$:{}@%+,=~^!#"
        lexer.commenters = ""
        lexer.whitespace_split = False
        return list(lexer)

    @staticmethod
    def _fallback_segments(command: str) -> list[list[str]]:
        """引號不成對（例：heredoc 內容有單引號）時，退回以分隔字元粗切、空白拆字。"""
        pieces = re.split(r"[;&|()`\n]+", command)
        return [[w.strip("'\"") for w in piece.split()] for piece in pieces if piece.split()]

    def _check_segment(self, words: list[str]) -> None:
        words = self._strip_prefix(words)
        if not words or self._is_gateway(words[0]):
            return
        for word in words:
            if self._secrets.mentioned_in(word):
                raise Denied(f"指令引用了受保護的秘密路徑（{word}）")
            for nested in _command_substitutions(word):
                self.check(nested)
        self._check_program(words)

    @staticmethod
    def _strip_prefix(words: list[str]) -> list[str]:
        index = 0
        while index < len(words) and (words[index] in KEYWORDS or ASSIGNMENT_RE.match(words[index])):
            index += 1
        return words[index:]

    @staticmethod
    def _is_gateway(word: str) -> bool:
        return word == "ldops" or word == GATEWAY_SUFFIX or word.endswith("/" + GATEWAY_SUFFIX)

    def _check_program(self, words: list[str]) -> None:
        program = os.path.basename(words[0])
        if program in REMOTE_PROGRAMS:
            raise Denied(f"不能直接執行 {program}")
        if program in WRAPPERS:
            for word in words[1:]:
                if os.path.basename(word) in REMOTE_PROGRAMS:
                    raise Denied(f"不能經 {program} 執行 {os.path.basename(word)}")
            rest = self._strip_wrapper_options(words[1:])
            if rest:
                self._check_program(rest)
        elif program in SHELLS and "-c" in words[1:]:
            script_index = words.index("-c", 1) + 1
            if script_index < len(words):
                self.check(words[script_index])
        elif program == "eval":
            self.check(" ".join(words[1:]))

    @staticmethod
    def _strip_wrapper_options(words: list[str]) -> list[str]:
        index = 0
        while index < len(words) and (words[index].startswith("-") or ASSIGNMENT_RE.match(words[index])):
            index += 1
        return words[index:]


def _command_substitutions(word: str) -> list[str]:
    """雙引號字串內的 $(...) 與 `...`，shlex 不會展開，要另外取出檢查。"""
    return re.findall(r"\$\(([^()]*)\)", word) + re.findall(r"`([^`]*)`", word)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        print("guard-secrets：hook 輸入不是合法 JSON，已拒絕。", file=sys.stderr)
        return 2
    tool = payload.get("tool_name") or ""
    tool_input = payload.get("tool_input") or {}
    cwd = Path(payload.get("cwd") or os.getcwd())
    secrets = SecretPaths(Path(os.path.expanduser("~")))
    try:
        if tool == "Bash":
            BashGuard(secrets).check(str(tool_input.get("command") or ""))
        else:
            FileToolGuard(secrets, cwd).check(tool, tool_input)
    except Denied as exc:
        print(f"已拒絕（秘密防護）：{exc}。", file=sys.stderr)
        if tool == "Bash":
            print(
                "主機與外部服務只能經網關操作：.claude/skills/ops-gateway/bin/ldops"
                "（維運請用 /ops）。commit 訊息需要提到這類路徑時，改用 git commit -F <檔案>。",
                file=sys.stderr,
            )
        else:
            print("SSH 金鑰與秘密檔只能由網關 ldops 讀取，Agent 不能直接存取。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
