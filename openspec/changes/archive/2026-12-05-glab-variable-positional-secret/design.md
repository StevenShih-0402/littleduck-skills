# Design

## Context

動機見 proposal.md。現況（`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`）：

- `ServiceTarget.problem()` 檢查程式歸屬、範圍旗標、api 範圍、`max_positionals`、`positional_check`；`read` 只呼叫它。
- `ServiceTarget.secret_value_problem()` 只檢查 `secret_options`；`plan save` 以 `problem() or secret_value_problem()` 檢查 command 與 rollback。
- `positionals()` 用**整個服務共用**的 `value_options` 判斷哪些旗標帶值。GitLab 的表是為 `ci`／`variable list` 這類查詢寫的（`-p`＝`--page`），不適用 `variable set|update`（`-p`＝`--protected`，布林）。
- `max_positionals` 超過時，`problem()` 的訊息會把多出來的位置參數原樣列出——用在秘密指令上等於把秘密值印出來。

各 CLI 實際參數（本機 `--help`）：

| 指令 | 位置參數 | 帶值旗標 | 現行網關 |
|------|----------|----------|----------|
| `glab variable set\|update`（1.135.0） | `<key> [<value>]` | `-d` `-s` `-t` `-v`（`-g` `-R` 為範圍旗標，已拒） | 無位置參數上限 → **漏洞** |
| `gh secret set` | `<secret-name>`（多帶時 gh 報錯，但值已進計畫檔） | `-a` `-b` `-e` `-f` `-r` `-v`（`-o` `-u` `-R` 為範圍旗標，已拒） | 無位置參數上限 → 同類問題 |
| `woodpecker-cli repo secret add\|update` | 無（名稱走 `--name`） | `--name` `--value` `--event` `--image` | `max_positionals=0`，但超過時訊息會回顯值 |

## Goals / Non-Goals

**Goals:**

- 設定秘密的指令多帶位置參數時，`read` 與 `plan save` 都以「秘密值」理由拒絕，訊息不回顯值。
- 秘密指令的位置參數計數不被布林旗標或未列入的帶值旗標弄錯。

**Non-Goals:**

- 不改拒絕時的稽核 argv：`read` 被拒時 argv 照現行經 `Masker` 遮罩後寫入（與 `--value abc` 被拒的現況相同）。要對被拒 argv 做結構性遮蔽是另一個議題，可另開 issue。
- 不處理 `gh variable set`（Actions 變數不是 secret，非 `secret_setter`）。

## Decisions

### 1. 秘密指令的位置參數上限沿用 `max_positionals`，檢查併入 `problem()` 且排在最前

- `gh secret set`、`glab variable set|update` 設 `max_positionals=1`；woodpecker 維持 0。
- `problem()` 比對到 `secret_setter` 規則時，先跑 `secret_value_problem()`（旗標值 + 多餘位置參數），通過後才走既有的 `max_positionals` 範圍檢查——秘密指令的多餘位置參數因此一律得到「秘密值」訊息，不會落到會回顯參數的範圍訊息。
- `read` 只呼叫 `problem()`，因此自動得到同樣的拒絕；`plan save` 的 `problem() or secret_value_problem()` 保持不動（後者變成重複但無害的保險）。

替代方案：在 `Rule` 新增 `secret_positionals` 欄位另算一套上限。否決理由：`max_positionals` 的語意（Agent 可帶的位置參數數）已正好等於「名稱的數量」，多一個欄位只會讓兩個上限可能不一致。

### 2. `Rule` 新增選填的 `value_options`，秘密指令用自己的帶值旗標表

- `Rule.value_options: tuple[str, ...] | None = None`；`positionals()` 優先用規則的表，沒有才用服務共用的表。
- `glab variable set|update`：`("--description", "-d", "--scope", "-s", "--type", "-t", "--value", "-v")`。
- `gh secret set`：`("--app", "-a", "--body", "-b", "--env", "-e", "--env-file", "-f", "--repos", "-r", "--visibility", "-v")`。
- 計數失準的兩個方向風險不對稱：布林旗標被當成帶值 → 名稱被吃掉、值溜過（**漏洞**）；帶值旗標沒列入 → 值被多算成位置參數（只會誤拒）。因此表只列 `--help` 確認帶值的旗標，寧缺勿濫。

替代方案：把 `-p` 從 GitLab 共用表拿掉。否決理由：`ci list` 等查詢的 `-p` 確實是 `--page`，拿掉會讓 `glab ci list -p 2` 的位置參數計數出錯；同一個短旗標在不同子指令語意不同，只能逐規則定義。

### 3. 拒絕訊息只說數量，不列值

訊息格式：`<指令> 只能帶秘密名稱（最多 N 個位置參數）；秘密值一律以 stdin_secret 引用 services.env 的名稱`。不列出多餘的 token，避免值經 stderr 回到 Agent 的對話或 `plan save` 輸出。

```mermaid
flowchart TD
    %% 宣告區
    Start(["read／plan save 檢查 argv"])
    CheckOwner{"程式與範圍旗標合法？"}
    RejectScope(["拒絕：範圍"])
    IsSecretSetter{"secret_setter 規則？"}
    CountNames("依規則的帶值旗標表算位置參數")
    TooMany{"超過名稱數？"}
    RejectPositional(["拒絕：指向 stdin_secret"])
    CheckSecretFlag{"秘密值旗標帶值？"}
    RejectFlag(["拒絕：指向 stdin_secret"])
    ScopeChecks("既有範圍檢查")
    Pass(["通過，進入分級"])

    %% 連線區
    Start ==> CheckOwner
    CheckOwner -- "否" --> RejectScope
    CheckOwner == "是" ==> IsSecretSetter
    IsSecretSetter -- "否" --> ScopeChecks
    IsSecretSetter == "是" ==> CountNames
    CountNames ==> TooMany
    TooMany -- "是" --> RejectPositional
    TooMany == "否" ==> CheckSecretFlag
    CheckSecretFlag -- "是" --> RejectFlag
    CheckSecretFlag == "否" ==> ScopeChecks
    ScopeChecks ==> Pass
```

- 名稱數：`gh secret set`、`glab variable set|update` 為 1；`woodpecker-cli repo secret add|update` 為 0。
- woodpecker 的 `--value @/dev/stdin` 視為合法（既有 `allowed_secret_value`）。
- 依據：`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`、`plans.py` 的 `_classify_action`、`commands/read.py` 的 `_run_service`。

## Risks / Trade-offs

- [glab／gh 日後新增帶值旗標，未列入規則表] → 只會誤拒（值被多算為位置參數），不會漏放；測試鎖住目前 `--help` 列出的旗標，參考文件註明 CLI 版本。
- [合法但少見的寫法被誤拒，例：`gh secret set X --visibility all`] → 該旗標只在 `--org`／`--user` 下有意義，而這兩個本來就被範圍檢查拒絕；已列入 `gh secret set` 的帶值表，實際不受影響。
- [`read` 被拒時稽核 argv 仍含值（僅經模式遮罩）] → 與 `--value` 被拒的現況相同，列為 Non-Goal；`read` 本來就不會執行 L2 指令。

## Migration Plan

無資料或設定遷移。已存在、但以位置參數帶值的計畫在 `approve`／`run` 時會因重算檢查而失效——這正是預期行為；改用 `stdin_secret` 重新 `plan save` 即可。
