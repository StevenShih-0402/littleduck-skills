# Design

## Context

- 動機與範圍見 proposal.md。完整的目標架構（四階段）以 SDP-220 附件《多 Agent 開發工作流 V3：加入 replica 與 gin》為準，本 change 只做階段 1。
- 現況：
  - `install.sh` 有兩種 kit（`agent-team-fullstack`、`agent-team-single-side`）。kit 的檔案走「已存在就略過」，角色 skill 依 `install.deps` 的 kit 列安裝。
  - Agent 範本的略過規則是「目標 `.claude/agents/` 在安裝前已有任何 `*.md`，就整組不建立」（`has_agent_definitions`）。這條規則會讓已裝 kit 的專案永遠裝不進 gin。
  - 既有 hook `guard-write-scope.sh` 以角色為參數，讀 hook JSON 的 `tool_input`，放行 exit 0、拒絕 exit 2。它管不到 Bash。
- 限制：
  - 網關要能在任何專案直接跑，不能要求 `pip install`，所以用 Python 3.11 以上與標準庫的 `tomllib`。本機是 3.12。
  - 測試依 CLAUDE.md 用 pytest。本機沒裝 pytest，有 `uvx`，以 `uvx pytest` 執行。網關執行期不依賴 pytest。
  - 子 Agent 不能用 AskUserQuestion。核准機制屬於階段 2，本階段不碰。

## Goals / Non-Goals

**Goals:**

- 建立階段 2～4 會沿用的網關骨架：設定載入、分級、遮罩、稽核、SSH 執行。之後只需加子指令與服務規則，不必改架構。
- 每一層都 fail closed：
  - hook 只放行 `ldops` 的 Agent 子指令。
  - 網關未啟用時拒絕。
  - 比對不到規則的指令算 L2，本階段一律不執行 L2。
- installer 改為依角色略過，同時讓既有專案重跑 fullstack／single-side 的結果不變。

**Non-Goals:**

- 不做核准、計畫檔、`run`／`put`／`env push`、`/ops` 指令，不改 `/ship-issue`。
- 不做外部服務（GitHub／GitLab／Cloudflare／Woodpecker）的分級規則與 `service-ops`。網關的 `status service-ops` 只依設定檔回報。
- 不做主機端網關，不做排程巡檢。

## Decisions

### D1. 唯讀查詢的完整路徑

```mermaid
sequenceDiagram
    autonumber
    participant Gin
    participant Hook as guard-ops.sh
    participant Gw as ldops
    participant Audit as audit.jsonl
    participant Host as 正式主機

    Gin->>Hook: Bash「ldops read production -- …」
    Note over Hook: 只放行 ldops 的 Agent 子指令<br/>拒絕串接與重導向
    Hook->>Gw: status host-ops --check
    Gw-->>Hook: 已啟用
    Hook-->>Gin: exit 0 放行
    Gin->>Gw: read production -- docker compose ps
    Gw->>Gw: 載入設定、分級
    alt 分級不是 L0
        Gw->>Audit: 記錄拒絕
        Gw-->>Gin: 拒絕並回報分級
    else L0
        Gw->>Host: ssh BatchMode 執行 argv
        Host-->>Gw: 原始輸出
        Gw->>Gw: 遮罩、截斷
        Gw->>Audit: 記錄雜湊與結果
        Gw-->>Gin: 遮罩後輸出
    end
```

依據：`agent-team-ops/.claude/hooks/guard-ops.sh`、`.claude/skills/ops-gateway/lib/ldops_gateway/`（本 change 新增）。

### D2. 網關的程式結構：薄啟動檔加套件

- `bin/ldops` 是可執行的 Python 啟動檔。它把同 skill 的 `lib/` 加進 `sys.path`，再呼叫 `ldops_gateway.cli.main()`。
- 邏輯拆成單一職責的模組：

  | 模組 | 職責 |
  |------|------|
  | `config.py` | 讀與驗證 TOML，產生 `RoleConfig`／`HostConfig` dataclass |
  | `tiers.py` | `Tier` 列舉與 `TierClassifier`：規則表、`extra_l2`、路徑規則 |
  | `masking.py` | `Masker`：規則清單逐條套用、截斷 |
  | `audit.py` | `AuditLog`：寫入與讀取 JSONL、決定狀態目錄 |
  | `runners.py` | `SshRunner`、`LocalRunner`：實際執行並回傳 `RunResult` |
  | `commands/*.py` | 每個子指令一個類別，共用 `Command` 介面 |
  | `cli.py` | argparse 分派 |

- 為什麼這樣拆：
  - 子指令用 Command pattern。階段 2 會加 `plan`／`approve`／`run`，到時只需新增類別，不必改分派以外的程式（開放封閉）。
  - 執行者抽成 `Runner` 介面。測試注入假的 `ssh`（PATH 上的假腳本）就能驗證引號與參數，不必真的連主機。
  - 遮罩與分級都是「規則表加引擎」，表驅動測試能直接對規則表逐列驗證。
- 替代方案是單一大檔 `ldops`。安裝最簡單，但 pytest 匯入不便，到階段 3 會超過千行，所以不採用。

### D3. 分級規則：比對 argv 前綴，不比對字串

- 規則以「argv 前綴加條件」表示，例：`("docker","compose","logs")` 必須帶 `--tail`。比對的是經 `shlex` 拆好的 argv，不做字串的 regex 比對，避免 `docker compose ps; reboot` 這類字串被誤判成 L0。網關本身也不經 shell 解析 Agent 傳來的 argv。
- 判定順序：先比對禁止清單；再看 `extra_l2`，命中就把分級拉高；然後比對 L0、L1 規則；都比對不到算 L2。最後取「規則分級」與「`extra_l2` 分級」較嚴的一級。
- `ls`／`cat`／`tail` 的路徑先用 `posixpath.normpath` 正規化再比對 `read_paths`／`deny_paths`。`~` 依遠端帳號的家目錄解讀，只做前綴比對，`deny_paths` 內的 `~/.ssh` 用 `~` 前綴比對。路徑規則失敗時直接拒絕，不降級。
- `docker compose` 的 `-f <compose_file>` 由網關依設定自動補上。Agent 寫 `docker compose ps` 就好，比對時忽略 `-f` 參數。

### D4. SSH 執行與引號

- 網關執行 `ssh -o BatchMode=yes -o ConnectTimeout=10 <alias> -- <remote>`，其中 `remote = "cd " + quote(app_dir) + " && " + " ".join(shlex.quote(a) for a in argv)`。`&&` 由網關產生，不來自 Agent。
- `ssh` 欄位只接受別名：不含 `@`、`/`，也不是 IP 字面值。連線帳號、金鑰與 IP 一律放在 `~/.ssh/config`，設定檔進版控也沒有風險。

### D5. env check 不讓值離開主機

- 遠端執行固定的 `sed -n 's/^\(export \)\{0,1\}\([A-Za-z_][A-Za-z0-9_]*\)=.*/\2/p' <env_file>`，主機只回傳變數名稱。
- 這條指令由網關組出，不經 Agent。`env_file` 雖然在 `deny_paths` 內，Agent 的 `cat` 會被拒，但 `env check` 是網關自己的內建操作，不受影響。
- 替代方案是把整份檔案 `cat` 回本機再解析。這樣值會經過網路與網關記憶體，所以不採用。

### D6. 遮罩

- 規則依序套用：私鑰區塊 → JWT → 平台 token 前綴 → `Authorization`／`Bearer` → 敏感變數名的值（`NAME=value`、`NAME: value`、JSON `"NAME": "value"`）→ URL 的 `user:pass@` → Email。
- 遮罩後若超過 200 行，保留前 100 行與後 100 行，中間插入 `‹省略 N 行›`。
- 稽核只存原始輸出的 SHA-256。遮罩後的輸出不寫進狀態目錄，「保存 30 天」留到階段 2 的 run 目錄再做。

### D7. 狀態目錄與 project 名稱

- 狀態目錄是 `$LITTLEDUCK_OPS_STATE`，未設定時用 `~/.local/state/littleduck-ops/<project>/`。`<project>` 取設定檔的 `project` 欄位，必填，限 `[a-z0-9-]`，避免路徑穿越。
- 專案根目錄依序取：`$CLAUDE_PROJECT_DIR`，再來是由 `bin/ldops` 位置往上四層推回。測試用 `LDOPS_PROJECT_DIR` 覆寫。

### D8. hook 判斷啟用時委派給網關

- `guard-ops.sh` 不自己解析 TOML，而是呼叫 `<專案>/.claude/skills/ops-gateway/bin/ldops status <role> --check`，用結束碼判斷。TOML 只由網關解析一次，避免 bash 與 Python 兩份解析結果不一致。
- 網關不存在或執行失敗時視為未啟用（fail closed）。
- 先用字元黑名單擋掉 `; & | $ ` < >`、反引號與換行，再用 `read -ra` 拆字，比對開頭是三種合法呼叫形式之一，子指令在白名單內。
- 白名單預先包含階段 2 的 `plan show`、`run`，以及階段 3 的 `secret check`。這些子指令本階段由網關回報「尚未提供」，以後擴充時不必改專案裡已裝、不會被覆寫的 hook。

### D9. installer：依角色略過，保留無標記相容規則

```mermaid
flowchart TD
    %% 宣告區
    Start(["kit 的一份 Agent 範本"])
    SameName{"目標有同名檔？"}
    SameRole{"安裝前已有同角色標記？"}
    IsCore{"屬於核心 kit？"}
    HasUnmarked{"安裝前有無標記的定義？"}
    SkipName(["略過：已存在"])
    SkipRole(["略過：角色已定義"])
    SkipLegacy(["略過：有無標記的舊定義"])
    Create(["建立範本"])

    %% 連線區
    Start ==> SameName
    SameName -- "是" --> SkipName
    SameName == "否" ==> SameRole
    SameRole -- "是" --> SkipRole
    SameRole == "否" ==> IsCore
    IsCore -- "否：agent-team-ops" --> Create
    IsCore == "是" ==> HasUnmarked
    HasUnmarked -- "是" --> SkipLegacy
    HasUnmarked == "否" ==> Create
```

依據：`install.sh` 的 `install_kit`（本 change 修改）。

- 「安裝前」的快照在迴圈開始前取得，和現行 `had_agents` 同理：迴圈中建立的範本不能影響其他範本的判斷。
- 為什麼保留無標記規則：已上線的專案改名後的 Agent 都沒有標記。只看角色的話，重跑 fullstack 會多建出一整套範本，破壞既有 spec 情境。新規則讓舊專案行為不變，而新裝的專案（有標記）可以逐一補裝缺少的角色。
- `agent-team-ops` 不受無標記規則限制：它的角色是新的，沒有任何舊定義可能代表它。
- 角色標記的格式固定為 `<!-- littleduck-role: <role> -->`，installer 用 `grep -h -o` 取出值。

### D10. 新 kit 在 installer 內的位置

- `KIT_NAMES` 加入 `agent-team-ops`，沿用 `install_kit` 加 `kit_skills`：`install.deps` 新增一列 `agent-team-ops: skill:ops-gateway skill:host-ops`。
- ops kit 沒有 `CLAUDE.md`，不呼叫 `install_claude_md`。
- `all` 會照常複製全部 skill（含 `ops-gateway`、`host-ops`）。沒有 Agent、hook 與設定檔時它們不會被觸發，不另寫排除邏輯。

### D11. 已確認的使用者決策寫進範例與文件

- `[secrets] source = "dir"`：本階段沒有讀取秘密的程式，只在範例與文件中定下格式。
- L1 一律核准：範例的 `[policy]` 只有 `extra_l2`，不提供 `auto_l1` 這類放鬆選項。文件明寫「設定只能調嚴」。
- `snapshot_before_l2 = false`。

## Risks / Trade-offs

- [Agent 自己把 `ldops` 換成別的程式，例如在 PATH 放同名檔] → Agent 沒有 Write／Edit，Bash 也只能呼叫 `ldops`，無法建立檔案。合法形式中的相對與絕對路徑都指向專案內的網關。純名稱 `ldops` 依 PATH 解析，文件建議用相對路徑形式。
- [字元黑名單漏掉某種 shell 語法] → 黑名單包含 `$`、`&`、反引號、重導向與換行，等於封住所有展開與串接。`read -ra` 拆字後再白名單比對子指令。網關自己不經 shell 執行 Agent 給的 argv，且只執行 L0。測試逐項涵蓋附件列出的繞過手法。
- [遮罩規則漏掉某種秘密格式] → 本階段只開放 L0 唯讀，輸出量受 `--tail` 與截斷限制。稽核不存原始輸出。遮罩規則用 fixture 驗證，發現新格式時加一列規則與一筆 fixture。
- [`docker` 群組等同 root，SSH 帳號權限過大] → 屬於主機設定，由 `docs/ops-agents.md` 的帳號建議與主機強化 playbook 提醒，網關無法替代。
- [無標記相容規則讓舊專案無法「只補裝缺的核心角色」] → 行為與現況相同，沒有退步。文件說明手動在既有定義加標記後即可逐角色補裝。
- [`hcloud server describe` 的輸出可能含 IP] → IP 不屬於秘密，不遮罩。Email 與 token 照遮。

## Migration Plan

- 既有專案：重跑 `agent-team-fullstack`／`agent-team-single-side`，行為不變。想加 Gin 就另跑 `agent-team-ops`，複製範例設定、設 `enabled = true`、跑 `ldops doctor`。
- 回滾：刪除專案內的 `.claude/agents/gin.md`、`.claude/hooks/guard-ops.sh`、`ops/`，或把設定改成 `enabled = false`，即完全停用。狀態目錄可以留著。

## 執行驗證觀察點

本 repo 是 skill 庫，沒有常駐服務。觀察點都是指令：

| 觀察點 | 指令 | 預期 |
|------|------|------|
| 網關測試 | `uvx pytest tests/ops-gateway` | 全數通過 |
| hook 測試 | `bash tests/agent-team-ops/guard-ops.test.sh` | 全數通過 |
| installer 測試 | `bash tests/install.test.sh` | 全數通過（含既有情境） |
| 未啟用回報 | 空專案裝 `agent-team-ops` 後執行 `.claude/skills/ops-gateway/bin/ldops status host-ops` | 輸出「未啟用」與啟用步驟 |

實機驗收（在 user 的 Hetzner 主機上，由 user 執行）：

- 列出 compose 狀態、取得遮罩過的 log、比對出 `.env` 缺少的變數名稱。
- Agent 直接下 `ssh` 會被擋。
- `audit.jsonl` 每步都有一筆紀錄，且沒有任何秘密值。

## 變異測試目標

`tiers.py`（分級與路徑規則）與 `masking.py`。這兩者錯了會直接放行危險指令或洩漏秘密。

## Open Questions

- `ldops doctor` 檢查 `bypassPermissions` 時，要不要一併讀 `~/.claude/settings.json`（使用者層級）？目前只讀專案層級的 `.claude/settings.json` 與 `settings.local.json`。這不影響 spec，實作時可以補。
