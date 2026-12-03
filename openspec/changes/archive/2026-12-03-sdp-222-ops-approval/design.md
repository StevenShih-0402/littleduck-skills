# Design

## Context

- 動機見 proposal.md。目標架構以 SDP-220 的 V3 規劃為準，本 change 是階段 2。
- 階段 1 留下的骨架（見 `2026-12-03-sdp-220-ops-agents-phase1/design.md`）：
  - `ldops_gateway` 以 Command pattern 分派子指令，`plan`／`approve`／`run`／`put`／`env push` 目前由 `UnavailableCommand` 回報「尚未提供」。
  - `TierClassifier` 已能把 argv 分成 L0／L1／L2／禁止；`RoleConfig.approval_ttl_minutes`、`HetznerConfig.snapshot_before_l2` 已在設定解析中，但沒有使用者。
  - `Runner` 一律 `stdin=DEVNULL`，還不能上傳內容。
  - `guard-ops.sh` 的白名單早已放行 `plan show`、`run`，拒絕 `approve`、`plan save`、`put`、`env push`。
  - kit 檔案「已存在就略過」：已裝階段 1 的專案不會拿到新版 `guard-ops.sh`／`gin.md`。
- 限制：
  - 網關仍只能用 Python 3.11 標準庫；測試用 `uvx pytest`。
  - 子 Agent 不能用 AskUserQuestion，所以核准一定發生在主對話（`/ops`）。
  - 主對話本身有 Write／Edit，理論上能直接寫狀態目錄；只能靠權限設定與稽核把關（見 Risks）。

## Goals / Non-Goals

**Goals:**

- 只有一條「檢查核准 → 執行」的程式路徑，`run`、`put`、`env push` 都走它。
- 核准綁定步驟內容：計畫、腳本或秘密來源以外的任何欄位被改，舊核准自動失效。
- 執行失敗或驗證失敗時自動回滾並停下，不繼續往下跑。
- 已裝階段 1 的專案不改 hook 也能用新網關。

**Non-Goals:**

- 不做 `service-ops`／`secret check`、`/ship-issue` 整合、主機端網關。
- 不做計畫的並行執行、跨主機交易；一份計畫依序執行。
- 不加密狀態目錄；權限 700／600 與 repo 外位置沿用階段 1。

## Decisions

### D1. `/ops` 的完整流程

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Main as 主對話 /ops
    participant Gin
    participant Gw as ldops
    participant Host as 正式主機

    Main->>Gw: status host-ops
    Gw-->>Main: 已啟用
    Main->>Gin: 計畫模式
    Gin->>Gw: read／env check（L0）
    Gw->>Host: 唯讀指令
    Gin-->>Main: 計畫 TOML
    Main->>Gw: plan save
    Note over Gw: 重新分級、檢查 L2 欄位<br/>禁止步驟整份拒收
    Gw-->>Main: plan id 與每步分級
    Main->>User: AskUserQuestion
    Note over Main,User: L1 整批問一次<br/>L2 每步各問一次
    User-->>Main: 核准項目
    Main->>Gw: approve
    Note over Main,Gw: Claude Code 原生權限提示
    Main->>Gin: 執行模式＋plan id
    Gin->>Gw: run plan id
    Gw->>Host: 逐步執行、verify
    alt 執行或驗證失敗
        Gw->>Host: rollback
        Gw-->>Gin: 失敗並停下
    else 全部成功
        Gw-->>Gin: 每步結果
    end
    Gin-->>Main: 執行報告
    Main-->>User: 回報
```

依據：`agent-team-ops/.claude/commands/ops.md`、`.claude/skills/ops-gateway/lib/ldops_gateway/commands/{plan,approve,run}.py`（本 change 新增）。

- `plan save` 的輸入檔由主對話寫到 scratchpad 再傳路徑；網關複製一份到狀態目錄 `plans/<plan-id>.toml`，之後只認這份。
- plan id 格式 `p-<YYYYMMDD>-<HHMMSS>-<4 碼亂數>`，只含 `[a-z0-9-]`，可直接當檔名，hook 也用這個樣式檢查。

### D2. 核准紀錄的生命週期

```mermaid
stateDiagram-v2
    %% 宣告區
    state "未核准" as Pending
    state "已核准" as Approved
    state "已使用" as Used
    state "已過期" as Expired
    state "內容不符" as Stale

    %% 連線區
    [*] --> Pending: plan save
    Pending --> Approved: approve
    Approved --> Used: run 開始執行該步
    Approved --> Expired: 超過 approval_ttl_minutes
    Approved --> Stale: 步驟或腳本雜湊改變
    Used --> [*]
    Expired --> [*]
    Stale --> [*]
```

依據：`ldops_gateway/approvals.py`（本 change 新增）。

- 「已過期」「內容不符」不另存狀態，在 `run`／`plan show` 時即時判斷；紀錄檔只寫 `approved_at`、`expires_at`、`sha256`、`used_at`。
- 核准紀錄存 `approvals/<plan-id>.json`。標記已用採「寫暫存檔 → `os.replace`」並以 `fcntl.flock` 鎖住同一份檔案，避免兩個 `run` 同時用掉同一筆核准。
- **先標已用、再執行**：執行中斷也不會留下可重用的核准；代價是中斷後要重新核准，接受。
- 步驟雜湊的 canonical 內容：步驟表格以 `json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":"))` 序列化，再加上 `script` 檔案的 sha256（有的話）與主機設定中影響執行的欄位（`ssh`、`app_dir`、`compose_file`、`env_file`）。所以改主機設定同樣會讓核准失效。
- `env-push` 的雜湊**另外納入秘密檔內容的 sha256**：核准後換了秘密值也要重新核准。雜湊本身不可逆，寫進核准檔與稽核無洩漏風險。
- 替代方案是 HMAC 簽章核准檔。金鑰只能放在同一台機器、主對話一樣讀得到，安全性沒有實質提升，所以不採用，改靠 D6 的權限設定。

### D3. 步驟執行以 Strategy 分派

| action | 執行者 | 分級 | 必要欄位 |
|------|------|------|------|
| `exec` | `ExecStep`：沿用 `TierClassifier`，`docker compose` 自動補 `-f` | 依規則，帶 `script` 時至少 L2 | `command`（或 `script` + `script_sha256`） |
| `put` | `PutStep`：`ssh … -- 'cat > tmp && mv'`，內容走 stdin | L2 | `src`、`dest` |
| `env-push` | `EnvPushStep`：同上，`umask 077`，結果只回名稱差異 | L2 | — （來源固定為 `<secrets.path>/<主機>.env`） |

- 所有步驟另有共通欄位：`id`、`target`、`tier`（Agent 宣告）、`why`、`verify`（argv，須為 L0）、`rollback`（argv、`"restore"`、由這兩種組成的動作清單，或 `"none"`）、`diff`（L2 必填）。
- 為什麼用 Strategy：`run`、`put`、`env push` 三個子指令共用同一個 `StepRunner`（核准檢查 → 快照 → 執行 → verify → rollback），差別只在「執行」這一格；新增 action 只加一個類別。
- `put`／`env-push` 的遠端指令由網關組出（檔名經 `shlex.quote`），內容經 SSH stdin 傳送，不出現在命令列，也不寫進稽核的 argv。`Runner.run` 新增選填的 `stdin_data` 參數。
- 備份：覆寫前在遠端 `cp -p <dest> <dest>.ldops-bak-<plan-id>`；`rollback = "restore"` 會把它搬回來。首次上傳（原檔不存在）時 `restore` 改為刪除新檔。
- **反向回滾**（實作時與 user 確認，2026-12-03）：某步執行或驗證失敗時，先跑該步的 rollback，再把**本次 `run` 已完成的步驟**由後往前逐一回滾，然後停下。核准被拒或快照失敗發生在步驟執行之前，只停下、不回滾已完成的步驟。以一般部署為例：s1 上傳新 compose（`rollback = ["restore", ["docker", "compose", "up", "-d"]]`）、s2 `up -d` 健康檢查失敗 → s2 的 rollback → 還原 s1 的 compose 並重新 `up -d`，回到上一版。只有一步一步分開 `run --step` 時，前面那次 run 的步驟不在回滾範圍內；playbook 因此一律整份 `run`。
- `verify` 必須分級為 L0，否則 `plan save` 拒收；`rollback` 會被分級，禁止就拒收，但不要求另外核准——核准該步時已一併看過並納入雜湊。
- `exec` 帶 `script` 時：`plan save` 與 `run` 都重算 repo 內腳本的 sha256，與 `script_sha256` 比對；`run` 時經 stdin 送 `bash -s`，不先上傳到主機。

### D4. 收件檢查順序

```mermaid
flowchart TD
    %% 宣告區
    Start(["plan save 收到計畫"])
    ParseOk{"TOML 與欄位合法？"}
    TargetOk{"target 是啟用的主機？"}
    Forbidden{"任一步禁止？"}
    PathOk{"put／script 路徑合規？"}
    ScriptHash{"腳本雜湊相符？"}
    L2Fields{"L2 都有 diff、verify、rollback？"}
    VerifyL0{"verify 都是 L0？"}
    Reject(["整份拒收"])
    Saved(["存檔並回傳 plan id"])

    %% 連線區
    Start ==> ParseOk
    ParseOk -- "否" --> Reject
    ParseOk == "是" ==> TargetOk
    TargetOk -- "否" --> Reject
    TargetOk == "是" ==> Forbidden
    Forbidden -- "是" --> Reject
    Forbidden == "否" ==> PathOk
    PathOk -- "否" --> Reject
    PathOk == "是" ==> ScriptHash
    ScriptHash -- "否" --> Reject
    ScriptHash == "是" ==> L2Fields
    L2Fields -- "否" --> Reject
    L2Fields == "是" ==> VerifyL0
    VerifyL0 -- "否" --> Reject
    VerifyL0 == "是" ==> Saved
```

依據：`ldops_gateway/plans.py`（本 change 新增）。

- 每一步的最終分級＝ max(Agent 宣告, 網關規則)。拒收訊息列出**所有**不合格的步驟，不只第一個，讓 Gin 一次改完。
- 路徑規則：`put.src` 必須在專案內（`resolve()` 後 `is_relative_to`）；`put.dest` 必須在 `app_dir` 內且不在 `deny_paths`；`[secrets] path` 展開 `~` 後必須在專案外。

### D5. 核准粒度由網關強制

- `approve <plan-id> --tier L1`：核准該計畫所有 L1 步驟。`--tier L2` 一律拒絕。
- `approve <plan-id> --step <id>`：核准一步；L0（不需核准）與禁止步驟拒絕。
- 同一步重新核准會覆寫舊紀錄（重新計時），已使用的步驟不能再核准，要重新 `plan save`。
- 沒有任何「自動核准」設定；`config.py` 遇到 `auto_approve` 類欄位不特別處理（未知欄位本來就無效），文件明寫不提供。

### D6. 原生權限提示是最後一道閘

- kit 的 `.claude/settings.json`：

  ```json
  {
    "permissions": {
      "ask": [
        "Bash(ldops approve:*)",
        "Bash(.claude/skills/ops-gateway/bin/ldops approve:*)",
        "Bash(./.claude/skills/ops-gateway/bin/ldops approve:*)",
        "Bash(\"$CLAUDE_PROJECT_DIR\"/.claude/skills/ops-gateway/bin/ldops approve:*)"
      ],
      "deny": [
        "Write(~/.local/state/littleduck-ops/**)",
        "Edit(~/.local/state/littleduck-ops/**)"
      ]
    }
  }
  ```

- `ask` 規則讓每次 `approve` 都跳出 Claude Code 自己的提示，模型無法以 AskUserQuestion 的答案代替；`bypassPermissions` 會略過 ask，所以文件明令不用、`doctor` 會警告。
- 目標已有 `.claude/settings.json` 時 installer 略過，`docs/ops-agents.md` 列出要合併的片段，`doctor` 檢查 ask 規則是否存在。
- `doctor` 判斷 ask 規則的方式：讀兩份專案設定的 `permissions.ask`，任一字串同時含 `ldops` 與 `approve` 即視為有。

### D7. hook 只做最小調整

- 放行／拒絕的子指令集合不變。新增：`plan show`、`run` 的下一個字必須符合 plan id 樣式 `p-[0-9a-z-]+`；`run` 之後只接受 `--step <id>`。
- 已裝階段 1 的專案沿用舊 hook 也安全：舊 hook 放行 `run`／`plan show` 但不檢查 plan id，網關本身會拒絕格式不符的 id。文件建議手動換新 hook，但不強制。

### D8. Gin 的兩種模式

- `host-ops` skill（每次安裝都覆寫）承載模式差異；`gin.md`（不覆寫）只在新版範本改寫「本版本只讀」的段落，並在「開工先讀」列出模式參數。舊 `gin.md` 搭配新 skill 仍能運作：skill 內容優先於 Agent 內文中的過時描述，文件提醒 user 合併。
- 計畫模式輸出完整計畫 TOML（D3 欄位），不再附 `manual` 單行指令；被網關判為禁止的動作仍以 `manual` 列給 user。
- 三個新 playbook 放 `host-ops/references/`：`deploy-routine.md`、`deploy-first.md`、`config-update.md`。

### D9. 稽核欄位擴充

- `AuditEntry` 新增選填的 `plan_id`、`step_id`、`approval_sha256`；`subcommand` 新增 `plan save`、`approve`、`run`、`snapshot`、`verify`、`rollback`。
- `env-push` 的 argv 只記遠端組出的指令（不含內容），`reason` 只寫名稱差異計數。

## Risks / Trade-offs

- [主對話直接寫狀態目錄偽造核准] → settings 範例以 `deny` 擋 Write／Edit 狀態目錄；每筆核准都寫稽核，`plan show` 會顯示核准時間；主對話仍可經 Bash 寫檔，這屬於「主對話被信任」的邊界，文件明寫。Gin 沒有 Write／Edit，Bash 也被 hook 限制，無法偽造。
- [使用者在 ask 提示上習慣性按允許] → AskUserQuestion 先問內容、原生提示再確認一次，兩次互相印證；提示顯示的 argv 含 plan id 與 step id。
- [verify 太弱，壞版本被判成功] → playbook 要求 verify 用設定檔的 `health` 指令；首次佈署 playbook 規定必須有 verify。網關只能檢查「有」，不能檢查「夠」。
- [回滾本身失敗] → 回報中標明「回滾失敗」與狀態，停下、不再嘗試；快照（若開啟）是最後手段，由 user 手動還原。
- [`.ldops-bak-*` 備份檔累積在主機] → 每份計畫最多一份/檔案；`deploy-routine` playbook 列出清理方式（L2，需核准）。不自動刪除。
- [秘密檔在本機以明文存放] → 位置在 repo 外、權限由 user 管理；`doctor` 檢查目錄在 repo 外，並在權限寬於 600 時警告。
- [舊 `gin.md` 仍寫「本版本只讀」] → skill 覆寫後流程正確；文件列出合併步驟。

## Migration Plan

- 已裝階段 1 的專案：重跑 `install.sh agent-team-ops` → 兩個 skill 更新、新增 `ops.md`、`settings.json`（目標沒有時）。依文件手動合併 `gin.md`、`guard-ops.sh`、`settings.json`，建立秘密目錄，跑 `ldops doctor`。
- 回滾：改回 `enabled = false` 即全面停用；狀態目錄中的計畫與核准可留著，過期後自然無效。

## 執行驗證觀察點

| 觀察點 | 指令 | 預期 |
|------|------|------|
| 網關測試 | `uvx pytest tests/ops-gateway` | 全數通過，含 proposal 列出的六類負向測試 |
| hook 測試 | `bash tests/agent-team-ops/guard-ops.test.sh` | 全數通過 |
| installer 測試 | `bash tests/install.test.sh` | 全數通過，新 kit 檔案出現在安裝結果 |
| 端到端（假主機） | pytest 以 PATH 上的假 `ssh` 跑完首次佈署計畫：`plan save` → `approve` → `run`，以及 verify 失敗觸發 rollback | 步驟順序、備份與回滾指令符合預期，稽核無秘密值 |

實機驗收（`/ops` 首次佈署測試服務、健康檢查失敗回到上一版）延到四個階段完成後，在 littledick_website 一次做。

## 變異測試目標

`approvals.py`（雜湊、有效期、一次性）與 `plans.py` 的收件檢查。這兩者錯了會讓未核准或被偷換的步驟被執行。

## Open Questions

- `.ldops-bak-*` 是否要有保留上限（例：每檔只留最近 3 份）？不影響 spec 與流程，可在實機測試後再決定。
