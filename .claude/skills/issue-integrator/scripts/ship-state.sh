#!/usr/bin/env bash
# .claude/skills/issue-integrator/scripts/ship-state.sh
# 判斷一張 issue 的既有進度，告訴 /ship-issue 要從哪一步接續。除了 git fetch，只讀不改。
#
# 用法：ship-state.sh --issue <ISSUE-ID> --base <主幹> --wt-root <worktree 根目錄> [--dir <repo>]
#
# 結束碼（最後一行以 "ship-state: " 開頭說明結果）：
#   0  全新，沒有既有進度
#   1  要停下交給 user（有未提交的修改、分支分岔、判斷不了進度等）
#   2  參數或環境錯誤
#   3  可接續，見 step
#   4  已合併，沒有剩下的步驟
# 結束碼 3 時逐行輸出 key=value（結束碼 4 只有 change_id 與 worktree）：
#   step          ship-issue 的步驟編號；rebuild 表示要先執行 command 重建 worktree，再執行一次本腳本
#   change_id、branch、worktree、pr（沒有就空白）
#   stage、last_done、next、paused   handoff.md 狀態區塊的值
#   push          yes 表示有 commit 還沒推送，接續前要先一般 push
#   idle_minutes  最後一筆 commit 距今幾分鐘，用來判斷是不是還有別的 session 在跑
set -uo pipefail

finish() {
    echo "ship-state: $2"
    exit "$1"
}

issue=""
base=""
wt_root=""
dir="."
while (($# > 0)); do
    (($# >= 2)) || finish 2 "參數錯誤（$1 缺少值或不認得）"
    case "$1" in
        --issue) issue="$2" ;;
        --base) base="$2" ;;
        --wt-root) wt_root="$2" ;;
        --dir) dir="$2" ;;
        *) finish 2 "參數錯誤（不認得的參數：$1）" ;;
    esac
    shift 2
done
[[ "$issue" =~ ^[A-Z][A-Z0-9]*-[0-9]+$ ]] || finish 2 "參數錯誤（--issue 應為 Linear 代號，例：ENG-123）"
[[ -n "$base" && -n "$wt_root" ]] || finish 2 "參數錯誤（需要 --base 與 --wt-root）"

# worktree 清單的第一筆一定是主 checkout，從哪個 worktree 執行都一樣
root="$(git -C "$dir" worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p')"
[[ -n "$root" ]] || finish 2 "環境錯誤（$dir 不在 git repo 內）"
repo_git() { git -C "$root" -c core.quotepath=false "$@"; }
err="$(repo_git fetch -q origin 2>&1)" || finish 2 "環境錯誤（無法 fetch origin：$err）"
repo_git rev-parse -q --verify "refs/remotes/origin/$base" >/dev/null || finish 2 "環境錯誤（找不到 origin/$base）"

# ---- 分支 ----
branches="$(repo_git for-each-ref --format='%(refname)' refs/heads refs/remotes/origin |
    sed -e 's|^refs/heads/||' -e 's|^refs/remotes/origin/||' | grep -E "^[^/]+/$issue-" | sort -u)"
if [[ -z "$branches" ]]; then
    existing="$(cd "$root" && grep -lE "^(issues|primary_issue):.*[ ,]$issue([ ,]|$)" \
        openspec/changes/*/.linear.md openspec/changes/archive/*/.linear.md 2>/dev/null)"
    [[ -z "$existing" ]] || finish 1 "這張 issue 已有其他變更目錄，但沒有對應的分支：${existing//$'\n'/、}"
    finish 0 "全新"
fi
if [[ "$branches" == *$'\n'* ]]; then
    finish 1 "這張 issue 有多條分支，無法判斷要接續哪一條：${branches//$'\n'/、}"
fi
branch="$branches"
change_id="$(printf '%s' "${branch#*/}" | tr '[:upper:]' '[:lower:]')"

# ---- PR：有開著的就用它，否則取最新一個 ----
prs="$(cd "$root" && gh pr list --head "$branch" --state all --json state,url --jq '.[] | .state + " " + .url' 2>&1 </dev/null)" ||
    finish 2 "環境錯誤（無法查詢 PR：$prs）"
pr_line="$(printf '%s\n' "$prs" | grep '^OPEN ' | head -n 1)"
[[ -n "$pr_line" ]] || pr_line="$(printf '%s\n' "$prs" | head -n 1)"
pr_state="${pr_line%% *}"
pr="${pr_line#* }"

# ---- worktree ----
wt="$(repo_git worktree list --porcelain |
    awk -v want="branch refs/heads/$branch" '/^worktree / { path = substr($0, 10) } $0 == want { print path }')"
case "$wt_root" in
    /*) expected="${wt_root%/}/$change_id" ;;
    *) expected="$root/${wt_root%/}/$change_id" ;;
esac

step=""
stage=""
last_done=""
next=""
paused=""
push="no"
command=""
resume() {
    local last_commit
    last_commit="$(repo_git log -1 --format=%ct "$([[ -n "$wt" ]] && echo "$branch" || echo "${start:-origin/$base}")" 2>/dev/null)"
    echo "step=$step"
    [[ -z "$command" ]] || echo "command=$command"
    echo "change_id=$change_id"
    echo "branch=$branch"
    echo "worktree=${wt:-$expected}"
    echo "pr=$pr"
    echo "stage=$stage"
    echo "last_done=$last_done"
    echo "next=$next"
    echo "paused=$paused"
    echo "push=$push"
    echo "idle_minutes=$((($(date +%s) - ${last_commit:-0}) / 60))"
    finish 3 "可接續（$step）"
}

# 變更目錄：進行中或已歸檔
change_dir() {
    local found
    for found in "$wt/openspec/changes/$change_id" "$wt"/openspec/changes/archive/*-"$change_id"; do
        if [[ -e "$found/handoff.md" ]]; then
            echo "$found"
            return
        fi
    done
}
# pending_ops <pre|post>：還有沒勾選的維運任務
pending_ops() { grep -qE "^- \[ \] .*\[OPS:$1\]" "$(change_dir)/tasks.md" 2>/dev/null; }

if [[ "$pr_state" == MERGED ]]; then
    # 合併後的維運紀錄只寫在 worktree、不提交，所以這裡不檢查工作樹
    if [[ -n "$wt" ]] && pending_ops post; then
        step="10.5"
        stage="archived"
        resume
    fi
    echo "change_id=$change_id"
    echo "worktree=$wt"
    finish 4 "已合併（$pr）"
fi
[[ "$pr_state" != CLOSED ]] || finish 1 "PR 已關閉但沒有合併：$pr"

if [[ "$wt" == "$root" ]]; then
    finish 1 "分支 $branch 在主 checkout，可能是單人流程（/issue-processor）正在使用"
fi
if [[ -z "$wt" ]]; then
    [[ ! -e "$expected" ]] || finish 1 "$expected 存在，但不在分支 $branch 上（可能停在 rebase 途中）"
    step="rebuild"
    if repo_git show-ref -q --verify "refs/heads/$branch"; then
        start="$branch"
        command="git worktree prune && git worktree add '$expected' '$branch'"
    else
        start="origin/$branch"
        command="git worktree prune && git worktree add --track -b '$branch' '$expected' 'origin/$branch'"
    fi
    resume
fi

wt_git() { git -C "$wt" -c core.quotepath=false "$@"; }

# ---- 工作樹與遠端 ----
if wt_git rev-parse -q --verify MERGE_HEAD >/dev/null; then
    finish 1 "$wt 停在 merge 途中（同步主幹沒做完）。放棄這次 merge：git -C '$wt' merge --abort，之後重新執行即可"
fi
commits="$(wt_git rev-list --count "origin/$base..HEAD")"
dirty="$(wt_git status --porcelain -uall)"
if [[ -n "$dirty" ]]; then
    # 提案還沒提交過時，變更目錄裡的檔案是 architect 的半成品，由它接著寫
    others="$(printf '%s\n' "$dirty" | cut -c4- | grep -v "^openspec/changes/$change_id/")"
    if [[ "$commits" != 0 || -n "$others" ]]; then
        printf '%s\n' "$dirty"
        finish 1 "$wt 有未提交的修改（如上）"
    fi
fi
if wt_git show-ref -q --verify "refs/remotes/origin/$branch"; then
    read -r ahead behind < <(wt_git rev-list --left-right --count "HEAD...origin/$branch")
    ((behind == 0)) || finish 1 "本機與遠端分支分岔或落後（本機多 $ahead 筆、遠端多 $behind 筆 commit）"
    ((ahead == 0)) || push="yes"
elif [[ "$commits" != 0 ]]; then
    push="yes"
fi

# ---- 狀態區塊 ----
handoff="$(change_dir)/handoff.md"
if [[ "$commits" == 0 ]]; then
    step="2"
    resume
fi
[[ -e "$handoff" ]] || finish 1 "分支上有 commit，但找不到 $change_id 的 handoff.md"
field() { sed -n "s/^- [*][*]$1[*][*]：//p" "$handoff" | head -n 1 | sed -e 's/<!--.*//' -e 's/[[:space:]]*$//'; }
stage="$(field 階段)"
last_done="$(field 最後完成)"
next="$(field 下一步)"
paused="$(field 暫停原因)"

case "$stage" in
    proposal) if [[ "$next" == 開始實作* ]]; then step="3"; else step="2"; fi ;;
    backend | frontend) step="3" ;;
    integrating) step="4" ;;
    reviewing)
        case "$last_done" in
            "PR 前審查"* | "維運（PR 前）"*) if pending_ops pre; then step="5.5"; else step="6"; fi ;;
            *) step="5" ;;
        esac
        ;;
    ops-pre) step="5.5" ;;
    pr-checking) if [[ "$last_done" == "PR 中檢查"* ]]; then step="8"; else step="7"; fi ;;
    awaiting-approval) step="8" ;;
    archived | ops-post) step="10" ;;
    *) finish 1 "handoff.md 的階段「$stage」無法辨識" ;;
esac
case "$step" in
    7 | 8 | 10) [[ -n "$pr" ]] || finish 1 "階段是 $stage，但找不到 PR" ;;
esac
resume
