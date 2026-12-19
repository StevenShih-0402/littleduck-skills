#!/usr/bin/env bash
# .claude/skills/issue-integrator/scripts/heavy-lock.sh
# 重型指令排隊鎖：同一個使用者的所有專案共用一把，測試、編譯、變異測試一次只執行一個。
#
# 用法：
#   heavy-lock.sh run [--label <標籤>] [--wait-sec <秒，預設 3600>] [--out <輸出檔>] -- <指令> [參數…]
#       等到鎖再執行指令。--out 給背景執行用：輸出全部寫進該檔（每次用新的暫存檔）
#   heavy-lock.sh wait --out <輸出檔> [--wait-sec <秒，預設 540>]
#       等 run --out 的指令結束，印出輸出的最後 40 行
#   heavy-lock.sh status
#
# 結束碼：
#   run     指令自己的結束碼；75 等鎖逾時，指令沒有執行；2 參數錯誤
#   wait    0 指令成功；1 指令失敗或等鎖逾時；3 還沒結束，再執行一次；2 參數錯誤，或執行程序已不在、結果無效
#   status  0 沒有人使用；1 使用中
# run 的最後一行固定是「heavy-lock: 結束（exit <N>，來源 …）」。指令自己也可能回 2 或 75，以「來源」區分：
#   指令＝指令的結果；未加鎖＝指令的結果，但環境無法加鎖；排隊鎖：…＝指令沒有執行。
#
# 鎖是作業系統的檔案鎖（flock），程序結束就由核心釋放，不會有殘留鎖；鎖檔會一直留著，不需要刪。
# 指令不繼承鎖，所以它留下的常駐程序不會占住鎖；代價是本腳本被 kill -9 時，還在執行的指令不再受保護。
# macOS 沒有 flock 指令，改用 perl 取同一種鎖。兩者都沒有或鎖檔建不起來時，照常執行並標示未加鎖。
# 環境變數：HEAVY_LOCK_FILE（鎖檔位置；所有專案要一致）、HEAVY_LOCK_POLL_SEC。
set -uo pipefail

LOCK="${HEAVY_LOCK_FILE:-$HOME/.cache/littleduck/heavy.lock}"
HOLDER="$LOCK.holder" # 只供顯示；鎖沒被持有時內容無意義
POLL_SEC="${HEAVY_LOCK_POLL_SEC:-3}"
MESSAGE_SEC=60

now() { date +%s; }
is_uint() { [[ "$1" =~ ^[0-9]+$ ]]; }
finish_run() {
    printf '\nheavy-lock: 結束（exit %s，來源 %s）\n' "$1" "$2" >&2
    exit "$1"
}
arg_error() { finish_run 2 "排隊鎖：參數錯誤，$1"; }

# ---- 鎖 ----
open_lock() {
    command -v flock >/dev/null 2>&1 || command -v perl >/dev/null 2>&1 || return 1
    mkdir -p "$(dirname "$LOCK")" 2>/dev/null && { exec 9>>"$LOCK"; } 2>/dev/null
}

try_lock() {
    if command -v flock >/dev/null 2>&1; then
        flock -n 9
    else
        perl -MFcntl=:flock -e 'open(my $f, ">&=", 9) or exit 2; exit(flock($f, LOCK_EX | LOCK_NB) ? 0 : 1)'
    fi
}

describe_holder() {
    local since
    since="$(sed -n 's/^since=//p' "$HOLDER" 2>/dev/null)"
    is_uint "$since" || since="$(now)"
    echo "$(sed -n 's/^label=//p' "$HOLDER" 2>/dev/null)，$(sed -n 's/^cwd=//p' "$HOLDER" 2>/dev/null)，已執行 $((($(now) - since) / 60)) 分鐘"
}

wait_for_lock() {
    local deadline=$(($(now) + wait_sec)) next_message=0 remaining
    until try_lock; do
        remaining=$((deadline - $(now)))
        ((remaining > 0)) || finish_run 75 "排隊鎖：等待逾時，使用中的是 $(describe_holder)"
        if (($(now) >= next_message)); then
            echo "heavy-lock: 等待中（使用中的是 $(describe_holder)）" >&2
            next_message=$(($(now) + MESSAGE_SEC))
        fi
        sleep "$((remaining < POLL_SEC ? remaining : POLL_SEC))"
    done
    printf 'label=%s\ncwd=%s\nsince=%s\n' "$label" "$PWD" "$(now)" >"$HOLDER.$$" && mv "$HOLDER.$$" "$HOLDER"
}

# ---- 子指令 ----
child=""
signaled=""
forward() {
    signaled="$1"
    [[ -z "$child" ]] || kill -TERM "$child" 2>/dev/null
}

cmd_run() {
    local source="指令" code
    (($# > 0)) || arg_error "沒有要執行的指令"
    is_uint "$wait_sec" || arg_error "--wait-sec 必須是非負整數"
    if [[ -n "$out" ]]; then
        { : >"$out"; } 2>/dev/null || arg_error "無法寫入 $out"
        exec >"$out" 2>&1
        echo "heavy-lock: 執行者 $$"
    fi
    [[ -n "$label" ]] || label="$1"
    # 外層已持有鎖（例：Makefile 內又呼叫本腳本）時直接執行，否則會等自己
    if [[ -z "${HEAVY_LOCK_HELD:-}" ]]; then
        if open_lock; then wait_for_lock; else source="未加鎖"; fi
    fi
    trap 'forward 143' TERM
    trap 'forward 130' INT
    trap 'forward 129' HUP
    HEAVY_LOCK_HELD=1 "$@" 9>&- &
    child=$!
    # 收到訊號時 wait 會提早返回，所以等到指令真的結束為止
    while true; do
        wait "$child"
        code=$?
        kill -0 "$child" 2>/dev/null || break
    done
    if [[ -n "$signaled" ]]; then finish_run "$signaled" "排隊鎖：被中斷"; fi
    finish_run "$code" "$source"
}

cmd_wait() {
    local deadline line pid
    [[ -n "$out" ]] || arg_error "wait 需要 --out"
    [[ -n "$wait_sec" ]] || wait_sec=540
    is_uint "$wait_sec" || arg_error "--wait-sec 必須是非負整數"
    deadline=$(($(now) + wait_sec))
    while true; do
        # 先取 pid 狀態再讀結束行，指令剛好在兩步之間結束時才不會誤判
        pid="$(sed -n '1s/^heavy-lock: 執行者 //p' "$out" 2>/dev/null)"
        if [[ -n "$pid" ]] && ! kill -0 "$pid" 2>/dev/null; then pid="dead"; fi
        line="$(grep '^heavy-lock: 結束（exit ' "$out" 2>/dev/null | tail -n 1)"
        if [[ -n "$line" && ("$pid" == dead || -z "$pid") ]]; then
            tail -n 40 "$out"
            [[ "$line" == "heavy-lock: 結束（exit 0，"* ]] && exit 0
            exit 1
        fi
        if [[ "$pid" == dead ]]; then
            tail -n 40 "$out"
            echo "heavy-lock: 執行程序已不在，結果無效，請重跑"
            exit 2
        fi
        if (($(now) >= deadline)); then
            [[ -n "$pid" ]] || { echo "heavy-lock: $out 沒有執行中的指令" && exit 2; }
            tail -n 3 "$out"
            echo "heavy-lock: 還沒結束"
            exit 3
        fi
        sleep 1
    done
}

cmd_status() {
    if ! open_lock; then
        echo "heavy-lock: 無法使用 $LOCK，指令會以未加鎖執行"
        exit 0
    fi
    if try_lock; then
        echo "heavy-lock: 沒有人使用"
        exit 0
    fi
    echo "heavy-lock: 使用中（$(describe_holder)）"
    exit 1
}

command="${1:-}"
(($# > 0)) && shift
label=""
wait_sec=""
out=""
while (($# > 0)); do
    case "$1" in
        --)
            shift
            break
            ;;
        --label | --wait-sec | --out) (($# >= 2)) || arg_error "$1 缺少值" ;;
        *) arg_error "不認得的參數 $1（指令要寫在 -- 之後）" ;;
    esac
    case "$1" in
        --label) label="$2" ;;
        --wait-sec) wait_sec="$2" ;;
        --out) out="$2" ;;
    esac
    shift 2
done

case "$command" in
    run)
        [[ -n "$wait_sec" ]] || wait_sec=3600
        cmd_run "$@"
        ;;
    wait) cmd_wait ;;
    status) cmd_status ;;
    *) arg_error "子指令應為 run、wait 或 status" ;;
esac
