# Design

## Context

- `/ship-issue`（兩個 kit 各一份 `ship-issue.md`）從提案一路自動跑到合併，只在停下條件成立時問 user。目前完全不知道維運 Agent 的存在。
- 維運 kit（`agent-team-ops`）是**選用**、可單獨安裝：Gin（`host-ops`）、Replica（`service-ops`）各自以 `ops/<角色>.toml` 啟用，Agent 定義帶角色標記 `<!-- littleduck-role: … -->`，可以改名。`/ops` 已經實作好「計畫 → `plan save` → 問 user 核准（L1 整批、L2 逐步）→ `approve` → 執行 → 回報」，`ldops approve` 會再跳一次原生權限提示。
- architect（hyuse）是 subagent：不能問 user，Bash 只能跑 `openspec` 與唯讀 git，所以「維運是否安裝／啟用」必須由主對話偵測後傳入。
- integrator「檢查」要求 `tasks.md` 沒有未勾選項目；「收尾」在檢查之後若 `handoff.md`、`review.md` 以外有變動就回報「需重新檢查」。
- 看板原型（`prototypes/agent-progress-dashboard/`）只從 `handoff.md` 狀態區塊與 `tasks.md` 推導進度，有 `node --test` 的單元測試。
- installer 對 kit 的 `ship-issue.md`、`handoff-template.md`、`CLAUDE.md` 已存在時不覆寫；角色 skill（`.claude/skills/issue-architect/` 等）每次覆寫更新。

## Goals / Non-Goals

**Goals:**

- 需要維運的 issue，從 `/ship-issue` 跑到部署後健康檢查，user 只在核准維運步驟（以及角色未啟用、需手動處理）時介入。
- 未安裝維運 kit 的專案：流程、提問、階段、任務格式完全不變。
- 維運步驟沿用 `/ops` 的核准流程，不另寫一套。
- 看板能顯示維運階段與負責的 Replica／Gin。

**Non-Goals:**

- 不改 `ldops`、Gin、Replica、`/ops` 的行為與分級。
- 不做正式看板（讀實際 worktree）；只改原型。
- 不在 `[OPS:post]` 失敗時自動退回開發或回滾合併（網關只回滾該次計畫的步驟）。
- 不處理 1Password／Bitwarden 等秘密來源。

## Decisions

### D1. 維運狀態由主對話在第 0 步偵測、傳給 architect

```mermaid
flowchart TD
    %% 宣告區
    Start(["/ship-issue 第 0 步"])
    HasMarker{"agents 有維運角色標記？"}
    NotInstalled(["ops：未安裝"])
    RunStatus("各角色跑 ldops status")
    RoleState(["ops：各角色啟用／未啟用與可用目標"])
    Architect("派 hyuse 帶入 ops 參數")

    %% 連線區
    Start ==> HasMarker
    HasMarker -- "兩個都沒有" --> NotInstalled
    HasMarker == "至少一個" ==> RunStatus
    RunStatus ==> RoleState
    NotInstalled --> Architect
    RoleState ==> Architect
```

- 「已安裝」只看 `.claude/agents/*.md` 的角色標記（不看檔名，因為 Agent 可改名）；只有一個角色有標記時，另一個角色視為「未安裝」。
- 「啟用」以 `ldops status <角色>` 為準，連設定檔有誤也算未啟用（沿用網關的判定）。
- 傳給 architect 的參數格式（新增一列）：`ops：未安裝`，或 `ops：service-ops 已啟用（github、cloudflare）；host-ops 未啟用`。
- **替代方案**：讓 architect 自己讀 `ops/*.toml`。不採用：architect 不能跑 `ldops`，自己解析 TOML 會和網關的判定（含設定錯誤）不一致。

依據：`agent-team-ops/docs/ops-agents.md` 第 2 節、`agent-team-ops/.claude/commands/ops.md` 步驟 0。

### D2. `[OPS]` 任務格式與時機判斷

格式：`- [ ] <章>.<n> [OPS:<pre|post>][<service-ops|host-ops>] <目標>：<要做什麼>[ — 手動：<單行指令>]`，寫在 `tasks.md` 最後的「## N. 維運」章節。

| 需求 | 時機 | 角色 | 理由 |
|------|------|------|------|
| CI 需要的 secret／變數 | `pre` | service-ops | PR 開啟就會跑 CI，沒到位 CI 會失敗、被誤判成實作退回 |
| 主機 `.env` 新變數、部署、健康檢查 | `post` | host-ops | 需要合併後的程式碼；變數先推上主機無害但無意義，跟部署同一份計畫 |
| DNS 記錄、新服務的 pipeline 設定 | 依是否影響 CI 決定，預設 `post` | service-ops | 新網域指向尚未部署的服務沒有用 |

- 一個 `[OPS:post][host-ops]` 任務若含部署，同一行點名健康檢查（Gin 的部署 playbook 會依 `ops/host-ops.toml` 的 `health` 驗證）。
- 角色**未啟用**時同一行附單行指令；秘密值一律從 stdin 或 user 控制的檔案讀入（例：`gh secret set DEPLOY_KEY --repo <owner/name> < <值檔路徑>`），指令裡不出現值。
- 維運**未安裝**時不寫 `[OPS]`，新變數只寫在 `design.md` 的部署備註（等同現行行為）。
- 開發 Agent 本來就只處理 `[BE]`／`[FE]`，不必改；看板以 `[OPS:` 前綴辨識。

### D3. 第 5.5 步與第 10.5 步沿用 `/ops` 的步驟 1～6

```mermaid
sequenceDiagram
    autonumber
    actor User as user
    participant Main as 主對話
    participant Ops as Replica／Gin
    participant Gw as ldops

    Main->>Main: 階段改 ops-pre，依角色分組
    Main->>Ops: 計畫模式＋[OPS] 任務＋change-id
    Ops->>Gw: 唯讀觀察
    Ops-->>Main: 計畫 TOML
    Main->>Gw: plan save／plan show
    Main->>User: 核准哪些步驟？
    User-->>Main: L1 整批、L2 逐步
    Main->>Gw: approve
    Main->>Ops: 執行模式＋plan id
    Ops->>Gw: run
    Gw-->>Ops: 結果、verify、回滾
    Ops-->>Main: 執行報告
    Main->>Main: 寫維運紀錄、勾任務、階段回 reviewing
```

- `ship-issue.md` 不複製 `/ops` 的內容，而是寫「照 `.claude/commands/ops.md` 步驟 1～6，派工 prompt 另帶 `[OPS]` 任務全文與 change-id」。只有安裝了維運 kit 才會走到這兩步，所以 `ops.md` 必定存在。
- 同一時機有兩個角色的任務時，**先 service-ops、後 host-ops**，各一份計畫（`/ops` 規定一份計畫只能一個角色）。
- 5.5 放在 PR 前審查**之後**：審查可能退回開發，若先設 secret 再退回，等於提早動了外部系統；審查通過後需求才算定案。
- 10.5 放在合併**之後**：部署的是合併後的主幹。

### D4. 停下條件與未啟用時的分流

```mermaid
flowchart TD
    %% 宣告區
    Start(["第 5.5／10.5 步"])
    HasTasks{"有該時機的 OPS 任務？"}
    Skip(["跳過，行為同現行"])
    Enabled{"角色已啟用？"}
    IsPre{"是 OPS:pre？"}
    ManualStop("停下，給單行指令")
    ListReport(["列入最終報告待手動"])
    Plan("照 /ops 產計畫")
    Approve{"user 核准？"}
    AskManual("停下問手動或中止")
    Run("執行並 verify")
    Ok{"成功？"}
    StopFail(["停下回報失敗與回滾"])
    Done(["寫維運紀錄、往下"])

    %% 連線區
    Start ==> HasTasks
    HasTasks -- "沒有" --> Skip
    HasTasks == "有" ==> Enabled
    Enabled -- "否" --> IsPre
    IsPre -- "是" --> ManualStop
    IsPre -- "否" --> ListReport
    ManualStop -- "user 回覆完成" --> Done
    Enabled == "是" ==> Plan
    Plan ==> Approve
    Approve -- "有步驟不核准" --> AskManual
    Approve == "全部核准" ==> Run
    Run ==> Ok
    Ok -- "否" --> StopFail
    Ok == "是" ==> Done
```

- 新增停下條件兩條：「維運步驟待核准」（就是核准提問本身）、「維運步驟失敗」。未啟用的 `[OPS:pre]` 手動停下歸在「維運步驟待核准」之下說明。
- 失敗**不計入退回次數、不退回開發 Agent**：維運失敗多半是設定、憑證、主機狀態問題，不是程式碼問題。
- `[OPS:post]` 未啟用不停下：已合併，停下也沒有後續步驟可擋。

### D5. handoff 階段與維運紀錄

```mermaid
stateDiagram-v2
    state "reviewing" as Reviewing
    state "ops-pre" as OpsPre
    state "pr-checking" as PrChecking
    state "awaiting-approval" as Awaiting
    state "archived" as Archived
    state "ops-post" as OpsPost

    Reviewing --> OpsPre: 審查通過且有 PR 前維運任務
    OpsPre --> Reviewing: 維運完成
    Reviewing --> PrChecking: Osamu 收尾開 PR
    PrChecking --> Awaiting: 高風險
    PrChecking --> Archived: 低／中風險歸檔
    Awaiting --> Archived: user 回覆合併
    Archived --> OpsPost: 合併後有部署維運任務
    OpsPost --> [*]: 維運完成
    Archived --> [*]: 合併且無部署維運任務
```

- `ops-pre` 完成後**改回 `reviewing`**，因為 Osamu「收尾」的前置條件是 `reviewing`；這樣不必改收尾的入口判斷。`最後完成` 寫「維運（PR 前）」。
- 第 5.5 步的 `handoff.md`、`tasks.md` 變動由主對話 commit（`wip(<ISSUE-ID>): 維運（PR 前）`）並 push，和 PR 前審查的 commit 做法相同。integrator 收尾的「需重新檢查」白名單加上「`tasks.md` 只有 `[OPS]` 行勾選」。
- 第 10.5 步在合併之後，分支已併入主幹，`handoff.md`／`tasks.md` 的更新**只寫在 worktree 的歸檔目錄、不 commit**。看板讀 worktree 所以看得到；最終報告提醒 user worktree 有未提交的維運紀錄（移除時要 `--force` 或先看過）。
  - 替代方案：另開 commit 推到主幹。不採用：會繞過 PR 與審查直接改主幹。
- 「## 維運紀錄」表格欄位：任務編號、角色、目標、plan id、結果（已執行／手動完成／待手動／失敗）、時間。放在狀態區塊之後、角色紀錄之前，就地追加列。

### D6. integrator 只放寬 `[OPS]`

- 「檢查」：未勾選的 `[OPS]` 不算未完成，但列在報告「待維運」。
- 「收尾」：`tasks.md` 的 diff 只有 `- [ ] x.y [OPS:` → `- [x] x.y [OPS:` 時不回報「需重新檢查」；其他任何 `tasks.md` 變動照舊回報。

### D7. 看板原型

- `STAGE_MAP` 加 `ops-pre`→`{key:"ops-pre", label:"維運（PR 前）"}`、`ops-post`→`{key:"ops-post", label:"維運（部署）"}`；`buildLane` 兩種結構都加兩個 `optional` 格。
- 負責角色：`roleForStage` 收到維運階段時，需要 tasks.md 才能決定，因此改由 `buildProgress`（已同時有 handoff 與 tasks）解析：以「下一步」的任務編號找 `[OPS:…][角色]`；找不到就取同時機第一個未勾選的 `[OPS]`；仍沒有時 `ops-pre`→Replica（service-ops）、`ops-post`→Gin（host-ops）。角色值新增 `service-ops`、`host-ops`。
- 完成度：計算時另計 `[OPS:` 開頭的任務，回傳 `ops: {done, total}`。
- RPG 基地：`STATIONS` 新增 Replica（`ops-pre` 位於審查與 PR 之間）與 Gin（`ops-post` 位於合併之後）兩個工作站；工作站 id 依負責角色決定，`stationOf` 對維運階段回傳 `ops:<角色>`。兩者為 `optional`，與審批站同樣處理。新增兩個頭盔外觀與色彩變數。
- 示範資料：新增 `ops-pre`（Replica）、`ops-post`（Gin）各一筆靜態任務；重播快照加上 `reviewing → ops-pre → reviewing → pr-checking … → archived → ops-post`。

## 執行驗證觀察點

本 repo 沒有可啟動的產品；可在執行時觀察的只有看板原型：

- **指令**：`node --test tests/prototypes/agent-progress-dashboard/handoff-status.test.mjs` → 全部通過，含新增的維運階段、角色與完成度案例。
- **截圖**：以本機 Playwright 開 `prototypes/agent-progress-dashboard/index.html` 與 `base.html` → 卡片看板可見「維運（PR 前）」「維運（部署）」兩張示範卡；基地可見 Replica、Gin 兩個工作站且各站有一個角色。

`/ship-issue` 的端到端驗收（需要新環境變數的 issue 跑到部署後健康檢查）在 littledick_website 實機測試時執行。

## 變異測試目標

無：本 repo 的變更是 Markdown 流程與原型 JS，未設定變異測試工具；原型解析邏輯以單元測試涵蓋。

## Risks / Trade-offs

- [既有專案不會自動拿到新 `ship-issue.md`] → `docs/ops-agents.md` 與兩個 kit 的 `multi-agent-workflow.md` 寫明手動合併的段落（第 0 步偵測、5.5、10.5、停下條件、最終報告、handoff 範本）。沒合併時 architect 會因缺 `ops` 參數停下，不會靜默產出錯誤提案。
- [新版 architect 搭舊版 `ship-issue.md`，缺 `ops` 參數就停下] → 這是刻意的 fail-closed；停下訊息要指出「更新 ship-issue.md 或在 prompt 補 `ops：未安裝`」。
- [OPS:post 的紀錄不進版控] → 稽核以網關的 `audit.jsonl` 為準，最終報告附 `ldops audit --run <plan-id>`。
- [architect 判斷時機錯誤（該 pre 寫成 post）] → CI 會失敗並被當成實作問題退回。緩解：D2 表格寫進 skill；CI 失敗訊息若是缺 secret，主對話在退回前先比對 `[OPS]` 任務，屬維運缺漏就停下問 user，而不是退回開發。
- [維運核准拖過 `approval_ttl_minutes`] → 沿用 `/ops`：核准後立刻執行，過期就重新核准。
