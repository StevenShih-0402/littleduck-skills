# Proposal

## Why

階段 1（SDP-220，已歸檔為 `2026-12-03-sdp-220-ops-agents-phase1`）讓 Gin 能經網關 `ldops` 唯讀觀察主機，但所有 L1／L2 步驟仍只能列成「手動單行指令」，user 還是得自己切到主機複製貼上。本 change 是 V3 規劃的**階段 2**（SDP-222）：加入「計畫 → user 核准 → 網關執行」的流程，讓 Gin 在 user 逐次核准後可以變更主機，並提供單獨使用的入口 `/ops`。

## What Changes

- `ldops` 新增子指令，取代階段 1 的「尚未提供」：
  - `plan save <計畫檔>`：讀 Gin 產出的計畫（TOML），網關對每一步**重新分級並取較嚴的一級**，存進 repo 外的狀態目錄，回傳 plan id。
    - 任一步分級為禁止 → 整份拒收。
    - L2 步驟缺 `diff`、`verify` 或 `rollback` → 整份拒收。
  - `plan show <plan-id>`：印出計畫與每步的分級、核准狀態。
  - `approve <plan-id> --tier L1`（整批核准所有 L1 步驟）或 `approve <plan-id> --step <id>`（核准單一步驟；L2 只能逐步核准）。核准紀錄存**步驟內容的 sha256**、到期時間（`approval_ttl_minutes`）與是否已使用。
  - `run <plan-id> [--step <id>]`：依序執行已核准的步驟。執行前檢查雜湊相符、未過期、未使用，並在執行前把核准標為已用（**用過即失效**）。每步執行後跑 `verify`，失敗就執行該步的 `rollback` 並停下。
  - 計畫步驟有三種 `action`：`exec`（argv，沿用分級規則）、`put`（把 repo 內檔案上傳到主機 `app_dir` 內）、`env-push`（把 repo 外秘密目錄的 `.env` 推到主機 `env_file`）。`put`／`env-push` 一律 L2。
  - `put <plan-id> <step-id>`、`env push <plan-id> <step-id>`：只執行單一已核准、且 action 相符的步驟，與 `run` 走同一條核准檢查。
  - `exec` 步驟可帶 `script`（repo 內腳本路徑）與 `script_sha256`：執行時重新計算，雜湊不符就拒絕。
  - `snapshot_before_l2 = true` 且主機有 `[hetzner]` 時，執行第一個 L2 步驟前先 `hcloud server create-image`。
  - `env-push` 的輸出與稽核只列變數名稱，不含任何值。
- 新增 `/ops` 總指揮指令（kit 的 `.claude/commands/ops.md`）：檢查啟用 → 派 Gin（計畫模式）→ `ldops plan save` → 以 AskUserQuestion 問 user（L1 整批、L2 逐步）→ `ldops approve` → 派 Gin（執行模式，`ldops run`）→ 回報。
- kit 新增 `.claude/settings.json` 範例：`permissions.ask` 涵蓋三種 `ldops approve` 寫法，讓核准時 Claude Code 再跳一次原生權限提示；`permissions.deny` 擋 Write／Edit 狀態目錄。`ldops doctor` 新增檢查：缺少 ask 規則時警告。文件說明不要用 `bypassPermissions`。
- `guard-ops.sh`：放行規則沿用階段 1（白名單早已預留 `plan show`、`run`；`approve`、`plan save`、`put`、`env push` 仍拒絕）。本次只更新說明文字，並限制 `run`／`plan show` 必須帶 plan id；補上對應測試。
- Gin 與 `host-ops` skill：新增**執行模式**（只呼叫 `ldops run`／`plan show`，不自行改計畫），以及「一般部署」「首次佈署」「更新設定」三個 playbook；計畫模式改為輸出可直接 `plan save` 的計畫檔內容，不再附手動指令。
- 範例設定：新增 `[secrets]` 的檔案配置說明（`<path>/<主機>.env`）；`snapshot_before_l2` 維持 `false`。文件、`ops-gateway` SKILL.md 移除「本版本只讀」的說法。
- 測試：計畫被改動後核准失效、過期核准失效、同一核准不能用兩次、禁止清單拒絕、L2 缺欄位拒收、腳本雜湊不符拒絕、`env push` 的輸出與稽核不含值、hook 對新子指令的正反向。

**已確認的決定（沿用 SDP-220）**：L1 一律需要核准、不開放逐主機自動；秘密來源為 repo 外目錄（`[secrets] source = "dir"`）；`snapshot_before_l2` 範例預設 `false`。上傳與推送 `.env` 採計畫步驟類型（user 於 2026-12-03 確認）。

**不在本 change**：replica 與 `service-ops`、`secret check`（階段 3）；`/ship-issue` 的 `[OPS]` 整合（階段 4）；主機端網關；實機測試（四階段完成後在 littledick_website 一次做）。

## Capabilities

### New Capabilities

- `ops-approval`：計畫、核准與執行流程——計畫格式與收件檢查、核准紀錄（雜湊、有效期、一次性）、`run` 的執行／驗證／回滾、`put` 與 `env-push` 步驟、腳本雜湊檢查、L2 前快照。

### Modified Capabilities

- `ops-gateway`：`read` 對 L1／L2 的拒絕訊息改為指向核准流程；`doctor` 新增 ask 規則檢查。
- `host-ops-skill`：「Plan mode only observes」改為輸出可存檔的計畫；新增執行模式與三個部署類 playbook。
- `agent-team-ops-kit`：kit 內容新增 `/ops` 與 `.claude/settings.json` 範例；hook 對 `run`／`plan show` 要求 plan id；Gin 範本與導入文件改為描述核准流程。

## Impact

- 新增：
  - `.claude/skills/ops-gateway/lib/ldops_gateway/`：`plans.py`、`approvals.py`、`executor.py`（步驟執行策略）、`commands/plan.py`、`commands/approve.py`、`commands/run.py`
  - `agent-team-ops/.claude/commands/ops.md`、`agent-team-ops/.claude/settings.json`
  - `.claude/skills/host-ops/references/` 三個 playbook
  - `tests/ops-gateway/` 對應測試
- 修改：`cli.py`、`runners.py`（支援 stdin 上傳）、`commands/read.py`、`commands/doctor.py`、`ops-gateway/SKILL.md`、`host-ops/SKILL.md`、`agent-team-ops/` 的 `gin.md`、`guard-ops.sh`、`host-ops.example.toml`、`docs/ops-agents.md`、README、`tests/agent-team-ops/guard-ops.test.sh`；`commands/unavailable.py` 只剩 `secret check` 使用。
- 既有專案相容性：kit 檔案「已存在就略過」，已裝階段 1 的專案重跑 installer 只會更新兩個 skill、新增 `ops.md`（以及目標沒有時的 `settings.json`）；既有的 `guard-ops.sh` 與 `gin.md` 不會被覆寫。舊 hook 本來就放行 `run`／`plan show`，可直接搭配新網關使用；文件說明如何手動合併新版 `gin.md`／`settings.json`。
- 對外系統：只對 `host-ops.toml` 中啟用的主機，在 user 核准後執行 L1／L2；禁止清單永遠不執行。
