#!/usr/bin/env bash
# tests/install.test.sh
# install.sh 的 agent-team kit 選項測試：舊選項報錯、兩種 kit 各裝自己的骨架、角色 skill、重跑行為，維運 kit 合併 settings.json 後的秘密防護，以及 Agent 的 Linear 工具授權。
#
# 執行：bash tests/install.test.sh
# 每個 test_* 在獨立的暫存目錄執行，以本地 clone 模式呼叫 install.sh，不連網。
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL="${REPO_DIR}/install.sh"
ROLE_SKILLS="issue-architect issue-integrator backend-processor frontend-processor custom-review"

PASSED=0
FAILED=0
FAILED_NAMES=()
CURRENT_OK=1

# ---------- 沙箱 ----------

setup_sandbox() {
    WORK="$(mktemp -d)"
    TARGET="${WORK}/target"
    mkdir -p "${TARGET}"
}

teardown_sandbox() {
    rm -rf "${WORK}"
}

# 執行 install.sh；結果放在 OUT（stdout+stderr）與 CODE
run_install() {
    OUT="$(sh "${INSTALL}" "$@" 2>&1)"
    CODE=$?
}

# 目標目錄內的檔案清單（相對路徑）
target_files() {
    (cd "${TARGET}" && find . -type f | sed 's|^\./||' | sort)
}

# ---------- assert ----------

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "${3:-} 預期 [$2]，實際 [$1]"; }
assert_ne() { [[ "$1" != "$2" ]] || fail "${3:-} 不應為 [$2]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "${3:-} 應包含 [$2]，實際：$1"; }
assert_file() { [[ -f "$1" ]] || fail "${2:-} 應存在：$1"; }
assert_no_file() { [[ ! -e "$1" ]] || fail "${2:-} 不應存在：$1"; }

# ---------- 舊選項 ----------

test_old_agent_team_selection_is_rejected_without_writes() {
    # Arrange：空目標
    # Act
    run_install agent-team "${TARGET}"
    # Assert
    assert_ne "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "agent-team-fullstack" "指引 fullstack"
    assert_contains "${OUT}" "agent-team-single-side" "指引 single-side"
    assert_eq "$(target_files)" "" "目標應為空"
}

test_list_shows_both_kits_and_not_old_option() {
    # Arrange：無
    # Act
    run_install --list
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "agent-team-fullstack" "列出 fullstack"
    assert_contains "${OUT}" "agent-team-single-side" "列出 single-side"
    if printf '%s\n' "${OUT}" | grep -qx 'agent-team'; then
        fail "不應列出 agent-team"
    fi
}

# ---------- 兩種 kit ----------

test_fullstack_installs_its_scaffold() {
    # Arrange：空目標
    # Act
    run_install agent-team-fullstack "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    for f in CLAUDE.md docs/multi-agent-workflow.md .claude/commands/ship-issue.md \
        .claude/hooks/guard-write-scope.sh openspec/handoff-template.md openspec/review-template.md; do
        assert_file "${TARGET}/${f}"
    done
    assert_eq "$(ls "${TARGET}/.claude/agents" | wc -l | tr -d ' ')" 5 "Agent 定義數"
    assert_file "${TARGET}/.claude/agents/chika.md" "後端 Agent"
    assert_contains "$(cat "${TARGET}/CLAUDE.md")" "fullstack" "CLAUDE.md 宣告結構"
}

test_single_side_installs_its_scaffold_only() {
    # Arrange：空目標
    # Act
    run_install agent-team-single-side "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(ls "${TARGET}/.claude/agents" | wc -l | tr -d ' ')" 4 "Agent 定義數"
    assert_no_file "${TARGET}/.claude/agents/chika.md" "single-side 不應有後端 Agent"
    assert_contains "$(cat "${TARGET}/CLAUDE.md")" "single-side" "CLAUDE.md 宣告結構"
}

test_both_kits_install_the_role_skills() {
    local kit
    for kit in agent-team-fullstack agent-team-single-side; do
        # Arrange：每種 kit 一個空目標
        rm -rf "${TARGET}" && mkdir -p "${TARGET}"
        # Act
        run_install "${kit}" "${TARGET}"
        # Assert
        assert_eq "${CODE}" 0 "${kit} 結束碼"
        for s in ${ROLE_SKILLS} issue-reader draw-mermaid openspec-archive-change; do
            assert_file "${TARGET}/.claude/skills/${s}/SKILL.md" "${kit}"
        done
        assert_file "${TARGET}/.claude/commands/opsx/apply.md" "${kit}"
        assert_file "${TARGET}/linear/question_template.md" "${kit}"
    done
}

test_kit_installs_runnable_integrator_scripts() {
    local kit lock
    for kit in agent-team-fullstack agent-team-single-side; do
        # Arrange：目標是 git repo
        rm -rf "${TARGET}" && mkdir -p "${TARGET}" && git init -q "${TARGET}"
        run_install "${kit}" "${TARGET}"
        lock="${TARGET}/.claude/skills/issue-integrator/scripts/merge-lock.sh"
        # Act
        OUT="$(cd "${TARGET}" && bash "${lock}" acquire --change a-1 --pr https://github.com/o/r/pull/1 && bash "${lock}" release --change a-1)"
        # Assert
        assert_contains "${OUT}" "merge-lock: 取得（a-1" "${kit}"
        assert_contains "${OUT}" "merge-lock: 已釋放" "${kit}"
        # Act：排隊鎖
        OUT="$(HEAVY_LOCK_FILE="${TARGET}/heavy.lock" bash "${TARGET}/.claude/skills/issue-integrator/scripts/heavy-lock.sh" run -- echo 執行了 2>&1)"
        # Assert
        assert_contains "${OUT}" "執行了" "${kit}"
        assert_contains "${OUT}" "來源 指令" "${kit}"
    done
}

test_rerun_keeps_edited_agent_and_updates_skill() {
    # Arrange：先裝一次，再改 Agent 定義、把 skill 弄舊
    run_install agent-team-fullstack "${TARGET}"
    printf 'edited\n' >"${TARGET}/.claude/agents/hyuse.md"
    printf 'old\n' >"${TARGET}/.claude/skills/issue-architect/SKILL.md"
    # Act
    run_install agent-team-fullstack "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(cat "${TARGET}/.claude/agents/hyuse.md")" "edited" "Agent 定義不覆寫"
    assert_contains "${OUT}" "略過（已存在）：.claude/agents/hyuse.md" "回報略過"
    assert_eq "$(cat "${TARGET}/.claude/skills/issue-architect/SKILL.md")" \
        "$(cat "${REPO_DIR}/.claude/skills/issue-architect/SKILL.md")" "skill 覆寫為新版"
}

# 把 .claude/agents/ 內每個範本 Agent 定義改名為 renamed-<原名>，模擬專案自訂 Agent 名稱
rename_all_agents() {
    local f
    for f in "${TARGET}"/.claude/agents/*.md; do
        mv "${f}" "${TARGET}/.claude/agents/renamed-$(basename "${f}")"
    done
}

# .claude/agents/ 的檔名與內容摘要；檔案增減或內容改變都會讓摘要不同
agents_digest() {
    (cd "${TARGET}/.claude/agents" && ls -A && cat ./*.md) | cksum
}

test_rerun_after_renaming_agents_creates_no_template_agents() {
    # Arrange：裝 fullstack 後把五個 Agent 定義全部改名
    run_install agent-team-fullstack "${TARGET}"
    rename_all_agents
    local before
    before="$(agents_digest)"
    # Act
    run_install agent-team-fullstack "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(agents_digest)" "${before}" "Agent 定義不增不變"
    assert_no_file "${TARGET}/.claude/agents/hyuse.md" "不應重建範本 Agent"
    assert_no_file "${TARGET}/.claude/agents/chika.md" "不應重建範本 Agent"
    assert_contains "${OUT}" "略過（.claude/agents/ 已有角色 architect 的 Agent 定義）：.claude/agents/hyuse.md" "回報略過原因與角色"
}

test_single_side_rerun_after_renaming_agents_still_restores_other_files() {
    # Arrange：裝 single-side 後改名全部 Agent，並刪掉 ship-issue.md
    run_install agent-team-single-side "${TARGET}"
    rename_all_agents
    rm "${TARGET}/.claude/commands/ship-issue.md"
    # Act
    run_install agent-team-single-side "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(ls "${TARGET}/.claude/agents" | wc -l | tr -d ' ')" 4 "Agent 定義數"
    assert_no_file "${TARGET}/.claude/agents/osamu.md" "不應重建範本 Agent"
    assert_file "${TARGET}/.claude/commands/ship-issue.md" "其他骨架檔照舊補建"
}

test_agents_dir_without_definitions_installs_all_templates() {
    # Arrange：.claude/agents/ 存在但只有非 .md 檔
    mkdir -p "${TARGET}/.claude/agents"
    : >"${TARGET}/.claude/agents/.gitkeep"
    # Act
    run_install agent-team-fullstack "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(ls "${TARGET}/.claude/agents" | wc -l | tr -d ' ')" 5 "Agent 定義數"
    assert_file "${TARGET}/.claude/agents/hyuse.md" "範本 Agent"
}

test_all_does_not_install_any_kit_file() {
    # Arrange：空目標
    # Act
    run_install all "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_no_file "${TARGET}/.claude/agents" "不應有 Agent 定義"
    assert_no_file "${TARGET}/.claude/commands/ship-issue.md" "不應有 ship-issue"
    assert_no_file "${TARGET}/.claude/hooks" "不應有 hook"
    assert_no_file "${TARGET}/ops" "不應有維運設定範例"
    assert_no_file "${TARGET}/docs/ops-agents.md" "不應有維運導入文件"
}

# ---------- 依角色標記略過 ----------

# 移除 .claude/agents/ 內所有角色標記，模擬標記出現前安裝的舊專案
strip_role_markers() {
    local f
    for f in "${TARGET}"/.claude/agents/*.md; do
        sed -i.bak '/<!-- littleduck-role: .* -->/d' "${f}" && rm -f "${f}.bak"
    done
}

test_legacy_unmarked_renamed_agents_still_skip_core_templates() {
    # Arrange：舊專案的 Agent 定義沒有角色標記，而且都改過名
    run_install agent-team-fullstack "${TARGET}"
    strip_role_markers
    rename_all_agents
    local before
    before="$(agents_digest)"
    # Act
    run_install agent-team-fullstack "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(agents_digest)" "${before}" "Agent 定義不增不變"
    assert_contains "${OUT}" "略過（.claude/agents/ 已有未標記角色的 Agent 定義，不建立範本 Agent）：.claude/agents/chika.md" "回報相容規則"
}

test_each_core_role_is_restored_alone() {
    local kit template
    for kit in agent-team-fullstack agent-team-single-side; do
        for template in "${REPO_DIR}/${kit}"/.claude/agents/*.md; do
            template="$(basename "${template}")"
            # Arrange：全部改名後刪掉其中一個角色的定義
            rm -rf "${TARGET}" && mkdir -p "${TARGET}"
            run_install "${kit}" "${TARGET}"
            rename_all_agents
            rm "${TARGET}/.claude/agents/renamed-${template}"
            # Act
            run_install "${kit}" "${TARGET}"
            # Assert：只補回缺少的那個角色
            assert_file "${TARGET}/.claude/agents/${template}" "${kit} 應補回 ${template}"
            local added=0 f
            for f in "${TARGET}"/.claude/agents/*.md; do
                [[ "$(basename "${f}")" == renamed-* ]] || added=$((added + 1))
            done
            assert_eq "${added}" 1 "${kit} 只新增 ${template}"
        done
    done
}

# ---------- agent-team-ops ----------

test_list_shows_ops_kit() {
    # Arrange：無
    # Act
    run_install --list
    # Assert
    assert_contains "${OUT}" "agent-team-ops" "列出 agent-team-ops"
    run_install
    assert_contains "${OUT}" "經 /ops 核准後才變更" "用法說明提到核准流程"
}

test_ops_kit_alone_installs_scaffold_and_gateway() {
    # Arrange：空目標
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    for f in .claude/agents/gin.md .claude/agents/replica.md .claude/hooks/guard-ops.sh \
        ops/host-ops.example.toml ops/service-ops.example.toml docs/ops-agents.md \
        .claude/commands/ops.md .claude/settings.json \
        .claude/skills/ops-gateway/SKILL.md .claude/skills/host-ops/SKILL.md \
        .claude/skills/host-ops/references/deploy-first.md \
        .claude/skills/service-ops/SKILL.md .claude/skills/service-ops/references/woodpecker.md; do
        assert_file "${TARGET}/${f}"
    done
    [[ -x "${TARGET}/.claude/skills/ops-gateway/bin/ldops" ]] || fail "ldops 應可執行"
    [[ -x "${TARGET}/.claude/hooks/guard-ops.sh" ]] || fail "guard-ops.sh 應可執行"
    [[ -x "${TARGET}/.claude/skills/ops-gateway/hooks/guard-secrets.sh" ]] || fail "guard-secrets.sh 應可執行"
    assert_no_file "${TARGET}/CLAUDE.md" "不應建立 CLAUDE.md"
    assert_no_file "${TARGET}/ops/host-ops.toml" "不應建立正式設定檔"
    assert_no_file "${TARGET}/ops/service-ops.toml" "不應建立服務的正式設定檔"
}

test_ops_kit_rerun_adds_replica_to_previous_install() {
    # Arrange：上一版的安裝（有 gin.md 與 ops.md，沒有 replica.md），且 user 改過 gin.md 與 ops.md
    run_install agent-team-ops "${TARGET}"
    rm -rf "${TARGET}/.claude/agents/replica.md" "${TARGET}/ops/service-ops.example.toml" "${TARGET}/.claude/skills/service-ops"
    printf '\n<!-- 專案自訂 -->\n' >>"${TARGET}/.claude/agents/gin.md"
    printf '\n<!-- 專案自訂 -->\n' >>"${TARGET}/.claude/commands/ops.md"
    local gin_before ops_before
    gin_before="$(cksum <"${TARGET}/.claude/agents/gin.md")"
    ops_before="$(cksum <"${TARGET}/.claude/commands/ops.md")"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_file "${TARGET}/.claude/agents/replica.md" "補建 replica"
    assert_file "${TARGET}/ops/service-ops.example.toml" "補建服務範例設定"
    assert_file "${TARGET}/.claude/skills/service-ops/SKILL.md" "安裝 service-ops skill"
    assert_eq "$(cksum <"${TARGET}/.claude/agents/gin.md")" "${gin_before}" "gin.md 不覆寫"
    assert_eq "$(cksum <"${TARGET}/.claude/commands/ops.md")" "${ops_before}" "ops.md 不覆寫"
}

test_ops_kit_installed_gateway_reports_service_ops_not_enabled() {
    # Arrange
    run_install agent-team-ops "${TARGET}"
    # Act
    local out
    out="$(cd "${TARGET}" && env -u CLAUDE_PROJECT_DIR .claude/skills/ops-gateway/bin/ldops status service-ops)"
    # Assert
    assert_contains "${out}" "未啟用" "未設定時回報未啟用"
    assert_contains "${out}" "service-ops.example.toml" "說明啟用方式"
}

test_ops_kit_installed_gateway_reports_not_enabled() {
    # Arrange
    run_install agent-team-ops "${TARGET}"
    # Act
    local out
    out="$(cd "${TARGET}" && env -u CLAUDE_PROJECT_DIR .claude/skills/ops-gateway/bin/ldops status host-ops)"
    # Assert
    assert_contains "${out}" "未啟用" "未設定時回報未啟用"
}

# 五個開發 Agent 定義（不含 gin.md）的摘要
core_agents_digest() {
    (cd "${TARGET}/.claude/agents" && ls chika.md hyuse.md osamu.md shiori.md yuma.md && cat chika.md hyuse.md osamu.md shiori.md yuma.md) | cksum
}

test_ops_kit_after_fullstack_adds_gin() {
    # Arrange
    run_install agent-team-fullstack "${TARGET}"
    local before
    before="$(core_agents_digest)"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_file "${TARGET}/.claude/agents/gin.md" "建立 gin"
    assert_eq "$(core_agents_digest)" "${before}" "開發 Agent 不變"
}

test_ops_kit_after_legacy_unmarked_agents_adds_gin() {
    # Arrange：舊專案的開發 Agent 沒有標記且改過名
    run_install agent-team-fullstack "${TARGET}"
    strip_role_markers
    rename_all_agents
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_file "${TARGET}/.claude/agents/gin.md" "無標記的舊定義不擋 gin"
}

test_renamed_gin_is_not_duplicated() {
    # Arrange：gin.md 改名為 kuro.md，保留角色標記
    run_install agent-team-ops "${TARGET}"
    mv "${TARGET}/.claude/agents/gin.md" "${TARGET}/.claude/agents/kuro.md"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_no_file "${TARGET}/.claude/agents/gin.md" "不應重建 gin"
    assert_contains "${OUT}" "已有角色 host-ops 的 Agent 定義" "回報角色已定義"
}

# 上一版維運 kit 的 settings.json（只有 approve 的 ask 與狀態目錄的 deny，沒有秘密防護）
OLD_OPS_SETTINGS='{
  "permissions": {
    "ask": ["Bash(ldops approve:*)"],
    "deny": ["Write(~/.local/state/littleduck-ops/**)", "Edit(~/.local/state/littleduck-ops/**)"]
  }
}'

# settings_query <python 運算式>：以 python3 讀目標 settings.json（變數 d），印出運算式結果
settings_query() {
    python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(eval(sys.argv[2]))' \
        "${TARGET}/.claude/settings.json" "$1"
}

# run_registered_hook <工具名稱> <tool_input JSON>：執行目標 settings.json 中 matcher 涵蓋該工具的每個 hook 指令，
# 以 CLAUDE_PROJECT_DIR 指向目標、HOME 指向沙箱家目錄；結果放在 HOOK_CODE（任一拒絕即為 2；沒有註冊為 -1）
run_registered_hook() {
    local tool="$1" input="$2" payload commands cmd code
    mkdir -p "${WORK}/home/.ssh"
    printf 'PRIVATE\n' >"${WORK}/home/.ssh/ops_ed25519"
    payload="$(python3 -c 'import json,sys; print(json.dumps({"tool_name":sys.argv[1],"tool_input":json.loads(sys.argv[2]),"cwd":sys.argv[3]}))' \
        "${tool}" "${input}" "${TARGET}")"
    commands="$(python3 -c '
import json, sys
data = json.load(open(sys.argv[1]))
for group in (data.get("hooks") or {}).get("PreToolUse") or []:
    if sys.argv[2] in (group.get("matcher") or "").split("|"):
        for hook in group.get("hooks") or []:
            print(hook.get("command", ""))
' "${TARGET}/.claude/settings.json" "${tool}")"
    HOOK_CODE=-1
    while IFS= read -r cmd; do
        [[ -n "${cmd}" ]] || continue
        (cd "${TARGET}" && printf '%s' "${payload}" | CLAUDE_PROJECT_DIR="${TARGET}" HOME="${WORK}/home" bash -c "${cmd}" >/dev/null 2>&1)
        code=$?
        if [[ "${HOOK_CODE}" == -1 || "${code}" != 0 ]]; then
            HOOK_CODE="${code}"
        fi
    done <<<"${commands}"
}

test_ops_kit_merges_existing_settings_json() {
    # Arrange：專案已有自己的 settings.json
    mkdir -p "${TARGET}/.claude"
    printf '{"permissions":{"allow":["Bash(npm test)"]}}\n' >"${TARGET}/.claude/settings.json"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(settings_query 'd["permissions"]["allow"]')" "['Bash(npm test)']" "保留既有規則"
    assert_eq "$(settings_query '"Read(~/.ssh/**)" in d["permissions"]["deny"]')" "True" "補進金鑰目錄的 deny"
    assert_eq "$(settings_query '"Bash(ldops approve:*)" in d["permissions"]["ask"]')" "True" "補進 approve 的 ask"
    assert_contains "${OUT}" "已合併：.claude/settings.json" "回報合併"
    run_registered_hook Bash '{"command":"scp a prod:/tmp/"}'
    assert_eq "${HOOK_CODE}" 2 "合併後的 hook 擋下 scp"
    assert_file "${TARGET}/.claude/commands/ops.md" "仍建立 /ops"
}

test_ops_kit_settings_merge_is_idempotent() {
    # Arrange：既有設定，先裝一次
    mkdir -p "${TARGET}/.claude"
    printf '%s\n' "${OLD_OPS_SETTINGS}" >"${TARGET}/.claude/settings.json"
    run_install agent-team-ops "${TARGET}"
    local first
    first="$(cat "${TARGET}/.claude/settings.json")"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(cat "${TARGET}/.claude/settings.json")" "${first}" "重跑內容完全相同"
    assert_eq "$(settings_query 'd["permissions"]["ask"].count("Bash(ldops approve:*)")')" "1" "ask 規則不重複"
    assert_eq "$(settings_query 'len(d["hooks"]["PreToolUse"])')" "2" "hook 註冊不重複"
}

test_ops_kit_leaves_malformed_settings_alone() {
    # Arrange：settings.json 不是合法 JSON
    mkdir -p "${TARGET}/.claude"
    printf '{"permissions": \n' >"${TARGET}/.claude/settings.json"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(cat "${TARGET}/.claude/settings.json")" '{"permissions": ' "不動既有檔案"
    assert_contains "${OUT}" "請手動合併" "提示手動合併"
    assert_file "${TARGET}/.claude/skills/ops-gateway/SKILL.md" "其餘照常安裝"
}

test_ops_kit_without_python_leaves_settings_alone() {
    # Arrange：PATH 沒有 python3，只留 installer 用到的工具
    mkdir -p "${TARGET}/.claude" "${WORK}/bin"
    printf '%s\n' "${OLD_OPS_SETTINGS}" >"${TARGET}/.claude/settings.json"
    local tool
    for tool in sh dirname readlink find sed sort mkdir cp rm mktemp head tr cat rsync; do
        if command -v "${tool}" >/dev/null 2>&1; then
            ln -s "$(command -v "${tool}")" "${WORK}/bin/${tool}"
        fi
    done
    # Act
    OUT="$(PATH="${WORK}/bin" sh "${INSTALL}" agent-team-ops "${TARGET}" 2>&1)"
    CODE=$?
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(cat "${TARGET}/.claude/settings.json")" "${OLD_OPS_SETTINGS}" "不動既有檔案"
    assert_contains "${OUT}" "請手動合併" "提示手動合併"
}

test_reinstall_over_previous_ops_install_blocks_ssh_and_key_reads() {
    # Arrange：上一版維運 kit 的安裝（settings.json 沒有秘密防護）
    run_install agent-team-ops "${TARGET}"
    printf '%s\n' "${OLD_OPS_SETTINGS}" >"${TARGET}/.claude/settings.json"
    printf 'enabled = true\nproject = "myapp"\n[hosts.production]\nenabled = true\nssh = "prod-app"\napp_dir = "/srv/myapp"\n' \
        >"${TARGET}/ops/host-ops.toml"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert：專案層級 hook 對維運 Agent 與開發 Agent 一體適用
    assert_eq "${CODE}" 0 "結束碼"
    run_registered_hook Read '{"file_path":"~/.ssh/ops_ed25519"}'
    assert_eq "${HOOK_CODE}" 2 "讀 ~/.ssh/ 下的金鑰被拒"
    run_registered_hook Grep '{"pattern":"PRIVATE","path":"~/.ssh"}'
    assert_eq "${HOOK_CODE}" 2 "Grep ~/.ssh/ 被拒"
    run_registered_hook Bash '{"command":"ssh prod-app uptime"}'
    assert_eq "${HOOK_CODE}" 2 "開發 Agent 下 ssh 被拒"
    run_registered_hook Bash '{"command":"scp a prod-app:/tmp/"}'
    assert_eq "${HOOK_CODE}" 2 "開發 Agent 下 scp 被拒"
    run_registered_hook Bash '{"command":".claude/skills/ops-gateway/bin/ldops status host-ops"}'
    assert_eq "${HOOK_CODE}" 0 "ldops 照常可用"
    # 維運 Agent 的 Bash 另外還有 guard-ops.sh：直接 ssh 一樣被拒
    printf '{"tool_name":"Bash","tool_input":{"command":"ssh prod-app"}}' \
        | env -u CLAUDE_PROJECT_DIR bash "${TARGET}/.claude/hooks/guard-ops.sh" host-ops >/dev/null 2>&1
    assert_eq "$?" 2 "Gin 的 guard-ops.sh 擋下 ssh"
}

test_ops_kit_rerun_updates_gateway_but_keeps_hook() {
    # Arrange
    run_install agent-team-ops "${TARGET}"
    printf 'old\n' >"${TARGET}/.claude/skills/ops-gateway/SKILL.md"
    printf 'edited\n' >"${TARGET}/.claude/hooks/guard-ops.sh"
    # Act
    run_install agent-team-ops "${TARGET}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_eq "$(cat "${TARGET}/.claude/skills/ops-gateway/SKILL.md")" \
        "$(cat "${REPO_DIR}/.claude/skills/ops-gateway/SKILL.md")" "網關更新為新版"
    assert_eq "$(cat "${TARGET}/.claude/hooks/guard-ops.sh")" "edited" "hook 不覆寫"
    assert_contains "${OUT}" "略過（已存在）：.claude/hooks/guard-ops.sh" "回報略過"
}

# ---------- Linear 工具授權 ----------

# linear_tools_in <檔案...>：印出檔案中提到的 Linear MCP 工具全名，去重、一行一個
linear_tools_in() {
    grep -ohE 'mcp__linear__[A-Za-z_]+' "$@" | sort -u
}

# granted_linear_tools <Agent 定義>：印出 frontmatter 的 tools 授權的 Linear 工具，一行一個
granted_linear_tools() {
    sed -n 's/^tools: //p' "$1" | tr -d ' ' | tr ',' '\n' | grep '^mcp__linear__' | sort -u
}

# assert_role_tools_granted <kit> <角色> <skill...>：依角色標記找出 Agent 定義，skill 用到的 Linear 工具都要有授權
assert_role_tools_granted() {
    local kit="$1" role="$2" agent skill used missing files=()
    shift 2
    agent="$(grep -l "littleduck-role: ${role} " "${TARGET}"/.claude/agents/*.md)"
    for skill in "$@"; do
        files+=("${TARGET}/.claude/skills/${skill}/SKILL.md")
    done
    used="$(linear_tools_in "${files[@]}")"
    assert_ne "${used}" "" "${kit} ${role} 的 skill 用到的 Linear 工具"
    missing="$(comm -23 <(printf '%s\n' "${used}") <(granted_linear_tools "${agent}") | tr '\n' ' ')"
    assert_eq "${missing}" "" "${kit} 的 $(basename "${agent}") 缺少工具："
}

test_agents_are_granted_the_linear_tools_their_skills_call() {
    # Arrange
    local kit
    for kit in agent-team-fullstack agent-team-single-side; do
        rm -rf "${TARGET}" && mkdir -p "${TARGET}"
        # Act
        run_install "${kit}" "${TARGET}"
        # Assert
        assert_eq "${CODE}" 0 "${kit} 結束碼"
        assert_role_tools_granted "${kit}" architect issue-architect issue-reader
        assert_role_tools_granted "${kit}" integrator issue-integrator issue-processor issue-solver
    done
}

test_kits_install_no_retired_linear_tool_names() {
    # Arrange：Linear MCP 改名前的工具是 snake_case，改名後以大寫開頭
    local kit
    for kit in agent-team-fullstack agent-team-single-side; do
        rm -rf "${TARGET}" && mkdir -p "${TARGET}"
        # Act
        run_install "${kit}" "${TARGET}"
        # Assert
        assert_eq "${CODE}" 0 "${kit} 結束碼"
        assert_eq "$(cd "${TARGET}" && grep -rlE 'mcp__linear__[a-z]' .claude | sort | tr '\n' ' ')" "" "${kit} 仍有舊工具名稱的檔案："
    done
}

# ---------- 執行 ----------

main() {
    local fn
    for fn in $(declare -F | awk '{print $3}' | grep '^test_'); do
        CURRENT_OK=1
        setup_sandbox
        "${fn}"
        teardown_sandbox
        if [[ "${CURRENT_OK}" == "1" ]]; then
            PASSED=$((PASSED + 1))
            printf '  ✓ %s\n' "${fn}"
        else
            FAILED=$((FAILED + 1))
            FAILED_NAMES+=("${fn}")
            printf '  ✗ %s\n' "${fn}"
        fi
    done
    printf '\n%d passed, %d failed\n' "${PASSED}" "${FAILED}"
    [[ "${FAILED}" == "0" ]]
}

main "$@"
