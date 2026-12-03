# 維運 Agent 導入（選用）

> 由 littleduck-skills 的 `install.sh agent-team-ops` 建立。本檔已存在時 installer 不覆寫。

維運 Agent 負責代替你在主機與外部服務之間切換、複製貼上指令。它們**只透過網關 `ldops`** 碰外部系統，網關負責：

- 判斷是否啟用
- 為每個指令分級
- 遮罩輸出
- 留下稽核紀錄

| Agent | 角色 | 負責 | 本版本 |
|-------|------|------|--------|
| Gin | `host-ops` | 正式環境主機：容器狀態、log、環境變數名稱比對、主機強化檢查、Hetzner 主機資訊 | **只讀** |
| Replica | `service-ops` | GitHub、GitLab、Cloudflare、Woodpecker 的設定 | 尚未提供 |

> **本版本只讀**。網關只執行 L0（讀取）指令，L1（重啟、部署）與 L2（改設定、推送 .env）都會被拒絕。需要變更時，Gin 會列出計畫，並附上給你手動執行的單行指令。核准與執行流程、`/ops` 指令、Replica 會在之後的版本提供。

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
| `.claude/skills/ops-gateway/` | 網關 `bin/ldops`（Python 3.11 以上、只用標準庫） | 每次覆寫更新 |
| `.claude/skills/host-ops/` | Gin 的流程步驟與三個唯讀 playbook | 每次覆寫更新 |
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

3. **設定 Hetzner（選填）**：主機有 `[hosts.<名稱>.hetzner]` 時，先在 shell 匯出 `token_env` 指定的環境變數（例：`HCLOUD_TOKEN`），並安裝 `hcloud` CLI。

4. **檢查**：

   ```sh
   .claude/skills/ops-gateway/bin/ldops doctor
   ```

   每一項會顯示 ✓ 或 ✗，有 ✗ 時結束碼非 0。只檢查已啟用主機需要的項目：
   - Python 版本
   - `ssh`、`hcloud` 指令
   - 環境變數是否已設（不顯示值）
   - SSH 能否以 BatchMode 連上，`app_dir` 是否存在

5. **試用**：在 Claude Code 對 Gin 說「看 production 最近 30 分鐘的 api log」或「比對 production 的環境變數」。

## 4. 分級與稽核

| 分級 | 例子 | 本版本 |
|------|------|--------|
| L0 讀取 | `docker compose ps`、`docker compose logs --tail N`、`df -h`、`read_paths` 內的 `cat`、設定檔的 `health` | 執行 |
| L1 操作 | `docker compose pull`、`restart`、`up -d` | 拒絕，列入計畫 |
| L2 變更 | 改設定、上傳檔案、推送 `.env`，以及所有比對不到規則的指令 | 拒絕，列入計畫 |
| 禁止 | `docker compose down -v`、刪除 volume、`mkfs`、`dd`、刪 `app_dir`、改 `authorized_keys`、關防火牆、`curl … \| sh`、`hcloud server delete` | 永遠拒絕，需要時你手動執行 |

完整規則見 `.claude/skills/ops-gateway/SKILL.md`。設定檔的 `[policy] extra_l2` 只能把指令調嚴，不提供調鬆的選項。L1 操作在之後的版本也會一律要求你核准。

- **遮罩**：輸出中的密碼、token、JWT、私鑰、URL 帳密、Email 都會換成 `‹masked›`；超過 200 行只留頭尾。
- **稽核紀錄**：每次執行或拒絕寫一筆 JSONL 到 `$LITTLEDUCK_OPS_STATE/audit.jsonl`，未設定時寫到 `~/.local/state/littleduck-ops/<project>/audit.jsonl`。紀錄放在 repo 外，只存輸出的雜湊，不存原始輸出與秘密。查看方式：`.claude/skills/ops-gateway/bin/ldops audit`。

## 5. 帳號與主機端建議（由你設定）

網關只能限制 Agent 能下的指令。真正的權限邊界仍是帳號本身：

- **維運專用 SSH 金鑰**：設 passphrase，交給 ssh-agent，與個人金鑰分開。
- **非 root 的 deploy 帳號**：注意加入 `docker` 群組等同 root；要更嚴就改用 rootless Docker，或用 sudoers 只允許特定指令。
- **SSH 限制**：只用金鑰登入、防火牆限制來源 IP、啟用 fail2ban。Gin 的「主機強化檢查」可以幫你確認這些設定。
- **token 最小範圍**：Hetzner token 只給需要的專案；各平台開 MFA。
- **不要用 `bypassPermissions` 執行 Claude Code**：之後版本的核准流程依賴 Claude Code 的權限提示。`ldops doctor` 讀到這個設定會發出警告。
- **AI 工具本身的權限**：專案若註冊了 docker MCP，它等同拿到本機 docker（接近 root）。維運 Agent 不使用任何 MCP 碰正式環境；請檢討是否還需要它。

## 6. 停用與移除

- 暫停：把 `ops/host-ops.toml` 的 `enabled` 改成 `false`。
- 移除：刪除 `.claude/agents/gin.md`、`.claude/hooks/guard-ops.sh`、`ops/`。狀態目錄可以留著，裡面是稽核紀錄。
