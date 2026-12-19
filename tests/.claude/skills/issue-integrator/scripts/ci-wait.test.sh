#!/usr/bin/env bash
# tests/.claude/skills/issue-integrator/scripts/ci-wait.test.sh
# 分段等 CI 腳本的測試：以假 gh 依序回傳 PR 的 JSON，--jq 交給真的 jq 執行（沒有 jq 時用 docker 的 jq 映像）。
#
# 執行：bash tests/.claude/skills/issue-integrator/scripts/ci-wait.test.sh
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../../.." && pwd)"
SCRIPT="${REPO_DIR}/.claude/skills/issue-integrator/scripts/ci-wait.sh"

if command -v jq >/dev/null 2>&1; then
    JQ_CMD="jq"
elif docker image inspect ghcr.io/jqlang/jq:latest >/dev/null 2>&1; then
    JQ_CMD="docker run --rm -i ghcr.io/jqlang/jq:latest"
else
    echo "需要 jq（或 docker 映像 ghcr.io/jqlang/jq:latest）才能執行本測試" >&2
    exit 1
fi

PASSED=0
FAILED=0
CURRENT_OK=1
ORIGINAL_PATH="${PATH}"
PR="https://github.com/o/r/pull/1"
HEAD_SHA="aaa111"

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "${3:-} 預期 [$2]，實際 [$1]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "${3:-} 應包含 [$2]，實際：$1"; }

setup_sandbox() {
    WORK="$(mktemp -d)"
    mkdir "${WORK}/bin"
    # 假 gh：第 N 次呼叫回 N.json，沒有就沿用前一份；檔案內容為 QUERY_ERROR 時模擬查詢失敗
    cat >"${WORK}/bin/gh" <<EOF
#!/usr/bin/env bash
n=\$((\$(cat "${WORK}/count" 2>/dev/null || echo 0) + 1))
echo "\$n" >"${WORK}/count"
while [[ ! -f "${WORK}/\$n.json" ]]; do n=\$((n - 1)); done
grep -q QUERY_ERROR "${WORK}/\$n.json" && exit 1
while [[ "\$1" != --jq ]]; do shift; done
${JQ_CMD} -r "\$2" <"${WORK}/\$n.json"
EOF
    chmod +x "${WORK}/bin/gh"
    export PATH="${WORK}/bin:${ORIGINAL_PATH}" CI_WAIT_POLL_SEC=1
}

teardown_sandbox() { rm -rf "${WORK}"; }

# check <名稱> <status> <conclusion> [run id] [startedAt]
check() {
    printf '{"__typename":"CheckRun","workflowName":"CI","name":"%s","status":"%s","conclusion":"%s","startedAt":"%s","detailsUrl":"https://github.com/o/r/actions/runs/%s/job/9"}' \
        "$1" "$2" "$3" "${5:-2026-01-01T00:00:00Z}" "${4:-100}"
}

# reply <第幾次> <checks，逗號分隔> [head] [mergeable] [state]
reply() {
    printf '{"headRefOid":"%s","mergeable":"%s","state":"%s","statusCheckRollup":[%s]}\n' \
        "${3:-${HEAD_SHA}}" "${4:-MERGEABLE}" "${5:-OPEN}" "$2" >"${WORK}/$1.json"
}

run_wait() {
    OUT="$(bash "${SCRIPT}" --pr "${PR}" --head "${HEAD_SHA}" --wait-sec 5 "$@" 2>&1)"
    CODE=$?
}

test_all_green_passes() {
    reply 1 "$(check test COMPLETED SUCCESS),$(check docs COMPLETED SKIPPED)"
    run_wait
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "ci-wait: 通過（2 項）"
}

test_failure_stops_at_once_with_link() {
    reply 1 "$(check lint COMPLETED FAILURE),$(check test IN_PROGRESS '')"
    run_wait --wait-sec 60
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "失敗：lint https://github.com/o/r/actions/runs/100/job/9"
    assert_contains "${OUT}" "ci-wait: 失敗（1 項）"
}

test_status_context_failure_is_failure() {
    reply 1 '{"__typename":"StatusContext","context":"woodpecker","state":"FAILURE","targetUrl":"https://ci.example.com/1"}'
    run_wait
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "失敗：woodpecker https://ci.example.com/1"
}

test_pending_at_segment_end() {
    reply 1 "$(check test IN_PROGRESS '')"
    run_wait --wait-sec 1
    assert_eq "${CODE}" 3 "結束碼"
    assert_contains "${OUT}" "ci-wait: 仍在跑"
}

test_pending_then_green() {
    reply 1 "$(check test QUEUED '')"
    reply 2 "$(check test COMPLETED SUCCESS)"
    run_wait --wait-sec 30
    assert_eq "${CODE}" 0 "結束碼"
}

test_rerun_replaces_old_failure() {
    # 同一個 run 重跑：舊的失敗、新的成功
    reply 1 "$(check test COMPLETED FAILURE 100 2026-01-01T00:00:00Z),$(check test COMPLETED SUCCESS 100 2026-01-01T01:00:00Z)"
    run_wait
    assert_eq "${CODE}" 0 "結束碼"
}

test_queued_rerun_is_not_hidden_by_old_result() {
    # 重跑排隊中時 startedAt 是零值，不可因此沿用舊的成功結果
    reply 1 "$(check test COMPLETED SUCCESS 100 2026-01-01T00:00:00Z),$(check test QUEUED '' 100 0001-01-01T00:00:00Z)"
    run_wait --wait-sec 1
    assert_eq "${CODE}" 3 "結束碼"
}

test_same_name_in_other_run_is_kept() {
    # push 與 pull_request 各觸發一次：其中一個失敗就是失敗
    reply 1 "$(check test COMPLETED FAILURE 100 2026-01-01T00:00:00Z),$(check test COMPLETED SUCCESS 200 2026-01-01T01:00:00Z)"
    run_wait
    assert_eq "${CODE}" 1 "結束碼"
}

test_waits_for_head_to_update() {
    # 舊 head 的 check 是綠的，不可當成通過
    reply 1 "$(check test COMPLETED SUCCESS)" old000
    reply 2 "$(check test COMPLETED FAILURE)"
    run_wait --wait-sec 30
    assert_eq "${CODE}" 1 "結束碼"
}

test_head_never_updates_is_error() {
    reply 1 "$(check test COMPLETED SUCCESS)" old000
    CI_WAIT_HEAD_TRIES=2 run_wait --wait-sec 30
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "old000"
}

test_no_checks_twice_means_no_ci() {
    reply 1 ""
    run_wait --wait-sec 30
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "ci-wait: 沒有 CI"
}

test_checks_registered_late() {
    reply 1 ""
    reply 2 "$(check test COMPLETED FAILURE)"
    run_wait --wait-sec 30
    assert_eq "${CODE}" 1 "結束碼"
}

test_no_checks_while_mergeable_unknown_is_not_no_ci() {
    reply 1 "" "${HEAD_SHA}" UNKNOWN
    reply 4 "" "${HEAD_SHA}" CONFLICTING
    run_wait --wait-sec 60
    assert_eq "${CODE}" 4 "結束碼"
}

test_conflicting_pr_is_reported() {
    reply 1 "" "${HEAD_SHA}" CONFLICTING
    run_wait --wait-sec 60
    assert_eq "${CODE}" 4 "結束碼"
    assert_contains "${OUT}" "ci-wait: PR 與主幹衝突"
}

test_closed_pr_is_error() {
    reply 1 "$(check test COMPLETED SUCCESS)" "${HEAD_SHA}" UNKNOWN CLOSED
    run_wait
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "CLOSED"
}

test_transient_query_failure_recovers() {
    echo QUERY_ERROR >"${WORK}/1.json"
    reply 2 "$(check test COMPLETED SUCCESS)"
    run_wait --wait-sec 30
    assert_eq "${CODE}" 0 "結束碼"
}

test_query_always_failing_is_error() {
    echo QUERY_ERROR >"${WORK}/1.json"
    run_wait --wait-sec 1
    assert_eq "${CODE}" 2 "結束碼"
}

test_missing_argument_is_error() {
    OUT="$(bash "${SCRIPT}" --pr "${PR}" 2>&1)"
    CODE=$?
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "ci-wait: 參數錯誤"
}

for t in $(declare -F | awk '$3 ~ /^test_/ {print $3}'); do
    CURRENT_OK=1
    setup_sandbox
    "$t"
    teardown_sandbox
    if [[ "${CURRENT_OK}" -eq 1 ]]; then
        PASSED=$((PASSED + 1))
        printf 'PASS %s\n' "$t"
    else
        FAILED=$((FAILED + 1))
        printf 'FAIL %s\n' "$t"
    fi
done

printf '\n通過 %d，失敗 %d\n' "${PASSED}" "${FAILED}"
[[ "${FAILED}" -eq 0 ]]
