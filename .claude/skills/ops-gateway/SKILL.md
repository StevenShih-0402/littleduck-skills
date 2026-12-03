---
name: ops-gateway
description: 維運網關 ldops 的使用說明：維運 Agent 碰正式環境與外部服務的唯一通道，負責啟用判定、指令分級（L0／L1／L2／禁止）、唯讀執行、環境變數名稱比對、輸出遮罩與稽核紀錄。本版本只執行 L0。Use when a maintenance agent (host-ops role) needs to observe a host, or the user asks how ldops classifies, masks or audits commands.
---

# Skill: ops-gateway（維運網關 ldops）

維運 Agent 不直接下指令，**只能呼叫 `ldops`**。這由 hook `guard-ops.sh` 強制：Bash 只放行 `ldops` 的 Agent 子指令，拒絕串接與重導向。

網關會做四件事：

1. 依專案 `ops/<角色>.toml` 判斷是否啟用。
2. 對指令重新分級。
3. 遮罩輸出。
4. 寫稽核紀錄。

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
| `doctor` | 全部 | 只檢查**已啟用**目標需要的條件：Python 版本、`ssh`／`hcloud`、環境變數名稱是否已設、SSH 別名能否以 BatchMode 連上、`bypassPermissions` 警告 |
| `read <主機> -- <指令…>` | 維運 Agent | 只執行 **L0**。主機指令經 SSH 在 `app_dir` 執行。`docker compose` 會自動套用設定檔的 `compose_file`。`hcloud server describe` 在本機對設定的 server 執行 |
| `env check <主機>` | 維運 Agent | 比對 repo 內 `env_template` 與主機 `env_file` 的**變數名稱**。主機端只回傳名稱，值不離開主機 |
| `audit [--role R] [--limit N]` | 全部 | 印出稽核紀錄 |
| `plan`、`approve`、`run`、`put`、`env push`、`secret check` | — | **本版本尚未提供**，回報「尚未提供」並以結束碼 2 結束 |

設定檔不存在、`enabled = false` 或內容有誤時，除了 `status` 與 `doctor` 一律拒絕（fail closed）。主機停用或不存在時同樣拒絕。

## 分級

比對的是拆好的 argv，不是字串。比對不到任何規則的指令**一律 L2**。設定檔 `[policy] extra_l2` 只能把指令調嚴，不能調鬆。

| 分級 | 主機指令（內建規則） | 本版本 |
|------|------|------|
| L0 讀取 | `docker compose ps`／`images`、`docker compose logs --tail N`（不可 `-f`）、`docker ps`、`docker stats --no-stream`、`docker inspect --format`（不含 Env 等欄位）、`systemctl status`／`is-active`／`is-enabled`、`journalctl -u <unit> -n N`、`df`、`free`、`uptime`、設定檔 `health` 列出的指令、`ls`／`cat`／`tail` 讀 `read_paths` 內且不在 `deny_paths` 的路徑、`hcloud server describe` | `read` 執行 |
| L1 操作 | `docker compose pull`／`restart`／`start`／`up -d`、`app_dir` 內的 `mkdir`、`hcloud server create-image` | 拒絕：需要核准流程 |
| L2 變更 | 其餘一切，例：`docker compose down`、`rm`、`chmod`、`systemctl restart` | 拒絕：需要核准流程 |
| 禁止 | `docker compose down -v`、刪除 docker volume、`mkfs`、`dd`、刪除 `app_dir` 或其上層、修改 `authorized_keys`、關閉或清空防火牆、`curl … \| sh`、`hcloud server delete`／`rebuild` | 永遠拒絕，由 user 手動執行 |

被拒絕的步驟要寫進計畫，附上給 user 手動執行的完整單行指令。不要換一種寫法重試。

## 遮罩

所有輸出交給 Agent 前，以下內容都會換成 `‹masked›`：

- 名稱含 `SECRET`、`TOKEN`、`PASS`、`KEY`、`DSN`、`DATABASE_URL` 的變數值
- `Authorization`／`Bearer` 的值、JWT、私鑰區塊
- `ghp_`／`github_pat_`／`glpat-` 等平台 token
- URL 裡的 `帳號:密碼@`、Email

輸出超過 200 行時只留頭尾各 100 行。**不要嘗試還原遮罩的內容。**

## 稽核紀錄

- 每次執行或拒絕都寫一筆 JSONL 到 `$LITTLEDUCK_OPS_STATE/audit.jsonl`。未設定這個環境變數時，寫到 `~/.local/state/littleduck-ops/<project>/audit.jsonl`。這個位置在 repo 之外，目錄權限 700、檔案權限 600。
- 每筆紀錄的欄位：時間、專案、角色、子指令、目標、argv（已遮罩）、分級、執行或拒絕、結束碼、耗時、原始輸出的 SHA-256。**不存原始輸出與秘密。**

## 設定檔

設定檔是 `ops/host-ops.toml`，範例見 `ops/host-ops.example.toml`，只放「去哪裡、能做什麼」：

- `ssh` 只能寫 `~/.ssh/config` 的 Host 別名，寫成帳號、IP 或路徑會被拒絕。
- token 只寫環境變數名稱（`token_env`）。
- `project` 決定狀態目錄名稱，只能用小寫英數與連字號。
