# Tasks

## 1. 測試與 Agent 定義

- [x] 1.1 在 `tests/install.test.sh` 新增兩個案例：兩種 kit 安裝後，architect 與 integrator 的 `tools` 涵蓋各自 skill 提到的 Linear 工具；安裝結果沒有舊工具名稱。執行 `bash tests/install.test.sh`，確認舊名稱的案例因範本尚未修改而失敗
- [x] 1.2 兩種 kit 的 `hyuse.md`（`RetrieveEntities`、`UpdateIssue`）與 `osamu.md`（再加 `PostComment`）更新 `tools`；以 `git diff` 確認每個檔案只改這一行

## 2. skill 與 ship-issue

- [x] 2.1 新增 `.claude/skills/issue-reader/linear-tools.md`：design 決策 1 的對照、欄位名稱、分頁、寫入要用 UUID、description 整份取代；用一次唯讀呼叫確認文件中的讀取範例可執行
- [x] 2.2 `issue-reader`：前置準備、步驟 2（sub-issue 改由 `subIssues` 取得）、步驟 5 改用新工具；以 `grep -nE 'mcp__linear__[a-z]|get_issue|save_issue|list_issue'` 確認沒有舊名稱
- [x] 2.3 `issue-processor`、`issue-solver` 改用新工具並連到 `linear-tools.md`；以同一個 grep（加上 `save_comment`）確認沒有舊名稱
- [x] 2.4 `issue-architect`（issue 與 comment 一次讀取）、`issue-integrator` 的 D3 改用新工具；以同一個 grep（加上 `list_comments`）確認沒有舊名稱
- [x] 2.5 兩種 kit 的 `ship-issue.md` 第 0 步改用 `RetrieveEntities`；執行 `bash tests/install.test.sh`，確認全部通過

## 3. 升級說明

- [x] 3.1 兩種 kit 的 `docs/multi-agent-workflow.md` 新增「升級：Linear 工具改名」：要手動改的行、檢查指令、沒改時的影響；`README.md` 的「既有專案升級」補一句。在沙箱模擬改過名的舊專案照著做一遍，確認檢查指令沒有輸出，且名稱與角色標記不變

## 4. 更新既有專案

- [x] 4.1 luke：開分支、重跑 `agent-team-fullstack`、手動改三個檔案；確認 `grep -rnE 'mcp__linear__[a-z]' .claude/` 沒有輸出、角色標記仍在、`git status` 沒有無關的新檔
  - 實際做法：四個多 Agent 專案都有進行中的工作，改從 `origin/main` 另開 worktree（`wt/sdp-288-linear-mcp-tool-rename`），不動原本簽出的內容
- [x] 4.2 在 luke 以 architect 與 integrator 定義各做一次唯讀派工（讀一張既有 issue），確認兩者都能取得標題與狀態；失敗就先修範本，再繼續 4.3
- [x] 4.3 littleduck_website、code_city、mygo_v2_anon：依 design 決策 5 更新，各自做與 4.1 相同的檢查
- [x] 4.4 ollama_tools：重跑 `issue-reader`，並修改 `diary-fill` 的工具名稱與篩選方式；確認舊名稱的 grep（含 `list_issues`、`get_issue`、`list_comments`）沒有輸出，且原有的未提交變更仍在
  - installer 另外更新了 `linear/` 的三份模板，並新增 `CLAUDE.md`、`spec-sync/`（原本是舊版安裝）

## 5. 整合檢查

- [x] 5.1 執行 `tests/` 下所有 shell 測試、對 `tests/install.test.sh` 跑 shellcheck、`openspec validate linear-mcp-tool-rename --strict`，全部通過
  - shellcheck 只剩 4 則 SC2012（info 等級），都是本次之前就有的行，未一併修改

## Workflow follow-up

- 各專案的提交、推送與 PR 由 user 確認後進行。
- 下一次實際執行 `/ship-issue` 時，確認 architect 能回填分析、integrator 能在歸檔後回寫與留言。
