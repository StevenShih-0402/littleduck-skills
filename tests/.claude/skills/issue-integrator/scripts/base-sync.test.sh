#!/usr/bin/env bash
# tests/.claude/skills/issue-integrator/scripts/base-sync.test.sh
# 試合併主幹腳本的測試：主幹沒前進、可合入、衝突、環境錯誤，且都不動工作樹。
#
# 執行：bash tests/.claude/skills/issue-integrator/scripts/base-sync.test.sh
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../../.." && pwd)"
SCRIPT="${REPO_DIR}/.claude/skills/issue-integrator/scripts/base-sync.sh"

PASSED=0
FAILED=0
CURRENT_OK=1

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "${3:-} 預期 [$2]，實際 [$1]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "${3:-} 應包含 [$2]，實際：$1"; }

git_q() { git -c user.name=t -c user.email=t@example.com "$@" >/dev/null 2>&1; }

commit_file() { # commit_file <repo> <檔案> <內容>
    printf '%s\n' "$3" >"$1/$2"
    git_q -C "$1" add -- "$2"
    git_q -C "$1" commit -m "改 $2"
}

setup_sandbox() {
    WORK="$(mktemp -d)"
    git init -q --bare -b main "${WORK}/origin.git"
    git_q clone "${WORK}/origin.git" "${WORK}/main"
    git_q -C "${WORK}/main" switch -c main
    commit_file "${WORK}/main" 說明.md "原始內容"
    git_q -C "${WORK}/main" push -u origin main
    git_q clone "${WORK}/origin.git" "${WORK}/wt"
    git_q -C "${WORK}/wt" switch -c feature
}

teardown_sandbox() { rm -rf "${WORK}"; }

push_main() {
    commit_file "${WORK}/main" "$1" "$2"
    git_q -C "${WORK}/main" push
}

run_sync() {
    OUT="$(bash "${SCRIPT}" "$@" 2>&1)"
    CODE=$?
}

test_base_not_moved_is_up_to_date() {
    # Arrange
    commit_file "${WORK}/wt" b.txt "分支"
    # Act
    run_sync --base main --dir "${WORK}/wt"
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
    assert_contains "${OUT}" "base-sync: 已是最新"
}

test_base_moved_without_conflict_is_mergeable() {
    # Arrange
    commit_file "${WORK}/wt" b.txt "分支"
    push_main c.txt "主幹"
    # Act
    run_sync --base main --dir "${WORK}/wt"
    # Assert
    assert_eq "${CODE}" 3 "結束碼"
    assert_contains "${OUT}" "base-sync: 可合入（主幹前進 1 個 commit）"
}

test_conflict_lists_files_and_keeps_worktree() {
    # Arrange
    commit_file "${WORK}/wt" 說明.md "分支版本"
    push_main 說明.md "主幹版本"
    local before
    before="$(git -C "${WORK}/wt" rev-parse HEAD)"
    # Act
    run_sync --base main --dir "${WORK}/wt"
    # Assert
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "衝突檔案：說明.md"
    assert_contains "${OUT}" "base-sync: 衝突（1 個檔案）"
    assert_eq "$(git -C "${WORK}/wt" rev-parse HEAD)" "${before}" "HEAD"
    assert_eq "$(git -C "${WORK}/wt" status --porcelain)" "" "工作樹"
    assert_eq "$(cat "${WORK}/wt/說明.md")" "分支版本" "檔案內容"
}

test_modify_delete_conflict_is_reported() {
    # Arrange：分支刪檔、主幹改檔
    git_q -C "${WORK}/wt" rm 說明.md
    git_q -C "${WORK}/wt" commit -m 刪除
    push_main 說明.md "主幹版本"
    # Act
    run_sync --base main --dir "${WORK}/wt"
    # Assert
    assert_eq "${CODE}" 1 "結束碼"
    assert_contains "${OUT}" "衝突檔案：說明.md"
}

test_missing_base_is_error() {
    run_sync --base 不存在 --dir "${WORK}/wt"
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "base-sync: 環境錯誤"
}

test_git_without_write_tree_is_error_not_conflict() {
    # Arrange：假 git 對 merge-tree 回 129（舊版 git 的用法錯誤），其餘照常
    commit_file "${WORK}/wt" b.txt "分支"
    push_main c.txt "主幹"
    mkdir "${WORK}/bin"
    cat >"${WORK}/bin/git" <<EOF
#!/usr/bin/env bash
for a in "\$@"; do [[ "\$a" == merge-tree ]] && exit 129; done
exec "$(command -v git)" "\$@"
EOF
    chmod +x "${WORK}/bin/git"
    # Act
    PATH="${WORK}/bin:${PATH}" run_sync --base main --dir "${WORK}/wt"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "git 2.38"
}

test_missing_argument_is_error() {
    run_sync --dir "${WORK}/wt"
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "base-sync: 參數錯誤"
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
