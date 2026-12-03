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
| Replica | `service-ops` | GitHub、GitLab、Cloudflare、Woodpecker 的設定 | 尚未提供 |

> 讀取（L0）Gin 可以直接做。重啟、部署（L1）與改設定、推送 `.env`（L2）一律要**先由你核准**：Gin 先產出計畫，你在 `/ops` 裡核准（L1 整批、L2 逐步），網關才會執行。禁止的操作（刪 volume、關防火牆等）永遠不執行。Replica 會在之後的版本提供。

## 1. 安裝

不依賴 `agent-team-fullstack`／`agent-team-single-side`，可以單獨安裝，也可以疊在開發 kit 上：

```sh
curl -fsSL https://raw.githubusercontent.com/StevenShih-0402/littleduck-skills/main/install.sh | sh -s -- agent-team-ops
```

裝進專案的檔案：

| 路徑 | 內容 | 重跑 installer 時 |
|------|------|-------------------|
| `.claude/agents/gin.md` | Gin 的 Agent 定義範本（含 `<!-- littleduck-role: host-ops -->`） | 同名檔或同角色標記已存在就略過 |
| `.claude/hooks/guard-ops.sh` | 限制 Gin 的 Bash 只能呼叫 `ldops` | 已存在就略過 |
| `.claude/commands/ops.md` | `/ops` 總指揮：計畫 → 核准 → 執行 | 已存在就略過 |
| `.claude/settings.json` | 範例：`ldops approve` 一律跳出 Claude Code 原生權限提示、禁止改寫狀態目錄 | 已存在就略過（請手動合併，見第 4 節） |
| `.claude/skills/ops-gateway/` | 網關 `bin/ldops`（Python 3.11 以上、只用標準庫） | 每次覆寫更新 |
| `.claude/skills/host-ops/` | Gin 的流程步驟與 playbook（查問題、環境變數比對、強化檢查、一般部署、首次佈署、更新設定） | 每次覆寫更新 |
| `ops/host-ops.example.toml` | 設定檔範例 | 已存在就略過 |
| `docs/ops-agents.md` | 本文件 | 已存在就略過 |

`gin.md` 可以改名，例如改成 `kuro.md`。只要保留角色標記那一行，重跑 installer 就不會再建一份。

## 2. 三種狀態

| 狀態 | 條件 | 行為 |
|------|------|------|
| 未安裝 | 沒跑 `agent-team-ops` | 沒有 Gin |
| 已安裝、未啟用 | 沒有 `ops/host-ops.toml`，或其中 `enabled = false` | Gin 開工第一步跑 `ldops status host-ops`，回報「未啟用」後停下；hook 除了 `ldops status` 全部拒絕 |
| 已啟用 | `ops/host-ops.toml` 存在、內容正確且 `enabled = true` | 只能操作設定檔中 `enabled = true` 的主機 |

設定檔內容有誤時（例：`ssh` 寫成 `root@203.0.113.5`），一律視為未啟用。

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

## 4. 核准流程（`/ops`）

```mermaid
sequenceDiagram
    autonumber
    actor You as 你
    participant Main as 主對話 /ops
    participant Gin
    participant Gw as ldops

    You->>Main: /ops production 部署 1.3.0
    Main->>Gin: 計畫模式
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

- **核准綁定內容**：網關記下每步內容的雜湊。核准之後，只要計畫、上傳的檔案、腳本、秘密檔或主機設定有任何改動，核准就失效。
- **有效期限**：`approval_ttl_minutes`（預設 30 分鐘）內要執行，過期要重新核准。
- **用過即失效**：同一個核准只能執行一次。
- **失敗就回滾**：某步執行失敗或健康檢查失敗時，網關會回滾這一步，再把同一次執行裡已完成的步驟由後往前回滾，然後停下。
- **快照（選用）**：主機設定 `snapshot_before_l2 = true` 時，第一個 L2 步驟前先建 Hetzner 快照（會產生快照費用，範例預設 `false`）。

### 第二道確認：原生權限提示

`ldops approve` 只能由主對話呼叫，Gin 被 hook 擋下。kit 的 `.claude/settings.json` 用 `permissions.ask` 讓每次 `approve` 都再跳一次 **Claude Code 自己的權限提示**，模型無法用自己的判斷取代。如果專案原本就有 `.claude/settings.json`，installer 不會覆寫，請把以下內容合併進去：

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

- **不要用 `bypassPermissions` 執行 Claude Code**：這個模式會跳過 ask 規則，核准提示就不會出現。`ldops doctor` 讀到這個設定、或缺少上面的 ask 規則時都會警告。
- `deny` 擋的是用 Write／Edit 工具改寫狀態目錄（計畫與核准紀錄）。主對話仍然可以用 Bash 寫檔，所以核准紀錄的可信度最終建立在「主對話照 `/ops` 的流程走」與稽核紀錄上。每一筆核准都會留在 `audit.jsonl`。

## 5. 分級與稽核

| 分級 | 例子 | 處理 |
|------|------|------|
| L0 讀取 | `docker compose ps`、`docker compose logs --tail N`、`df -h`、`read_paths` 內的 `cat`、設定檔的 `health` | 直接執行 |
| L1 操作 | `docker compose pull`、`restart`、`up -d`、`app_dir` 內的 `mkdir` | 寫進計畫，你整批核准後執行 |
| L2 變更 | 上傳檔案、推送 `.env`、執行腳本，以及所有比對不到規則的指令 | 寫進計畫（必須附差異、驗證、回滾），你逐步核准後執行 |
| 禁止 | `docker compose down -v`、刪除 volume、`mkfs`、`dd`、刪 `app_dir`、改 `authorized_keys`、關防火牆、`curl … \| sh`、`hcloud server delete` | 永遠拒絕，需要時你手動執行 |

完整規則見 `.claude/skills/ops-gateway/SKILL.md`。設定檔的 `[policy] extra_l2` 只能把指令調嚴，不提供調鬆的選項；L1 也沒有自動核准的設定。

- **遮罩**：輸出中的密碼、token、JWT、私鑰、URL 帳密、Email 都會換成 `‹masked›`；超過 200 行只留頭尾。推送 `.env` 時只顯示變數名稱的增減，不顯示值。
- **狀態目錄**：`$LITTLEDUCK_OPS_STATE`，未設定時用 `~/.local/state/littleduck-ops/<project>/`，放在 repo 外，權限 700。
  - `audit.jsonl`：每次執行、拒絕、存計畫、核准各一筆，只存輸出的雜湊，不存原始輸出與秘密。查看：`.claude/skills/ops-gateway/bin/ldops audit`，只看某份計畫加 `--run <plan-id>`。
  - `plans/<plan-id>.toml`：存下的計畫。
  - `approvals/<plan-id>.json`：核准紀錄。

## 6. 從唯讀版升級

已經裝過唯讀版（沒有 `/ops`）的專案，重跑 `install.sh agent-team-ops` 時：

- `ops-gateway`、`host-ops` 兩個 skill 會更新成新版。
- 新增 `.claude/commands/ops.md`；目標沒有 `.claude/settings.json` 時也會建立。
- 以下三個檔案已存在就**不會被覆寫**，請手動處理：

| 檔案 | 要做的事 |
|------|----------|
| `.claude/agents/gin.md`（或改名後的檔案） | 照新版範本更新 description 與「開工先讀」「邊界」「結束時回報」三段：加入計畫模式／執行模式、不能核准。流程細節在 skill 裡，舊內文不改也能運作，但描述會過時 |
| `.claude/hooks/guard-ops.sh` | 可直接換成新版。舊版也安全：它本來就放行 `run`、`plan show` 並拒絕 `approve`、`plan save`，只是不檢查 plan id 格式，這部分網關會再檢查 |
| `.claude/settings.json` | 合併第 4 節的 `ask`／`deny` 規則 |

另外，要用 `.env` 推送就需要在設定檔加上 `[secrets]`，並建立秘密目錄（第 3 節）。改完跑一次 `ldops doctor`。

## 7. 帳號與主機端建議（由你設定）

網關只能限制 Agent 能下的指令。真正的權限邊界仍是帳號本身：

- **維運專用 SSH 金鑰**：設 passphrase，交給 ssh-agent，與個人金鑰分開。
- **非 root 的 deploy 帳號**：注意加入 `docker` 群組等同 root；要更嚴就改用 rootless Docker，或用 sudoers 只允許特定指令。
- **SSH 限制**：只用金鑰登入、防火牆限制來源 IP、啟用 fail2ban。Gin 的「主機強化檢查」可以幫你確認這些設定。
- **token 最小範圍**：Hetzner token 只給需要的專案；各平台開 MFA。
- **不要用 `bypassPermissions` 執行 Claude Code**：核准流程依賴 Claude Code 的權限提示（見第 4 節）。
- **AI 工具本身的權限**：專案若註冊了 docker MCP，它等同拿到本機 docker（接近 root）。維運 Agent 不使用任何 MCP 碰正式環境；請檢討是否還需要它。

## 8. 停用與移除

- 暫停：把 `ops/host-ops.toml` 的 `enabled` 改成 `false`。
- 移除：刪除 `.claude/agents/gin.md`、`.claude/hooks/guard-ops.sh`、`.claude/commands/ops.md`、`ops/`，以及 `.claude/settings.json` 中的 `ldops` 規則。狀態目錄可以留著，裡面是稽核紀錄、計畫與核准紀錄（過期後自然無效）。
