# Design

## Context

動機見 proposal.md。現況（`.claude/skills/ops-gateway/lib/ldops_gateway/`）：

- `tiers.with_compose_file` 只在 argv 以 `docker compose` 開頭時補 `-f`；`HostTarget.prepare` 和 `commands/read.py` 各自呼叫它。`read` 的主機路徑**沒有**經過 `HostTarget`，自己組 `SshRunner`。
- `SshRunner.build` 組出遠端字串 `cd <app_dir> && <逐一 shlex.quote 的 argv>`，交給遠端 shell 執行。
- `HostTarget.digest_fields` 納入 `ssh`／`app_dir`／`compose_file`／`env_file`，核准雜湊由 `PlanValidator.digest` 組成。
- `Masker` 由 `GatewayContext` 以預設規則建立，載入設定**之前**就已存在；稽核紀錄 `AuditLog` 也用同一個 masker。
- `commands/plan.py` 的 `_rollback_text` 對 list 直接 `" ".join`，動作清單（`["restore", [...]]`）因而丟 `TypeError`。
- `config.py` 不能 import `tiers.py`（`tiers` 已 import `config`），而 `resolve_host_path`／`is_inside`／`is_denied` 定義在 `tiers.py`。

littleduck_website 每個部署目錄都有 CD 上傳的 `image.txt`（內容為映像全名），`remote-deploy.sh` 以它 export `LITTLEDUCK_<SERVICE>_IMAGE`。

## Goals / Non-Goals

**Goals:**

- compose 指令的變數值留在主機端：網關只送「從哪個檔案讀」，不經手值。
- 所有主機上的 compose 執行路徑（`read`、exec、verify、rollback）共用同一個組指令的地方，不再各自補 `-f`。
- 新欄位全部選填，未設定時行為與現行逐位元相同（含核准雜湊：未設 `compose_env` 時雜湊內容不變，既有核准不失效）。

**Non-Goals:**

- 計畫步驟自帶變數值、辨認 `env NAME=…` 前綴（proposal 已排除）。
- `docker ps` 的容器過濾、`script` 步驟帶入 `compose_env`（腳本自行處理）。

## Decisions

### 1. 遠端以 `NAME=$(cat -- file) && export NAME &&` 前綴帶入變數

```mermaid
sequenceDiagram
    participant Agent
    participant Gateway as ldops
    participant Host as 主機 shell
    participant Compose as docker compose

    Agent->>Gateway: read api-staging -- docker compose logs --tail 50 api
    Gateway->>Gateway: 分級 L0（compose 規則不變）
    Gateway->>Gateway: 補 -f compose_file、組變數前綴
    Gateway->>Host: cd app_dir && NAME=$(cat -- image.txt) && export NAME && docker compose -f … logs …
    alt image.txt 不存在
        Host-->>Gateway: cat 失敗，結束碼非 0，compose 未啟動
    else 讀到值
        Host->>Compose: 以 NAME 插值 compose 檔
        Compose-->>Host: 輸出
        Host-->>Gateway: 輸出與結束碼
    end
    Gateway->>Gateway: 遮罩輸出、寫稽核（只記名稱與檔名）
    Gateway-->>Agent: 遮罩後輸出
```

- `SshRunner` 新增選填參數 `env_files: dict[str, str]`（名稱 → 已驗證的 app_dir 內相對／絕對路徑）。`build` 在 `cd … &&` 之後、argv 之前，為每個變數插入 `NAME=$(cat -- <quoted path>) && export NAME &&`。名稱已由設定驗證為 `[A-Z_][A-Z0-9_]*`，路徑經 `shlex.quote`，不會被當成指令。
- 用 `&&` 串起來：檔案不存在時 `cat` 失敗、整串中止，compose 不會以空值啟動（符合「檔案缺少就不啟動」的規格）。
- **替代方案**：`docker compose --env-file <file>`——`image.txt` 只有值、不是 `KEY=VALUE` 格式，而且 `--env-file` 會取代預設 `.env`，要同時帶兩個；在本機讀檔再把值放進 argv——值會出現在本機 argv 與稽核，也違背「值不經網關」。

### 2. 主機上的 compose 組裝集中在 `HostTarget`

- `HostTarget.prepare(argv)`：compose 指令補 `-f`（沿用 `with_compose_file`）；`HostTarget.run` 對 compose 指令把 `host.compose_env` 交給 `SshRunner(env_files=…)`，非 compose 指令不帶。
- `commands/read.py` 的主機路徑改呼叫 `HostTarget.run`（`hcloud` 仍走本機），移除自己的 `with_compose_file`。exec／verify／rollback 本來就經 `target.run`，自動受惠。
- `run` 回傳給稽核的 executed argv，在 compose 指令前加上顯示用的 `NAME=<image.txt>` token（檔名以角括號包住），讓稽核看得出帶了哪個變數、來自哪個檔，但沒有值。
- 新增 `HostTarget.compose_env_note(argv) -> str`，供 `plan show` 顯示 `LITTLEDUCK_API_IMAGE ← image.txt`。

### 3. 路徑工具搬到 `hostpaths.py`，供設定驗證使用

`resolve_host_path`／`is_inside`／`is_denied` 從 `tiers.py` 搬到新模組 `hostpaths.py`（只依賴 `posixpath`），`tiers.py`、`plans.py` 改從這裡 import。`config._parse_host` 用它驗證 `compose_env` 的檔案：不能以 `~` 開頭、須在 `app_dir` 內且不等於 `app_dir`、不在 `deny_paths`。名稱另以 masking 的同一組敏感字樣（`SECRET`／`TOKEN`／`PASS`／`KEY`／`DSN`／`DATABASE_URL`／`CREDENTIAL`）檢查，避免把秘密當成 compose 變數帶入。

- **替代方案**：在 `config.py` 複製一份路徑正規化——兩份規則日後容易分歧。

### 4. `containers` 白名單與 `docker logs`／`inspect` 分級

```mermaid
flowchart TD
    %% 宣告區
    Start(["docker logs／inspect"])
    IsLogs{"logs？"}
    HasList{"設了 containers？"}
    LogsShape{"--tail N、無 -f、單一容器？"}
    InList{"容器都在白名單？"}
    InspectFormat{"--format 安全？"}
    InspectList{"設了 containers？"}
    InspectNames{"指定的名稱都在白名單？"}
    LogsL0(["L0"])
    InspectL0(["L0"])
    L2(["L2"])

    %% 連線區
    Start ==> IsLogs
    IsLogs == "是" ==> HasList
    HasList == "是" ==> LogsShape
    HasList -- "否" --> L2
    LogsShape == "是" ==> InList
    LogsShape -- "否" --> L2
    InList == "是" ==> LogsL0
    InList -- "否" --> L2
    IsLogs -- "否，inspect" --> InspectFormat
    InspectFormat -- "否" --> L2
    InspectFormat -- "是" --> InspectList
    InspectList -- "否" --> InspectL0
    InspectList -- "是" --> InspectNames
    InspectNames -- "是" --> InspectL0
    InspectNames -- "否" --> L2
```

- `docker logs` 允許的選項：`--tail`／`-n N`（必填、數字）、`-t`／`--timestamps`、`--since X`、`--until X`；其餘選項或 `-f`／`--follow` 一律不是 L0。必須恰好一個位置參數。
- `docker inspect` 的位置參數排除 `--format`／`-f`、`--type` 的值後逐一比對白名單；`--format` 安全規則維持不變並先判斷。
- 容器名稱設定驗證：`^[A-Za-z0-9][A-Za-z0-9_.-]*$`，字串陣列。
- 圖中 L2 終點共用一個節點，簡化閱讀。

依據：`.claude/skills/ops-gateway/lib/ldops_gateway/tiers.py`

### 5. 遮罩：`Masker.with_extra_names` 與 IP 規則

- `GatewayContext.load_enabled` 載入設定後，以 `Masker.with_extra_names(config.extra_mask_names)` 取代 `ctx.masker`，之後的輸出與稽核都用新的 masker。`extra_mask_names` 規則與 `sensitive-variable` 同樣支援 `NAME=v`、`NAME: v`、`"NAME": "v"`，名稱以 `re.escape` 精確比對（不分大小寫），排在 `sensitive-variable` 之後。
- 設定驗證：`[policy] extra_mask_names` 為字串陣列、每項符合 `[A-Za-z_][A-Za-z0-9_]*`，兩個角色都讀。
- IP 規則排在最後，標為「只用於指令輸出」：`Masker.mask_output` 套用全部規則（`read`、`run`、`env check`、`secret check` 的指令輸出），`mask`（plan show 等網關自組文字）與 `mask_value`（稽核 argv）不套用 IP 規則。原因：DNS 計畫（`cf dns create --content <IP>`）核准前要看得到完整 IP，稽核也要記得到（實作時發現，經 user 決定）。
  - IPv4：四段 0–255，前後不接數字或 `.數字`（避免吃掉 `1.2.3.4.5` 這類版本字串）；保留前三段、最後一段換成 `‹masked›`。
  - IPv6：只比對「完整 8 組」或「含 `::`」兩種形式，避免誤判時間 `12:34:56` 與 MAC；保留 `::` 之前、最多前三組，其餘換成 `‹masked›`。
- **替代方案**：IP 整個遮掉——查問題時看不出是否同一網段，user 已選「遮最後一段」。

### 6. 核准雜湊與 `plan show`

- `HostTarget.digest_fields` 只在 `compose_env` 非空時加入 `"compose_env": {名稱: 檔案}`（排序後），未設定的主機雜湊與現行相同。`containers` 只影響分級，分級每次執行前都會重做，不納入雜湊。
- `_rollback_text` 改用 `rollback_actions()` 逐項顯示：`restore` → 「還原上傳前的備份」，argv → `shlex.join`，以「→」串接；並附上該動作的 `compose_env_note`。步驟本身與 verify 也附註。

## Risks / Trade-offs

- [Agent 不能指定映像版本，只能重建現行版本] → 換版仍走 CD；proposal 已列為非目標，日後需要再以獨立 change 加做法 A。
- [`image.txt` 被 CD 換掉後，已核准的 `up -d` 會用新映像] → 雜湊綁的是「從哪個檔讀」而非值；這與「重建現行版本」的語意一致，於 SKILL.md 註明。
- [IPv4 規則誤遮四段式版本號（如 `10.0.0.1` 樣式的版本）] → 只在四段都 ≤255 且前後無延伸時才遮，最多損失一段可讀性，不會外洩。
- [設了 `containers` 後，原本 L0 的 `docker inspect <映像>` 變 L2] → 只影響主動設定的專案。設定檔 `health` 列出的指令在分級時優先判為 L0，不受白名單影響，所以既有健康檢查不會壞（實作時確認，原先規劃的 doctor 警告因此不需要）。
- [`read` 改走 `HostTarget` 牽動既有測試] → 行為不變（同樣補 `-f`、同樣經 SSH），以現有 `test_cli.py` 驗證未退化。

## Migration Plan

1. 本 repo 合併後，littleduck_website 重跑 installer 更新 `ops-gateway`。
2. 在該專案 `ops/host-ops.toml` 四筆主機加上 `compose_env`（api → `LITTLEDUCK_API_IMAGE`、web → `LITTLEDUCK_WEB_IMAGE`，皆為 `image.txt`）、`containers`，`[policy] extra_mask_names = ["ECPAY_HASH_IV", "ECPAY_MERCHANT_ID"]`，`ldops doctor` 確認。
3. 以 `/ops api-staging` 重跑更新設定流程（env-push → `docker compose up -d api` → health）驗收。
4. 回滾：移除上述設定即回到舊行為；或還原 installer 前的 `ops-gateway`。
