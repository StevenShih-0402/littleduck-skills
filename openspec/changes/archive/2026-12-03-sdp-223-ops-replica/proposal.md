# Proposal

## Why

階段 1、2（SDP-220、SDP-222，已歸檔）讓 Gin 能經網關 `ldops` 觀察主機，並在 user 核准後變更主機。但 GitHub、GitLab、Cloudflare、Woodpecker 的設定（CI secret、DNS 記錄、pipeline）仍要 user 自己切換網頁或終端機、複製貼上指令，容易斷句、漏字，也會讓秘密值經過剪貼簿與對話。本 change 是 V3 規劃的**階段 3**（SDP-223）：新增操作外部服務的 Replica（角色 `service-ops`）。Replica 的指令以 argv 陣列寫在計畫檔，沿用階段 2 的 `plan save`／`approve`／`run`，由網關原樣執行。秘密值由網關經 stdin 注入，不經過 Agent。

## What Changes

- **網關支援第二個角色 `service-ops`**（設定檔 `ops/service-ops.toml`）：
  - 四個服務 `github`、`gitlab`、`cloudflare`、`woodpecker` 各自以 `[services.<名稱>] enabled` 開關。每個服務寫明操作範圍（GitHub／GitLab／Woodpecker 的 repo、Cloudflare 的 zone）與憑證的環境變數名稱。未啟用或未列出的服務一律拒絕。
  - 服務指令在本機執行（不經 SSH），由網關依設定補上範圍參數（例：`gh … --repo <repo>`）。Agent 不能自己指定其他 repo 或 zone，帶了範圍參數就拒絕。這和階段 1 由網關補 `docker compose -f` 的做法相同。
  - `ldops read <服務> -- <argv…>` 可對已啟用的服務執行 L0 指令。
- **四個服務的分級規則**：
  - 例：`gh secret list`、`gh run list` 為 L0；`gh workflow run` 為 L1；設定 secret、新增或刪除 DNS 記錄為 L2。
  - 刪除 repo、刪除 zone 等不可回復的操作為禁止。
  - 比對不到規則的一律 L2，`[policy] extra_l2` 只能調嚴。
- **Cloudflare 用網關內建的簡易 API client**（user 確認）：對外是 argv 形式（`cf dns list|create|delete …`），以 Python 標準庫呼叫 Cloudflare API。token 從設定的環境變數讀取。不需要另外安裝 CLI。
- **秘密值經 stdin 注入**：
  - 秘密值放在 repo 外秘密目錄的 `services.env`（user 確認：四個服務共用一份）。計畫步驟以 `stdin_secret = "<名稱>"` 引用，網關執行時才讀取該值，經 stdin 交給 CLI（例：`gh secret set NAME`）。
  - 秘密值不出現在 argv、指令輸出、計畫檔、`plan show`、稽核紀錄與 Agent 的 context。
  - 計畫裡出現疑似秘密的字面值（例：`--body`、`--value` 帶值）一律拒收。
- **`ldops secret check`**：取代階段 1 的「尚未提供」。
  - 列出 `services.env` 裡有哪些秘密名稱，以及各已啟用服務上已存在的 secret 名稱與差異。
  - 只比對名稱，不顯示值。
- **計畫綁定角色**：
  - 計畫檔新增頂層 `role`，未寫時為 `host-ops`，既有計畫照常可用。
  - 一份計畫只能有一個角色的目標；`plan save`／`approve`／`run` 依計畫的角色載入設定。
- **新增 Replica**：
  - kit 新增 `.claude/agents/replica.md`（角色標記 `<!-- littleduck-role: service-ops -->`，hook 為 `guard-ops.sh service-ops`）與 `ops/service-ops.example.toml`。
  - 新增 `.claude/skills/service-ops/`：計畫模式與執行模式的流程，以及 `references/github.md`、`gitlab.md`、`cloudflare.md`、`woodpecker.md`。references 依實際安裝版本的 `--help` 記錄參數與分級。
- **`/ops` 依目標分派**（user 確認）：
  - `/ops <目標> <請求>`：目標是主機就派 Gin，是服務就派 Replica。
  - 計畫、核准、執行的流程共用。
- `install.deps` 的 `agent-team-ops` 列加上 `skill:service-ops`；`doctor` 檢查已啟用服務需要的 CLI 與環境變數。
- 文件：`docs/ops-agents.md`、README、`ops-gateway` SKILL.md 移除「Replica 之後提供」的說法，補上 Replica 的啟用方式與 `services.env` 的放法。
- 測試：
  - 秘密值不出現在 argv、輸出、計畫、稽核紀錄。
  - 未啟用的服務一律拒絕。
  - Agent 自帶範圍參數時拒絕。
  - 計畫角色與目標不符時拒收。
  - hook 放行 `service-ops` 的對應子指令。

**已確認的決定**：

- 秘密來源只支援 `dir`，1Password／Bitwarden 之後再說（SDP-223 原文）。
- Cloudflare 用內建 client。
- 秘密檔共用 `services.env`。
- `/ops` 依目標分派（以上三項 user 於 2026-12-03 確認）。

**不在本 change**：

- `/ship-issue` 的 `[OPS]` 整合與看板階段（階段 4）。
- 1Password／Bitwarden 秘密來源。
- 實機測試：四個階段完成後在 littledick_website 一次做。驗收項目「同一個 secret 一次加到 GitHub Actions 與 Woodpecker」「Cloudflare 加一筆測試 DNS 記錄再刪除」屆時執行；本 change 以假 CLI 與假 API 的自動化測試涵蓋相同流程。

## Capabilities

### New Capabilities

- `service-ops-skill`：`service-ops` skill（Replica 的流程步驟）。
  - 開工的啟用檢查。
  - 計畫模式只觀察並產出計畫，執行模式只執行已核准的計畫。
  - 四個服務的 references。
  - 秘密只以名稱引用。

### Modified Capabilities

- `ops-gateway`：
  - 角色與目標涵蓋 `service-ops` 的服務。
  - 新增四個服務的分級規則與範圍限制，以及 Cloudflare 內建 client。
  - `read` 支援服務目標，新增 `secret check`。
  - `doctor` 檢查服務需要的 CLI 與環境變數。
- `ops-approval`：
  - 計畫綁定角色。
  - 新增 `stdin_secret` 步驟欄位與秘密值不外洩的要求。
  - 服務步驟的雜湊涵蓋服務設定。
- `agent-team-ops-kit`：
  - kit 內容新增 `replica.md` 與 `service-ops.example.toml`。
  - `/ops` 依目標分派。
  - 導入文件涵蓋 Replica。
  - hook 的 `service-ops` 角色補上正反向規格。
- `skill-installer`：選 `agent-team-ops` 時一併安裝 `service-ops` skill。

## Impact

- 新增：
  - `.claude/skills/ops-gateway/lib/ldops_gateway/`：`services.py`（四個服務的分級規則與範圍參數）、`cloudflare.py`（內建 client）、`secret_store.py`（讀 `services.env`）、`commands/secret_check.py`
  - `.claude/skills/service-ops/`（SKILL.md 與四份 references）
  - `agent-team-ops/.claude/agents/replica.md`、`agent-team-ops/ops/service-ops.example.toml`
  - `tests/ops-gateway/` 對應測試
- 修改：
  - 網關：`config.py`（服務欄位）、`plans.py`（角色、服務目標、`stdin_secret`）、`executor.py`（服務步驟策略）、`runners.py`（環境變數注入）、`commands/` 的 `read`、`plan`、`approve`、`run`、`doctor`、`status`；`cli.py` 不再使用 `unavailable.py`。
  - 文件與 kit：`ops-gateway/SKILL.md`、`agent-team-ops/.claude/commands/ops.md`、`docs/ops-agents.md`、README、`install.deps`、`tests/agent-team-ops/guard-ops.test.sh`、`tests/install.test.sh`
  - `guard-ops.sh` 的放行規則不必改：白名單早已包含 `secret check`，`service-ops` 角色也已支援。
- 既有專案相容性：
  - 沒寫 `role` 的計畫視為 `host-ops`，Gin 的流程不變。
  - kit 檔案「已存在就略過」，重跑 installer 只會新增 `replica.md`、`service-ops.example.toml` 與 `service-ops` skill。
  - 既有的 `ops.md` 不會被覆寫，文件說明如何手動合併新版。
- 對外系統：只對 `service-ops.toml` 中啟用的服務、設定的 repo 或 zone，在 user 核准後執行 L1／L2。新增的相依程式是 user 自行安裝的 `gh`、`glab`、`woodpecker-cli`；Cloudflare 不需要額外 CLI。
