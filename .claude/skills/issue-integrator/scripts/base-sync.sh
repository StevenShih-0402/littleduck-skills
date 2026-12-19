#!/usr/bin/env bash
# .claude/skills/issue-integrator/scripts/base-sync.sh
# 試合併最新主幹：判斷主幹有沒有前進、會不會衝突，不動工作樹與 index。
#
# 用法：base-sync.sh --base <主幹> [--dir <worktree>]
#
# 結束碼（最後一行以 "base-sync: " 開頭說明結果）：
#   0  已是最新，主幹沒有前進
#   1  衝突；逐行列出「衝突檔案：<路徑>」
#   2  參數或環境錯誤（fetch 失敗、主幹不存在、git 早於 2.38）
#   3  可合入：主幹有前進、沒有文字衝突
set -uo pipefail

finish() {
    echo "base-sync: $2"
    exit "$1"
}

base=""
dir="."
while (($# > 0)); do
    (($# >= 2)) || finish 2 "參數錯誤（$1 缺少值或不認得）"
    case "$1" in
        --base) base="$2" ;;
        --dir) dir="$2" ;;
        *) finish 2 "參數錯誤（不認得的參數：$1）" ;;
    esac
    shift 2
done
[[ -n "$base" ]] || finish 2 "參數錯誤（需要 --base）"

# core.quotepath=false：中文檔名原樣輸出
repo_git() { git -C "$dir" -c core.quotepath=false "$@"; }

if ! err="$(repo_git fetch -q origin "$base" 2>&1)"; then
    finish 2 "環境錯誤（無法 fetch origin ${base}：${err}）"
fi
target="refs/remotes/origin/${base}"
ahead="$(repo_git rev-list --count "HEAD..${target}" 2>/dev/null)" ||
    finish 2 "環境錯誤（找不到 ${target}）"
if [[ "$ahead" == 0 ]]; then
    finish 0 "已是最新"
fi

# 輸出第一行是合併後的 tree；衝突時，其後每行一個檔案
merged="$(repo_git merge-tree --write-tree --name-only --no-messages HEAD "$target" 2>/dev/null)"
case $? in
    0) finish 3 "可合入（主幹前進 ${ahead} 個 commit）" ;;
    1) ;;
    *) finish 2 "環境錯誤（無法試合併，需要 git 2.38 以上，目前為 $(git --version)）" ;;
esac

count=0
while IFS= read -r path; do
    [[ -n "$path" ]] || continue
    echo "衝突檔案：${path}"
    count=$((count + 1))
done < <(printf '%s\n' "$merged" | tail -n +2)
finish 1 "衝突（${count} 個檔案）"
