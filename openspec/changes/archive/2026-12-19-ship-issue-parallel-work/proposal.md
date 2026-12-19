# Proposal

## Why

SDP-276 解決了合併段的衝突與等待，但並行跑多個 issue 時還有三個問題（SDP-275）：

- **共用紀錄檔每次都衝突**：luke 最近最多 40 個已合併 PR 中，有 19 個改到 `docs/DECISIONS.md`；mygo_v2_anon 兩天跳了 6 次版號，SDP-236 與 SDP-238 都因此衝突。
- **重型指令互搶記憶體**：四個專案共用一台 15 GB 的機器，同時測試或編譯時沒有協調。
- **中斷後不能接續**：`/ship-issue` 看到既有分支或 worktree 就停下，要 user 自己判斷做到哪裡。

## What Changes

- **片段檔**：kit 的 `CLAUDE.md` 新增「## 片段檔」，決策與變更紀錄一個 issue 一個檔，版號在發版時才跳。角色 skill 照該段執行，integrator 檢查有沒有改到彙整檔。fullstack 的寫入限制 hook 新增選填的「片段檔目錄」，前後端都可寫。
- **重型指令排隊鎖**：新增 `heavy-lock.sh`，同一個使用者的所有專案共用一把。可前景執行，也可背景執行再分段等待。
- **中斷後接續**：新增唯讀的 `ship-state.sh`，依狀態區塊、`tasks.md`、git 與 PR 判斷要從哪一步接續；`/ship-issue` 第 0 步改用它。有未提交的修改、分支分岔，或 merge 做到一半時停下回報。
- 兩種 kit 的文件寫明既有專案的升級步驟。

與 issue 原文的差異：

- 排隊鎖用作業系統的檔案鎖，程序結束就由核心釋放，所以不需要「清除殘留鎖」的功能。
- 沒有提供合併片段檔的腳本：各專案的變更紀錄格式不同，目前也沒有專案有 `CHANGELOG.md`，先寫成發版步驟。

## Capabilities

### New Capabilities
無。

### Modified Capabilities
- `issue-integrator-skill`：排隊鎖與判斷進度的腳本、重型指令的執行方式、片段檔檢查。
- `agent-team-kit`：中斷後接續、片段檔與重型指令的宣告、寫入限制、升級說明。
- `backend-processor-skill`、`frontend-processor-skill`：重型指令排隊、寫片段檔。
- `issue-architect-skill`：提案不排跳版號的任務。
- `dev-conventions`：片段檔的通用規則。

## Impact

- 新增：`.claude/skills/issue-integrator/` 的 `heavy-commands.md`、`scripts/heavy-lock.sh`、`scripts/ship-state.sh` 與對應測試。
- 修改：五個 skill、兩種 kit 的 `ship-issue.md`／`CLAUDE.md`／文件、fullstack 的寫入限制 hook、根目錄 `CLAUDE.md`、`README.md`。
- 既有專案重跑 installer 後，重型指令會開始排隊；接續與片段檔要手動合併骨架檔才生效。
- 不在範圍：轉換各專案既有的 `DECISIONS.md` 與版號流程。
