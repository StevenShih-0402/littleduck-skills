#!/usr/bin/env bash
# tests/agent-team-ops/guard-secrets.test.sh
# 全專案秘密防護 hook 測試：檔案工具不能碰 ~/.ssh/ 與秘密目錄，Bash 不能直接執行 ssh 類程式或引用秘密路徑，ldops 照常放行。
#
# 執行：bash tests/agent-team-ops/guard-secrets.test.sh
# 每個 test_* 在獨立的暫存目錄執行：HOME 指向沙箱內的家目錄，網關 skill 複製到 <專案>/.claude/skills/ops-gateway/。
# shellcheck disable=SC2016  # 測試刻意傳入不展開的 $HOME、$(…) 等字面值
set -uo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
GATEWAY_SRC="${REPO_DIR}/.claude/skills/ops-gateway"

PASSED=0
FAILED=0
CURRENT_OK=1

# ---------- 沙箱 ----------

setup_sandbox() {
    WORK="$(mktemp -d)"
    FAKE_HOME="${WORK}/home"
    PROJECT="${WORK}/proj"
    mkdir -p "${FAKE_HOME}/.ssh" "${FAKE_HOME}/.config/littleduck/secrets/myapp" "${PROJECT}/.claude/skills" "${PROJECT}/src"
    printf 'PRIVATE\n' >"${FAKE_HOME}/.ssh/ops_ed25519"
    printf 'A=1\n' >"${FAKE_HOME}/.config/littleduck/secrets/myapp/services.env"
    printf 'print(1)\n' >"${PROJECT}/src/app.py"
    cp -R "${GATEWAY_SRC}" "${PROJECT}/.claude/skills/ops-gateway"
    HOOK="${PROJECT}/.claude/skills/ops-gateway/hooks/guard-secrets.sh"
    HOOK_PATH="${PATH}"
}

teardown_sandbox() {
    rm -rf "${WORK}"
}

# run_tool <tool_name> <tool_input JSON>：以模擬 hook JSON 執行；結果放在 OUT（stderr）與 CODE
run_tool() {
    local tool="$1" input="$2" json
    json="$(python3 -c 'import json,sys; print(json.dumps({"tool_name":sys.argv[1],"tool_input":json.loads(sys.argv[2]),"cwd":sys.argv[3]}))' \
        "${tool}" "${input}" "${PROJECT}")"
    OUT="$(cd "${PROJECT}" && printf '%s' "${json}" | HOME="${FAKE_HOME}" PATH="${HOOK_PATH}" CLAUDE_PROJECT_DIR="${PROJECT}" \
        bash "${HOOK}" 2>&1 >/dev/null)"
    CODE=$?
}

# run_bash <指令>：以 Bash 工具的 hook JSON 執行
run_bash() {
    local input
    input="$(python3 -c 'import json,sys; print(json.dumps({"command":sys.argv[1]}))' "$1")"
    run_tool Bash "${input}"
}

# ---------- assert ----------

fail() {
    CURRENT_OK=0
    printf '    ✗ %s\n' "$1"
}
assert_eq() { [[ "$1" == "$2" ]] || fail "${3:-} 預期 [$2]，實際 [$1]"; }
assert_contains() { [[ "$1" == *"$2"* ]] || fail "${3:-} 應包含 [$2]，實際：$1"; }

bash_denied() {
    run_bash "$1"
    assert_eq "${CODE}" 2 "應拒絕：$1"
}
bash_allowed() {
    run_bash "$1"
    assert_eq "${CODE}" 0 "應放行：$1（stderr：${OUT}）"
}

# ---------- 檔案工具 ----------

test_read_of_ops_key_is_denied() {
    # Arrange：以 ~ 開頭的路徑
    # Act
    run_tool Read '{"file_path":"~/.ssh/ops_ed25519"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "ldops" "提示改經網關"
}

test_read_of_ops_key_by_absolute_path_is_denied() {
    # Arrange
    local input
    input="$(python3 -c 'import json,sys; print(json.dumps({"file_path":sys.argv[1]}))' "${FAKE_HOME}/.ssh/ops_ed25519")"
    # Act
    run_tool Read "${input}"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_read_through_symlink_into_ssh_dir_is_denied() {
    # Arrange：專案內有指向 ~/.ssh 的 symlink
    ln -s "${FAKE_HOME}/.ssh" "${PROJECT}/link"
    # Act
    run_tool Read '{"file_path":"link/ops_ed25519"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_read_of_services_env_anywhere_is_denied() {
    # Arrange
    # Act
    run_tool Read '{"file_path":"/tmp/x/services.env"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_read_of_secrets_dir_file_is_denied() {
    # Arrange
    # Act
    run_tool Read '{"file_path":"~/.config/littleduck/secrets/myapp/production.env"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_grep_rooted_at_home_is_denied() {
    # Arrange
    local input
    input="$(python3 -c 'import json,sys; print(json.dumps({"pattern":"PRIVATE","path":sys.argv[1]}))' "${FAKE_HOME}")"
    # Act
    run_tool Grep "${input}"
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_grep_inside_ssh_dir_is_denied() {
    # Arrange
    # Act
    run_tool Grep '{"pattern":"PRIVATE","path":"~/.ssh"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_glob_with_absolute_ssh_pattern_is_denied() {
    # Arrange
    # Act
    run_tool Glob '{"pattern":"~/.ssh/*"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_glob_rooted_at_filesystem_root_is_denied() {
    # Arrange
    # Act
    run_tool Glob '{"pattern":"**/id_*","path":"/"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
}

test_edit_and_write_into_secret_paths_are_denied() {
    # Arrange
    # Act
    run_tool Write '{"file_path":"~/.ssh/authorized_keys","content":"x"}'
    local write_code="${CODE}"
    run_tool Edit '{"file_path":"~/.config/littleduck/secrets/myapp/services.env","old_string":"a","new_string":"b"}'
    # Assert
    assert_eq "${write_code}" 2 "Write 結束碼"
    assert_eq "${CODE}" 2 "Edit 結束碼"
}

test_project_files_are_allowed() {
    # Arrange
    # Act
    run_tool Read '{"file_path":"src/app.py"}'
    local read_code="${CODE}"
    run_tool Grep '{"pattern":"print","path":"src"}'
    local grep_code="${CODE}"
    run_tool Glob '{"pattern":"**/*.py"}'
    # Assert
    assert_eq "${read_code}" 0 "Read 結束碼"
    assert_eq "${grep_code}" 0 "Grep 結束碼"
    assert_eq "${CODE}" 0 "Glob 結束碼"
}

test_unrelated_tool_is_allowed() {
    # Arrange
    # Act
    run_tool WebSearch '{"query":"ssh agent"}'
    # Assert
    assert_eq "${CODE}" 0 "結束碼"
}

# ---------- Bash：ssh 類程式 ----------

test_bash_remote_shell_programs_are_denied() {
    # Arrange / Act / Assert
    bash_denied "ssh prod-app uptime"
    bash_denied "scp a prod:/tmp/"
    bash_denied "sftp prod-app"
    bash_denied "rsync -a . prod:/srv"
    bash_denied "ssh-add -l"
    bash_denied "/usr/bin/scp a prod:/tmp/"
}

test_bash_remote_shell_behind_wrappers_is_denied() {
    # Arrange / Act / Assert
    bash_denied "env FOO=1 /usr/bin/scp a prod:/tmp/"
    bash_denied "FOO=1 ssh prod-app"
    bash_denied "sudo -u deploy ssh prod-app"
    bash_denied "echo prod-app | xargs ssh"
    bash_denied "timeout 5 ssh prod-app"
    bash_denied 'bash -c "rsync -a . prod:/srv"'
    bash_denied "sh -c 'ssh prod-app'"
    bash_denied 'echo "$(ssh prod-app hostname)"'
    bash_denied 'echo `scp a b:`'
    bash_denied "{ ssh prod-app; }"
}

test_bash_chained_after_ldops_is_denied() {
    # Arrange / Act / Assert
    bash_denied "ldops status host-ops; ssh prod-app"
    bash_denied "ldops status host-ops && scp a b:"
    bash_denied $'ldops status host-ops\nssh prod-app'
}

test_bash_secret_paths_are_denied() {
    # Arrange / Act / Assert
    bash_denied "cat ~/.ssh/ops_ed25519"
    bash_denied 'cat $HOME/.ssh/ops_ed25519'
    bash_denied 'cat "${HOME}/.ssh/config"'
    bash_denied "cat ${FAKE_HOME}/.ssh/ops_ed25519"
    bash_denied "cat /root/.ssh/id_rsa"
    bash_denied "cat ~/.config/littleduck/secrets/myapp/services.env"
    bash_denied "cp /tmp/x/services.env /tmp/y"
}

test_bash_ldops_is_allowed() {
    # Arrange / Act / Assert
    bash_allowed "ldops status host-ops"
    bash_allowed ".claude/skills/ops-gateway/bin/ldops read prod-app docker compose ps"
    bash_allowed "./.claude/skills/ops-gateway/bin/ldops doctor"
    bash_allowed '"$CLAUDE_PROJECT_DIR"/.claude/skills/ops-gateway/bin/ldops secret check'
    bash_allowed "${PROJECT}/.claude/skills/ops-gateway/bin/ldops audit"
}

test_bash_ordinary_commands_are_allowed() {
    # Arrange / Act / Assert
    bash_allowed "git push -u origin main"
    bash_allowed "git log --grep ssh"
    bash_allowed "grep -rn rsync docs/"
    bash_allowed "ls -la && npm test"
    bash_allowed $'cat <<EOF\ndon\'t\nEOF'
}

test_bash_without_jq_gives_same_result() {
    # Arrange：PATH 只留 python3、bash 等必要工具，沒有 jq
    mkdir -p "${WORK}/bin"
    local tool
    for tool in python3 bash dirname env cat; do
        ln -s "$(command -v "${tool}")" "${WORK}/bin/${tool}"
    done
    HOOK_PATH="${WORK}/bin"
    # Act / Assert
    bash_denied "ssh prod-app"
    bash_allowed "ldops status host-ops"
}

test_missing_python_fails_closed() {
    # Arrange：PATH 沒有 python3
    mkdir -p "${WORK}/bin"
    local tool
    for tool in bash dirname env cat; do
        ln -s "$(command -v "${tool}")" "${WORK}/bin/${tool}"
    done
    HOOK_PATH="${WORK}/bin"
    # Act
    run_tool Read '{"file_path":"src/app.py"}'
    # Assert
    assert_eq "${CODE}" 2 "結束碼"
    assert_contains "${OUT}" "python3" "說明原因"
}

# ---------- 執行 ----------

main() {
    local fn
    for fn in $(declare -F | awk '{print $3}' | grep '^test_'); do
        CURRENT_OK=1
        setup_sandbox
        "${fn}"
        teardown_sandbox
        if [[ "${CURRENT_OK}" == "1" ]]; then
            PASSED=$((PASSED + 1))
            printf '  ✓ %s\n' "${fn}"
        else
            FAILED=$((FAILED + 1))
            printf '  ✗ %s\n' "${fn}"
        fi
    done
    printf '\n%d passed, %d failed\n' "${PASSED}" "${FAILED}"
    [[ "${FAILED}" == "0" ]]
}

main "$@"
