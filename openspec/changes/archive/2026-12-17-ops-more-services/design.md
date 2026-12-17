# Design

## Context

網關 `ldops` 以「服務目標」包住外部服務：`ServiceTarget` 子類別提供規則表（`Rule`：子指令字詞 → L0／L1／L2／禁止）、範圍旗標與秘密旗標，分級後由 `read`（只跑 L0）或計畫（`plan save` → `approve` → `run`）執行，輸出一律遮罩、截斷並寫稽核。`cloudflare` 是唯一不走外部 CLI 的服務，由 `cloudflare.py` 的內建 client（`CloudflareRunner`，標準庫 urllib）執行 `cf …`。`gh api`／`glab api` 另由 `service_api.py` 的 `ApiPolicy` 檢查端點必須落在 `repos/<repo>` 底下。

目前每個服務只有一個範圍值（`ServiceConfig.scope`），`SERVICE_SCOPES` 同時決定「哪些名稱是服務」（`role_of_target`、主機命名衝突檢查都用它）。

## Goals / Non-Goals

**Goals：**
- 新增 `jenkins`（內建 REST client，`jk`）與 `r2`（`rclone`）兩個服務，範圍分別是 job 清單與單一 bucket。
- `github` 支援 `packages`（GHCR）與 `extra_repos`（多 repo）。
- 維持既有保證：比對不到一律 L2、禁止清單、`extra_l2` 只能調嚴、秘密不進 argv／輸出／稽核。

**Non-Goals：**
- 各專案的 `ops/service-ops.toml` 啟用設定（SDP-258 其他 sub-issue）。
- Jenkins credentials、R2 上傳（`copy`／`sync`）、gitlab／woodpecker 的多 repo。
- `secret check` 擴及 extra_repos 或 Jenkins（Jenkins 的秘密不在網關管理範圍）。

## Decisions

### 1. 新服務的分類與範圍流程

```mermaid
flowchart TD
    %% 宣告區
    Start(["ldops read／plan save"])
    WhichService{"目標服務"}
    JenkinsJob{"job 在 jobs 內？"}
    R2Path{"路徑在 bucket 內？"}
    GhRepo{"--repo 在清單內？"}
    GhApi{"api 端點屬於？"}
    PkgListed{"package 在清單內？"}
    Refuse(["拒絕，不執行"])
    Classify("依規則表分級")
    Policy("套用 extra_l2")
    Tiered(["L0 執行／L1–L2 進計畫"])

    %% 連線區
    Start ==> WhichService
    WhichService -- "jenkins" --> JenkinsJob
    WhichService -- "r2" --> R2Path
    WhichService == "github" ==> GhRepo
    WhichService -- "gh api" --> GhApi
    JenkinsJob -- "是" --> Classify
    JenkinsJob -- "否" --> Refuse
    R2Path -- "是" --> Classify
    R2Path -- "否" --> Refuse
    GhRepo == "是或未帶" ==> Classify
    GhRepo -- "否" --> Refuse
    GhApi -- "repos/任一已設定 repo" --> Classify
    GhApi -- "packages/container" --> PkgListed
    GhApi -- "其他" --> Refuse
    PkgListed -- "是" --> Classify
    PkgListed -- "否" --> Refuse
    Classify ==> Policy
    Policy ==> Tiered
```

- 禁止級（`jk job delete`、`rclone purge`、DELETE 整個 package）在分級時直接回禁止，`plan save` 整份拒收。
- R2 的「路徑在 bucket 內」：不含 `:`、不以 `/` 開頭、沒有 `..` 區段，且未帶 `--config` 或任何 `--s3-…` 旗標。

依據：`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`、`service_api.py`

### 2. Jenkins：內建 REST client，不用 jenkins-cli.jar

`JenkinsService`（`program = "jk"`，規則表同 `CloudflareService` 的 `SCOPE_NONE` 寫法）＋新檔 `jenkins.py` 的 `JenkinsRunner(Runner)`。理由：不需要 Java；HTTP 請求由網關組出，job 清單在組 URL 前檢查，沒有任意子指令可繞；token 只放 `Authorization` header。

| 指令 | 分級 | REST |
|------|------|------|
| `jk job list` | L0 | 每個設定的 job：`GET <job>/api/json?tree=name,color,lastBuild[number,result,timestamp]` |
| `jk build list <job>` | L0 | `GET <job>/api/json?tree=builds[number,result,timestamp,duration]{0,20}` |
| `jk build show <job> [<n>\|last]` | L0 | `GET <job>/<n>/api/json?tree=number,result,building,timestamp,duration` |
| `jk build log <job> <n>\|last` | L0 | `GET <job>/<n>/consoleText`（經遮罩與截斷） |
| `jk build trigger <job> [--param K=V…]` | L1 | `POST <job>/build` 或 `buildWithParameters` |
| `jk build stop <job> <n>` | L2 | `POST <job>/<n>/stop` |
| `jk job delete` | 禁止 | — |

- `folder/name` 轉成 `job/folder/job/name`，每段 URL encode。
- API token 認證不需要 CSRF crumb（Jenkins 2.96 之後）；回 403 時訊息提示確認 token 權限，不自動取 crumb。
- `LDOPS_JENKINS_API` 環境變數只給測試把 base URL 指到本機假伺服器（同 `LDOPS_CLOUDFLARE_API`）。
- `--param` 值可能是設定值但不是秘密；秘密參數不支援（`stdin_secret` 不適用於 jk）。

### 3. R2：rclone ＋ 環境變數組出的臨時 remote

```mermaid
sequenceDiagram
    participant Agent as Replica
    participant Gateway as ldops
    participant Rclone as rclone
    participant Bucket as Cloudflare R2

    Agent->>Gateway: rclone lsl db/
    Note over Gateway: 檢查路徑與旗標、分級 L0
    Gateway->>Rclone: rclone lsl ldops_r2:bucket/db/
    Note over Gateway,Rclone: 金鑰與 endpoint 只放 RCLONE_CONFIG_LDOPS_R2_* 環境變數
    Rclone->>Bucket: S3 ListObjects
    Bucket-->>Rclone: 物件清單
    Rclone-->>Gateway: 輸出
    Gateway-->>Agent: 遮罩、截斷後的輸出
```

- 環境變數：`RCLONE_CONFIG_LDOPS_R2_TYPE=s3`、`_PROVIDER=Cloudflare`、`_ENDPOINT=https://<account_id>.r2.cloudflarestorage.com`、`_ACCESS_KEY_ID`、`_SECRET_ACCESS_KEY`（後兩者取自 `access_key_env`／`secret_key_env`）。另設 `RCLONE_CONFIG=/dev/null`，避免讀到使用者本機的 rclone.conf。
- 稽核記錄的 argv 含 remote 與 bucket，不含任何金鑰。
- 選 rclone 不選 wrangler：R2 的 bucket 級 API token 是 S3 access key，wrangler 只吃帳號級 API token，無法限定單一 bucket；littleduck_website 的備份腳本也已在用 rclone。
- `delete <path>` 會遞迴刪除前綴下的物件，列 L2 並要求非空路徑；無路徑的 `delete`、`purge`、對根目錄的 `rmdir`／`rmdirs` 列禁止。

依據：`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`（新增 `R2Service`）

### 4. GitHub：`extra_repos` 與 `packages`

- `ServiceConfig` 新增 `extra_repos: tuple[str, ...]`、`packages: tuple[str, ...]`，加上 `repos` 屬性（`(repo, *extra_repos)`）。
- `GithubService` 不再把 `--repo`／`-R` 一律視為自帶範圍：值在 `repos` 內就保留、不再補主 repo；值不在清單或同一指令帶兩次即拒絕。`GH_REPO` 環境變數跟著選定的 repo。`--org`／`--user` 照舊拒絕。
- `ApiPolicy` 的範圍改成「多個前綴」：`scope_prefixes(service) -> list[(prefix, allowlist, delete_rule)]`。repo 前綴沿用既有白名單；package 前綴（`users/<owner>/packages/container/<name>`、`orgs/<owner>/…`，name 中的 `/` 以 `%2F` 比對）的白名單為 `""`、`versions`、`versions/<id>`。
- `-X DELETE` 只在 package 的 `versions/<id>` 判為 L2（其餘旗標仍不得出現）；DELETE package 本身判禁止。repo 端點的寫入照舊 L2。
- 不新增 ghcr 服務：GHCR 與 gh 共用同一個登入與 token，分開只會多一份設定。

### 5. 設定驗證與服務名稱

`SERVICE_SCOPES` 加入 `jenkins: "url"`、`r2: "bucket"`，讓 `role_of_target`、主機命名衝突、hook 的角色判定自動涵蓋新服務。`_TOKEN_REQUIRED` 加入兩者；r2 另驗 `secret_key_env`、`account_id`（32 位十六進位），jenkins 另驗 `user_env`、`jobs`（非空、每項為 `[A-Za-z0-9._-]+(/…)*`）、`url` 必須 https。各服務的專屬欄位在 `_parse_service` 以每服務一個小解析函式處理，避免一個函式長出所有分支。

### 6. doctor

`SERVICE_PROGRAMS` 改為「有外部 CLI 的服務」：github／gitlab／woodpecker／r2；cloudflare 與 jenkins 印「使用網關內建的 API client」。每個服務的所有憑證變數名稱（`token_env`、`user_env`、`access_key_env`、`secret_key_env`）都檢查是否已設定。不檢查 Java。

## Risks / Trade-offs

- [Jenkins token 權限過大] → 文件要求建立專用使用者，只給設定 job 的 Read／Build（／Cancel）權限；網關另以 `jobs` 擋第二層。
- [consoleText 可能很長或含秘密] → 走既有 `mask_output` 的遮罩與頭尾截斷；遮罩規則不足時用 `[policy] extra_mask_names`。
- [rclone 旗標眾多，未知旗標可能改變行為] → 除了拒絕 `--config`／`--s3-…`，再以分級補強：只有規則表內的子指令是 L0，L0 指令帶非白名單旗標（`--max-depth`、`-R`、`--include`、`--exclude`、`--files-only`、`--dirs-only`、`--json`、`--human-readable` 以外）時調為 L2。
- [`--repo` 開放後行為變化] → 只有設定了 `extra_repos` 才會接受 `--repo`；沒設定時帶 `--repo` 仍拒絕，現有專案行為不變。

## Migration Plan

新欄位與新服務都是選填，既有 `ops/service-ops.toml` 不需修改。重跑 `install.sh agent-team-ops` 取得新版 skill；`service-ops.example.toml`、`replica.md`、`ops.md` 若已存在不覆寫，文件說明要手動合併的服務清單。

## Open Questions

無。Jenkins／R2 的實作方式、多 repo 的指定方式、GHCR 的範圍設定已於 2026-12-17 由 user 選定。
