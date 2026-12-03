# Proposal

## Why

使用多 Agent 流程的專案，CI/CD 設定大量卡在「切到 Hetzner 主機、GitHub、GitLab、Cloudflare、Woodpecker 複製貼上指令」：繁瑣、易因斷句出錯，已經拖慢開發（SDP-220）。V3 規劃新增兩個選用的維運 Agent：replica 操作外部服務，gin 操作正式環境主機；兩者都只能經一層會分級、遮罩、留紀錄的網關碰外部系統。依規劃的分段建議，本 change 只做**階段 1：網關與唯讀的 Gin**。先讓 Gin 只能看、用一陣子，確認遮罩與紀錄可靠，再開放變更。

## What Changes

- 新增網關 skill `ops-gateway`：`bin/ldops`，Python 3.11 以上、只用標準庫。子指令有 `status`、`doctor`、`read`、`env check`、`audit`。
  - 指令分為 L0／L1／L2／禁止四級。比對不到規則的一律算 L2，設定檔缺漏或 `enabled = false` 一律拒絕（fail closed）。本階段只執行 L0，L1 以上回報分級後拒絕。
  - 輸出先遮罩敏感值，超過 200 行只留頭尾。
  - 每次執行在 repo 外的狀態目錄寫一筆 JSONL 稽核紀錄，只存輸出的雜湊，不存原始輸出與秘密。
- 新增角色 skill `host-ops`：Gin 的計畫模式步驟，以及三個 L0 playbook：查問題、環境變數名稱比對、主機強化檢查。
- 新增第三種 kit `agent-team-ops/`（放在 repo 的 `.claude/` 之外），內容是：
  - Agent 定義範本 `gin.md`：工具只有 Read／Grep／Glob／Bash，內文帶 `littleduck-role: host-ops` 標記。
  - hook `guard-ops.sh`：Bash 只能呼叫 `ldops` 的 Agent 子指令，拒絕串接與重導向；未啟用時只放行 `ldops status`。
  - 設定檔範例 `ops/host-ops.example.toml`：`snapshot_before_l2 = false`。
  - 導入文件 `docs/ops-agents.md`。
- 「裝了不等於啟用」：沒有 `ops/host-ops.toml` 或 `enabled = false` 時，Gin 回報未啟用並停下。主機在設定檔裡逐台開關。
- installer 有三處變更：
  - 新增選項 `agent-team-ops`，可以和 fullstack／single-side 一起裝，也可以單獨裝。
  - Agent 範本的略過規則從「`.claude/agents/` 已有任何定義就整組不建立」改為**依角色判斷**：同名檔或同角色標記已存在就略過。為了不讓已改名、沒有標記的舊專案多出一套 Agent，保留相容規則：目標有「沒有角色標記」的 Agent 定義時，核心五角色範本照舊整組略過。
  - 核心五角色範本一併加上角色標記。`install.deps`、`--list`、tab 補齊、README 同步更新。
- 測試：
  - `guard-ops.sh` 的正反向 shell 測試。
  - `ldops` 的分級表驅動測試、遮罩 fixture、稽核紀錄測試（pytest，以 `uvx pytest` 執行）。
  - installer 的角色標記略過測試。
- 已和 user 確認：秘密來源採 repo 外目錄（`[secrets] source = "dir"`），L1 操作一律逐次核准、不開放逐主機自動，`snapshot_before_l2` 範例預設 `false`。前兩項到階段 2／3 才會實作，本階段只寫進範例設定與文件。
- **不在本 change**：`plan save/show`、`approve`、`run`、`put`、`env push`、`/ops` 指令（階段 2），replica 與 `service-ops`（階段 3），`/ship-issue` 的 `[OPS]` 整合與看板階段（階段 4），主機端網關 `ldops-remote`。

## Capabilities

### New Capabilities

- `ops-gateway`：維運網關 `ldops`，包含啟用判定、指令分級、唯讀執行、環境變數名稱比對、輸出遮罩、稽核紀錄與環境檢查。
- `host-ops-skill`：Gin 依循的主機操作流程，包含計畫模式與 L0 playbook。
- `agent-team-ops-kit`：選用維運 kit 的內容，包含 Agent 範本、Bash 限制 hook、設定檔範例、導入文件與啟用模型。

### Modified Capabilities

- `skill-installer`：新增 `agent-team-ops` 選項（可選名單、說明文件、tab 補齊、只在明確選擇時安裝）。
- `agent-team-kit`：「Agent templates are skipped when the target already defines agents」改為依角色標記與同名檔判斷，並保留無標記舊定義的相容規則。核心範本加上角色標記。

## Impact

- 新增：
  - `.claude/skills/ops-gateway/`（`bin/ldops`、`lib/ldops_gateway/*.py`、`SKILL.md`）
  - `.claude/skills/host-ops/`
  - `agent-team-ops/`
  - `tests/ops-gateway/`、`tests/agent-team-ops/`
- 修改：
  - `install.sh`、`install.deps`、README
  - 兩個 kit 的 Agent 範本（只加一行角色標記）與 `CLAUDE.md`／`docs/multi-agent-workflow.md` 中說明略過規則的段落
  - `tests/install.test.sh`
- 執行環境：網關需要 Python ≥ 3.11，因為用到 `tomllib`。測試需要 `uvx` 或已安裝的 pytest，ldops 本身不需要 pytest。
- `all` 會一併安裝 `ops-gateway` 與 `host-ops` 兩個 skill。它們不帶 Agent 與 hook，單獨存在不會啟用任何東西。
- 既有專案相容性：重跑 fullstack／single-side 的行為不變。重跑 `agent-team-ops` 時，已有改名的 `gin` 定義（帶標記）不會被重建。
- 對外系統：本階段只對 `host-ops.toml` 列出的主機做唯讀 SSH 與 `hcloud server describe`，不做任何變更。
