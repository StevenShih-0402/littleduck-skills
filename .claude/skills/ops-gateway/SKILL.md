---
name: ops-gateway
description: 維運網關 ldops 的使用說明：維運 Agent 碰正式環境與外部服務的唯一通道，負責啟用判定、指令分級（L0／L1／L2／禁止）、唯讀執行、環境變數名稱比對、計畫收件與核准（L1 整批、L2 逐步、雜湊綁定、有效期、用過即失效）、執行與回滾、輸出遮罩與稽核紀錄。Use when a maintenance agent (host-ops role) needs to observe or change a host, the main conversation saves or approves an ops plan, or the user asks how ldops classifies, approves, masks or audits commands.
---

# Skill: ops-gateway（維運網關 ldops）

維運 Agent 不直接下指令，**只能呼叫 `ldops`**。這由 hook `guard-ops.sh` 強制：Bash 只放行 `ldops` 的 Agent 子指令，拒絕串接與重導向。

網關會做五件事：

1. 依專案 `ops/<角色>.toml` 判斷是否啟用。
2. 對指令重新分級。
3. L1／L2 只在 user 核准後執行，且核准綁定步驟內容。
4. 遮罩輸出。
5. 寫稽核紀錄。

安全不靠 Agent 自律。

## 呼叫方式

在專案根目錄執行，以下三種寫法都可以（hook 只認這三種）：

```bash
.claude/skills/ops-gateway/bin/ldops <子指令> …      # 建議
"<專案絕對路徑>"/.claude/skills/ops-gateway/bin/ldops <子指令> …
ldops <子指令> …                                   # 需自行把 bin/ 放進 PATH
```

需要 Python 3.11 以上，只用標準庫。

## 子指令

| 子指令 | 誰用 | 用途 |
|--------|------|------|
| `status <host-ops\|service-ops>` | 全部 | 回報是否啟用、可用與停用的目標；`--check` 只以結束碼回答（hook 使用） |
| `doctor` | 全部 | 只檢查**已啟用**目標需要的條件：Python 版本、`ssh`／`hcloud`、環境變數名稱是否已設、SSH 別名能否以 BatchMode 連上、秘密目錄在 repo 外且存在、`bypassPermissions` 與缺少 `ldops approve` ask 規則的警告 |
| `read <主機> -- <指令…>` | 維運 Agent | 只執行 **L0**。主機指令經 SSH 在 `app_dir` 執行。`docker compose` 會自動套用設定檔的 `compose_file`。`hcloud server describe` 在本機對設定的 server 執行 |
| `env check <主機>` | 維運 Agent | 比對 repo 內 `env_template` 與主機 `env_file` 的**變數名稱**。主機端只回傳名稱，值不離開主機 |
| `plan save <計畫檔>` | **主對話** | 收件檢查（見下方「計畫」），合格才存進狀態目錄並回傳 plan id；不合格整份拒收、列出所有問題 |
| `plan show <plan-id>` | 全部 | 列出每步的分級、做什麼、verify、rollback 與核准狀態 |
| `approve <plan-id> --tier L1` | **主對話** | 整批核准所有 L1 步驟 |
| `approve <plan-id> --step <id>` | **主對話** | 核准單一步驟；**L2 只能這樣逐步核准**。L0（不需要）與禁止步驟不能核准 |
| `run <plan-id> [--step <id>]` | 維運 Agent（執行模式） | 依序執行已核准的步驟；任一步失敗就回滾並停下 |
| `put <plan-id> <step-id>`、`env push <plan-id> <step-id>` | 網關內部 | 只執行一個 action 相符的已核准步驟，和 `run` 走同一條核准檢查 |
| `audit [--role R] [--limit N] [--run <plan-id>]` | 全部 | 印出稽核紀錄；`--run` 只列某份計畫 |
| `secret check` | — | **本版本尚未提供**，回報「尚未提供」並以結束碼 2 結束 |

設定檔不存在、`enabled = false` 或內容有誤時，除了 `status` 與 `doctor` 一律拒絕（fail closed）。主機停用或不存在時同樣拒絕。

## 分級

比對的是拆好的 argv，不是字串。比對不到任何規則的指令**一律 L2**。設定檔 `[policy] extra_l2` 只能把指令調嚴，不能調鬆。

| 分級 | 主機指令（內建規則） | 處理 |
|------|------|------|
| L0 讀取 | `docker compose ps`／`images`、`docker compose logs --tail N`（不可 `-f`）、`docker ps`、`docker stats --no-stream`、`docker inspect --format`（不含 Env 等欄位）、`systemctl status`／`is-active`／`is-enabled`、`journalctl -u <unit> -n N`、`df`、`free`、`uptime`、設定檔 `health` 列出的指令、`ls`／`cat`／`tail` 讀 `read_paths` 內且不在 `deny_paths` 的路徑、`hcloud server describe` | `read` 直接執行；計畫中不需核准 |
| L1 操作 | `docker compose pull`／`restart`／`start`／`up -d`、`app_dir` 內的 `mkdir`、`hcloud server create-image` | 寫進計畫，user 整批核准後由 `run` 執行 |
| L2 變更 | 其餘一切，例：`docker compose down`、`rm`、`chmod`、`systemctl restart`；以及 `put`、`env-push`、`script` 步驟 | 寫進計畫（須有 diff、verify、rollback），user 逐步核准後由 `run` 執行 |
| 禁止 | `docker compose down -v`、刪除 docker volume、`mkfs`、`dd`、刪除 `app_dir` 或其上層、修改 `authorized_keys`、關閉或清空防火牆、`curl … \| sh`、`hcloud server delete`／`rebuild` | 永遠拒絕，由 user 手動執行 |

`read` 拒絕 L1／L2 時，把那一步寫進計畫；禁止的動作只能附上給 user 手動執行的完整單行指令。不要換一種寫法重試。

## 計畫

計畫是 TOML，每一步一個 `[[steps]]`：

```toml
[[steps]]
id = "s2"                        # 英數、底線、連字號；同一份計畫內不重複
target = "production"            # 已啟用的主機
action = "put"                   # exec（預設）、put、env-push
tier = "L2"                      # Agent 的判斷；網關重新分級後取較嚴的一級
src = "deploy/docker-compose.prod.yml"   # put：專案內的檔案
dest = "docker-compose.prod.yml"         # put：app_dir 內、不在 deny_paths
diff = "新檔：api 服務"           # L2 必填：會改變什麼（秘密只寫名稱）
verify = ["ls", "docker-compose.prod.yml"]   # 必須是 L0；L2 必填
rollback = "restore"             # argv、"restore"（只限 put／env-push）、兩者組成的清單，或 "none"（要加 rollback_note）
why = "首次佈署"
```

| action | 欄位 | 分級 | 執行方式 |
|--------|------|------|----------|
| `exec` | `command`（argv） | 依內建規則 | 經 SSH 在 `app_dir` 執行 |
| `exec` | `script`（專案內路徑）＋ `script_sha256`，選填 `args` | 至少 L2 | 收件與執行時都重算雜湊，不符就拒絕；內容經 stdin 交給 `bash -s` |
| `put` | `src`、`dest` | L2 | 內容經 stdin 上傳；原檔備份為 `<dest>.ldops-bak-<plan-id>` |
| `env-push` | —（來源固定為 `<secrets.path>/<主機>.env`） | L2 | 推到主機 `env_file`（權限 600），原檔同樣備份；**輸出只列變數名稱的增減，不含值** |

`plan save` 收件檢查，任一項不合格就整份拒收：TOML 與欄位合法、`target` 是已啟用的主機、沒有禁止步驟、`put`／`script` 路徑合規、腳本雜湊相符、秘密目錄在 repo 外、L2 有 `diff`／`verify`／`rollback`、`verify` 都是 L0、`rollback` 不是禁止。

## 核准

- 核准紀錄存每步的**內容雜湊**、核准時間、到期時間（`approval_ttl_minutes`，預設 30）與使用時間。
- 雜湊涵蓋：步驟的所有欄位、主機的 `ssh`／`app_dir`／`compose_file`／`env_file`、步驟引用的檔案內容（腳本、上傳來源、秘密檔）。其中任一個在核准後被改，核准就失效。
- `run` 在執行某步**之前**把它的核准標為已用：同一核准只能用一次，中斷後要重新核准。
- L1 可以整批核准，L2 只能逐步核准；沒有任何「自動核准」設定。
- `approve` 只能由主對話在 user 同意後呼叫。kit 的 `.claude/settings.json` 以 `permissions.ask` 讓 Claude Code 每次都跳原生權限提示，**不要用 `bypassPermissions`**。

## 執行

`run` 對每一步依序做：

1. 檢查核准，並把核准標為已用。L0 步驟不需要核准。
2. 主機設定 `snapshot_before_l2 = true` 時，在本次執行中該主機的第一個 L2 步驟前，先跑 `hcloud server create-image`。快照失敗就停下。
3. 執行步驟。
4. 執行 `verify`。

步驟本身或 `verify` 失敗時：

1. 先執行該步的 `rollback`。
2. 再把**本次 `run` 已完成的步驟由後往前**逐一回滾。
3. 停下，後面的步驟都不執行。

核准被拒或快照失敗發生在執行之前，只停下，不回滾已完成的步驟。

`rollback` 的寫法：

| 寫法 | 意思 |
|------|------|
| `["docker", "compose", "stop"]` | 執行一個指令 |
| `"restore"` | 還原上傳前的備份；原檔本來不存在時改為刪除新建的檔案（只限 put／env-push） |
| `["restore", ["docker", "compose", "up", "-d"]]` | 依序執行多個動作，例：還原舊 compose 後重新拉起上一版 |
| `"none"` ＋ `rollback_note` | 無法回滾，說明原因 |

回滾只涵蓋同一次 `run`，所以部署類計畫要整份 `run`，不要拆成多次 `--step`。

## 遮罩

所有輸出交給 Agent 前，以下內容都會換成 `‹masked›`：

- 名稱含 `SECRET`、`TOKEN`、`PASS`、`KEY`、`DSN`、`DATABASE_URL` 的變數值
- `Authorization`／`Bearer` 的值、JWT、私鑰區塊
- `ghp_`／`github_pat_`／`glpat-` 等平台 token
- URL 裡的 `帳號:密碼@`、Email

輸出超過 200 行時只留頭尾各 100 行。**不要嘗試還原遮罩的內容。**

## 稽核紀錄

- 每次執行或拒絕都寫一筆 JSONL 到 `$LITTLEDUCK_OPS_STATE/audit.jsonl`。未設定這個環境變數時，寫到 `~/.local/state/littleduck-ops/<project>/audit.jsonl`。這個位置在 repo 之外，目錄權限 700、檔案權限 600。
- 每筆紀錄的欄位：時間、專案、角色、子指令、目標、argv（已遮罩）、分級、決定（executed／refused／saved／approved）、結束碼、耗時、原始輸出的 SHA-256，以及計畫相關的 `plan_id`、`step_id`、`approval_sha256`。**不存原始輸出與秘密**；上傳內容經 stdin 傳送，不會出現在 argv。
- 計畫與核准也存在同一個狀態目錄：`plans/<plan-id>.toml`、`approvals/<plan-id>.json`。

## 設定檔

設定檔是 `ops/host-ops.toml`，範例見 `ops/host-ops.example.toml`，只放「去哪裡、能做什麼」：

- `ssh` 只能寫 `~/.ssh/config` 的 Host 別名，寫成帳號、IP 或路徑會被拒絕。
- token 只寫環境變數名稱（`token_env`）。
- 秘密值放在 `[secrets] path` 指的 repo 外目錄，每台主機一份 `<主機>.env`。
- `project` 決定狀態目錄名稱，只能用小寫英數與連字號。
