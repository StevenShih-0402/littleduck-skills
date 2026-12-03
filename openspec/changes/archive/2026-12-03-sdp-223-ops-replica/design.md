# Design

## Context

- 動機見 proposal.md。目標架構以 SDP-220 的 V3 規劃為準，本 change 是階段 3。
- 階段 1、2 留下的骨架：
  - `config.py` 已認得 `service-ops` 角色與 `[services.<名稱>] enabled`，但服務只有開關，沒有範圍與憑證欄位。
  - `TierClassifier` 只認主機指令，建構時需要 `HostConfig`。
  - `PlanValidator`、`StepRunner`、`commands/{plan,approve,run,read}.py` 都寫死 `ROLE = "host-ops"`，步驟的 `target` 一律當主機解析；`digest()` 綁的是主機設定。
  - `Runner.run()` 已支援 `stdin_data` 與 `extra_env`，`LocalRunner` 在本機直接執行 argv、不經 shell。
  - `guard-ops.sh` 已支援 `service-ops` 角色，白名單也已包含 `secret check`；`cli.py` 目前把 `secret check` 交給 `UnavailableCommand`。
  - kit 檔案「已存在就略過」：已裝階段 2 的專案不會拿到新版 `ops.md`。
- 本機實際版本（寫 references 的依據）：`gh` 2.45.0、`woodpecker-cli` 3.20.1；`glab` 未安裝。
  - `gh secret set <名稱>` 未給 `--body` 時從 stdin 讀值。
  - `woodpecker-cli repo secret add` 只有 `--value`，沒有 stdin 選項。
- 限制：網關只能用 Python 3.11 標準庫（Cloudflare client 用 `urllib`）；測試用 `uvx pytest`，不得連真實服務。

## Goals / Non-Goals

**Goals:**

- 主機與服務共用同一條「計畫 → 核准 → 執行」路徑。不為服務另寫一套核准或執行器，只把「目標」抽象化。
- 秘密值只在網關的執行當下存在於記憶體：從 `services.env` 讀出，經 stdin 交給子程序。之後不寫進任何檔案或輸出。
- Agent 碰不到範圍參數：repo、zone 一律由設定決定。
- 既有 host-ops 計畫、hook、Gin 的流程不需要改。

**Non-Goals:**

- 不做 1Password／Bitwarden 來源，不做組織層級（org）的 secret。
- 不做跨角色的計畫：一份計畫只屬於一個角色。
- 不代管 CLI 登入；`gh auth login`、`glab auth login`、Woodpecker 的 server／token 由 user 自行設定。
- 不在本機以外執行服務指令（不經 SSH）。

## Decisions

### D1. 目標抽象：`Target` 取代直接使用 `HostConfig`

```mermaid
classDiagram
    class Target {
        <<interface>>
        +name
        +classify(argv)
        +runner()
        +prepare(argv)
        +digest_fields()
    }
    class HostTarget
    class ServiceTarget {
        <<abstract>>
        +scope_args()
    }
    class GithubService
    class GitlabService
    class WoodpeckerService
    class CloudflareService
    Target <|.. HostTarget
    Target <|.. ServiceTarget
    ServiceTarget <|-- GithubService
    ServiceTarget <|-- GitlabService
    ServiceTarget <|-- WoodpeckerService
    ServiceTarget <|-- CloudflareService
```

- `RoleConfig.get_target(name)` 依角色回傳 `HostTarget` 或 `ServiceTarget`。
- `PlanValidator`、`StepRunner`、`read` 只依賴 `Target` 介面，新增服務不必改這三者（開放封閉）。
- 每個服務一個類別（Strategy），各自負責：
  - 分級規則。
  - 「這個指令屬於我嗎」的判斷：`gh` 屬 github、`glab` 屬 gitlab、`woodpecker-cli` 屬 woodpecker、`cf` 屬 cloudflare。
  - 範圍參數：github、gitlab 補 `--repo`，woodpecker 補 `--repository`，cloudflare 用設定的 zone。
  - 執行方式：前三者用 `LocalRunner`，cloudflare 用內建 client。
- `HostTarget` 包住既有的 `TierClassifier` 與 `SshRunner`，主機的行為完全不變。
- 替代方案是在 `plans.py`、`executor.py` 裡加 `if role == "service-ops"` 分支。這樣每加一個服務都要改這些檔案，分支會散落在各處，所以不採用。

依據：`.claude/skills/ops-gateway/lib/ldops_gateway/{config,plans,executor}.py`

### D2. 計畫綁定角色

```mermaid
flowchart TD
    %% 宣告區
    Load(["載入計畫原文"])
    HasRole{"有頂層 role？"}
    DefaultHost("視為 host-ops")
    UseRole("用 role 的值")
    RoleEnabled{"角色已啟用？"}
    RefuseRole(["拒絕：角色未啟用"])
    EachStep("逐步解析 target")
    TargetOk{"是該角色已啟用的目標？"}
    RefuseStep(["整份拒收"])
    Classify(["重新分級與收件檢查"])

    %% 連線區
    Load ==> HasRole
    HasRole -- "否" --> DefaultHost
    HasRole == "是" ==> UseRole
    DefaultHost --> RoleEnabled
    UseRole ==> RoleEnabled
    RoleEnabled -- "否" --> RefuseRole
    RoleEnabled == "是" ==> EachStep
    EachStep ==> TargetOk
    TargetOk -- "否" --> RefuseStep
    TargetOk == "是" ==> Classify
```

- `role` 是計畫原文的一部分，存檔、核准雜湊、`run` 都以原文為準。執行前重讀計畫時，用的是計畫自己的角色設定。
- 計畫仍存在同一個狀態目錄（`plans/`）。plan id 不變，`plan show`／`approve`／`run` 不必多帶 `--role` 參數，hook 也不用改。
- 替代方案是在 plan id 裡加角色前綴。但 hook 的 plan id 正規式與既有 id 都要改，所以不採用。
- 無法防的情境：Gin 執行 service-ops 的計畫。核准仍由 user 逐步給，風險與 Replica 執行相同，可接受。

依據：`plans.py`、`commands/{plan,approve,run}.py`

### D3. 秘密值經 stdin 注入

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Main as 主對話 /ops
    participant Replica
    participant Gw as ldops
    participant Store as services.env
    participant Cli as gh／woodpecker-cli

    User->>Store: 自行寫入 DEPLOY_KEY
    Replica->>Gw: secret check
    Gw->>Store: 只讀名稱
    Gw-->>Replica: 缺少的名稱
    Replica-->>Main: 計畫（stdin_secret）
    Main->>Gw: plan save
    Note over Gw: 名稱存在才收件<br/>argv 帶值一律拒收
    Main->>User: 逐步核准 L2
    Main->>Gw: approve
    Note over Gw: 雜湊含秘密值的摘要
    Replica->>Gw: run plan id
    Gw->>Store: 讀值（只在記憶體）
    Gw->>Cli: argv＋stdin
    Cli-->>Gw: 結果
    Gw-->>Replica: 遮罩後輸出
```

- 讀取：`secret_store.py` 解析 `services.env`（`NAME=value`，支援引號與 `#` 註解），回傳 `dict[str, str]`。只有執行策略與 `digest()` 會取值；`secret check`、`plan show` 只取名稱。
- 注入：
  - `gh secret set NAME` 與 `glab variable set NAME` 都在沒給值時讀 stdin，網關直接把值當 `stdin_data`。
  - `woodpecker-cli` 3.20.1 的 `--value` 沒有 stdin 選項。計畫寫 `--value @/dev/stdin`（`@` 前綴是讀檔語法）；已用真實 CLI 對本機假 server 實測，值確實來自 stdin。Woodpecker 會把 secret 名稱存成小寫，`secret check` 對它不分大小寫比對。
- 防漏：
  - 收件檢查拒絕秘密值選項帶字面值（spec：Plans must not carry literal secret values）。
  - 執行輸出除了一般遮罩，還會把本次注入的值逐字換成 `‹masked›`，防止 CLI 回顯。
  - 稽核的 `out_sha256` 是對「替換後」的輸出計算，原值連雜湊也不留。
- 核准雜湊：`digest()` 的 `files` 段落加入 `secret:<名稱>` → `sha256(值)`，只存在合併後的雜湊裡，核准紀錄不單獨保存。值被改後舊核准自動失效，與 `env-push` 綁秘密檔雜湊的做法一致。
- 替代方案：
  - 用環境變數傳值（`GH_TOKEN` 式）。子程序的環境在 `/proc/<pid>/environ` 對同帳號可見，而且 `gh secret set` 不吃環境變數。
  - 讓 Agent 自己讀秘密檔。違反「秘密不進 Agent context」。
  - 以上皆不採用。

依據：`runners.py`（`stdin_data`）、`executor.py`（`EnvPushStep` 的做法）

### D4. Cloudflare 內建 client

- 對外是 argv：`cf dns list`、`cf dns create --type --name --content [--ttl] [--proxied]`、`cf dns delete <record-id>`。它和其他服務一樣經過分級、計畫、核准，只是 `runner()` 換成 `CloudflareRunner`。
- `CloudflareRunner` 實作 `Runner` 介面，回傳同樣的 `RunResult`，所以 `StepRunner`、遮罩、稽核都不用知道它不是子程序。
- 實作細節：
  - 以 `urllib.request` 呼叫 `https://api.cloudflare.com/client/v4/zones/<zone_id>/dns_records`。zone id 由設定的 zone 名稱先查一次，同一次執行內快取。
  - `Authorization: Bearer` 只放在 request header，不進 argv、輸出、稽核。
  - 輸出為對齊的文字表格，不輸出原始 JSON，避免帶出不需要的欄位。
  - API base URL 可由環境變數 `LDOPS_CLOUDFLARE_API` 覆寫，只給測試指向本機假伺服器用。
- 分級：`list` 為 L0；`create`、`delete` 為 L2。`delete` 的 rollback 寫「以原內容 `create`」（由 Agent 依 `list` 結果寫進計畫）。不支援刪 zone、改 zone 設定，比對不到的一律 L2；`cf zone delete` 列為禁止。
- 替代方案是 flarectl。目前維護狀態不明，而且 user 要另外安裝，所以不採用（user 已確認）。

依據：`runners.py`

### D5. 分級規則與範圍參數

| 服務 | L0 | L1 | L2 | 禁止 |
|------|----|----|----|------|
| github | `secret list`、`variable list`、`run list`、`run view`、`workflow list`、`workflow view` | `workflow run`、`run rerun`、`run cancel` | `secret set`／`delete`、`variable set`／`delete` | `repo delete`、`repo archive` |
| gitlab | `variable list`、`ci list`、`ci get` | `ci run`、`ci retry` | `variable set`／`update`／`delete` | `repo delete`、`repo archive` |
| woodpecker | `repo secret ls`／`show`、`repo show`、`pipeline ls`／`last`／`show`／`ps` | `pipeline start`、`pipeline stop` | `repo secret add`／`update`／`rm` | `repo rm`、`pipeline purge` |
| cloudflare | `dns list` | — | `dns create`、`dns delete` | `zone delete` |

- 其餘一律 L2；`gh api`、`glab api` 也是 L2（無法判斷 method 安全）。
- 範圍參數：
  - 指令中已出現 `--repo`、`-R`、`--repository`、`--org`、`-o`、`--zone`，或 woodpecker 的位置參數 repo，就拒絕。
  - 網關再補上設定的值。
- 表格已以 `gh` 2.45.0、`woodpecker-cli` 3.20.1 的 `--help` 校正（`gh` 沒有 `variable get`；woodpecker 3.x 的 pipeline 指令以位置參數指定 repo，網關把 repo 補成第一個位置參數）。`glab` 未安裝，依官方文件。
- `gh api` 不吃 `--repo`，網關改設 `GH_REPO`；`glab api` 與 woodpecker 比對不到規則的指令不補範圍，一律 L2，由 user 逐步核准。

依據：`tiers.py`（`_unmatched` 的預設 L2）

### D6. `/ops` 依目標分派

- `ops.md` 的步驟 0 改為先跑 `ldops status host-ops` 與 `ldops status service-ops`，依 `$ARGUMENTS` 的第一個字落在哪個角色的可用清單決定派誰。兩邊都沒有就用 AskUserQuestion 問。
- 派工對象以 `.claude/agents/` 中的角色標記（`host-ops` 或 `service-ops`）為準，不寫死 Agent 名稱。
- 步驟 1～6 的核准流程不變。只是把「Gin」改為「該角色的 Agent」，並補上服務計畫的 L2 題目內容（stdin_secret 只顯示名稱）。

依據：`agent-team-ops/.claude/commands/ops.md`

## Risks / Trade-offs

- [CLI 版本差異：子指令或旗標改名，分級比對失準] → 比對不到一律 L2，最差情況是多一次逐步核准，不會被誤放行。references 記錄撰寫時的版本，`doctor` 印出各 CLI 版本。
- [CLI 回顯秘密值] → 執行輸出逐字替換本次注入的值，再套一般遮罩；稽核只存替換後輸出的雜湊。
- [`woodpecker-cli` 之後的版本拿掉 `@` 讀檔語法] → references 記錄實測版本；屆時改由網關寫 600 權限暫存檔、傳 `@<暫存檔>`，執行後刪除，對 spec 的外部行為相同。
- [秘密值摘要進入核准雜湊，低熵秘密可被暴力比對] → 只存合併後的單一雜湊（含計畫 id、步驟內容），無法單獨對秘密比對；狀態目錄權限 700。
- [`gh`／`glab` 使用 user 已登入的帳號，權限可能大於設定的 repo] → 網關強制補範圍參數、拒絕自帶範圍。文件建議使用 fine-grained token，只授權該 repo 的 secrets／actions。
- [Cloudflare API 有速率限制或暫時失敗] → client 失敗時回傳非零結束碼與遮罩後的錯誤訊息，由 `run` 照常回滾並停下，不自動重試。

## Migration Plan

- 已裝階段 2 的專案重跑 installer：
  - 新增 `replica.md`、`service-ops.example.toml`、`service-ops` skill；`ops-gateway` skill 被更新。
  - `gin.md`、`guard-ops.sh`、`settings.json`、`ops.md` 不覆寫。
- 舊 `ops.md` 仍可用於主機。要用 Replica 時依 `docs/ops-agents.md` 手動合併新版 `ops.md` 的步驟 0；也可以不合併，直接指名 Replica 由主對話派工。
- 回滾：刪除 `ops/service-ops.toml` 或設 `enabled = false`，service-ops 全部失效（fail closed）；主機流程不受影響。

## Open Questions

- `glab` 本機未安裝。`references/gitlab.md` 的旗標以官方文件為準，實作時若能安裝就以 `--help` 校正；不能安裝則在 reference 註明「未經實機確認」。不影響 spec 與分級原則（比對不到即 L2）。
