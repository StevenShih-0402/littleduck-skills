# .claude/skills/ops-gateway/lib/ldops_gateway/secret_store.py
# 外部服務的秘密來源：讀 repo 外的 services.env（支援雙引號跨行，格式錯誤整檔拒讀）；名稱可列出，值只在執行當下取用（經 stdin 交給 CLI），錯誤訊息不帶任何值。
import hashlib
import re
from pathlib import Path

_LINE_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
_TAIL_RE = re.compile(r"^\s*(?:#.*)?$")


class SecretStoreError(Exception):
    """秘密檔不存在、格式錯誤或沒有指定名稱；訊息只含檔案路徑、行號與名稱。"""


class SecretFormatError(ValueError):
    """services.env 的格式錯誤；只帶行號與原因，不帶該行內容。"""

    def __init__(self, line: int, reason: str):
        super().__init__(f"第 {line} 行：{reason}")
        self.line = line
        self.reason = reason


class SecretStore:
    def __init__(self, path: Path):
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def names(self) -> set[str]:
        return set(self._load())

    def value(self, name: str) -> str:
        values = self._load()
        if name not in values:
            raise SecretStoreError(f"{self._path.name} 沒有 {name}")
        return values[name]

    def digest(self, name: str) -> str:
        """值的 SHA-256：只用來讓核准綁定目前的值，本身不單獨保存。"""
        return hashlib.sha256(self.value(name).encode("utf-8")).hexdigest()

    def _load(self) -> dict[str, str]:
        try:
            text = self._path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SecretStoreError(f"讀不到秘密檔 {self._path}") from exc
        try:
            return parse_services_env(text)
        except SecretFormatError as exc:
            raise SecretStoreError(f"{self._path.name} {exc}（整份檔案不讀取，請修正後再試）") from None


def parse_services_env(text: str) -> dict[str, str]:
    """解析 services.env：每行 NAME=value，雙引號值可跨行；任何無法解析的內容都丟 SecretFormatError，不回傳部分結果。"""
    lines = text.splitlines()
    values: dict[str, str] = {}
    index = 0
    while index < len(lines):
        number = index + 1
        line = lines[index]
        index += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _LINE_RE.match(line)
        if not match:
            raise SecretFormatError(number, "不是 NAME=value 格式（若是上一個值的續行，請用雙引號把整個值包起來）")
        name, raw = match.group(1), match.group(2).strip()
        if not raw.startswith('"') or _is_whole_quoted(raw):
            values[name] = _unquote(raw)
            continue
        body = raw[1:]
        if '"' in body:
            values[name] = _closed_value(body, number)
            continue
        collected = [body]
        while True:
            if index >= len(lines):
                raise SecretFormatError(number, "雙引號沒有成對（從這一行開始到檔尾都沒有結尾的雙引號）")
            current = lines[index]
            index += 1
            if '"' in current:
                head, _, tail = current.partition('"')
                if not _TAIL_RE.match(tail):
                    raise SecretFormatError(index, "結尾雙引號後面只能接空白或 # 註解")
                collected.append(head)
                values[name] = "\n".join(collected)
                break
            collected.append(current)
    return values


def _is_whole_quoted(raw: str) -> bool:
    return len(raw) >= 2 and raw[-1] == '"'


def _closed_value(body: str, number: int) -> str:
    """同一行內有結尾引號、但後面還有東西：只接受註解。"""
    value, _, tail = body.partition('"')
    if not _TAIL_RE.match(tail):
        raise SecretFormatError(number, "結尾雙引號後面只能接空白或 # 註解")
    return value


def _unquote(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw
