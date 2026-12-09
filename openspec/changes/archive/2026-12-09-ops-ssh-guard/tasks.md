# Tasks

## 1. 秘密防護 hook（TDD）

- [x] 1.1 新增 `tests/agent-team-ops/guard-secrets.test.sh`（AAA、以 `HOME` 指向暫存目錄執行 hook）：檔案工具情境（`Read ~/.ssh/ops_ed25519`、symlink 指進 `~/.ssh/`、`Grep` 以 `~` 為根、`services.env`、`Edit`／`Write` 進秘密目錄 → exit 2；專案內一般檔案 → exit 0），先跑一次確認全部失敗
- [x] 1.2 同一檔補 Bash 情境：`ssh`、`scp`、`sftp`、`rsync`、`ssh-add`、絕對路徑 `/usr/bin/scp`、`env FOO=1 scp`、`sudo ssh`、`xargs ssh`、`bash -c "rsync …"`、`$(ssh …)`、`ldops status host-ops; ssh x`、`cat ~/.ssh/ops_ed25519`、`cat $HOME/.ssh/x`、`cat ~/.config/littleduck/secrets/p/services.env` → exit 2；三種寫法的 `ldops` 子指令、`git push`、`git log --grep ssh`、`grep -r rsync docs/` → exit 0；沒有 jq 時（PATH 移除 jq）結果相同
- [x] 1.3 實作 `.claude/skills/ops-gateway/hooks/guard-secrets.sh`（檔頭兩行註解、jq／python3 解析、依 design 第 3 節拆片段與包裝指令、路徑展開 `~` 並 `realpath`），`bash tests/agent-team-ops/guard-secrets.test.sh` 全數通過
- [x] 1.4 確認 `install.deps` 的 `ops-gateway` 會連同 `hooks/` 一起同步（skill 目錄整個複製），並確保 hook 檔有執行權限：以 `install.sh agent-team-ops` 裝到暫存目錄後檢查 `-x`

## 2. kit 的 settings.json 範例

- [x] 2.1 擴充 `tests/agent-team-ops/settings.test.sh`：deny 含 `Read`／`Edit`／`Write` 的 `~/.ssh/**` 與 `~/.config/littleduck/secrets/**`；`hooks.PreToolUse` 對 `Bash` 與 `Read|Grep|Glob|Edit|Write|NotebookEdit` 各註冊 `guard-secrets.sh`；並實際執行註冊的 command（以 `CLAUDE_PROJECT_DIR` 指向 repo 內一個模擬專案）驗證 `scp` 被拒，先確認失敗
- [x] 2.2 更新 `agent-team-ops/.claude/settings.json`，`bash tests/agent-team-ops/settings.test.sh` 通過

## 3. installer 合併 settings.json

- [x] 3.1 在 `tests/install.test.sh` 新增測試並確認失敗：既有 settings 被合併且保留 `Bash(npm test)`、重跑後內容完全相同、JSON 壞掉時不動檔案並提示手動合併（exit 0）、沒有 `python3`（PATH 只留必要工具）時同樣不動並提示；把既有的 `test_ops_kit_keeps_existing_settings_json` 改為驗證合併
- [x] 3.2 新增完成條件的流程測試：舊版 ops 安裝（settings 沒有防護）重裝後，執行 settings 內註冊的 hook——`Read ~/.ssh/ops_ed25519`、`Bash ssh prod-app`、`Bash scp a prod:/tmp/` 被拒，`Bash .claude/skills/ops-gateway/bin/ldops status host-ops` 放行；維運 Agent 與開發 Agent 情境都走同一個專案層級 hook，另驗證 `guard-ops.sh` 仍拒絕 Gin 的 `ssh`
- [x] 3.3 實作 `install.sh` 的合併（POSIX sh 呼叫 `python3 -`，只補缺、保留鍵順序、2 格縮排），`bash tests/install.test.sh` 全數通過；更新 `install.sh` 檔頭說明 settings 例外

## 4. ldops doctor

- [x] 4.1 在 `tests/ops-gateway/test_cli.py` 新增測試並確認失敗：settings 沒註冊 `guard-secrets.sh` 時警告且 exit code 不變；註冊在 `settings.local.json` 也算；`[secrets] path` 不在 `~/.config/littleduck/secrets/` 底下時警告；`ssh -G` 解析出的 identity file 可用空 passphrase 讀取時警告且輸出不含金鑰內容；有 passphrase 時不警告（以 fake `ssh`／`ssh-keygen` 模擬）
- [x] 4.2 實作 `doctor.py` 的三項警告，`python3 -m pytest tests/ops-gateway -q` 全數通過

## 5. 文件

- [x] 5.1 更新 `agent-team-ops/docs/ops-agents.md`：安裝清單加上秘密防護 hook；第 4 節的 settings 範例改為新版並說明 installer 會自動合併；新增「升級：秘密防護」小節；第 6 節升級表把 settings.json 改為自動合併；第 7 節補 hook 的極限、passphrase + ssh-agent 的步驟（`ssh-keygen -p`、`ssh-add`）與另一個 OS 帳號的評估結論
- [x] 5.2 更新 `.claude/skills/ops-gateway/SKILL.md` 與 README 的 installer 說明（settings 合併例外、需要 `python3`）；檢查 `gin.md`／`replica.md` 的「邊界」描述與新行為一致
- [x] 5.3 只對本次變更的檔案跑 lint（`shellcheck` 兩支 shell、`ruff` doctor.py 與測試），並跑完整測試：`bash tests/install.test.sh`、`bash tests/agent-team-ops/*.test.sh`、`python3 -m pytest tests/ops-gateway -q`（實際以 `uvx` 執行 shellcheck、ruff、pytest，本機未安裝這三項工具）

## 6. 重新安裝到既有專案

- [ ] 6.1 用本地 clone 的 `install.sh agent-team-ops` 依序重裝 mygo_v2_anon、littleduck_website、luke、code_city；每個專案確認 settings 合併訊息、`git diff .claude/settings.json` 只有新增，並跑 `.claude/skills/ops-gateway/bin/ldops doctor` 記錄警告（金鑰 passphrase 等需 user 處理的項目列給 user）
  - env-blocked（2026-12-09，user 決定）：PR 合併後才重裝，避免把未審查的版本裝進四個專案。合併後執行 `./install.sh agent-team-ops <專案路徑>`
- [ ] 6.2 在其中一個專案以 Claude Code 實測：主對話 `Read ~/.ssh/config` 被拒、開發 Agent 下 `ssh` 被拒、`ldops status host-ops` 正常
  - env-blocked：需要在重裝後的專案以互動式 Claude Code 實測，隨 6.1 於 PR 合併後進行
