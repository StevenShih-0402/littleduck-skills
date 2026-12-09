#!/usr/bin/env bash
# tests/agent-team-ops/settings.test.sh
# 維運 kit 的 .claude/settings.json 範例：合法 JSON、三種 ldops approve 寫法都會跳原生權限提示、禁止改寫狀態目錄與秘密目錄、
# 註冊的秘密防護 hook 實際會擋下 scp 與讀金鑰、不使用 bypassPermissions。
#
# 執行：bash tests/agent-team-ops/settings.test.sh
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SETTINGS="${REPO_DIR}/agent-team-ops/.claude/settings.json"
GATEWAY_SRC="${REPO_DIR}/.claude/skills/ops-gateway"

# Arrange：模擬專案（含網關 skill）與家目錄，給註冊的 hook 指令實際執行
WORK="$(mktemp -d)"
trap 'rm -rf "${WORK}"' EXIT
mkdir -p "${WORK}/proj/.claude/skills" "${WORK}/home/.ssh"
cp -R "${GATEWAY_SRC}" "${WORK}/proj/.claude/skills/ops-gateway"

# Act：以 Python 解析並逐項檢查，失敗時印出原因並以非 0 結束
python3 - "${SETTINGS}" "${WORK}/proj" "${WORK}/home" <<'PY'
import json
import os
import subprocess
import sys

path, project, home = sys.argv[1:4]
failures = []
try:
    data = json.load(open(path, encoding="utf-8"))
except ValueError as exc:
    print(f"  ✗ 不是合法 JSON：{exc}")
    sys.exit(1)

permissions = data.get("permissions", {})
ask = permissions.get("ask", [])
deny = permissions.get("deny", [])

# Assert：三種呼叫形式（純名稱、相對路徑、$CLAUDE_PROJECT_DIR 絕對路徑）都有 approve 的 ask 規則
forms = {
    "純名稱": "Bash(ldops approve:*)",
    "相對路徑": "Bash(.claude/skills/ops-gateway/bin/ldops approve:*)",
    "專案絕對路徑": 'Bash("$CLAUDE_PROJECT_DIR"/.claude/skills/ops-gateway/bin/ldops approve:*)',
}
for name, rule in forms.items():
    if rule not in ask:
        failures.append(f"permissions.ask 缺少{name}的規則：{rule}")
for tool in ("Write", "Edit"):
    if f"{tool}(~/.local/state/littleduck-ops/**)" not in deny:
        failures.append(f"permissions.deny 缺少 {tool} 狀態目錄")
for tool in ("Read", "Edit", "Write"):
    for target in ("~/.ssh/**", "~/.config/littleduck/secrets/**"):
        if f"{tool}({target})" not in deny:
            failures.append(f"permissions.deny 缺少 {tool}({target})")


def registered_commands(matcher_tool):
    """回傳 PreToolUse 中 matcher 涵蓋該工具的 hook 指令。"""
    commands = []
    for group in (data.get("hooks") or {}).get("PreToolUse") or []:
        if matcher_tool in (group.get("matcher") or "").split("|"):
            commands += [h.get("command", "") for h in group.get("hooks") or []]
    return [c for c in commands if "guard-secrets.sh" in c]


def run_registered(matcher_tool, tool_name, tool_input):
    """以模擬專案執行註冊的 hook 指令，回傳結束碼（沒註冊時回傳 None）。"""
    commands = registered_commands(matcher_tool)
    if not commands:
        return None
    payload = json.dumps({"tool_name": tool_name, "tool_input": tool_input, "cwd": project})
    env = dict(os.environ, CLAUDE_PROJECT_DIR=project, HOME=home)
    return subprocess.run(["bash", "-c", commands[0]], input=payload, text=True, env=env, cwd=project,
                          capture_output=True).returncode


# Act / Assert：註冊的 hook 真的擋下 scp 與讀金鑰、放行 ldops
cases = [
    ("Bash", "Bash", {"command": "scp a prod:/tmp/"}, 2),
    ("Bash", "Bash", {"command": "ldops status host-ops"}, 0),
    ("Read", "Read", {"file_path": "~/.ssh/ops_ed25519"}, 2),
    ("Grep", "Grep", {"pattern": "x", "path": "~/.ssh"}, 2),
    ("Glob", "Glob", {"pattern": "~/.ssh/*"}, 2),
    ("Edit", "Edit", {"file_path": "~/.ssh/config", "old_string": "a", "new_string": "b"}, 2),
    ("Write", "Write", {"file_path": "~/.ssh/config", "content": "a"}, 2),
    ("NotebookEdit", "NotebookEdit", {"notebook_path": "~/.ssh/x.ipynb"}, 2),
]
for matcher_tool, tool_name, tool_input, expected in cases:
    code = run_registered(matcher_tool, tool_name, tool_input)
    if code is None:
        failures.append(f"hooks.PreToolUse 沒有對 {matcher_tool} 註冊 guard-secrets.sh")
    elif code != expected:
        failures.append(f"{tool_name} {tool_input} 預期結束碼 {expected}，實際 {code}")

if permissions.get("defaultMode") == "bypassPermissions" or data.get("defaultMode") == "bypassPermissions":
    failures.append("不可設定 bypassPermissions")
if any("allow" == key for key in permissions) and any("approve" in r for r in permissions["allow"]):
    failures.append("permissions.allow 不可放行 ldops approve")

for failure in failures:
    print(f"  ✗ {failure}")
print(f"\n{0 if failures else 1} passed, {1 if failures else 0} failed")
sys.exit(1 if failures else 0)
PY
