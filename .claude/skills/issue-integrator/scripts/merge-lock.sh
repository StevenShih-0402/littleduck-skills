#!/usr/bin/env bash
# .claude/skills/issue-integrator/scripts/merge-lock.sh
# 合併鎖：同一個 repo 同一時間只讓一個任務做「同步主幹、重驗、等 CI、合併」。
#
# 用法（皆可加 --dir <repo 或任一 worktree>，預設目前目錄）：
#   merge-lock.sh acquire --change <change-id> --pr <PR 網址> [--wait-sec <秒，預設 0>]
#   merge-lock.sh renew   --change <change-id>
#   merge-lock.sh release --change <change-id> [--force]
#   merge-lock.sh status
#
# 結束碼（最後一行以 "merge-lock: " 開頭說明結果）：
#   acquire  0 取得，或本來就是自己的而沿用；1 等到期限仍被別人持有
#   renew    0 仍是自己的，已更新時間；1 鎖已不是自己的，呼叫端必須停下
#   release  0（不是自己的就不動；--force 不論持有者都移除，只給 user 手動處理）
#   status   0 沒有持有者；1 有持有者
#   皆同     2 參數或環境錯誤
#
# 鎖是 git common dir 下的目錄，所有 worktree 共用；以 mkdir 的原子性取得。持有者以 change-id 識別，
# 因為合併段由多次獨立的指令呼叫組成，沒有能持續存活的程序可當持有者。
# 殘留判定（只在被別人持有時做）：持有者的 PR 已 MERGED／CLOSED、超過 120 分鐘沒有 renew，
# 或目錄內沒有持有者記錄超過 60 秒。PR 狀態查不到時不算殘留。
# 移除鎖之前先取得互斥目錄（<鎖>.guard）再核對一次內容：多個等待者同時判定殘留時，
# 較慢的那個不會把新持有者的鎖當成舊的清掉。就算鎖真的丟了，持有者下一次 renew 會失敗而停下。
#
# 只用 bash 3.2 語法，不依賴 flock（macOS 沒有內建）。
# 測試用環境變數：MERGE_LOCK_POLL_SEC、MERGE_LOCK_PR_CHECK_SEC、MERGE_LOCK_MAX_HOLD_SEC。
set -uo pipefail

POLL_SEC="${MERGE_LOCK_POLL_SEC:-10}"
PR_CHECK_SEC="${MERGE_LOCK_PR_CHECK_SEC:-60}"
MAX_HOLD_SEC="${MERGE_LOCK_MAX_HOLD_SEC:-7200}"
NO_HOLDER_SEC=60

finish() {
    echo "merge-lock: $2"
    exit "$1"
}
arg_error() { finish 2 "參數錯誤（$1）"; }
now() { date +%s; }
is_uint() { [[ "$1" =~ ^[0-9]+$ ]]; }

# ---- 持有者記錄 ----
HOLDER="" # holder 檔全文，沒有就是空字串
field() { printf '%s\n' "$HOLDER" | sed -n "s/^$1=//p"; }

read_holder() {
    HOLDER="$(cat "$LOCK/holder" 2>/dev/null)"
    [[ -n "$HOLDER" ]]
}

# write_holder <change> <pr> <since>：先寫暫存檔再改名，讀的人不會讀到半份
write_holder() {
    local tmp="$LOCK/holder.tmp.$$"
    { printf 'change=%s\npr=%s\nsince=%s\nrenewed=%s\n' "$1" "$2" "$3" "$(now)" >"$tmp"; } 2>/dev/null &&
        mv "$tmp" "$LOCK/holder" 2>/dev/null
}

held_minutes() {
    local since
    since="$(field since)"
    is_uint "$since" || since="$(now)"
    echo $((($(now) - since) / 60))
}

# refresh <change> [pr]：持有者仍是自己才更新時間，寫完再讀一次確認
refresh() {
    read_holder && [[ "$(field change)" == "$1" ]] || return 1
    write_holder "$1" "${2:-$(field pr)}" "$(field since)" || return 1
    read_holder && [[ "$(field change)" == "$1" ]]
}

# older_than_grace <目錄>：建立後超過寬限期
older_than_grace() {
    local mtime
    mtime="$(stat -c %Y "$1" 2>/dev/null || stat -f %m "$1" 2>/dev/null)"
    is_uint "$mtime" && (($(now) - mtime > NO_HOLDER_SEC))
}

# remove_lock <預期的 holder 全文>：在互斥目錄內重新核對，相符才移除
remove_lock() {
    local guard="$LOCK.guard" moved="$LOCK.removing.$$" ok=1
    if ! mkdir "$guard" 2>/dev/null; then
        # 前一個移除者中途死掉時，互斥目錄會留下來
        if older_than_grace "$guard"; then rmdir "$guard" 2>/dev/null; fi
        return 1
    fi
    # 沒有記錄的鎖可能是別人剛建好、還沒寫入，所以要再看一次時間
    if [[ "$(cat "$LOCK/holder" 2>/dev/null)" == "$1" ]] &&
        { [[ -n "$1" ]] || older_than_grace "$LOCK"; } &&
        mv "$LOCK" "$moved" 2>/dev/null; then
        if [[ "$(cat "$moved/holder" 2>/dev/null)" == "$1" ]]; then
            rm -f "$moved/holder" "$moved"/holder.tmp.*
            rmdir "$moved" 2>/dev/null
            ok=0
        elif [[ ! -e "$LOCK" ]]; then
            # 核對與改名之間持有者剛好 renew：放回去
            mv "$moved" "$LOCK" 2>/dev/null
        fi
    fi
    rmdir "$guard" 2>/dev/null
    return "$ok"
}

# ---- 殘留判定 ----
STALE_REASON=""
LAST_PR_CHECK=0

pr_state() {
    if command -v timeout >/dev/null 2>&1; then
        timeout 15 gh pr view "$1" --json state --jq .state 2>/dev/null </dev/null
    else
        gh pr view "$1" --json state --jq .state 2>/dev/null </dev/null
    fi
}

# is_stale：依 HOLDER 目前的內容判定，原因放 STALE_REASON
is_stale() {
    local state renewed
    if [[ -z "$HOLDER" ]]; then
        STALE_REASON="沒有持有者記錄"
        older_than_grace "$LOCK"
        return
    fi
    renewed="$(field renewed)"
    if is_uint "$renewed" && (($(now) - renewed > MAX_HOLD_SEC)); then
        STALE_REASON="超過 $((MAX_HOLD_SEC / 60)) 分鐘沒有更新"
        return 0
    fi
    if (($(now) - LAST_PR_CHECK >= PR_CHECK_SEC)); then
        LAST_PR_CHECK="$(now)"
        state="$(pr_state "$(field pr)")"
        if [[ "$state" == MERGED || "$state" == CLOSED ]]; then
            STALE_REASON="PR 已 ${state}"
            return 0
        fi
    fi
    return 1
}

# ---- 子指令 ----
cmd_acquire() {
    local start deadline owner remaining missing=0 unwritten=0
    [[ -n "$pr" ]] || arg_error "acquire 需要 --pr"
    is_uint "$wait_sec" || arg_error "--wait-sec 必須是非負整數"
    start="$(now)"
    deadline=$((start + wait_sec))
    while true; do
        if mkdir "$LOCK" 2>/dev/null; then
            write_holder "$change" "$pr" "$(now)" && finish 0 "取得（${change}，等待 $(($(now) - start)) 秒）"
            unwritten=$((unwritten + 1))
            ((unwritten < 5)) || finish 2 "環境錯誤（無法寫入 ${LOCK}）"
            rmdir "$LOCK" 2>/dev/null
            continue
        fi
        if [[ ! -d "$LOCK" ]]; then
            # 別人剛釋放就立刻重試；連續多次都建不起來才是環境問題
            missing=$((missing + 1))
            ((missing < 20)) || finish 2 "環境錯誤（無法建立 ${LOCK}）"
            continue
        fi
        missing=0
        if read_holder && [[ "$(field change)" == "$change" ]]; then
            refresh "$change" "$pr" && finish 0 "沿用（${change}）"
            continue
        fi
        owner="$(field change)"
        if is_stale && remove_lock "$HOLDER"; then
            echo "merge-lock: 清除殘留鎖（${owner:-不明}：${STALE_REASON}）"
            continue
        fi
        remaining=$((deadline - $(now)))
        ((remaining > 0)) || finish 1 "仍被持有（${owner:-不明}，$(field pr)，已持有 $(held_minutes) 分鐘）"
        sleep "$((remaining < POLL_SEC ? remaining : POLL_SEC))"
    done
}

cmd_renew() {
    refresh "$change" && finish 0 "仍持有（${change}）"
    finish 1 "鎖已不是自己的（持有者：$(field change)）"
}

cmd_release() {
    local tries=0
    while [[ -d "$LOCK" ]]; do
        read_holder
        if [[ "$force" == 0 && "$(field change)" != "$change" ]]; then
            finish 0 "持有者是 $(field change)，未釋放"
        fi
        remove_lock "$HOLDER" && finish 0 "已釋放"
        # 有等待者正在核對同一個鎖，稍後再試
        tries=$((tries + 1))
        ((tries < 5)) || finish 2 "環境錯誤（無法移除 ${LOCK}）"
        sleep 1
    done
    finish 0 "沒有持有者，未釋放"
}

cmd_status() {
    [[ -d "$LOCK" ]] || finish 0 "沒有持有者"
    read_holder
    finish 1 "被持有（$(field change)，$(field pr)，已持有 $(held_minutes) 分鐘）"
}

command="${1:-}"
(($# > 0)) && shift
case "$command" in
    acquire | renew | release | status) ;;
    *) arg_error "子指令應為 acquire、renew、release 或 status" ;;
esac

change=""
pr=""
wait_sec=0
force=0
dir="."
while (($# > 0)); do
    case "$1" in
        --force)
            force=1
            shift
            continue
            ;;
        --change | --pr | --wait-sec | --dir) (($# >= 2)) || arg_error "$1 缺少值" ;;
        *) arg_error "不認得的參數：$1" ;;
    esac
    case "$1" in
        --change) change="$2" ;;
        --pr) pr="$2" ;;
        --wait-sec) wait_sec="$2" ;;
        --dir) dir="$2" ;;
    esac
    shift 2
done
if [[ "$command" != status ]]; then
    [[ "$change" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || arg_error "--change 必填，只接受英數、點、底線與連字號"
fi

common_dir="$(git -C "$dir" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" ||
    finish 2 "環境錯誤（${dir} 不在 git repo 內，或 git 早於 2.31）"
LOCK="${common_dir}/littleduck-merge.lock"

"cmd_${command}"
