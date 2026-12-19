#!/usr/bin/env bash
# tests/.claude/skills/issue-integrator/scripts/heavy-lock.test.sh
# 重型指令排隊鎖的測試：輪流執行、結束碼照傳、逾時、持有者被強制結束、背景執行與分段等待。
#
# 執行：bash tests/.claude/skills/issue-integrator/scripts/heavy-lock.test.sh
# 鎖檔指向沙箱，不碰使用者真正的鎖。
set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../../../../.." && pwd)"
SCRIPT="$REPO_DIR/.claude/skills/issue-integrator/scripts/heavy-lock.sh"

PASSED=0
FAILED=0
CURRENT_OK=1

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "$3 預期 [$2]，實際 [$1]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "應包含 [$2]，實際：$1"; }

setup_sandbox() {
    WORK="$(mktemp -d)"
    mkdir "$WORK/a" "$WORK/b"
    export HEAVY_LOCK_FILE="$WORK/state/heavy.lock" HEAVY_LOCK_POLL_SEC=1
    unset HEAVY_LOCK_HELD
}

teardown_sandbox() {
    touch "$WORK/stop"
    wait
    rm -rf "$WORK"
}

# wait_for <檔案>：最多等 10 秒
wait_for() {
    local i
    for ((i = 0; i < 100; i++)); do
        [[ -e "$1" ]] && return 0
        sleep 0.1
    done
    fail "等不到 $1"
    return 1
}

# hold：在專案 a 佔住鎖，直到 stop 檔出現
hold() {
    (cd "$WORK/a" && exec bash "$SCRIPT" run --label a-test -- bash -c "touch $WORK/held; for i in {1..150}; do [[ -e $WORK/stop ]] && break; sleep 0.1; done; echo a結束 >>$WORK/order") >/dev/null 2>&1 &
    HOLDER_PID=$!
    wait_for "$WORK/held"
}

test_exit_code_and_output_pass_through() {
    # Act
    OUT="$(bash "$SCRIPT" run --label x -- bash -c 'echo 內容; exit 7' 2>"$WORK/err")"
    CODE=$?
    # Assert
    assert_eq "$CODE" 7 "結束碼"
    assert_eq "$OUT" "內容" "標準輸出"
    assert_contains "$(cat "$WORK/err")" "heavy-lock: 結束（exit 7，來源 指令"
}

test_second_project_waits_for_the_first() {
    # Arrange
    hold
    # Act：專案 b 排隊，確認等待期間沒有執行，再放行 a
    (cd "$WORK/b" && bash "$SCRIPT" run --label b-test -- bash -c "echo b開始 >>$WORK/order") 2>"$WORK/b.err" &
    local waiter=$!
    sleep 1.5
    [[ ! -e "$WORK/order" ]] || fail "a 還沒結束，b 就執行了"
    touch "$WORK/stop"
    wait "$waiter"
    # Assert
    assert_eq "$(tr '\n' ' ' <"$WORK/order")" "a結束 b開始 " "執行順序"
    assert_contains "$(cat "$WORK/b.err")" "a-test"
}

test_many_waiters_never_overlap() {
    local i
    for i in 1 2 3 4 5 6; do
        bash "$SCRIPT" run --label "w$i" -- bash -c "mkdir $WORK/busy || touch $WORK/overlap; sleep 0.2; rmdir $WORK/busy; echo $i >>$WORK/done" 2>/dev/null &
    done
    wait
    [[ ! -e "$WORK/overlap" ]] || fail "有兩個指令同時執行"
    assert_eq "$(wc -l <"$WORK/done" | tr -d ' ')" 6 "完成數"
}

test_wait_timeout_does_not_run_the_command() {
    hold
    OUT="$(bash "$SCRIPT" run --label b --wait-sec 1 -- touch "$WORK/ran" 2>&1)"
    CODE=$?
    assert_eq "$CODE" 75 "結束碼"
    [[ ! -e "$WORK/ran" ]] || fail "逾時後仍執行了指令"
    assert_contains "$OUT" "來源 排隊鎖：等待逾時"
}

test_killed_holder_releases_the_lock() {
    hold
    kill -9 "$HOLDER_PID"
    OUT="$(bash "$SCRIPT" run --label b --wait-sec 5 -- echo 執行了 2>/dev/null)"
    CODE=$?
    assert_eq "$CODE" 0 "結束碼"
    assert_eq "$OUT" "執行了" "輸出"
}

test_terminated_wrapper_stops_the_command() {
    bash "$SCRIPT" run --label x -- bash -c "echo \$\$ >$WORK/pid; touch $WORK/started; exec sleep 30" 2>/dev/null &
    local wrapper=$!
    wait_for "$WORK/started"
    kill -TERM "$wrapper"
    wait "$wrapper"
    assert_eq "$?" 143 "結束碼"
    if kill -0 "$(cat "$WORK/pid")" 2>/dev/null; then fail "指令還在執行"; fi
}

test_leftover_child_does_not_hold_the_lock() {
    # 指令留下背景程序（例：編譯器的常駐程序）時，鎖仍要釋放
    bash "$SCRIPT" run --label x -- bash -c 'sleep 5 >/dev/null 2>&1 &' 2>/dev/null
    OUT="$(bash "$SCRIPT" status)"
    assert_eq "$?" 0 "status 結束碼"
}

test_nested_run_does_not_deadlock() {
    OUT="$(bash "$SCRIPT" run --label outer -- bash "$SCRIPT" run --label inner --wait-sec 2 -- echo 內層 2>/dev/null)"
    assert_eq "$?" 0 "結束碼"
    assert_eq "$OUT" "內層" "輸出"
}

test_status_names_the_holder() {
    OUT="$(bash "$SCRIPT" status)"
    assert_eq "$?" 0 "沒有人使用時"
    hold
    OUT="$(bash "$SCRIPT" status)"
    assert_eq "$?" 1 "有人使用時"
    assert_contains "$OUT" "a-test"
    assert_contains "$OUT" "$WORK/a"
}

test_background_run_reports_through_wait() {
    # 還在執行 → 3；完成且成功 → 0
    bash "$SCRIPT" run --label x --out "$WORK/out" -- bash -c "for i in {1..100}; do [[ -e $WORK/stop ]] && break; sleep 0.1; done; echo 測試全過" &
    OUT="$(bash "$SCRIPT" wait --out "$WORK/out" --wait-sec 1)"
    assert_eq "$?" 3 "還在執行"
    touch "$WORK/stop"
    OUT="$(bash "$SCRIPT" wait --out "$WORK/out" --wait-sec 10)"
    assert_eq "$?" 0 "完成"
    assert_contains "$OUT" "測試全過"
}

test_wait_reports_a_failed_command() {
    bash "$SCRIPT" run --label x --out "$WORK/out" -- bash -c 'echo 壞了; exit 3'
    OUT="$(bash "$SCRIPT" wait --out "$WORK/out" --wait-sec 5)"
    assert_eq "$?" 1 "結束碼"
    assert_contains "$OUT" "壞了"
    assert_contains "$OUT" "exit 3"
}

test_wait_detects_a_dead_runner() {
    bash "$SCRIPT" run --label x --out "$WORK/out" -- sleep 3 &
    local wrapper=$!
    wait_for "$WORK/out"
    sleep 0.5
    kill -9 "$wrapper"
    OUT="$(bash "$SCRIPT" wait --out "$WORK/out" --wait-sec 20)"
    assert_eq "$?" 2 "結束碼"
    assert_contains "$OUT" "結果無效"
}

test_works_without_flock_command() {
    # macOS 沒有 flock 指令：改用 perl，仍要互斥
    command -v perl >/dev/null || return 0
    mkdir "$WORK/bin"
    local tool
    for tool in bash cat date dirname mkdir mv perl sed sleep tail touch grep; do ln -s "$(command -v $tool)" "$WORK/bin/$tool"; done
    hold
    OUT="$(PATH="$WORK/bin" bash "$SCRIPT" run --label b --wait-sec 1 -- touch "$WORK/ran" 2>&1)"
    assert_eq "$?" 75 "有人持有時的結束碼"
    touch "$WORK/stop"
    wait
    OUT="$(PATH="$WORK/bin" bash "$SCRIPT" run --label b --wait-sec 5 -- echo 執行了 2>/dev/null)"
    assert_eq "$OUT" "執行了" "釋放後的輸出"
}

test_unusable_lock_location_still_runs() {
    touch "$WORK/file"
    OUT="$(HEAVY_LOCK_FILE="$WORK/file/heavy.lock" bash "$SCRIPT" run --label x -- echo 執行了 2>"$WORK/err")"
    assert_eq "$?" 0 "結束碼"
    assert_eq "$OUT" "執行了" "輸出"
    assert_contains "$(cat "$WORK/err")" "來源 未加鎖"
}

test_invalid_arguments() {
    OUT="$(bash "$SCRIPT" run --label x 2>&1)"
    assert_eq "$?" 2 "沒有指令"
    OUT="$(bash "$SCRIPT" run --wait-sec 十 -- true 2>&1)"
    assert_eq "$?" 2 "秒數不合法"
    OUT="$(bash "$SCRIPT" wait 2>&1)"
    assert_eq "$?" 2 "wait 缺 --out"
    OUT="$(bash "$SCRIPT" 不存在 2>&1)"
    assert_contains "$OUT" "參數錯誤"
}

for t in $(declare -F | awk '$3 ~ /^test_/ {print $3}'); do
    CURRENT_OK=1
    setup_sandbox
    "$t"
    teardown_sandbox
    if [[ "$CURRENT_OK" -eq 1 ]]; then
        PASSED=$((PASSED + 1))
        printf 'PASS %s\n' "$t"
    else
        FAILED=$((FAILED + 1))
        printf 'FAIL %s\n' "$t"
    fi
done

printf '\n通過 %d，失敗 %d\n' "$PASSED" "$FAILED"
[[ "$FAILED" -eq 0 ]]
