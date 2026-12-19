#!/usr/bin/env bash
# .claude/skills/issue-integrator/scripts/ci-wait.sh
# 分段等 PR 的 CI：一次最多等 --wait-sec 秒就結束，由呼叫端決定要不要再等一段。
#
# 用法：ci-wait.sh --pr <PR 網址> --head <預期的 commit SHA> [--wait-sec <秒，預設 540>]
#
# 結束碼（最後一行以 "ci-wait: " 開頭說明結果）：
#   0  全部通過；或連續兩次都沒有任何 check，視為這個 repo 沒有 CI
#   1  有 check 失敗（不等其他 check）；逐行列出「失敗：<名稱> <連結>」
#   2  參數或環境錯誤：PR 的 head 一直不是預期的 commit、PR 不是 OPEN、整段都查不到
#   3  這一段結束時仍在跑
#   4  PR 與主幹衝突。GitHub 此時不會執行 CI，等下去沒有結果
#
# 同一個 run 重跑會留下同名的舊結果，只看最新一筆；不同 run 的同名 check 各自計算。
# 測試用環境變數：CI_WAIT_POLL_SEC（輪詢間隔）、CI_WAIT_HEAD_TRIES（等 head 更新的次數）。
set -uo pipefail

POLL_SEC="${CI_WAIT_POLL_SEC:-30}"
HEAD_TRIES="${CI_WAIT_HEAD_TRIES:-10}"

finish() {
    echo "ci-wait: $2"
    exit "$1"
}

pr=""
head=""
wait_sec=540
while (($# > 0)); do
    (($# >= 2)) || finish 2 "參數錯誤（$1 缺少值或不認得）"
    case "$1" in
        --pr) pr="$2" ;;
        --head) head="$2" ;;
        --wait-sec) wait_sec="$2" ;;
        *) finish 2 "參數錯誤（不認得的參數：$1）" ;;
    esac
    shift 2
done
[[ -n "$pr" && -n "$head" ]] || finish 2 "參數錯誤（需要 --pr 與 --head）"
[[ "$wait_sec" =~ ^[0-9]+$ ]] || finish 2 "參數錯誤（--wait-sec 必須是非負整數）"

# 第一行：head、mergeable、state；其後每個 check 一行：結果、名稱、連結（皆以 tab 分隔）
# shellcheck disable=SC2016  # 這是 jq 程式，不是 shell 變數
JQ='
"\(.headRefOid)\t\(.mergeable)\t\(.state)",
(.statusCheckRollup // []
 | group_by([.workflowName // "", .name // .context // "",
             ([(.detailsUrl // "") | scan("/runs/[0-9]+")] | first // "")])
 | map(max_by([((.status // "COMPLETED") != "COMPLETED"), .startedAt // ""]))
 | .[]
 | (if .__typename == "StatusContext" then
      (if .state == "SUCCESS" then "pass"
       elif .state == "PENDING" or .state == "EXPECTED" then "pending"
       else "fail" end)
    elif .status != "COMPLETED" then "pending"
    elif .conclusion == "SUCCESS" or .conclusion == "NEUTRAL" or .conclusion == "SKIPPED" then "pass"
    else "fail" end) as $result
 | "\($result)\t\(.name // .context)\t\(.detailsUrl // .targetUrl // "")")
'

query() {
    if command -v timeout >/dev/null 2>&1; then
        timeout 30 gh pr view "$pr" --json headRefOid,mergeable,state,statusCheckRollup --jq "$JQ" 2>/dev/null </dev/null
    else
        gh pr view "$pr" --json headRefOid,mergeable,state,statusCheckRollup --jq "$JQ" 2>/dev/null </dev/null
    fi
}

deadline=$(($(date +%s) + wait_sec))
head_misses=0
empty=0
answered=0
summary="尚未查到結果"
while true; do
    if result="$(query)" && [[ -n "$result" ]]; then
        answered=1
        IFS=$'\t' read -r pr_head mergeable state <<<"$result"
        checks="$(printf '%s\n' "$result" | tail -n +2)"
        [[ "$state" == OPEN ]] || finish 2 "環境錯誤（PR 狀態是 ${state}，不是 OPEN）"
        if [[ "$pr_head" != "$head" ]]; then
            head_misses=$((head_misses + 1))
            summary="PR 的 head 是 ${pr_head}，還不是 ${head}"
            ((head_misses < HEAD_TRIES)) || finish 2 "環境錯誤（${summary}）"
        elif failed="$(printf '%s\n' "$checks" | grep '^fail')"; then
            while IFS=$'\t' read -r _ name link; do echo "失敗：${name} ${link}"; done <<<"$failed"
            finish 1 "失敗（$(printf '%s\n' "$failed" | wc -l | tr -d ' ') 項）"
        elif [[ "$mergeable" == CONFLICTING ]]; then
            finish 4 "PR 與主幹衝突"
        elif [[ -z "$checks" ]]; then
            # mergeable 還在計算時，沒有 check 可能是因為衝突，不能當成沒有 CI
            empty=$((empty + 1))
            summary="還沒有任何 check"
            if ((empty >= 2)) && [[ "$mergeable" == MERGEABLE ]]; then
                finish 0 "沒有 CI"
            fi
        else
            pending="$(printf '%s\n' "$checks" | grep -c '^pending')"
            total="$(printf '%s\n' "$checks" | wc -l | tr -d ' ')"
            ((pending > 0)) || finish 0 "通過（${total} 項）"
            summary="${pending}／${total} 項未完成"
        fi
    fi
    remaining=$((deadline - $(date +%s)))
    if ((remaining <= 0)); then
        ((answered == 1)) || finish 2 "環境錯誤（查不到 PR 狀態：${pr}）"
        finish 3 "仍在跑（${summary}）"
    fi
    sleep "$((remaining < POLL_SEC ? remaining : POLL_SEC))"
done
