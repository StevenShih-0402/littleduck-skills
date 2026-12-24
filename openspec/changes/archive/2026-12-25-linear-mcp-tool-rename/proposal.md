# Proposal

## Why

Linear MCP 的工具改名後（例：`get_issue` → `RetrieveEntities`），本 repo 的 Agent 定義與 skill 仍寫舊名稱（SDP-288）。Agent 的 `tools` 清單列的是不存在的工具，所以 `/ship-issue` 派出的 architect 與 integrator 讀不到 issue，也無法回填分析、轉狀態或留言，只能由主對話代勞。

## What Changes

- **Agent 定義**：兩種 kit 的 `hyuse.md`、`osamu.md`，`tools` 改列新工具，只給該角色用得到的。
- **skill 與 `ship-issue.md`**：五個 issue-\* skill 與兩份 `ship-issue.md` 改用新工具名稱與參數；參數寫法集中在 `issue-reader` 的一份對照文件。
- **以 parent 篩選**：改為讀取 issue 時一併取回 `subIssues`。
- **測試**：安裝 kit 後，檢查各角色的 skill 用到的 Linear 工具都有授權給對應的 Agent，且沒有舊名稱。
- **升級說明**：兩種 kit 的文件與 `README.md` 寫明既有專案要手動改哪幾行。
- **更新既有專案**：luke、code_city、littleduck_website、mygo_v2_anon、ollama_tools。

與 issue 原文的差異：

- **只重跑 `install.sh` 不夠**：installer 只覆寫 skill；Agent 定義與 `ship-issue.md` 已存在就略過。所以這些專案的 Agent 定義各改 `tools` 一行、`ship-issue.md` 改一行，其餘內容（名稱、角色標記、顏色、模型）不動。
- **不使用 `ListIssues`**：`RetrieveEntities` 一次就能取得 parent、sub-issue、comment，傳入 team 則能取得狀態清單，原本的 `list_issues`、`list_comments`、`list_issue_statuses` 都由它取代。
- **`diary-fill` 不由 installer 管理**：本 repo 沒有這個 skill，直接在 ollama_tools 修改。

## Capabilities

### New Capabilities
無。

### Modified Capabilities
- `issue-flow-skills`：讀取與寫入 Linear 時使用目前存在的工具；sub-issue 隨主 issue 一起讀取。
- `agent-team-kit`：Agent 必須獲得其 skill 所需的 Linear 工具；升級說明涵蓋工具改名。

## Impact

- 修改：`.claude/skills/` 的 `issue-reader`、`issue-processor`、`issue-solver`、`issue-architect`、`issue-integrator`；兩種 kit 的 `hyuse.md`、`osamu.md`、`ship-issue.md`、`docs/multi-agent-workflow.md`；`README.md`；`tests/install.test.sh`。
- 新增：`.claude/skills/issue-reader/linear-tools.md`。
- 其他 repo：上列五個專案的 `.claude/`。`.claude/agents/**` 屬於高風險檔案，各專案分開提交與審查。
- `install.sh` 與 Linear 回填模板不變。
- 不在範圍：`openspec/changes/archive/` 內的舊名稱（歷史紀錄）、batting_record（沒有用到）。
