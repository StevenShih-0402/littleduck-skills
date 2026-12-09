# Proposal

## Why

SDP-194 要求「Agent 拿不到金鑰本身」與「所有 Agent 都不能繞過網關直接 ssh」，目前兩件都沒做到（SDP-248）：

1. `guard-ops.sh` 只掛在 Gin／Replica 的 `Bash` 上，Gin 卻有 `Read`、`Grep`、`Glob`，可以直接讀 `~/.ssh/ops_ed25519`。
2. 防繞道 hook 只裝在維運 Agent 的 frontmatter。主對話與開發 Agent（後端、前端、integrator、reviewer）直接下 `ssh`、`scp` 不會被擋。

這張要在主機整理（帳號、金鑰）之前完成，否則新金鑰一放上本機就處在可被讀取的狀態。

## What Changes

- **新增全專案的秘密防護 hook** `guard-secrets.sh`，放在 `ops-gateway` skill 內（`.claude/skills/ops-gateway/hooks/`），因此每次重裝都會更新。由專案 `.claude/settings.json` 註冊為 PreToolUse hook，主對話與所有 subagent 都生效：
  - `Read`／`Grep`／`Glob`／`Edit`／`Write`／`NotebookEdit`：路徑落在 `~/.ssh/`、`~/.config/littleduck/secrets/`，或檔名是 `services.env` 時拒絕。路徑會展開 `~`、解析 symlink；`Grep`／`Glob` 的搜尋根目錄是這些目錄的上層（例：`~`、`/`）時也拒絕。
  - `Bash`：在指令位置（含 `env`、`sudo`、`xargs`、`bash -c` 等包裝後）出現 `ssh`、`scp`、`sftp`、`rsync`、`ssh-add` 時拒絕。指令文字提到上述秘密路徑時也拒絕。以 `ldops` 開頭的片段不檢查，`git push` 這類由子程序自己呼叫 ssh 的情況也不受影響。
- **kit 的 `.claude/settings.json` 範例**新增：
  - `permissions.deny`：`Read`／`Edit`／`Write` 這兩個秘密目錄。這是 Claude Code 原生的第一道防線。
  - `hooks.PreToolUse`：註冊 `guard-secrets.sh`。
- **installer 自動合併 `settings.json`**：選 `agent-team-ops` 時，目標已有 `.claude/settings.json` 就用 `python3` 合併，只補進缺少的 kit 規則與 hook 註冊，不刪除、不改動既有內容，重跑結果相同。JSON 無法解析或沒有 `python3` 時不動檔案，並提示手動合併。其他 kit 檔案仍維持「已存在就略過」。
- **`ldops doctor`** 新增警告：settings 缺少秘密目錄的 deny 規則或 `guard-secrets.sh` 註冊時警告；`[secrets] path` 不在 `~/.config/littleduck/secrets/` 底下（不受預設規則保護）時警告；維運金鑰沒設 passphrase 時警告。
- **評估結論**寫進 design 與 `docs/ops-agents.md` 第 7 節：hook 擋不住所有寫法（例：用 python 拼字串讀檔），真正做到「拿不到金鑰」要靠「金鑰設 passphrase、只交給 ssh-agent」。這次採用這個建議，並由 doctor 檢查。改由另一個 OS 帳號持有金鑰的做法，這次不採用，列為之後需要更強隔離時的選項。
- **重新安裝**：修完用 `install.sh agent-team-ops` 重裝到 mygo_v2_anon、littleduck_website、luke、code_city，並跑 `ldops doctor` 確認。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `agent-team-ops-kit`：kit 新增全專案秘密防護 hook；settings 範例新增秘密目錄的 deny 規則與 hook 註冊；文件補上威脅模型與 ssh-agent 建議。
- `skill-installer`：選 `agent-team-ops` 時，既有的 `.claude/settings.json` 改為合併，不再略過。
- `ops-gateway`：`doctor` 新增秘密防護設定、秘密目錄位置與金鑰 passphrase 的檢查。

## Impact

- 程式：`.claude/skills/ops-gateway/hooks/guard-secrets.sh`（新增）、`.claude/skills/ops-gateway/lib/ldops_gateway/commands/doctor.py`、`agent-team-ops/.claude/settings.json`、`install.sh`、`agent-team-ops/docs/ops-agents.md`、README 的 installer 說明。
- 測試：`tests/install.test.sh`（重裝後 hook 拒絕讀 `~/.ssh/`、開發 Agent 情境拒絕 `ssh`／`scp`、`ldops` 放行、settings 合併與重跑）、新增 `tests/agent-team-ops/guard-secrets.test.sh`、`tests/agent-team-ops/settings.test.sh`、`tests/ops-gateway/` 的 doctor 測試。
- 相依：installer 合併 settings 需要 `python3`（網關本來就要求 Python 3.11 以上）；缺少時退回提示手動合併。
- 行為變化：裝了維運 kit 的專案，主對話與所有 Agent 都不能再直接 `ssh`、`scp`、`sftp`、`rsync`，也不能讀秘密目錄；commit 訊息等指令文字若出現 `~/.ssh/` 字樣也會被擋，要改用檔案帶入（`git commit -F`）。
- 外部：四個已安裝專案需要重裝；這是本機操作，不影響正式主機。
