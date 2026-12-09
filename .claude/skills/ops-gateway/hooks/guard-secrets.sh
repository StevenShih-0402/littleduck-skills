#!/usr/bin/env bash
# .claude/skills/ops-gateway/hooks/guard-secrets.sh
# 全專案秘密防護 hook（PreToolUse）：主對話與所有 Agent 都不能讀寫 ~/.ssh/ 與秘密目錄，也不能直接執行 ssh 類程式；只留網關 ldops。
#
# 由專案 .claude/settings.json 的 hooks.PreToolUse 註冊（Bash 與 Read|Grep|Glob|Edit|Write|NotebookEdit 各一組）：
#     "$CLAUDE_PROJECT_DIR"/.claude/skills/ops-gateway/hooks/guard-secrets.sh
# stdin 為 Claude Code 的 hook JSON，判斷邏輯在同目錄的 guard_secrets.py。
# 放行 exit 0；拒絕 exit 2，stderr 回饋給 Agent。找不到 python3 時一律拒絕（fail closed）。
set -euo pipefail

hook_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v python3 >/dev/null 2>&1; then
    echo "guard-secrets.sh：找不到 python3，無法檢查工具呼叫，已拒絕。請安裝 Python 3.11 以上（ldops 網關同樣需要）。" >&2
    exit 2
fi

exec python3 -I "${hook_dir}/guard_secrets.py"
