# Proposal

## Why

SDP-228 是 luke 第一次用網關 `ldops` 實機操作 GitLab（Moa，service-ops）。過程中發現好幾個只讀資料的指令沒有 L0 規則，落入「比對不到規則一律 L2」。結果每次查詢都要 user 逐步核准，看 e2e 跑了幾支測試時，最後只能請 user 自己開瀏覽器（SDP-230）。

這些指令包括：

- `glab ci trace`、`glab schedule list`
- `gh pr list`
- `gh api` 的 GET

專案端的 `[policy]` 只能把分級調嚴，不能調鬆，所以要在上游修。

另一個問題是 `gh api`／`glab api` 沒有範圍：網關不補 repo，也不檢查路徑，目前只靠「一律 L2、由 user 把關」擋住。要放寬 GET，範圍必須一起處理。

## What Changes

- **新增 L0 規則**：
  - GitLab：`glab ci trace <job-id|job-name>`、`glab schedule list`
  - GitHub：`gh pr list`、`gh pr view [<number>|<branch>]`
- **`glab ci trace` 的限制**：
  - 必須指定剛好一個 job。不指定時 glab 會進互動選單，所以不指定就不是 L0。
  - 輸出照現行做法遮罩，超過 200 行時只留頭尾。
  - 對執行中的 job，網關不會讓它無限串流，到執行逾時（120 秒）就停。
- **`gh pr view` 不能帶 PR URL**：URL 會蓋過網關補上的 `--repo`，帶 URL 的指令一律拒絕。
- **`gh api`／`glab api` 改為「先驗範圍、再分級」**：
  - 端點必須落在設定檔的 repo 底下：
    - GitHub：`repos/<repo>`
    - GitLab：`projects/<URL 編碼的 repo>`
  - 以下情況一律**拒絕**，`read` 與 `plan save` 都不收：
    - 端點不在 repo 底下，例：`repos/other/repo`、`user`、`graphql`
    - 使用 placeholder（`{owner}`、`{repo}`、`:fullpath`、`:id`）
    - 自帶 `--hostname`
  - 範圍內的 GET 只有**固定白名單**是 L0：
    - GitHub：`repos/<repo>`、`repos/<repo>/vulnerability-alerts`、`repos/<repo>/automated-security-fixes`
    - GitLab：`projects/<編碼 repo>`、`projects/<編碼 repo>/pipeline_schedules`
  - 只要帶了以下任一旗標就維持 L2：
    - 非 GET 的 `-X`／`--method`
    - `-f`／`-F`／`--raw-field`／`--field`／`--input`
    - `-H`／`--header`
    - 其他不在唯讀清單內的旗標
  - 範圍內但不在白名單的端點，維持 L2。
- **`gh run view --log` 不需新增規則**：現有的 `run view` 規則已判為 L0，輸出也經過遮罩。這次只在 reference 註明。`glab job view` 在 glab 1.135.0 不存在，不新增。
- **文件**：
  - 更新 `service-ops` 的 `references/github.md`、`references/gitlab.md`，gitlab.md 改以實機 `glab 1.135.0 --help` 確認。
  - 更新 `ops-gateway/SKILL.md` 與 `agent-team-ops/docs/ops-agents.md` 的分級表與「範圍限定」說明。

**BREAKING**：

- `gh api`／`glab api` 的越界端點以前判 L2，可經 user 核准後執行；這次改為一律拒絕。
- 已存檔的計畫若含越界 api 步驟，重新 `plan save` 時會被退件。
- 這是刻意調嚴（user 已確認）。需要跨 repo 的 api 呼叫時，請 user 手動操作。

**不在本 change**：

- repo 底下任意 GET 都算 L0：user 選了固定白名單，之後需要新端點再逐條補。
- `gh api --paginate` 的頁數上限、`glab ci trace` 改成只留尾段。
- 其他服務（Woodpecker、Cloudflare）的規則。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `ops-gateway`：
  - 服務唯讀規則新增 `glab ci trace`、`glab schedule list`、`gh pr list`、`gh pr view`。
  - `gh api`／`glab api` 改為「越界拒絕、白名單 GET 為 L0、其餘 L2」。
  - 範圍限定涵蓋 api 端點與 PR URL。
- `service-ops-skill`：references 列出新指令與 api 白名單，gitlab reference 以實機版本確認。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`（規則表、api 端點檢查、`gh pr view` 位置參數檢查）。
- 測試：`tests/ops-gateway/test_services.py`、`test_service_cli.py`、`test_service_flow.py`。
- 文件：
  - `.claude/skills/ops-gateway/SKILL.md`
  - `.claude/skills/service-ops/references/github.md`、`gitlab.md`
  - `agent-team-ops/docs/ops-agents.md`
- 已安裝的專案（luke）需重跑 installer 更新 `ops-gateway` 與 `service-ops`，不需要改設定檔。
