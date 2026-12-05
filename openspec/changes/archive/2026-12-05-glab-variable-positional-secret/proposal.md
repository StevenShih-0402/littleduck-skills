# Proposal

## Why

SDP-231：`glab variable set|update` 的值可以寫成第二個位置參數（`glab variable set <key> <value>`，glab 1.135.0 `--help` 已確認），但網關只檢查 `--value`／`-v` 這類秘密值旗標。計畫寫 `["glab", "variable", "set", "DEPLOY_KEY", "<秘密值>"]` 時 `plan save` 會收件，秘密值以明文留在計畫檔、`plan show` 與稽核紀錄的 argv，違反「秘密一律以 `stdin_secret` 引用」的設計。

調查時另外發現兩個會讓位置參數計數失準的問題：

- glab 的帶值旗標表把 `-p` 當成 `--page`（會吃掉下一個 token），但 `variable set|update` 的 `-p` 是 `--protected`（布林）。`glab variable set -p DEPLOY_KEY <秘密值>` 會讓名稱被當成 `-p` 的值，秘密值變成唯一的位置參數而通過。
- `-d`／`--description` 不在帶值旗標表，描述文字會被誤算成位置參數。

## What Changes

- 設定秘密的指令（`gh secret set`、`glab variable set|update`、`woodpecker-cli repo secret add|update`）的位置參數只能是秘密名稱：
  - `gh secret set`、`glab variable set|update`：最多 1 個（名稱）。
  - `woodpecker-cli repo secret add|update`：0 個（名稱走 `--name`，既有限制不變）。
- 多帶的位置參數一律視為秘密值：`plan save`（含 rollback 動作）與 `read` 都拒絕，訊息指向 `stdin_secret`，**訊息不回顯該值**。
- 設定秘密的指令改用該指令自己的帶值旗標表計算位置參數，修正 `-p`（布林）吃掉名稱、`-d` 描述被誤算的問題。
- 補測試：帶位置參數值時被拒、`-p` 繞過被擋、只帶名稱 + `stdin_secret` 照常收件。
- `service-ops` 的 `references/gitlab.md`、`references/github.md` 註明值不能以位置參數帶入。

非破壞性變更：合法寫法（只帶名稱 + `stdin_secret`）不受影響；被拒的寫法原本就違反設計。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `ops-approval`：「Plans must not carry literal secret values」擴充為也涵蓋以位置參數帶入的值，並要求拒絕訊息不回顯該值。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`（`Rule`、`ServiceTarget.problem`／`secret_value_problem`／`positionals`、GitHub／GitLab 規則表）。
- 測試：`tests/ops-gateway/test_services.py`、`tests/ops-gateway/test_service_flow.py`、`tests/ops-gateway/test_service_cli.py`。
- 文件：`.claude/skills/service-ops/references/gitlab.md`、`references/github.md`。
- 相依、設定檔格式、計畫檔格式皆不變。
