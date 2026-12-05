# Tasks

> 依 TDD：每項先寫失敗的測試（AAA、流程式／正負向呼叫，不做欄位存在型斷言），確認先紅再實作。測試在 `tests/ops-gateway/`，以 `python -m pytest tests/ops-gateway -q` 執行；format／lint 只跑本次變更的檔案。fixture 沿用 `test_services.py` 的 `GITHUB`／`GITLAB`／`WOODPECKER`。

## 1. 秘密指令的位置參數檢查（design 決策 1、3）

- [x] 1.1 `test_services.py` 新增負向：`glab variable set DEPLOY_KEY s3cr3t-value`、`glab variable update DEPLOY_KEY s3cr3t-value`、`gh secret set DEPLOY_KEY s3cr3t-value`、`woodpecker-cli repo secret add --name K s3cr3t-value` 的 `problem()` 與 `secret_value_problem()` 皆非空、提到 `stdin_secret`、且不含 `s3cr3t-value`；確認先紅
- [x] 1.2 `test_services.py` 新增正向：`glab variable set DEPLOY_KEY`、`glab variable update DEPLOY_KEY --masked`、`gh secret set DEPLOY_KEY --env prod` 的 `problem()` 與 `secret_value_problem()` 皆為空（鎖住合法寫法）
- [x] 1.3 `services.py`：`gh secret set`、`glab variable set|update` 設 `max_positionals=1`；`problem()` 比對到 `secret_setter` 規則時先跑秘密檢查；`secret_value_problem()` 加上多餘位置參數檢查，訊息只說數量不列值；1.1、1.2 與既有 `test_services.py` 全數通過

## 2. 秘密指令專用的帶值旗標表（design 決策 2）

- [x] 2.1 `test_services.py` 新增：`glab variable set -p DEPLOY_KEY s3cr3t-value` 被拒（`-p` 為布林）；`glab variable set DEPLOY_KEY -d "deploy key" -s prod -t file --masked`、`gh secret set DEPLOY_KEY -a dependabot -e prod` 通過；既有 `glab ci trace lint -p 99` 仍為 L0（共用表的 `-p` 語意不變）；確認先紅
- [x] 2.2 `services.py`：`Rule` 新增選填 `value_options`，`positionals()` 優先採用；`glab variable set|update` 與 `gh secret set` 填入 design 決策 2 的旗標表；2.1 與全部 `tests/ops-gateway` 通過

## 3. 計畫與 read 的流程驗證

- [x] 3.1 `test_service_flow.py` 新增：command 為 `["glab", "variable", "set", "DEPLOY_KEY", "s3cr3t-value"]` 的計畫 `plan save` 非零結束、stderr 含步驟 id 與 `stdin_secret`、不含 `s3cr3t-value`、未存檔；rollback 動作帶位置參數值同樣退件
- [x] 3.2 `test_service_flow.py` 新增：`["glab", "variable", "set", "DEPLOY_KEY", "--masked", "--description", "deploy key"]` + `stdin_secret = "DEPLOY_KEY"` 照常收件，核准後執行時值只經 stdin 送出（沿用既有 gh 案例的斷言方式）
- [x] 3.3 `test_service_cli.py` 新增：`ldops read gitlab -- glab variable set DEPLOY_KEY s3cr3t-value` 被拒、未執行假 `glab`、輸出提到 `stdin_secret` 且不含 `s3cr3t-value`

## 4. 文件

- [x] 4.1 `.claude/skills/service-ops/references/gitlab.md`、`references/github.md`：註明值不能以位置參數帶入、多帶會被網關拒絕；以 `glab --version`／`gh --version` 確認文件標示的 CLI 版本
- [x] 4.2 `ops-gateway` 的 SKILL.md 若有列出秘密值拒收規則，同步補上位置參數；`grep -n "\-\-value" .claude/skills/ops-gateway/SKILL.md` 確認無遺漏
