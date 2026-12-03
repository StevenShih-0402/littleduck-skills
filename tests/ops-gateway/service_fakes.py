# tests/ops-gateway/service_fakes.py
# 測試用的假服務 CLI（gh、glab、woodpecker-cli）：每次呼叫把 argv、stdin 與 token 環境變數寫成一筆 JSON，依規則印出輸出與結束碼。
import json
import stat
from pathlib import Path

FAKE_CLI = """#!/usr/bin/env python3
import json, os, pathlib, sys
log = pathlib.Path({log!r})
log.mkdir(parents=True, exist_ok=True)
data = sys.stdin.buffer.read() if not sys.stdin.isatty() else b""
argv = sys.argv[1:]
# woodpecker-cli 的 --value @<檔案> 讀檔（模擬實際 CLI 的行為）
if "--value" in argv:
    value = argv[argv.index("--value") + 1]
    if value == "@/dev/stdin":
        pass
    elif value.startswith("@"):
        data = pathlib.Path(value[1:]).read_bytes()
env = {{k: os.environ.get(k, "") for k in ("GH_TOKEN", "GH_REPO", "GITLAB_TOKEN", "WOODPECKER_TOKEN")}}
n = len(list(log.glob("call-*.json")))
(log / f"call-{{n:03d}}.json").write_text(json.dumps({{
    "program": {name!r}, "argv": argv, "stdin": data.decode("utf-8", "replace"), "env": env,
}}))
rules = json.loads(pathlib.Path({rules!r}).read_text()) if pathlib.Path({rules!r}).exists() else []
for rule in rules:
    if rule.get("program", {name!r}) == {name!r} and all(word in argv for word in rule["match"]):
        sys.stdout.write(rule.get("output", ""))
        sys.exit(rule.get("exit", 0))
sys.exit(0)
"""


class FakeServices:
    """在 bin/ 放三個假 CLI；calls() 依呼叫順序回傳紀錄，respond() 設定某些 argv 的輸出。"""

    def __init__(self, bin_dir: Path, work_dir: Path):
        self.log = work_dir / "service-calls"
        self.rules_file = work_dir / "service-rules.json"
        self._rules: list[dict] = []
        for name in ("gh", "glab", "woodpecker-cli"):
            script = bin_dir / name
            script.write_text(FAKE_CLI.format(log=str(self.log), rules=str(self.rules_file), name=name))
            script.chmod(script.stat().st_mode | stat.S_IEXEC)

    def respond(self, program: str, match: list[str], output: str = "", exit_code: int = 0) -> None:
        self._rules.append({"program": program, "match": match, "output": output, "exit": exit_code})
        self.rules_file.write_text(json.dumps(self._rules))

    def calls(self) -> list[dict]:
        if not self.log.is_dir():
            return []
        return [json.loads(p.read_text()) for p in sorted(self.log.glob("call-*.json"))]
