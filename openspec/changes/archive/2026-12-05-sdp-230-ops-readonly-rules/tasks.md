# Tasks

> 依 TDD：每項先寫失敗的測試（AAA、流程式／正負向呼叫，不做欄位存在型斷言），再實作。測試在 `tests/ops-gateway/`，以 `python -m pytest tests/ops-gateway -q` 執行；format／lint 只跑本次變更的檔案。測試 fixture 的設定沿用 `test_services.py` 的 `GITHUB`（`acme/myapp`）與 `GITLAB`（`acme/group/myapp`）。

## 1. 規則的位置參數檢查（design 決策 2）

- [x] 1.1 `test_services.py` 新增正負向：`glab ci trace 224356863`、`glab ci trace lint -p 99` 為 L0；`glab ci trace`（無 job）為 L2 且理由提到需指定 job；`glab ci trace 1 2` 被 `problem()` 拒絕；確認先紅
- [x] 1.2 `test_services.py` 新增：`gh pr view 42`、`gh pr view feature/x`、`gh pr list --state open --search "author:app/dependabot"` 為 L0；`gh pr view https://github.com/other/repo/pull/1` 被 `problem()` 拒絕且訊息提到範圍由設定檔決定；確認先紅
- [x] 1.3 `services.py`：`Rule` 新增 `min_positionals` 與 `positional_check`，`problem()` 套用 `positional_check`，`classify()` 在位置參數不足時回 L2；GitHub／GitLab 的 `value_options` 補齊 design 決策 2 列出的旗標；新增 `glab ci trace`（max 1、min 1）、`glab schedule list`、`gh pr list`、`gh pr view`（max 1、擋 URL）規則；1.1、1.2 與既有 `test_services.py` 全數通過
- [x] 1.4 `test_services.py` 新增：`gh run view 123 --log` 為 L0（鎖住既有行為，design 決策 4）並通過
- [x] 1.5 `test_service_cli.py` 新增：`ldops read gitlab -- glab ci trace 224356863` 以假 `glab` 執行，實際 argv 含 `--repo acme/group/myapp`，假 log 內的 `glpat-…` 不出現在輸出與稽核紀錄；`ldops read gitlab -- glab ci trace` 以 L2 拒絕且未執行

## 2. api 端點範圍與白名單（design 決策 1）

- [x] 2.1 新增 `tests/ops-gateway/test_service_api.py`（對應新模組），依 design 的流程圖逐條寫正負向：
  - 拒絕：`--hostname`、找不到端點、`{owner}`／`:fullpath` placeholder、`graphql`、`user`、`repos/other/repo`、`repos/acme/myapp-other`（前綴相似）、GitLab 數字 project id
  - 範圍內：`/repos/acme/myapp`、`repos/acme/myapp?x=1`、`projects/acme%2fgroup%2fmyapp/pipeline_schedules`
  - 分級：白名單端點 L0，帶 `-X GET` 仍 L0，`-X PUT`／`--method=POST`／`-f`／`-F`／`--raw-field`／`--field`／`--input`／`-H`／未知旗標皆 L2，範圍內非白名單（`repos/acme/myapp/hooks`）L2
  - 確認先紅
- [x] 2.2 新增 `lib/ldops_gateway/service_api.py`：`ApiPolicy`（端點擷取、placeholder 辨識、範圍比對、唯讀旗標、白名單），GitHub／GitLab 各一組設定；2.1 通過
- [x] 2.3 `services.py`：`GithubService`／`GitlabService` 持有 `api_policy`，`problem()`／`classify()` 遇到 `api` 時委派；`extra_l2 = ["gh api"]` 仍把白名單端點調為 L2（`test_services.py` 新增此案例）；既有 `gh api repos/x/y -X DELETE` 的分級測試改為範圍內端點，並新增越界端點在 `problem()` 被拒的測試；全部通過
- [x] 2.4 `test_service_cli.py` 新增：`ldops read github -- gh api repos/acme/myapp/vulnerability-alerts` 直接執行（假 `gh`）且不補 `--repo`；`ldops read github -- gh api repos/other/repo` 被拒、假 `gh` 未被呼叫、稽核紀錄為 refused
- [x] 2.5 `test_service_flow.py` 新增：計畫步驟 `["gh", "api", "user"]` 與 `["glab", "api", "projects/:fullpath"]` 在 `plan save` 被退件並點名步驟；範圍內 `["gh", "api", "repos/acme/myapp/hooks", "--input", "-"]` 仍收件為 L2（既有 stdin_secret 測試照舊通過）

## 3. 文件

- [x] 3.1 `.claude/skills/service-ops/references/gitlab.md`：以 `glab 1.135.0 --help` 實機確認並改寫版本註記；加入 `glab ci trace <job>`（必須指定 job、輸出遮罩並截頭尾、執行中 job 到逾時停止、建議先 `glab ci get`）、`glab schedule list`、`glab api` 白名單與拒絕條件、`glab job view` 不存在的說明；`test_service_references.py` 若檢查 reference 內容則同步更新並通過
- [x] 3.2 `.claude/skills/service-ops/references/github.md`：加入 `gh pr list`、`gh pr view`（不可帶 URL）、`gh api` 白名單、唯讀旗標、越界拒絕；`gh run view --log` 註明為 L0；api 列由「一律 L2」改寫；`test_service_references.py` 通過
- [x] 3.3 `.claude/skills/ops-gateway/SKILL.md` 分級表與 `agent-team-ops/docs/ops-agents.md`（第 222、294 行附近）改寫 api 的分級與「範圍限定不是權限邊界」段落，並加升級說明（越界 api 改為拒絕、需重跑 installer）；以 grep 確認兩份文件不再寫「`gh api` 一律 L2」

## 4. 整體驗證

- [x] 4.1 `python -m pytest tests/ops-gateway -q` 全數通過；對本次變更的 Python 檔跑 format／lint 無錯誤
- [x] 4.2 `openspec validate sdp-230-ops-readonly-rules --strict` 通過

## Workflow follow-up

- 歸檔後在 luke 重跑 installer，以 design 的 Migration Plan 第 2 步驗收（`glab ci trace`、`glab schedule list`、`gh api repos/<repo>/vulnerability-alerts` 不需核准即可執行）。
