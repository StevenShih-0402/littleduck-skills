# Design

## Context

動機見 `proposal.md` 的「Why」。影響做法的現況：

- installer 有兩種更新方式：skill 每次覆寫；kit 骨架（`.claude/agents/*.md`、`ship-issue.md`）已存在就略過，Agent 另依角色標記判斷。
- luke、code_city、littleduck_website、mygo_v2_anon 的五個 issue-\* skill 目前與本 repo 完全相同，重跑 installer 只會帶入本次修改。Agent 都改過名，但角色標記都在。
- 舊工具用 issue 代號就能寫入；新的寫入工具要 UUID，所以寫入前一定要先讀取。

2026-12-24 以現有連線實測 `RetrieveEntities`：

| 需求 | 結果 |
| --- | --- |
| 以 `SDP-288` 這種代號讀 issue | 可以，回傳包含 UUID |
| 一次取回 parent、sub-issue（含 description）、comment | 可以，欄位是 `parentIssue`、`subIssues`、`comments`；寫成 `parent`、`children` 會被拒絕 |
| 以 team 代號（`SDP`）讀狀態清單 | 可以，欄位是 `issueStates` |

更新到既有專案的路徑：

```mermaid
flowchart LR
    %% 宣告區
    Template(["範本修改完成"])
    subgraph Auto["重跑 installer"]
        Skills("覆寫 issue-* skill")
        Scaffold{"骨架檔已存在？"}
        Create("建立骨架檔")
    end
    subgraph Manual["手動修改"]
        AgentTools("Agent 定義的 tools")
        ShipIssue("ship-issue.md")
    end
    Check{"還有舊名稱？"}
    Done(["專案更新完成"])

    %% 連線區
    Template ==> Skills
    Template ==> Scaffold
    Scaffold -- "否" --> Create
    Scaffold == "是，略過" ==> Manual
    Skills ==> Check
    Create --> Check
    Manual ==> Check
    Check -- "是" --> Manual
    Check == "否" ==> Done
```

architect 讀取與回填一張 issue 的呼叫順序：

```mermaid
sequenceDiagram
    participant Main as 主對話
    participant Architect as architect
    participant Linear as Linear MCP

    Main->>Architect: 派工（issue 代號）
    Architect->>Linear: RetrieveEntities（代號、所需欄位）
    Linear-->>Architect: UUID、description、sub-issue、comment
    Architect->>Architect: 分析並寫提案
    Architect->>Linear: UpdateIssue（UUID、完整 description、state）
    Linear-->>Architect: 更新結果
    Architect-->>Main: 回報
```

## Goals / Non-Goals

**Goals:**
- architect 與 integrator 不需要主對話代勞就能讀寫 Linear。
- 工具再次改名時，測試能指出漏改的 Agent 定義。

**Non-Goals:**
- 不改 installer 的覆寫規則，也不加自動改寫 Agent 定義的功能。
- 不改三段式流程本身：狀態流轉、分層回填、留言規則都照舊。

## Decisions

### 1. 舊工具對應到三個新工具

| 舊工具 | 新工具 | 呼叫重點 |
| --- | --- | --- |
| `get_issue` | `RetrieveEntities` | `entities: [{type: "Issue", id: "ENG-99"}]`，用 `selectByType` 指定欄位 |
| `list_issues`（以 parent 篩選） | `RetrieveEntities` | 主 issue 的 `subIssues`，巢狀選取 `identifier`、`title`、`description`、`status` |
| `list_comments` | `RetrieveEntities` | 欄位 `comments` |
| `list_issue_statuses` | `RetrieveEntities` | `type: "Team"`，欄位 `issueStates` |
| `save_issue` | `UpdateIssue` | `issue: {id: <UUID>}`、`state: {name: "In Progress"}`；`description` 傳字串時代表整份內容 |
| `save_comment` | `PostComment` | `target: {type: "Issue", id: <UUID>}`、`body` |

授權：architect 給 `RetrieveEntities`、`UpdateIssue`；integrator 再加 `PostComment`。

替代方案：sub-issue 用 `ListIssues` 加篩選條件。要多授權一個工具，篩選語法也要另外查，而且預設不回傳 description，因此不採用。

清單欄位可能分頁：`page.hasMore` 為 true 時要用 `offset` 繼續讀。

### 2. 參數寫法集中在 `issue-reader/linear-tools.md`

各 skill 的步驟只寫工具名稱與要做的事，參數連到這份文件。`install.deps` 已保證裝任一個 issue-\* skill 都會帶入 `issue-reader`，所以連結不會失效。

替代方案：每個 skill 各寫一次參數。五份內容容易改漏，這次的問題就是名稱散在多處造成的。

### 3. Agent 逐一列出工具，不用整個 server 授權

列出 `mcp__linear` 雖然不怕改名，但會連帶給 Agent 刪除 issue、合併 PR 等工具，違反 kit「權限要真的限制」的原則。改名的風險由測試處理。

### 4. 測試比對「skill 用到的」與「Agent 有的」

在 `tests/install.test.sh` 安裝 kit 到沙箱後，取出各角色的 `SKILL.md` 提到的 `mcp__linear__*`，確認都在該角色的 `tools` 內：

| 角色 | 比對的 skill |
| --- | --- |
| architect | `issue-architect`、`issue-reader` |
| integrator | `issue-integrator`、`issue-processor`、`issue-solver` |

另外檢查安裝結果沒有 `mcp__linear__` 後接小寫字母的名稱。這些測試不連線到 Linear，所以抓不到「Linear 又改名」；那要靠實際執行才會發現。

### 5. 既有專案只改必要的行

| 專案 | installer 選項 | 手動修改 |
| --- | --- | --- |
| luke | `agent-team-fullstack` | `kururu.md`、`keroro.md`、`ship-issue.md` |
| littleduck_website | `agent-team-fullstack` | `hikaru.md`、`teshima.md`、`ship-issue.md` |
| code_city | `agent-team-single-side` | `gintoki.md`、`shinpachi.md`、`ship-issue.md` |
| mygo_v2_anon | `agent-team-single-side` | `anon.md`、`soyo.md`、`ship-issue.md` |
| ollama_tools | `issue-reader` | `diary-fill/SKILL.md` |

替代方案：先刪掉舊骨架再重跑。會失去改過的名稱、顏色、模型與專案規則，因此不採用。

`diary-fill` 需要「列出某個專案的 issue」，這裡改用 `ListIssues`（`view: {type: "Project", projectId: <UUID>}`），專案 UUID 先用 `SearchEntities` 查；讀 issue 與留言用 `RetrieveEntities`。維持只讀不寫。

## 執行驗證觀察點

- 在每個專案執行 `grep -rnE 'mcp__linear__[a-z]' .claude/`，預期沒有輸出。
- 在 luke 以 architect 角色讀取一張既有 issue（只讀），預期回報標題與狀態，沒有「找不到工具」。

## Risks / Trade-offs

- [`UpdateIssue` 的 `description` 會整份取代] → 寫入前先讀完整內容，新段落接在原文之後；`linear-tools.md` 明寫不可用截斷過的內容寫回。
- [Agent 的 `tools` 沒有 `ToolSearch`，延遲載入的工具可能無法使用] → 用唯讀的派工驗證；若真的不行，在 `tools` 補上 `ToolSearch` 並同步到各專案。
- [重跑 kit 可能補建專案刻意刪掉的骨架檔] → 安裝後看 `git status`，與本次無關的新檔不提交。
- [ollama_tools 有 14 個未提交的變更，其中 10 個在 `.claude/` 且內容與本 repo 相同] → 內容不會被蓋成別的版本，但提交時要與本次修改分開。
- [ollama_tools 沒有 `CLAUDE.md`，installer 會建立通用版本] → 新版 `issue-processor` 會讀其中的規範，因此保留，並在回報中說明。

## Migration Plan

1. 本 repo 的範本、測試與文件完成。
2. 先更新 luke 並做唯讀派工驗證，通過後再更新其餘四個專案。
3. 每個專案開自己的分支；提交、推送與開 PR 前先由 user 確認。
4. 復原：各 repo 各自 revert，彼此不影響。進行中的 `/ship-issue` 任務先走完再更新該專案。
