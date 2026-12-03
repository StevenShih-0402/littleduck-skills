#!/usr/bin/env bash
# tests/agent-team-ops/settings.test.sh
# 維運 kit 的 .claude/settings.json 範例：合法 JSON、三種 ldops approve 寫法都會跳原生權限提示、禁止改寫狀態目錄、不使用 bypassPermissions。
#
# 執行：bash tests/agent-team-ops/settings.test.sh
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SETTINGS="${REPO_DIR}/agent-team-ops/.claude/settings.json"

# Act：以 Python 解析並逐項檢查，失敗時印出原因並以非 0 結束
python3 - "${SETTINGS}" <<'PY'
import json
import sys

path = sys.argv[1]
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
if permissions.get("defaultMode") == "bypassPermissions" or data.get("defaultMode") == "bypassPermissions":
    failures.append("不可設定 bypassPermissions")
if any("allow" == key for key in permissions) and any("approve" in r for r in permissions["allow"]):
    failures.append("permissions.allow 不可放行 ldops approve")

for failure in failures:
    print(f"  ✗ {failure}")
print(f"\n{0 if failures else 1} passed, {1 if failures else 0} failed")
sys.exit(1 if failures else 0)
PY
