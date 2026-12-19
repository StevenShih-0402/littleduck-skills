#!/usr/bin/env bash
# tests/.claude/skills/issue-integrator/scripts/merge-lock.test.sh
# 合併鎖腳本的測試：取得、等待、沿用、renew、殘留清除與釋放。以假 gh 回報 PR 狀態，不連 GitHub。
#
# 執行：bash tests/.claude/skills/issue-integrator/scripts/merge-lock.test.sh
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../../.." && pwd)"
SCRIPT="${REPO_DIR}/.claude/skills/issue-integrator/scripts/merge-lock.sh"

PASSED=0
FAILED=0
CURRENT_OK=1
ORIGINAL_PATH="${PATH}"
PR1="https://github.com/o/r/pull/1"
PR2="https://github.com/o/r/pull/2"

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "${3:-} 預期 [$2]，實際 [$1]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "${3:-} 應包含 [$2]，實際：$1"; }

setup_sandbox() {
    WORK="$(mktemp -d)"
    git init -q -b main "${WORK}/repo"
    git -C "${WORK}/repo" -c user.name=t -c user.email=t@example.com commit -q --allow-empty -m init
    git -C "${WORK}/repo" worktree add -q -b other "${WORK}/wt" 2>/dev/null
    LOCK="${WORK}/repo/.git/littleduck-merge.lock"
    mkdir "${WORK}/bin" "${WORK}/pr"
    # 假 gh：gh pr view <網址> …，狀態讀 pr/<網址最後一段>，沒有該檔就失敗
    cat >"${WORK}/bin/gh" <<EOF
#!/usr/bin/env bash
cat "${WORK}/pr/\${3##*/}" 2>/dev/null
EOF
    chmod +x "${WORK}/bin/gh"
    export PATH="${WORK}/bin:${ORIGINAL_PATH}" MERGE_LOCK_POLL_SEC=1 MERGE_LOCK_PR_CHECK_SEC=0
    printf 'OPEN\n' >"${WORK}/pr/1"
    printf 'OPEN\n' >"${WORK}/pr/2"
}

teardown_sandbox() { rm -rf "${WORK}"; }

run_lock() {
    OUT="$(bash "${SCRIPT}" "$@" --dir "${DIR:-${WORK}/repo}" 2>&1)"
    CODE=$?
}

age_holder() { # age_holder <秒>：把持有者的時間往前推
    local past=$(($(date +%s) - $1))
    sed -i.bak -e "s/^since=.*/since=${past}/" -e "s/^renewed=.*/renewed=${past}/" "${LOCK}/holder"
    rm -f "${LOCK}/holder.bak"
}

test_acquire_free_lock() {
    run_lock acquire --change a-1 --pr "${PR1}"
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "merge-lock: 取得（a-1"
    run_lock status
    assert_eq "${CODE}" 1 "status 結束碼"
    assert_contains "${OUT}" "a-1"
}

test_other_change_times_out_across_worktrees() {
    # Arrange：在主 worktree 取得
    run_lock acquire --change a-1 --pr "${PR1}"
    # Act：另一份 worktree 的任務來要
    DIR="${WORK}/wt" run_lock acquire --change b-2 --pr "${PR2}" --wait-sec 1
    # Assert
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "merge-lock: 仍被持有（a-1"
}

test_waiter_acquires_after_release() {
    # Arrange
    run_lock acquire --change a-1 --pr "${PR1}"
    (sleep 2 && bash "${SCRIPT}" release --change a-1 --dir "${WORK}/repo" >/dev/null) &
    # Act
    run_lock acquire --change b-2 --pr "${PR2}" --wait-sec 15
    wait
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "merge-lock: 取得（b-2"
}

test_same_change_resumes_without_waiting() {
    run_lock acquire --change a-1 --pr "${PR1}"
    run_lock acquire --change a-1 --pr "${PR1}"
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "merge-lock: 沿用（a-1）"
}

test_renew_extends_hold() {
    # Arrange：接近上限時 renew
    run_lock acquire --change a-1 --pr "${PR1}"
    age_holder 7000
    # Act
    run_lock renew --change a-1
    assert_eq "${CODE}" 0 "renew 結束碼"
    # Assert：等待者不會判為殘留
    MERGE_LOCK_MAX_HOLD_SEC=6000 run_lock acquire --change b-2 --pr "${PR2}"
    assert_eq "${CODE}" 1 "等待者結束碼"
}

test_renew_fails_when_lock_lost() {
    # Arrange
    run_lock acquire --change b-2 --pr "${PR2}"
    # Act
    run_lock renew --change a-1
    # Assert
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "merge-lock: 鎖已不是自己的（持有者：b-2）"
}

test_renew_fails_when_no_lock() {
    run_lock renew --change a-1
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "merge-lock: 鎖已不是自己的"
}

test_merged_pr_lock_is_cleared() {
    # Arrange
    run_lock acquire --change a-1 --pr "${PR1}"
    printf 'MERGED\n' >"${WORK}/pr/1"
    # Act
    run_lock acquire --change b-2 --pr "${PR2}"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "merge-lock: 清除殘留鎖（a-1"
    assert_contains "${OUT}" "merge-lock: 取得（b-2"
}

test_expired_lock_is_cleared() {
    run_lock acquire --change a-1 --pr "${PR1}"
    age_holder 7300
    run_lock acquire --change b-2 --pr "${PR2}"
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "超過 120 分鐘"
}

test_unknown_pr_state_is_not_stale() {
    run_lock acquire --change a-1 --pr "${PR1}"
    rm "${WORK}/pr/1"
    run_lock acquire --change b-2 --pr "${PR2}"
    assert_eq "${CODE}" 1 "結束碼"
}

test_lock_without_holder_is_cleared_after_grace() {
    # Arrange：持有者死在建立目錄與寫入之間
    mkdir "${LOCK}"
    run_lock acquire --change b-2 --pr "${PR2}"
    assert_eq "${CODE}" 1 "寬限期內"
    # Act
    touch -t 202001010000 "${LOCK}"
    run_lock acquire --change b-2 --pr "${PR2}"
    # Assert
    assert_eq "${CODE}" 0 "超過寬限期"
}

test_release_only_own_lock() {
    run_lock acquire --change a-1 --pr "${PR1}"
    run_lock release --change b-2
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "merge-lock: 持有者是 a-1，未釋放"
    run_lock release --change a-1
    assert_contains "${OUT}" "merge-lock: 已釋放"
    run_lock status
    assert_eq "${CODE}" 0 "釋放後 status"
}

test_release_force_removes_other_lock() {
    run_lock acquire --change a-1 --pr "${PR1}"
    run_lock release --change b-2 --force
    assert_contains "${OUT}" "merge-lock: 已釋放"
    run_lock status
    assert_eq "${CODE}" 0 "釋放後 status"
}

test_concurrent_waiters_get_one_winner() {
    # Arrange：殘留鎖，6 個等待者同時搶
    run_lock acquire --change old-0 --pr "${PR1}"
    printf 'MERGED\n' >"${WORK}/pr/1"
    local i
    # Act
    for i in 1 2 3 4 5 6; do
        bash "${SCRIPT}" acquire --change "c-${i}" --pr "${PR2}" --dir "${WORK}/repo" >"${WORK}/out.${i}" 2>&1 &
    done
    wait
    # Assert
    assert_eq "$(grep -l 'merge-lock: 取得' "${WORK}"/out.* | wc -l | tr -d ' ')" 1 "取得的數量"
    assert_eq "$(find "${WORK}/repo/.git" -maxdepth 1 -name 'littleduck-merge.lock*' | wc -l | tr -d ' ')" 1 "鎖目錄數量"
}

test_invalid_arguments() {
    run_lock acquire --change a-1
    assert_eq "${CODE}" 2 "缺 --pr"
    run_lock acquire --change '../x' --pr "${PR1}"
    assert_eq "${CODE}" 2 "change 不合法"
    run_lock acquire --change a-1 --pr "${PR1}" --wait-sec 十
    assert_eq "${CODE}" 2 "秒數不合法"
    run_lock 不存在
    assert_contains "${OUT}" "merge-lock: 參數錯誤"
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
