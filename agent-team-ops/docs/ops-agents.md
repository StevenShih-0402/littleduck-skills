# 維運 Agent 導入（選用）

> 由 littleduck-skills 的 `install.sh agent-team-ops` 建立。本檔已存在時 installer 不覆寫。

維運 Agent 負責代替你在主機與外部服務之間切換、複製貼上指令。它們**只透過網關 `ldops`** 碰外部系統，網關負責：

- 判斷是否啟用
- 為每個指令分級
- 遮罩輸出
- 留下稽核紀錄

| Agent | 角色 | 負責 | 本版本 |
|-------|------|------|--------|
| Gin | `host-ops` | 正式環境主機：容器狀態、log、環境變數名稱比對、主機強化檢查、Hetzner 主機資訊；經你核准後部署、上傳設定、推送 `.env` | 觀察＋核准後變更 |
| Replica | `service-ops` | 外部服務的設定：GitHub Actions secret／workflow、GHCR 映像版本、GitLab CI/CD 變數／pipeline、Woodpecker secret／pipeline、Cloudflare DNS 記錄、Jenkins build、Cloudflare R2 物件 | 觀察＋核准後變更 |

> 讀取（L0）兩個 Agent 都可以直接做。重啟、部署、觸發 pipeline（L1）與改設定、推送 `.env`、設定 secret、改 DNS（L2）一律要**先由你核准**：Agent 先產出計畫，你在 `/ops` 裡核准（L1 整批、L2 逐步），網關才會執行。禁止的操作（刪 volume、關防火牆、刪 repo、刪 zone 等）永遠不執行。兩個角色各自啟用，可以只用其中一個。

## 1. 安裝

不依賴 `agent-team-fullstack`／`agent-team-single-side`，可以單獨安裝，也可以疊在開發 kit 上：

```sh
curl -fsSL https://raw.githubusercontent.com/StevenShih-0402/littleduck-skills/main/install.sh | sh -s -- agent-team-ops
```

裝進專案的檔案：

| 路徑 | 內容 | 重跑 installer 時 |
|------|------|-------------------|
| `.claude/agents/gin.md` | Gin 的 Agent 定義範本（含 `<!-- littleduck-role: host-ops -->`） | 同名檔或同角色標記已存在就略過 |
| `.claude/agents/replica.md` | Replica 的 Agent 定義範本（含 `<!-- littleduck-role: service-ops -->`） | 同名檔或同角色標記已存在就略過 |
| `.claude/hooks/guard-ops.sh` | 限制 Gin 與 Replica 的 Bash 只能呼叫 `ldops` | 已存在就略過 |
| `.claude/commands/ops.md` | `/ops` 總指揮：依目標派給 Gin 或 Replica，計畫 → 核准 → 執行 | 已存在就略過（升級見第 6 節） |
| `.claude/settings.json` | 範例：`ldops approve` 一律跳出 Claude Code 原生權限提示、禁止改寫狀態目錄、秘密防護（所有 Agent 都不能讀金鑰、不能直接 `ssh`） | 已存在就**自動合併**：只補缺少的規則與 hook 註冊，不刪改既有內容（見第 4 節） |
| `.claude/skills/ops-gateway/` | 網關 `bin/ldops`（Python 3.11 以上、只用標準庫），以及全專案的秘密防護 hook `hooks/guard-secrets.sh` | 每次覆寫更新 |
| `.claude/skills/host-ops/` | Gin 的流程步驟與 playbook（查問題、環境變數比對、強化檢查、一般部署、首次佈署、更新設定） | 每次覆寫更新 |
| `.claude/skills/service-ops/` | Replica 的流程步驟與各服務的 reference（指令分級、網關補上的範圍、secret 寫法、計畫範例） | 每次覆寫更新 |
| `ops/host-ops.example.toml` | 主機設定檔範例 | 已存在就略過 |
| `ops/service-ops.example.toml` | 外部服務設定檔範例 | 已存在就略過 |
| `docs/ops-agents.md` | 本文件 | 已存在就略過 |

`gin.md`、`replica.md` 可以改名，例如改成 `kuro.md`。只要保留角色標記那一行，重跑 installer 就不會再建一份。

## 2. 三種狀態

| 狀態 | 條件 | 行為 |
|------|------|------|
| 未安裝 | 沒跑 `agent-team-ops` | 沒有 Gin、Replica |
| 已安裝、未啟用 | 沒有 `ops/<角色>.toml`，或其中 `enabled = false` | Agent 開工第一步跑 `ldops status <角色>`，回報「未啟用」後停下；hook 除了 `ldops status` 全部拒絕 |
| 已啟用 | `ops/<角色>.toml` 存在、內容正確且 `enabled = true` | 只能操作設定檔中 `enabled = true` 的主機或服務 |

`host-ops`（Gin）看 `ops/host-ops.toml`，`service-ops`（Replica）看 `ops/service-ops.toml`，兩者互不影響。設定檔內容有誤時（例：`ssh` 寫成 `root@203.0.113.5`、`repo` 不是 `owner/name`），一律視為未啟用。

## 3. 啟用

1. **準備 SSH 別名**：在 `~/.ssh/config` 加一段 Host 設定。連線資訊都放在這裡，不寫進 repo：

   ```
   Host prod-app
     HostName <主機 IP 或網域>
     User deploy
     IdentityFile ~/.ssh/ops_ed25519
     IdentitiesOnly yes
   ```

   先確認 `ssh -o BatchMode=yes prod-app true` 能直接連上，不會跳出密碼提示。

2. **建立設定檔**：

   ```sh
   cp ops/host-ops.example.toml ops/host-ops.toml
   ```

   依專案修改：
   - `project`
   - `hosts.<名稱>` 底下的 `ssh`、`app_dir`、`compose_file`、`env_file`、`env_template`、`health`、`read_paths`、`deny_paths`

   視需要加上選填欄位（範例檔內有註解掉的寫法）：
   - `compose_env`：compose 檔需要、但不在主機 `.env` 的變數，例：`image: ${APP_IMAGE:?}` 由 CD 帶入時，寫 `compose_env = { APP_IMAGE = "image.txt" }`（`app_dir` 內存放目前映像的檔案）。沒有這項，Gin 連 `docker compose ps`／`logs` 都會因變數未設定而失敗。
   - `containers`：屬於這台主機的容器名稱。設定後 Gin 可以用 `docker logs --tail N <容器>` 看 log，`docker inspect` 也只限這些容器（同一台機器跑其他專案時建議設定）。
   - `[policy] extra_mask_names`：內建規則沒遮到的敏感變數名稱，例：`["PAYMENT_HASH_IV"]`。

   最後把最上方的 `enabled` 改成 `true`。設定檔不含秘密，可以進版控。

3. **準備秘密目錄**：`.env` 的值不進 repo。在 repo 外建目錄（路徑寫在設定檔 `[secrets] path`），每台主機放一份完整的 `.env`：

   ```sh
   mkdir -p ~/.config/littleduck/secrets/myapp && chmod 700 ~/.config/littleduck/secrets/myapp
   $EDITOR ~/.config/littleduck/secrets/myapp/production.env
   chmod 600 ~/.config/littleduck/secrets/myapp/production.env
   ```

4. **設定 Hetzner（選填）**：主機有 `[hosts.<名稱>.hetzner]` 時，先在 shell 匯出 `token_env` 指定的環境變數（例：`HCLOUD_TOKEN`），並安裝 `hcloud` CLI。

5. **檢查**：

   ```sh
   .claude/skills/ops-gateway/bin/ldops doctor
   ```

   每一項會顯示 ✓ 或 ✗，有 ✗ 時結束碼非 0。只檢查已啟用主機需要的項目：
   - Python 版本
   - `ssh`、`hcloud` 指令
   - 環境變數是否已設（不顯示值）
   - SSH 能否以 BatchMode 連上，`app_dir` 是否存在
   - 秘密目錄在 repo 外且存在，秘密檔權限是否寬於 600
   - 警告：`bypassPermissions`、`permissions.ask` 缺少 `ldops approve` 規則

6. **試用**：
   - 只看不改：對 Gin 說「看 production 最近 30 分鐘的 api log」或「比對 production 的環境變數」。
   - 要變更：`/ops production 部署 1.3.0`、`/ops production 新增 EXPORT_BUCKET`。

### 啟用 Replica（外部服務）

1. **準備 CLI 與憑證**：只需要準備要啟用的服務。

   | 服務 | 需要 | 憑證 | token 建議的最小權限 |
   |------|------|------|------------------|
   | GitHub | `gh` | `gh auth login`，或 `token_env` 指定的環境變數 | fine-grained token，只授權這個 repo 的 Secrets（讀寫）、Actions（讀寫）、Metadata（讀） |
   | GitLab | `glab` | `glab auth login`，或 `token_env` | project access token，`api` scope、Maintainer 角色，只限這個專案 |
   | Woodpecker | `woodpecker-cli` | `woodpecker-cli setup`，或 `WOODPECKER_SERVER`／`WOODPECKER_TOKEN`、`token_env` | 個人 token；帳號只需要這個 repo 的管理權限 |
   | Cloudflare | 不需要（網關內建 client） | `token_env` 必填 | API token，只授權這個 zone 的 `Zone:Read`、`DNS:Edit` |
   | Jenkins | 不需要（網關內建 client，**不需要 Java**） | `user_env`、`token_env` 必填 | 專用帳號的 API token；帳號只給設定 `jobs` 的 Job／Read、Build、Cancel |
   | Cloudflare R2 | `rclone` | `access_key_env`、`secret_key_env` 必填 | 在 R2 的「Manage API tokens」建立 token，權限選 Object Read（要刪物件才選 Object Read & Write），**只套用到這一個 bucket**；記下 S3 的 Access Key ID 與 Secret Access Key |

   GitHub 另外有兩個選填欄位：`extra_repos` 讓 Replica 以 `--repo` 選另外幾個 repo（例：發版用的 `myapp-releases`），token 也要授權這些 repo；`packages` 讓 Replica 查 GHCR 的映像版本，token 需要 `read:packages`，要刪舊版本時再加 `delete:packages`（classic token 的 scope；fine-grained token 目前不支援 packages）。

   只想讓 Replica **查**某個 repo（例：查發版 repo 的 Release）時，再把它列進 `readonly_repos`：清單內的 repo 只允許 L0，`gh secret set`、`gh workflow run` 等 L1 以上的指令一律判為禁止，不會進入核准流程。每一項必須是 `repo` 或 `extra_repos` 之一；這時 token 對該 repo 只需要 Contents（讀）與 Metadata（讀）。

2. **建立設定檔**：

   ```sh
   cp ops/service-ops.example.toml ops/service-ops.toml
   ```

   依專案修改 `project`，以及每個 `services.<名稱>` 的 `enabled`、範圍與憑證變數名稱，最後把最上方的 `enabled` 改成 `true`。範圍就是 Replica 能碰的地方，網關會自動補上，Agent 不能自己改：

   | 服務 | 範圍欄位 |
   |------|----------|
   | GitHub、GitLab、Woodpecker | `repo`（GitHub 可加 `extra_repos`、`packages`） |
   | Cloudflare | `zone` |
   | Jenkins | `url`（只接受 https）與 `jobs`（只能查看、觸發這些 job） |
   | R2 | `bucket` 與 `account_id`（Cloudflare 帳號 ID，不是秘密） |

3. **準備秘密檔**：要讓 Replica 設定 CI secret 時，把值放在秘密目錄的 `services.env`（所有服務共用一份，格式 `NAME=value`）：

   ```sh
   $EDITOR ~/.config/littleduck/secrets/myapp/services.env
   chmod 600 ~/.config/littleduck/secrets/myapp/services.env
   ```

   多行的值（例：minisign 私鑰）用雙引號跨行包起來，換行會原樣保留；反斜線不轉義，值內不能含 `"`：

   ```sh
   MINISIGN_SECRET_KEY="untrusted comment: minisign encrypted secret key
   RWQ…第二行…"
   ```

   檔案裡有無法解析的行（例：沒加引號的值換行）或引號沒成對時，網關會整份拒讀並指出行號，不會把截斷的值送出。**從舊版升級**：舊版會默默略過這類行，升級後若 `ldops doctor` 回報 `services.env 第 N 行`，照行號修正即可。

   計畫只寫名稱（`stdin_secret = "DEPLOY_KEY"`），網關執行時才讀值、經 stdin 交給 CLI，值不會出現在指令參數、輸出、計畫或稽核紀錄。Replica 回報缺少某個名稱時，由你把它加進這個檔案。

4. **檢查**：`ldops doctor` 會檢查已啟用服務的 CLI（並印出版本；Cloudflare、Jenkins 用內建 client，不檢查 CLI 或 Java）、每個憑證變數名稱是否已設、秘密目錄與 `services.env` 能否完整解析；`ldops secret check` 比對 `services.env` 與各服務上的 secret 名稱。

5. **試用**：
   - 只看不改：對 Replica 說「比對 GitHub 和 Woodpecker 的 secret」或「看最近的 CI 狀態」。
   - 要變更：`/ops github 新增 DEPLOY_KEY`、`/ops cloudflare 新增測試 TXT 記錄後刪除`、`/ops jenkins 以 1.3.0 重新部署 production`。
   - R2：「確認 r2 今天的 DB 備份有沒有上傳」。

## 4. 核准流程（`/ops`）

```mermaid
sequenceDiagram
    autonumber
    actor You as 你
    participant Main as 主對話 /ops
    participant Gin as Gin／Replica
    participant Gw as ldops

    You->>Main: /ops production 部署 1.3.0
    Main->>Gin: 依目標派工（計畫模式）
    Gin->>Gw: 唯讀觀察
    Gin-->>Main: 計畫
    Main->>Gw: plan save
    Main->>You: 核准哪些步驟？
    You-->>Main: L1 整批、L2 逐步
    Main->>Gw: approve
    Note over Main,Gw: Claude Code 再跳一次權限提示
    Main->>Gin: 執行模式＋plan id
    Gin->>Gw: run
    Gw-->>Gin: 結果、驗證、回滾
    Gin-->>Main: 執行報告
    Main-->>You: 回報
```

依據：`.claude/commands/ops.md`、`.claude/skills/ops-gateway/SKILL.md`。

- **依目標派工**：`/ops` 的第一個字是目標。`github`、`gitlab`、`cloudflare`、`woodpecker`、`jenkins`、`r2` 派給 Replica，其餘當主機派給 Gin。一個請求同時動到主機和外部服務時，拆成兩份計畫依序處理。
- **核准綁定內容**：網關記下每步內容的雜湊。核准之後，只要計畫、上傳的檔案、腳本、秘密檔（含 `services.env` 中被引用的值）、主機或服務設定有任何改動，核准就失效。
- **有效期限**：`approval_ttl_minutes`（預設 30 分鐘）內要執行，過期要重新核准。
- **用過即失效**：同一個核准只能執行一次。
- **失敗就回滾**：某步執行失敗或健康檢查失敗時，網關會回滾這一步，再把同一次執行裡已完成的步驟由後往前回滾，然後停下。
- **快照（選用）**：主機設定 `snapshot_before_l2 = true` 時，第一個 L2 步驟前先建 Hetzner 快照（會產生快照費用，範例預設 `false`）。

### 第二道確認：原生權限提示

`ldops approve` 只能由主對話呼叫，Gin 與 Replica 都被 hook 擋下。kit 的 `.claude/settings.json` 用 `permissions.ask` 讓每次 `approve` 都再跳一次 **Claude Code 自己的權限提示**，模型無法用自己的判斷取代。

如果專案原本就有 `.claude/settings.json`，installer 會用 `python3` 把下面的規則**合併**進去：只補缺少的項目，不刪除、不重排既有內容，重跑結果相同。檔案不是合法 JSON 或找不到 `python3` 時，installer 不動檔案，提示你照下面的內容手動合併：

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
      "Edit(~/.local/state/littleduck-ops/**)",
      "Read(~/.ssh/**)",
      "Edit(~/.ssh/**)",
      "Write(~/.ssh/**)",
      "Read(~/.config/littleduck/secrets/**)",
      "Edit(~/.config/littleduck/secrets/**)",
      "Write(~/.config/littleduck/secrets/**)"
    ]
  },
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/skills/ops-gateway/hooks/guard-secrets.sh" }]
      },
      {
        "matcher": "Read|Grep|Glob|Edit|Write|NotebookEdit",
        "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/skills/ops-gateway/hooks/guard-secrets.sh" }]
      }
    ]
  }
}
```

- **不要用 `bypassPermissions` 執行 Claude Code**：這個模式會跳過 ask 規則，核准提示就不會出現。`ldops doctor` 讀到這個設定、或缺少上面的 ask 規則時都會警告。
- `deny` 擋的是用 Write／Edit 工具改寫狀態目錄（計畫與核准紀錄）。主對話仍然可以用 Bash 寫檔，所以核准紀錄的可信度最終建立在「主對話照 `/ops` 的流程走」與稽核紀錄上。每一筆核准都會留在 `audit.jsonl`。

### 秘密防護：所有 Agent 都碰不到金鑰

金鑰與秘密檔只該由網關讀取。上面的 `deny` 規則與 `guard-secrets.sh` 都寫在專案的 `settings.json`，所以**主對話與所有 Agent**（Gin、Replica，以及後端、前端、integrator 等開發 Agent）都受限制：

| 工具 | 被拒絕的情況 |
|------|-------------|
| `Read`、`Grep`、`Glob`、`Edit`、`Write`、`NotebookEdit` | 路徑在 `~/.ssh/` 或 `~/.config/littleduck/secrets/` 底下、檔名是 `services.env`；`Grep`／`Glob` 以這些目錄的上層（例：`~`、`/`）為搜尋根目錄。會解析 symlink |
| `Bash` | 直接執行 `ssh`、`scp`、`sftp`、`rsync`、`ssh-add`（含 `env`、`sudo`、`xargs`、`bash -c`、`$(…)` 等寫法）；指令文字提到 `~/.ssh`、`$HOME/.ssh`、秘密目錄或 `services.env` |

- `ldops` 不受影響：網關在自己的程序裡呼叫 `ssh`，不經過 Claude Code 的工具。`git push` 這類由程式自己啟動 ssh 的指令也不受影響。
- commit 訊息需要提到 `~/.ssh/` 這類路徑時會被擋，改用 `git commit -F <檔案>`。
- 秘密目錄放在 `~/.config/littleduck/secrets/` 以外的地方時，預設規則保護不到，`ldops doctor` 會警告；請搬過去，或自行把該目錄加進 `permissions.deny`。
- 找不到 `python3` 時 hook 一律拒絕（fail closed），因為無法判斷。網關本來就需要 Python 3.11 以上。
- 這是工具層的防護，有極限，見第 7 節。

## 5. 分級與稽核

| 分級 | 例子 | 處理 |
|------|------|------|
| L0 讀取 | `docker compose ps`、`docker compose logs --tail N`、`df -h`、`read_paths` 內的 `cat`、設定檔的 `health` | 直接執行 |
| L1 操作 | `docker compose pull`、`restart`、`up -d`、`app_dir` 內的 `mkdir` | 寫進計畫，你整批核准後執行 |
| L2 變更 | 上傳檔案、推送 `.env`、執行腳本，以及所有比對不到規則的指令 | 寫進計畫（必須附差異、驗證、回滾），你逐步核准後執行 |
| 禁止 | `docker compose down -v`、刪除 volume、`mkfs`、`dd`、刪 `app_dir`、改 `authorized_keys`、關防火牆、`curl … \| sh`、`hcloud server delete` | 永遠拒絕，需要時你手動執行 |

外部服務（Replica）：

| 分級 | 例子 |
|------|------|
| L0 讀取 | `gh secret list`、`gh run list`、`gh pr list`、`glab variable list`、`glab ci trace <job>`、`glab schedule list`、`gh api`／`glab api` 的唯讀白名單端點、`woodpecker-cli repo secret ls`、`woodpecker-cli pipeline ls`、`cf dns list`、`jk build log <job> last`、`rclone lsl <路徑>`、GHCR 映像版本列表 |
| L1 操作 | `gh workflow run`、`gh run rerun`、`glab ci run`、`woodpecker-cli pipeline start`、`jk build trigger` |
| L2 變更 | 設定或刪除 secret／變數、`cf dns create`／`delete`、`jk build stop`、`rclone deletefile`／`delete <路徑>`、刪除單一 GHCR 版本、白名單以外或帶寫入旗標的 `gh api`／`glab api`，以及所有比對不到規則的指令 |
| 禁止 | 刪除或封存 repo、`woodpecker-cli pipeline purge`、刪除 Cloudflare zone、刪除 Jenkins job、`rclone purge` 或沒給路徑的刪除、刪除整個 GHCR package |

完整規則見 `.claude/skills/ops-gateway/SKILL.md` 與 `.claude/skills/service-ops/references/`。設定檔的 `[policy] extra_l2` 只能把指令調嚴，不提供調鬆的選項；L1 也沒有自動核准的設定。

- **遮罩**：輸出中的密碼、token、JWT、私鑰、URL 帳密、Email 都會換成 `‹masked›`；超過 200 行只留頭尾。推送 `.env` 時只顯示變數名稱的增減，不顯示值；經 `stdin_secret` 送出的值若被 CLI 回顯，也會逐字換成 `‹masked›`。
- **狀態目錄**：`$LITTLEDUCK_OPS_STATE`，未設定時用 `~/.local/state/littleduck-ops/<project>/`，放在 repo 外，權限 700。
  - `audit.jsonl`：每次執行、拒絕、存計畫、核准各一筆，只存輸出的雜湊，不存原始輸出與秘密。查看：`.claude/skills/ops-gateway/bin/ldops audit`，只看某份計畫加 `--run <plan-id>`。
  - `plans/<plan-id>.toml`：存下的計畫。
  - `approvals/<plan-id>.json`：核准紀錄。

## 6. 從唯讀版升級

已經裝過唯讀版（沒有 `/ops`）的專案，重跑 `install.sh agent-team-ops` 時：

- `ops-gateway`、`host-ops` 兩個 skill 會更新成新版。
- 新增 `.claude/commands/ops.md`；目標沒有 `.claude/settings.json` 時也會建立。
- 以下檔案已存在就**不會被覆寫**（`settings.json` 例外，見表）：

| 檔案 | 要做的事 |
|------|----------|
| `.claude/agents/gin.md`（或改名後的檔案） | 照新版範本更新 description 與「開工先讀」「邊界」「結束時回報」三段：加入計畫模式／執行模式、不能核准。流程細節在 skill 裡，舊內文不改也能運作，但描述會過時 |
| `.claude/hooks/guard-ops.sh` | 可直接換成新版。舊版也安全：它本來就放行 `run`、`plan show` 並拒絕 `approve`、`plan save`，只是不檢查 plan id 格式，這部分網關會再檢查 |
| `.claude/settings.json` | 新版 installer 會自動合併；只有檔案不是合法 JSON 或沒有 `python3` 時，才需要手動合併第 4 節的規則 |

另外，要用 `.env` 推送就需要在設定檔加上 `[secrets]`，並建立秘密目錄（第 3 節）。改完跑一次 `ldops doctor`。

### 升級：秘密防護（所有 Agent 擋金鑰與直接 ssh）

舊版只在 Gin、Replica 的 Bash 掛 `guard-ops.sh`：Gin 仍能用 `Read` 讀 `~/.ssh/` 下的金鑰，主對話與開發 Agent 也能直接 `ssh`、`scp`。重跑 `install.sh agent-team-ops`：

- `ops-gateway` 會帶進 `hooks/guard-secrets.sh`。
- `.claude/settings.json` 會自動合併秘密目錄的 `deny` 規則與 hook 註冊，輸出 `已合併：.claude/settings.json`。合併失敗時照第 4 節手動合併。
- `guard-ops.sh` 與 Agent 定義不用改，新 hook 疊在它們之上。
- 跑一次 `ldops doctor`：還缺防護、秘密目錄不在預設位置、維運金鑰沒有 passphrase 時都會警告（不影響結束碼）。
- 重新開啟 Claude Code，新的 hook 才會生效。

### 升級網關：compose 變數、容器白名單、額外遮罩

重跑 `install.sh agent-team-ops` 會更新 `ops-gateway` 與 `host-ops` 兩個 skill。新版多了三個**選填**設定，不加就維持舊行為：

| 設定 | 什麼時候要加 |
|------|-------------|
| `hosts.<名稱>.compose_env` | compose 檔用 `${VAR:?}` 帶映像等變數、值不在主機 `.env`（例：由 CD 帶入）。加了之後 Gin 可以 `docker compose ps`／`logs`，也能以 L1 `docker compose up -d <服務>` 重建現行版本 |
| `hosts.<名稱>.containers` | 想讓 Gin 用 `docker logs` 看單一容器，或同一台主機有其他專案、要限制 `docker inspect` 的範圍 |
| `[policy] extra_mask_names` | 有敏感變數的名稱不含 `SECRET`／`TOKEN`／`PASS`／`KEY` 等字樣 |

另外，指令輸出裡的 IP 現在會遮掉最後一段（計畫內容與稽核紀錄保留完整 IP）。改完跑一次 `ldops doctor` 確認設定有效。

### 升級網關：外部服務的唯讀查詢與 api 範圍

重跑 `install.sh agent-team-ops` 會更新 `ops-gateway` 與 `service-ops`，設定檔不用改。新版有以下變化：

- **新增 L0**：`glab ci trace <job>`、`glab schedule list`、`gh pr list`、`gh pr view`，以及 `gh api`／`glab api` 的唯讀白名單端點。Replica 查這些資料不再需要你逐步核准。
- **api 改為先驗範圍**：端點不在設定的 repo 底下（其他 repo、`user`、`graphql`、placeholder、自帶 `--hostname`）時一律拒絕。以前這類指令是 L2，可經你核准後執行。已存檔的計畫若含這類步驟，重新 `plan save` 會被退件；真的需要時請手動操作。

### 升級網關：Jenkins、R2、GHCR 與多 repo

重跑 `install.sh agent-team-ops` 會更新 `ops-gateway` 與 `service-ops`。新服務與新欄位都是選填，既有的 `ops/service-ops.toml` 不用改：

- 要用 Jenkins、R2：照第 3 節「啟用 Replica」的表準備憑證，把新版 `ops/service-ops.example.toml` 的 `[services.jenkins]`、`[services.r2]` 複製到自己的設定檔（範例檔已存在時不會被覆寫，請從 `littleduck-skills/agent-team-ops/ops/service-ops.example.toml` 複製）。
- 要查 GHCR 或操作第二個 repo：在 `[services.github]` 加 `packages` 或 `extra_repos`。沒加 `extra_repos` 時，帶 `--repo` 一樣會被拒絕。
- 要讓某個 repo 只能查不能改：在 `[services.github]` 加 `readonly_repos`（見第 3 節）。加上後該服務的計畫雜湊改變，已核准但還沒執行的計畫要重新核准。`gh release list`／`gh release view` 與 `gh api` 的 Release 端點現在是 L0。
- `.claude/agents/replica.md` 與 `.claude/commands/ops.md` 已存在就不會被覆寫；要讓 `/ops jenkins …`、`/ops r2 …` 派給 Replica，請把服務清單補上 `jenkins`、`r2`（或換成新版再合併自己的修改）。
- 改完跑一次 `ldops doctor`。

### 從只有 Gin 的版本升級（加入 Replica）

重跑 `install.sh agent-team-ops` 時：

- 新增 `.claude/agents/replica.md`、`.claude/skills/service-ops/`、`ops/service-ops.example.toml`；`ops-gateway` skill 更新成新版。
- `.claude/hooks/guard-ops.sh` 不需要更新：它本來就接受 `service-ops` 角色。
- `.claude/settings.json` 不需要更新：`approve` 的 ask 規則不分角色。
- `.claude/commands/ops.md` 已存在就**不會被覆寫**。舊版只會派給 Gin，要讓 `/ops github …` 派給 Replica，請把它換成新版（`littleduck-skills/agent-team-ops/.claude/commands/ops.md`）；改過的地方再手動合併回去。
- Replica 在你建立 `ops/service-ops.toml` 前都是未啟用，不影響 Gin。

### 升級既有 agent-team 專案（讓 `/ship-issue` 自動派維運）

專案同時裝了 `agent-team-fullstack` 或 `agent-team-single-side` 時，重跑**該 kit** 的 installer：

- `issue-architect`、`issue-integrator` 兩個角色 skill 會更新：architect 會寫 `[OPS]` 任務，integrator 不把未勾選的 `[OPS]` 任務當成未完成。
- 以下檔案已存在就**不會被覆寫**，請從 littleduck-skills 的 kit 目錄手動合併：

| 檔案 | 要合併的段落 |
|------|-------------|
| `.claude/commands/ship-issue.md` | 開場的維運 Agent 說明、「停下條件」新增的三列、「退回規則」的「維運步驟失敗不算退回」、第 0 步第 6 點（偵測維運 Agent）、第 2 步派 Hyuse 帶 `ops`、第 5.5 步、7.1 CI 失敗先比對維運任務、第 10.5 步、第 11 步的維運清單與 worktree 提醒、文末「不需要維運的 issue」 |
| `openspec/handoff-template.md` | 階段註解與階段值的 `ops-pre`、`ops-post`，以及「## 維運紀錄」表格 |
| `CLAUDE.md` | 「交接規則」的階段鏈與停下條件、「層層把關」的合併後維運列與說明 |

- **只更新 skill、沒合併 `ship-issue.md` 時**：新版 architect 收不到 `ops` 參數會停下並提示你更新 `ship-issue.md`（或在派工 prompt 補 `ops：未安裝`），不會靜默產出缺維運任務的提案。

### 升級網關：備份檔沿用原檔的保護

重跑 `install.sh agent-team-ops` 會更新 `ops-gateway`：

- 上傳時留在主機的備份（`<檔名>.ldops-bak-<plan-id>`）與暫存檔現在沿用原檔的 `deny_paths`，不用改設定就生效。以前維運 Agent 讀得到 `.env` 的備份。
- 請在自己的 `ops/host-ops.toml` 的 `deny_paths` 加入應用程式目錄的 `.git`（例：`"/srv/myapp/.git"`）：遠端網址可能帶 token，歷史也可能含已移除的秘密。範例檔已加，既有設定檔不會自動修改。

## 7. 帳號與主機端建議（由你設定）

網關只能限制 Agent 能下的指令。真正的權限邊界仍是帳號本身：

- **維運專用 SSH 金鑰**：設 passphrase，交給 ssh-agent，與個人金鑰分開。第 4 節的秘密防護只擋得住明顯的寫法，例如用 `python3 -c` 拼字串讀檔、先寫腳本再執行就能繞過。所以要讓 Agent **拿不到金鑰本身**，靠的是金鑰檔加密：

  ```sh
  ssh-keygen -p -f ~/.ssh/ops_ed25519   # 加上 passphrase（已有就略過）
  ssh-add ~/.ssh/ops_ed25519            # 開機後載入一次，之後 ldops 經 ssh-agent 連線
  ```

  這樣磁碟上的金鑰檔就算被讀走也無法使用。`ldops doctor` 會檢查 SSH 別名解析出的金鑰，沒有 passphrase 就警告。
  - 剩下的風險：ssh-agent 的 socket 仍在 Agent 的環境裡，繞過 hook 的指令還是能**使用**金鑰連線（拿不到私鑰，但能登入）。這部分由下面的 deploy 帳號權限與稽核把關。
  - 更強的隔離是讓金鑰由另一個 OS 帳號持有、網關以 `sudo -u` 執行，Agent 的帳號連 socket 都碰不到。代價是要設 sudoers、跨帳號的狀態目錄與專案權限，目前不採用；真的需要時再評估。
- **非 root 的 deploy 帳號**：注意加入 `docker` 群組等同 root；要更嚴就改用 rootless Docker，或用 sudoers 只允許特定指令。
- **SSH 限制**：只用金鑰登入、防火牆限制來源 IP、啟用 fail2ban。Gin 的「主機強化檢查」可以幫你確認這些設定。
- **token 最小範圍**：Hetzner token 只給需要的專案；GitHub／GitLab／Cloudflare 的 token 只授權設定檔中的那個 repo 或 zone，Jenkins 帳號只給設定的 job 權限，R2 token 只套用到設定的 bucket（建議權限見第 3 節）；各平台開 MFA。
- **網關的範圍限定不是權限邊界**：網關會補上 repo／zone／bucket，並拒絕自帶範圍、PR URL、清單外的 Jenkins job 與設定 repo 以外的 `gh api`／`glab api` 端點。但它只看指令文字，token 本身只授權單一 repo／zone 才是真正的限制。
- **不要用 `bypassPermissions` 執行 Claude Code**：核准流程依賴 Claude Code 的權限提示（見第 4 節）。
- **AI 工具本身的權限**：專案若註冊了 docker MCP，它等同拿到本機 docker（接近 root）。維運 Agent 不使用任何 MCP 碰正式環境；請檢討是否還需要它。

## 8. 停用與移除

- 暫停：把 `ops/host-ops.toml` 或 `ops/service-ops.toml` 的 `enabled` 改成 `false`；只暫停某個服務就改該服務的 `enabled`。
- 移除：刪除 `.claude/agents/gin.md`、`.claude/agents/replica.md`、`.claude/hooks/guard-ops.sh`、`.claude/commands/ops.md`、`ops/`，以及 `.claude/settings.json` 中的 `ldops` 規則、秘密目錄的 `deny` 規則與 `guard-secrets.sh` 的 hook 註冊（`.claude/skills/ops-gateway/` 刪除後還留著註冊，每次工具呼叫都會出現 hook 找不到檔案的錯誤）。狀態目錄可以留著，裡面是稽核紀錄、計畫與核准紀錄（過期後自然無效）。

## 9. 與 `/ship-issue` 整合

同時裝了 agent-team kit 時，`/ship-issue` 會在需要維運的 issue 中自動派 Replica 或 Gin，你只在核准維運步驟時介入。沒裝維運 kit 的專案流程完全不變。

| 時機 | `/ship-issue` 步驟 | 任務標記 | 例子 |
|------|-------------------|----------|------|
| PR 前審查通過後、開 PR 之前 | 第 5.5 步 | `[OPS:pre]` | CI 需要的 secret、CI 變數（PR 一開就會跑 CI） |
| 合併之後 | 第 10.5 步 | `[OPS:post]` | 主機 `.env` 新變數、部署與健康檢查、DNS 記錄 |

- **誰決定要不要維運**：`/ship-issue` 第 0 步以 `.claude/agents/` 的角色標記判斷是否安裝、以 `ldops status` 判斷是否啟用，傳給 architect；architect 依 issue 內容在 `tasks.md` 最後一章寫 `[OPS:<pre|post>][<service-ops|host-ops>]` 任務。
- **你在哪裡被問**：每一份維運計畫照第 4 節的 `/ops` 流程問你核准（L1 整批、L2 逐步），`ldops approve` 仍會跳原生權限提示。核准後主對話派 Agent 執行，結果記在 `handoff.md` 的「## 維運紀錄」與 `audit.jsonl`。
- **角色未啟用**（已安裝、沒有 `ops/<角色>.toml` 或 `enabled = false`）：任務行會附一條完整的單行指令（秘密值從 stdin 或你的檔案讀入，不會寫進指令）。`[OPS:pre]` 會停下等你手動做完並回覆；`[OPS:post]` 已在合併之後，不停下，列在最終報告。
- **失敗**：網關回滾後 `/ship-issue` 停下，不算退回、不退回開發 Agent。`[OPS:pre]` 失敗時不會開 PR。
- **未安裝**（`.claude/agents/` 沒有任何維運角色標記）：architect 不寫 `[OPS]` 任務，第 5.5、10.5 步跳過；新的環境變數只會寫在 `design.md` 的部署備註，由你自行處理。
- 合併後的維運紀錄只寫在 worktree（分支已合併，不另開 commit），移除 worktree 前先看過；稽核以 `ldops audit --run <plan-id>` 為準。
