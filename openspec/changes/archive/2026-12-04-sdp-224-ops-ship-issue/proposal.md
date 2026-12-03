# Proposal

## Why

階段 1～3（SDP-220、SDP-222、SDP-223，已歸檔）讓 Gin（`host-ops`）與 Replica（`service-ops`）能經網關 `ldops` 觀察與變更主機、外部服務，但只能由 user 另外下 `/ops`。一張需要新環境變數、CI secret、DNS 記錄或新服務上線的 issue 跑 `/ship-issue` 時，流程不知道有維運步驟：CI 會因 secret 未到位失敗、合併後也沒人部署。本 change 是 V3 規劃的**階段 4**（SDP-224）：讓 `/ship-issue` 在對的時機自動派 Replica 或 Gin，user 只在核准維運步驟時介入；沒裝維運 Agent 的專案行為不變。

## What Changes

- **維運狀態由主對話偵測、傳給 architect**：`/ship-issue` 第 0 步以 `.claude/agents/` 的角色標記（`littleduck-role: host-ops`／`service-ops`）判斷是否安裝維運 Agent，已安裝就跑 `ldops status <角色>` 取得啟用狀態與可用目標，連同其他參數派給 architect。兩個角色都沒有標記時判定「未安裝」，後續一律走現行流程。
- **`issue-architect` 寫 `[OPS]` 任務**：維運已安裝時，判斷 issue 是否需要維運（新環境變數、CI secret、DNS 記錄、新服務上線、部署），在 `tasks.md` 的「維運」章節寫 `[OPS:pre|post][service-ops|host-ops]` 任務：
  - `pre`：PR 開啟前就要到位（CI 需要的 secret、CI 變數）；`post`：合併之後（推送 `.env`、部署、DNS、健康檢查）。
  - 該角色**未啟用**時，任務同一行附上完整的單行指令，方便 user 手動執行；指令不含秘密值。
  - 維運未安裝時不寫 `[OPS]` 任務（與現行相同）。
- **兩個 kit 的 `ship-issue.md`**：
  - **第 5.5 步 `[OPS:pre]`**：PR 前審查通過後、Osamu 收尾開 PR 之前執行（CI 需要的 secret 要先到位）。階段改 `ops-pre`；依角色分組，照 `/ops` 的步驟 1～6 走計畫 → 存計畫 → 問 user 核准 → 執行。完成後階段回到 `reviewing`，再進第 6 步。
  - **第 10.5 步 `[OPS:post]`**：合併之後執行，階段 `ops-post`；部署後跑健康檢查。
  - 新停下條件：「維運步驟待核准」「維運步驟失敗」。
  - 角色**未啟用**時：`[OPS:pre]` 停下，列出單行指令等 user 手動完成後回覆再繼續；`[OPS:post]` 不停下（已合併），列進最終報告請 user 手動執行。
  - 最終報告新增「維運清單」：每項 `[OPS]` 任務的結果（已執行／手動完成／待手動／失敗）、plan id 與稽核查法。
  - 沒有 `[OPS]` 任務或維運未安裝時，第 5.5、10.5 步跳過，行為與現行相同。
- **`handoff-template.md`**（兩個 kit）：階段新增 `ops-pre`（`reviewing` 與 `pr-checking` 之間）與 `ops-post`（`archived` 之後）；新增「## 維運紀錄」區段，記每項 `[OPS]` 任務的角色、目標、plan id、結果。
- **`issue-integrator`**：「檢查」核對 `tasks.md` 時不把未勾選的 `[OPS]` 任務算成未完成；「收尾」判斷「需重新檢查」時，`tasks.md` 只有 `[OPS]` 行的勾選變動不算。
- **Agent 進度看板（原型）**：
  - 階段對照加入 `ops-pre`→「維運（PR 前）」、`ops-post`→「維運（部署）」，兩格都是選用格（只有含 `[OPS]` 任務的 change 會經過）。
  - 完成度另計 `[OPS]` 任務。
  - 負責角色依「下一步」指到的 `[OPS]` 任務標記決定 Replica 或 Gin。
  - RPG 基地新增 Replica、Gin 兩個工作站，示範資料與重播加入維運情境。
- **文件**：兩個 kit 的 `CLAUDE.md`（交接規則的階段鏈、層層把關）與 `docs/multi-agent-workflow.md`、`agent-team-ops/docs/ops-agents.md`（新增「與 `/ship-issue` 整合」與升級說明：`ship-issue.md`、`handoff-template.md` 已存在不覆寫，需手動合併）。

**解讀與決定**（issue 未明說、依現況推定，見 design）：

- 「偵測不到維運 Agent」＝未安裝（沒有角色標記），行為完全不變；「維運未啟用」＝已安裝但 `ldops status` 為未啟用，才會寫單行指令並在 `[OPS:pre]` 停下。
- `[OPS:post]` 發生在合併之後，分支已併入主幹，`ops-post` 的 `handoff.md`／`tasks.md` 更新只寫在 worktree、不 commit；最終報告會提醒。

**不在本 change**：

- `ldops`、Gin、Replica、`/ops` 本身的行為（沿用階段 1～3，不改）。
- 正式看板（讀實際 worktree 的版本）；本次只改原型。
- 實機測試：四個階段完成後在 littledick_website 一次做（驗收：需要新環境變數的 issue 從 `/ship-issue` 跑到部署後健康檢查）。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `agent-team-kit`：handoff 階段新增 `ops-pre`／`ops-post` 與「## 維運紀錄」；`/ship-issue` 新增第 5.5、10.5 步、維運偵測、兩個停下條件與最終報告的維運清單。
- `issue-architect-skill`：輸入新增維運狀態；`tasks.md` 允許 `[OPS:pre|post][角色]` 任務，未啟用時附單行指令。
- `issue-integrator-skill`：一致性檢查不計未勾選的 `[OPS]` 任務；收尾的「需重新檢查」排除 `[OPS]` 勾選變動。
- `agent-progress-dashboard`：階段對照、階段列、完成度、負責角色、基地工作站與示範資料加入維運。
- `agent-team-ops-kit`：設定文件說明與 `/ship-issue` 的整合與升級方式。

## Impact

- `agent-team-fullstack/`、`agent-team-single-side/`：`.claude/commands/ship-issue.md`、`openspec/handoff-template.md`、`CLAUDE.md`、`docs/multi-agent-workflow.md`
- `.claude/skills/issue-architect/SKILL.md`、`.claude/skills/issue-integrator/SKILL.md`
- `agent-team-ops/docs/ops-agents.md`
- `prototypes/agent-progress-dashboard/`（`handoff-status.js`、`demo-data.js`、`base.html`、`index.html`）與 `tests/prototypes/agent-progress-dashboard/handoff-status.test.mjs`
- README（kit 說明的階段鏈）
- 既有專案升級：installer 不覆寫已存在的 `ship-issue.md`、`handoff-template.md`、`CLAUDE.md`，需依文件手動合併；角色 skill（architect、integrator）重跑 installer 即更新。
