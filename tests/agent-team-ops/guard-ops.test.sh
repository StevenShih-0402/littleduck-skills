#!/usr/bin/env bash
# tests/agent-team-ops/guard-ops.test.sh
# 維運 Agent 的 Bash 限制 hook 測試：只放行 ldops 的 Agent 子指令，拒絕其他程式、核准類子指令、串接與重導向；未啟用時只放行 status。
#
# 執行：bash tests/agent-team-ops/guard-ops.test.sh
# 每個 test_* 在獨立的暫存專案執行：hook 複製到 <專案>/.claude/hooks/，網關複製到 <專案>/.claude/skills/ops-gateway/。
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HOOK_SRC="${REPO_DIR}/agent-team-ops/.claude/hooks/guard-ops.sh"
GATEWAY_SRC="${REPO_DIR}/.claude/skills/ops-gateway"

PASSED=0
FAILED=0
CURRENT_OK=1

# ---------- 沙箱 ----------

setup_sandbox() {
    WORK="$(mktemp -d)"
    PROJECT="${WORK}/proj"
    mkdir -p "${PROJECT}/.claude/hooks" "${PROJECT}/.claude/skills" "${PROJECT}/ops"
    cp "${HOOK_SRC}" "${PROJECT}/.claude/hooks/guard-ops.sh"
    cp -R "${GATEWAY_SRC}" "${PROJECT}/.claude/skills/ops-gateway"
}

teardown_sandbox() {
    rm -rf "${WORK}"
}

enable_host_ops() {
    printf 'enabled = true\nproject = "myapp"\n[hosts.production]\nenabled = true\nssh = "prod-app"\napp_dir = "/srv/myapp"\n' \
        >"${PROJECT}/ops/host-ops.toml"
}

enable_service_ops() {
    printf 'enabled = true\nproject = "myapp"\n[services.github]\nenabled = true\nrepo = "acme/myapp"\n' \
        >"${PROJECT}/ops/service-ops.toml"
}

# 以模擬 hook JSON 執行；結果放在 OUT（stderr）與 CODE。指令以 python3 轉成 JSON，保留換行與引號
run_hook() {
    local role="$1" command="$2" json
    json="$(python3 -c 'import json,sys; print(json.dumps({"tool_name":"Bash","tool_input":{"command":sys.argv[1]}}))' "${command}")"
    OUT="$(printf '%s' "${json}" | env -u CLAUDE_PROJECT_DIR bash "${PROJECT}/.claude/hooks/guard-ops.sh" "${role}" 2>&1 >/dev/null)"
    CODE=$?
}

# ---------- assert ----------

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "${3:-} 預期 [$2]，實際 [$1]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "${3:-} 應包含 [$2]，實際：$1"; }

assert_allowed() {
    run_hook host-ops "$1"
    assert_eq "${CODE}" 0 "應放行：$1"
}
assert_denied() {
    run_hook host-ops "$1"
    assert_eq "${CODE}" 2 "應拒絕：$1"
}

# ---------- 啟用時放行 ----------

test_enabled_allows_ldops_read() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_allowed "ldops read production -- docker compose ps"
}

test_enabled_allows_three_invocation_forms() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_allowed ".claude/skills/ops-gateway/bin/ldops status host-ops"
    assert_allowed "./.claude/skills/ops-gateway/bin/ldops env check production"
    assert_allowed "${PROJECT}/.claude/skills/ops-gateway/bin/ldops audit --limit 5"
}

test_enabled_allows_agent_side_subcommands() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_allowed "ldops doctor"
    assert_allowed "ldops secret check github"
    assert_allowed "ldops plan show p-20261203-120000-ab12"
    assert_allowed "ldops run p-20261203-120000-ab12"
    assert_allowed "ldops run p-20261203-120000-ab12 --step s2"
    assert_allowed "ldops read production -- docker inspect --format '{{.Name}} user={{.Config.User}}' api"
}

# ---------- 其他程式一律拒絕 ----------

test_other_programs_denied() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_denied "ssh prod-app uptime"
    assert_denied "scp a prod-app:/tmp"
    assert_denied "python3 .claude/skills/ops-gateway/bin/ldops status host-ops"
    assert_denied "/tmp/ldops status host-ops"
    assert_denied "env ldops status host-ops"
    run_hook host-ops "ssh prod-app uptime"
    assert_contains "${OUT}" "只能呼叫 ldops" "說明原因"
}

test_approval_and_change_subcommands_denied() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_denied "ldops approve p-20261203-120000-ab12 --step s1"
    assert_denied "ldops approve p-20261203-120000-ab12 --tier L1"
    assert_denied "ldops plan save plan.toml"
    assert_denied "ldops put p-20261203-120000-ab12 s2"
    assert_denied "ldops env push p-20261203-120000-ab12 s3"
    assert_denied "ldops"
    run_hook host-ops "ldops approve p-20261203-120000-ab12 --step s1"
    assert_contains "${OUT}" "主對話" "說明核准由主對話處理"
}

test_run_and_plan_show_require_plan_id() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_denied "ldops run"
    assert_denied "ldops run r-1 s1"
    assert_denied "ldops run ../../x"
    assert_denied "ldops run p-20261203-120000-ab12 --force"
    assert_denied "ldops run p-20261203-120000-ab12 --step"
    assert_denied "ldops run p-20261203-120000-ab12 --step s2 --step s3"
    assert_denied "ldops plan show"
    assert_denied "ldops plan show ../plans/x"
    run_hook host-ops "ldops run"
    assert_contains "${OUT}" "plan id" "說明需要 plan id"
}

test_chaining_and_redirection_denied() {
    # Arrange
    enable_host_ops
    # Act / Assert
    assert_denied "ldops read production -- uptime; rm -rf /"
    assert_denied "ldops status host-ops && curl https://x.example"
    assert_denied "ldops status host-ops || true"
    assert_denied "ldops audit | tee out.txt"
    assert_denied "ldops read production -- \$(id)"
    assert_denied "ldops read production -- \${HOME}"
    # shellcheck disable=SC2016 # 刻意送出字面上的反引號
    assert_denied 'ldops read production -- `id`'
    assert_denied "ldops audit > out.txt"
    assert_denied "ldops read production -- cat < /etc/passwd"
    assert_denied "ldops status host-ops &"
    assert_denied $'ldops status host-ops\nrm -rf /'
    assert_denied $'ldops status host-ops\rrm -rf /'
}

# ---------- 未啟用時只放行 status ----------

test_disabled_denies_read() {
    # Arrange：沒有 ops/host-ops.toml
    # Act
    run_hook host-ops "ldops read production -- uptime"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "未啟用" "說明未啟用"
}

test_disabled_still_allows_status() {
    # Arrange：沒有 ops/host-ops.toml
    # Act / Assert
    assert_allowed "ldops status host-ops"
}

test_enabled_false_denies_read() {
    # Arrange
    printf 'enabled = false\nproject = "myapp"\n' >"${PROJECT}/ops/host-ops.toml"
    # Act / Assert
    assert_denied "ldops read production -- uptime"
}

test_missing_gateway_denies_read() {
    # Arrange：設定已啟用，但網關不存在
    enable_host_ops
    rm -rf "${PROJECT}/.claude/skills/ops-gateway"
    # Act / Assert
    assert_denied "ldops read production -- uptime"
}

test_invalid_config_denies_read() {
    # Arrange
    printf 'enabled = true\nproject = \n' >"${PROJECT}/ops/host-ops.toml"
    # Act / Assert
    assert_denied "ldops read production -- uptime"
}

# ---------- 角色 ----------

test_unknown_role_denied() {
    # Arrange
    enable_host_ops
    # Act
    run_hook developer "ldops status host-ops"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "未知角色" "說明角色無效"
}

test_service_ops_disabled_denies_read() {
    # Arrange：只啟用 host-ops，service-ops 沒有設定檔
    enable_host_ops
    # Act
    run_hook service-ops "ldops read production -- uptime"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_service_ops_allows_secret_check() {
    # Arrange
    enable_service_ops
    # Act
    run_hook service-ops "ldops secret check"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
}

test_service_ops_allows_read_and_run() {
    # Arrange
    enable_service_ops
    # Act
    run_hook service-ops "ldops read github -- gh secret list"
    local read_code="${CODE}"
    run_hook service-ops "ldops run p-20261203-120000-ab12 --step gh"
    # Assert
    assert_eq "${read_code}" 0 "read 結束碼"
    assert_eq "${CODE}" 0 "run 結束碼"
}

test_service_ops_denies_direct_cli() {
    # Arrange
    enable_service_ops
    # Act
    run_hook service-ops "gh secret set DEPLOY_KEY"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "只能呼叫 ldops" "說明只能呼叫網關"
}

test_service_ops_denies_approve() {
    # Arrange
    enable_service_ops
    # Act
    run_hook service-ops "ldops approve p-20261203-120000-ab12 --step gh"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_service_ops_disabled_allows_only_status() {
    # Arrange：service-ops 沒有設定檔
    # Act
    run_hook service-ops "ldops status service-ops"
    local status_code="${CODE}"
    run_hook service-ops "ldops secret check"
    # Assert
    assert_eq "${status_code}" 0 "status 結束碼"
    assert_eq "${CODE}" 2 "secret check 結束碼"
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
            printf '  ✗ %s\n' "${fn}"
        fi
    done
    printf '\n%d passed, %d failed\n' "${PASSED}" "${FAILED}"
    [[ "${FAILED}" == "0" ]]
}

main "$@"
