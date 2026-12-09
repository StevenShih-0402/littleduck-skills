# Design

## Context

- `guard-ops.sh` 掛在 `gin.md`／`replica.md` 的 frontmatter，只對這兩個 Agent 的 `Bash` 生效。主對話與開發 Agent 沒有任何限制，維運 Agent 的 `Read`／`Grep`／`Glob` 也沒有。
- 網關 `ldops` 是 Python 程序，內部用 `subprocess` 呼叫 `ssh`（`runners.py`）。它不經過 Claude Code 的工具層，所以工具層的 hook 與 `permissions.deny` 擋不到它，也不該擋到它。
- `install.sh` 對 kit 檔案一律「已存在就略過」。四個已安裝專案（mygo_v2_anon、littleduck_website、luke、code_city）都已有 `.claude/settings.json`，照現況重裝拿不到新規則。
- 秘密的預設位置：SSH 金鑰在 `~/.ssh/`（`IdentityFile` 由 `~/.ssh/config` 指定），`.env` 與 `services.env` 在 `[secrets] path`，文件建議 `~/.config/littleduck/secrets/<project>/`。

## Goals / Non-Goals

**Goals:**

- 主對話與所有 subagent 都不能用檔案工具讀寫 `~/.ssh/` 與秘密目錄。
- 主對話與所有 subagent 都不能用 `Bash` 直接執行 `ssh`、`scp`、`sftp`、`rsync`、`ssh-add`，`ldops` 不受影響。
- 已安裝的專案重跑 installer 就能拿到新規則，不必手動合併。
- 寫清楚 hook 的極限，並給出「真正拿不到金鑰」的做法。

**Non-Goals:**

- 不改 `guard-ops.sh` 的規則（維運 Agent 的 Bash 白名單維持原樣，新 hook 疊在它上面）。
- 不改網關的執行方式（不改成 sudo 到別的帳號）。
- 不處理 token 類環境變數（`HCLOUD_TOKEN` 等）的讀取；它們在 Agent 的環境變數裡，屬於另一個議題。
- 不保護 `~/.ssh/` 與秘密目錄以外、使用者自訂的路徑（doctor 會警告）。

## Decisions

### 1. 用「專案層級 hook + `permissions.deny`」兩道防線

```mermaid
flowchart LR
    %% 宣告區
    ToolCall(["任一 Agent 呼叫工具"])
    subgraph Native["Claude Code 原生"]
        DenyRules{"命中 permissions.deny？"}
    end
    subgraph Hook["guard-secrets.sh"]
        WhichTool{"工具類型"}
        CheckPath{"路徑在秘密目錄？"}
        CheckBash{"指令位置有 ssh 類？"}
    end
    Refused(["拒絕"])
    Allowed(["放行"])

    %% 連線區
    ToolCall ==> DenyRules
    DenyRules -- "是" --> Refused
    DenyRules == "否" ==> WhichTool
    WhichTool -- "Read 等檔案工具" --> CheckPath
    WhichTool == "Bash" ==> CheckBash
    CheckPath -- "是" --> Refused
    CheckPath -- "否" --> Allowed
    CheckBash -- "是" --> Refused
    CheckBash == "否或 ldops 片段" ==> Allowed
```

- Bash 的「秘密路徑」檢查也在 `CheckBash` 內（指令文字提到 `~/.ssh` 等就拒絕）。維運 Agent 的 Bash 在這之後還會再過 `guard-ops.sh`。
- 依據：`agent-team-ops/.claude/settings.json`、`.claude/skills/ops-gateway/hooks/guard-secrets.sh`（新增）。

理由：

- **`permissions.deny`**（`Read(~/.ssh/**)` 等）是 Claude Code 原生規則，對檔案工具最可靠，但只能寫固定路徑，也無法正確擋 `Bash` 的各種寫法（`Bash(ssh:*)` 只比對前綴，`env ssh` 就繞過了）。
- **hook** 補上原生規則做不到的事：解析 symlink、判斷 `Grep`／`Glob` 的搜尋根目錄是不是秘密目錄的上層、在 `Bash` 拆出每個指令片段再判斷。hook 也是唯一能在 `tests/install.test.sh` 直接執行驗證的那一層。
- 兩者都寫在**專案 `.claude/settings.json`**，所以主對話與所有 subagent 都生效。不寫在個別 Agent 的 frontmatter，否則開發 Agent 一樣漏掉。

替代方案：

- 每個 Agent 的 frontmatter 都掛 hook：漏掉主對話，也要改五個以上的範本，而且已安裝專案的 Agent 檔不會被覆寫。不採用。
- Claude Code 的 Bash sandbox（檔案系統讀取限制）：會連 `ldops` 呼叫的 `ssh` 一起擋，因為 `ldops` 也是從 Bash tool 啟動的。不採用。

### 2. hook 放在 `ops-gateway` skill 內，不放 kit 的 `.claude/hooks/`

kit 檔案已存在就略過，`guard-ops.sh` 改版至今都得手動換。skill 每次安裝都覆寫，hook 放在 `.claude/skills/ops-gateway/hooks/guard-secrets.sh` 才能跟著網關一起更新。它本來就是網關防護的一部分（「秘密只能經 `ldops` 取得」）。

### 3. Bash 規則：只看指令位置，不看所有單字

- 拆片段：依 `;`、`&&`、`||`、`|`、`&`、換行、`$(`、反引號切開。
- 每段去掉開頭的環境變數設定（`FOO=1`），以及包裝指令（`env`、`command`、`exec`、`sudo`、`nohup`、`time`、`nice`、`timeout`、`xargs`，含它們的選項），取第一個字的 basename 比對 `ssh|scp|sftp|rsync|ssh-add`。
- `bash -c`／`sh -c` 的字串遞迴套用同樣規則。
- 第一個字是 `ldops`（三種寫法）的片段不檢查。`ldops read prod-app cat …` 的遠端指令由網關自己分級，hook 不重複判斷。
- 只看指令位置，是為了不誤擋 `git log --grep ssh`、`grep -r rsync docs/` 這類正常操作。
- 路徑規則則比對整段文字（含引號內）。`git commit -m "… ~/.ssh/ …"` 也會被擋，這是刻意偏嚴，訊息會提示改用 `git commit -F <檔案>`。

### 4. installer 合併 settings.json（user 已選定）

- 只有 `.claude/settings.json` 例外，其他 kit 檔案維持已存在就略過。
- 用 `python3` 合併（網關本來就要求 Python 3.11 以上）：`permissions.ask`／`permissions.deny` 逐條補缺；`hooks.PreToolUse` 以 `matcher` 找同一組，該組沒有同樣的 `command` 才補。不刪除、不重排既有內容；JSON 寫回時保留原有鍵的順序，縮排固定 2 格。
- 檔案不是合法 JSON、不是物件，或沒有 `python3` 時，不動檔案、印出手動合併提示，安裝照常完成（exit 0）。

```mermaid
flowchart TD
    %% 宣告區
    Start(["安裝 agent-team-ops"])
    HasSettings{"目標已有 settings.json？"}
    CopyNew("複製 kit 範例")
    CanParse{"python3 可用且 JSON 合法？"}
    Merge("逐條補缺 ask、deny、hook")
    Warn("提示手動合併")
    Done(["繼續安裝 skill"])

    %% 連線區
    Start ==> HasSettings
    HasSettings -- "否" --> CopyNew
    HasSettings == "是" ==> CanParse
    CanParse == "是" ==> Merge
    CanParse -- "否" --> Warn
    CopyNew --> Done
    Merge ==> Done
    Warn --> Done
```

依據：`install.sh` 的 `install_kit`。

### 5. 評估結論：hook 擋不住的情況與真正的做法

hook 與 deny 規則只能擋「明顯的寫法」。下列情況擋不住：

- 用直譯器拼字串讀檔，例：`python3 -c "open(__import__('os').path.expanduser('~')+'/.s'+'sh/ops_ed25519')"`。
- 先寫一支腳本到專案內再執行，腳本內容不在指令文字裡。
- 用其他能開 TCP 連線的程式自行實作 SSH。

所以「Agent 拿不到金鑰本身」不能只靠 hook。評估的兩個做法：

| 做法 | 效果 | 成本 | 結論 |
|------|------|------|------|
| 金鑰設 passphrase，只載入 ssh-agent | 磁碟上的金鑰檔就算被讀走也無法使用；私鑰只在 ssh-agent 記憶體內，Agent 拿不到私鑰本身 | 低：`ssh-keygen -p` 加密、開機後 `ssh-add` 一次。網關照常用 `SSH_AUTH_SOCK` 連線 | **採用**。寫進文件，doctor 檢查金鑰是否沒有 passphrase |
| 金鑰由另一個 OS 帳號持有，網關以 `sudo -u` 執行 | Agent 的帳號連 agent socket 都碰不到，可以真正擋住「使用」金鑰 | 高：sudoers、狀態目錄權限、WSL 設定、網關要能跨帳號讀專案設定，每個專案都要設 | **這次不採用**，列為之後需要更強隔離時的選項 |

剩下的風險：ssh-agent 的 socket 仍在 Agent 的環境裡，被繞過的 hook 仍然可以**使用**金鑰連線（拿不到私鑰，但能登入）。這由 hook（擋明顯寫法）、主機端 deploy 帳號權限與稽核共同承擔，文件第 7 節會寫明。

### 6. doctor 的新檢查只警告，不讓 doctor 失敗

這三項（hook 是否註冊、秘密目錄是否在預設保護範圍、金鑰是否沒有 passphrase）都是建議性質。改成失敗會讓既有專案升級後 doctor 突然變紅，`/ops` 的流程也會被卡住。金鑰檢查：用 `ssh -G <alias>` 取 `identityfile`，對存在的檔案執行 `ssh-keygen -y -P "" -f <file>`，成功代表沒有 passphrase。只看結束碼，輸出直接丟棄。

## Risks / Trade-offs

- [誤擋正常操作] → 只檢查指令位置；路徑規則誤擋 commit 訊息時，訊息提示改用 `-F`。測試涵蓋 `git log --grep ssh`、`git push` 放行。
- [hook 可被繞過] → 寫明極限，以 passphrase + ssh-agent 讓金鑰檔本身沒用；主機端權限仍是最後的邊界。
- [合併改壞使用者的 settings.json] → 只新增不刪改；解析失敗就不動；重跑結果完全相同（測試涵蓋）。
- [每次工具呼叫多跑一個 hook] → hook 只做字串處理，不呼叫網關，延遲可忽略。
- [自訂秘密目錄不在保護範圍] → doctor 警告並提示把路徑加進 `permissions.deny`。
- [jq 不存在] → hook 的判斷邏輯寫在同目錄的 `guard_secrets.py`，一律用 `python3` 解析 hook JSON 與拆解指令（`shlex`），不依賴 jq。
- [找不到 python3] → hook 一律拒絕（fail closed），stderr 說明原因；網關本來就需要 Python 3.11 以上。
- [引號不成對] → 例如 heredoc 內容有單引號，`shlex` 解析失敗時退回以分隔字元粗切、空白拆字，仍逐段檢查（粗切可能誤判引號內的分隔字元，但不會整段略過）。
