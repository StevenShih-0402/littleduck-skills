#!/usr/bin/env bash
# tests/.claude/skills/issue-integrator/scripts/ship-state.test.sh
# 既有進度判斷的測試：全新、各階段接續到哪一步、要停下的情況與已完成。以假 gh 回報 PR，不連 GitHub。
#
# 執行：bash tests/.claude/skills/issue-integrator/scripts/ship-state.test.sh
set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../../../../.." && pwd)"
SCRIPT="$REPO_DIR/.claude/skills/issue-integrator/scripts/ship-state.sh"
TEMPLATE="$REPO_DIR/agent-team-fullstack/openspec/handoff-template.md"

PASSED=0
FAILED=0
CURRENT_OK=1
ORIGINAL_PATH="$PATH"
BRANCH="feature/ENG-1-export"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "$3 預期 [$2]，實際 [$1]；輸出：$OUT"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "應包含 [$2]，實際：$1"; }

setup_sandbox() {
    WORK="$(mktemp -d)"
    git init -q --bare -b main "$WORK/origin.git"
    git clone -q "$WORK/origin.git" "$WORK/repo" 2>/dev/null
    REPO="$WORK/repo"
    WT="$REPO/wt/eng-1-export"
    CHANGE="$WT/openspec/changes/eng-1-export"
    git -C "$REPO" switch -q -c main 2>/dev/null
    echo /wt/ >"$REPO/.gitignore"
    echo init >"$REPO/app.txt"
    git -C "$REPO" add .
    git -C "$REPO" commit -q -m init
    git -C "$REPO" push -q -u origin main
    mkdir "$WORK/bin"
    : >"$WORK/pr"
    printf '#!/usr/bin/env bash\n[[ -e "%s" ]] || exit 1\ncat "%s"\n' "$WORK/pr" "$WORK/pr" >"$WORK/bin/gh"
    chmod +x "$WORK/bin/gh"
    export PATH="$WORK/bin:$ORIGINAL_PATH"
}

teardown_sandbox() { rm -rf "$WORK"; }

add_worktree() { git -C "$REPO" worktree add -q -b "$BRANCH" "$WT" origin/main 2>/dev/null; }

# write_handoff <目錄> <階段> <最後完成> <下一步>：以 kit 的範本產生交接檔
write_handoff() {
    mkdir -p "$1"
    sed -e "s/^- [*][*]階段[*][*]：proposal/- **階段**：$2/" \
        -e "s/^- [*][*]最後完成[*][*]：.*/- **最後完成**：$3/" \
        -e "s/^- [*][*]下一步[*][*]：.*/- **下一步**：$4/" "$TEMPLATE" >"$1/handoff.md"
}

commit_push() {
    git -C "$WT" add -A
    git -C "$WT" commit -q -m "$1"
    git -C "$WT" push -q -u origin "$BRANCH" 2>/dev/null
}

# at_stage <階段> <最後完成> <下一步> [tasks 內容]：已提交並推送的 change
at_stage() {
    add_worktree
    write_handoff "$CHANGE" "$1" "$2" "$3"
    printf '%s\n' "$4" >"$CHANGE/tasks.md"
    commit_push "wip(ENG-1): $1"
}

run_state() {
    OUT="$(bash "$SCRIPT" --issue ENG-1 --base main --wt-root wt/ --dir "$REPO" 2>&1)"
    CODE=$?
    STEP="$(printf '%s\n' "$OUT" | sed -n 's/^step=//p')"
}

assert_resumes_at() {
    assert_eq "$CODE" 3 "結束碼"
    assert_eq "$STEP" "$1" "步驟"
}

test_new_issue() {
    run_state
    assert_eq "$CODE" 0 "結束碼"
}

test_similar_issue_number_is_not_matched() {
    git -C "$REPO" branch feature/ENG-11-other
    run_state
    assert_eq "$CODE" 0 "結束碼"
}

test_worktree_without_proposal_goes_to_architect() {
    add_worktree
    run_state
    assert_resumes_at 2
}

test_half_written_proposal_goes_to_architect() {
    add_worktree
    mkdir -p "$CHANGE"
    echo 草稿 >"$CHANGE/proposal.md"
    run_state
    assert_resumes_at 2
}

test_submitted_proposal_goes_to_implementation() {
    at_stage proposal 提案 開始實作 "- [ ] 1.1 [BE] a"
    run_state
    assert_resumes_at 3
}

test_proposal_returned_for_revision_goes_to_architect() {
    at_stage proposal "1.1" "修正需求" "- [ ] 1.1 [BE] a"
    run_state
    assert_resumes_at 2
}

test_implementation_resumes_with_parameters() {
    at_stage backend "1.1" "1.2" "- [x] 1.1 [BE] a"
    run_state
    assert_resumes_at 3
    assert_contains "$OUT" "stage=backend"
    assert_contains "$OUT" "change_id=eng-1-export"
    assert_contains "$OUT" "branch=$BRANCH"
    assert_contains "$OUT" "worktree=$WT"
    assert_contains "$OUT" "push=no"
}

test_each_later_stage_maps_to_its_step() {
    at_stage frontend "1.1" "2.1" "- [ ] 2.1 [FE] a"
    echo "OPEN https://github.com/o/r/pull/1" >"$WORK/pr"
    local row stage done_item step
    for row in "frontend|1.1|3" "integrating|2.1|4" "reviewing|integrator 檢查|5" "reviewing|PR 前審查|6" \
        "reviewing|維運（PR 前）|6" "ops-pre|PR 前審查|5.5" "pr-checking|收尾|7" "pr-checking|PR 中檢查|8" "awaiting-approval|PR 中檢查|8"; do
        IFS='|' read -r stage done_item step <<<"$row"
        write_handoff "$CHANGE" "$stage" "$done_item" 下一步
        commit_push "$row" >/dev/null
        run_state
        assert_resumes_at "$step"
    done
}

test_reviewed_change_with_pending_ops_goes_to_ops_step() {
    at_stage reviewing "PR 前審查" "Osamu 收尾" "- [ ] 3.1 [OPS:pre][service-ops] github：secret"
    run_state
    assert_resumes_at 5.5
}

archive_change() {
    at_stage pr-checking "PR 中檢查" "風險審批" "$1"
    mkdir -p "$WT/openspec/changes/archive"
    mv "$CHANGE" "$WT/openspec/changes/archive/2026-01-01-eng-1-export"
    write_handoff "$WT/openspec/changes/archive/2026-01-01-eng-1-export" archived 歸檔 合併
    commit_push 歸檔
}

test_archived_change_with_open_pr_goes_to_merge() {
    archive_change "- [x] 1.1 [BE] a"
    echo "OPEN https://github.com/o/r/pull/1" >"$WORK/pr"
    run_state
    assert_resumes_at 10
    assert_contains "$OUT" "pr=https://github.com/o/r/pull/1"
}

test_merged_change_is_done() {
    archive_change "- [x] 1.1 [BE] a"
    echo "MERGED https://github.com/o/r/pull/1" >"$WORK/pr"
    run_state
    assert_eq "$CODE" 4 "結束碼"
    assert_contains "$OUT" "change_id=eng-1-export"
}

test_merged_change_with_pending_post_ops_continues() {
    # 合併後的維運紀錄只寫在 worktree、不提交，所以有未提交的修改也要能接續
    archive_change "- [ ] 3.1 [OPS:post][host-ops] production：部署"
    echo "MERGED https://github.com/o/r/pull/1" >"$WORK/pr"
    echo 紀錄 >>"$WT/openspec/changes/archive/2026-01-01-eng-1-export/handoff.md"
    run_state
    assert_resumes_at 10.5
}

test_missing_worktree_can_be_rebuilt() {
    at_stage backend "1.1" "1.2" "- [x] 1.1 [BE] a"
    git -C "$REPO" worktree remove "$WT"
    git -C "$REPO" branch -q -D "$BRANCH"
    run_state
    assert_resumes_at rebuild
    (cd "$REPO" && eval "$(printf '%s\n' "$OUT" | sed -n 's/^command=//p')") >/dev/null 2>&1
    run_state
    assert_resumes_at 3
}

test_unpushed_commits_are_reported() {
    at_stage backend "1.1" "1.2" "- [x] 1.1 [BE] a"
    git -C "$WT" commit -q --allow-empty -m 未推送
    run_state
    assert_resumes_at 3
    assert_contains "$OUT" "push=yes"
}

test_uncommitted_changes_stop() {
    at_stage backend "1.1" "1.2" "- [x] 1.1 [BE] a"
    echo 半成品 >"$WT/未完成.txt"
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "未完成.txt"
    [[ -e "$WT/未完成.txt" ]] || fail "檔案被動過"
}

test_diverged_branch_stops() {
    at_stage backend "1.1" "1.2" "- [x] 1.1 [BE] a"
    git -C "$WT" commit -q --amend -m 改寫
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "分岔"
}

test_interrupted_merge_stops() {
    at_stage integrating "1.1" "檢查" "- [x] 1.1 [BE] a"
    echo feat >"$WT/app.txt"
    commit_push 改檔
    echo main >"$REPO/app.txt"
    git -C "$REPO" commit -q -am main
    git -C "$REPO" push -q
    git -C "$WT" merge -q origin/main >/dev/null 2>&1
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "merge"
}

test_interrupted_rebase_stops() {
    at_stage integrating "1.1" "檢查" "- [x] 1.1 [BE] a"
    git -C "$WT" checkout -q --detach
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "不在分支"
}

test_branch_checked_out_in_main_checkout_stops() {
    git -C "$REPO" switch -q -c "$BRANCH"
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "單人流程"
}

test_change_from_single_person_flow_stops() {
    mkdir -p "$REPO/openspec/changes/export"
    echo "issues: ENG-1" >"$REPO/openspec/changes/export/.linear.md"
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "openspec/changes/export"
}

test_several_branches_stop() {
    git -C "$REPO" branch "$BRANCH"
    git -C "$REPO" branch fix/ENG-1-other
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "fix/ENG-1-other"
}

test_commits_without_handoff_stop() {
    add_worktree
    echo x >"$WT/x.txt"
    commit_push x
    run_state
    assert_eq "$CODE" 1 "結束碼"
    assert_contains "$OUT" "handoff.md"
}

test_closed_pr_stops() {
    at_stage pr-checking 收尾 檢查 "- [x] 1.1 [BE] a"
    echo "CLOSED https://github.com/o/r/pull/1" >"$WORK/pr"
    run_state
    assert_eq "$CODE" 1 "結束碼"
}

test_unreadable_pr_state_is_an_error() {
    at_stage pr-checking 收尾 檢查 "- [x] 1.1 [BE] a"
    rm "$WORK/pr"
    run_state
    assert_eq "$CODE" 2 "結束碼"
}

test_invalid_arguments() {
    OUT="$(bash "$SCRIPT" --issue eng --base main --wt-root wt --dir "$REPO" 2>&1)"
    assert_eq "$?" 2 "issue 不合法"
    OUT="$(bash "$SCRIPT" --issue ENG-1 --dir "$REPO" 2>&1)"
    assert_eq "$?" 2 "缺 --base"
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
