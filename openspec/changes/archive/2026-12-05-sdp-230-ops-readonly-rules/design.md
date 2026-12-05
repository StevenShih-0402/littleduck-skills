# Design

## Context

動機見 proposal.md。這次要改的現況如下：

- `ServiceTarget`（`services.py`）的處理分兩步。
  - `problem(argv)`：檢查指令是否屬於該服務、有沒有自帶範圍、位置參數是否超量。`read` 與 `plan save`（`plans.py` 的 command／verify／rollback）都會先呼叫它，有問題就拒絕。
  - `classify(argv)`：依規則表取最長前綴的 `Rule` 決定分級。比對不到時用 `unmatched()`，一律 L2；`extra_l2` 只能把分級調高。
- `api` 指令比對不到規則，所以判 L2，`unmatched_scope` 回傳 `SCOPE_NONE`，網關不補 `--repo`。GitHub 另外會設 `GH_REPO`。
- 輸出一律經 `Masker.mask_output`：套用所有遮罩規則，超過 200 行時只留頭尾各 100 行。`LocalRunner` 預設 120 秒逾時。
- 本機實測 CLI 版本：`gh` 2.45.0、`glab` 1.135.0。
  - `glab ci trace` 不帶參數會進互動選單，對執行中的 job 會持續串流。
  - `glab job` 只有 `artifact` 子指令，沒有 `view`。
  - `gh pr view` 可以帶 URL，URL 指定的 repo 會蓋過 `--repo`。

## Goals / Non-Goals

**Goals：**

- 新規則沿用現有的 `Rule`／`problem`／`classify` 架構。`read` 與 `plan save` 都不需要改，範圍檢查集中在服務類別內。
- api 的判斷寫成一個可單獨測試的元件（端點範圍 + 唯讀旗標），GitHub 與 GitLab 共用流程，只有端點格式與旗標清單不同。

**Non-Goals：**

- 不重寫通用的規則比對：`Rule` 仍以前綴比對。
- 不給個別指令另設遮罩或截斷策略：`ci trace` 沿用「頭尾各 100 行」。
- 不處理 `--paginate` 的頁數上限：輸出已有 200 行截斷與 120 秒逾時兜底。

## Decisions

### 1. api 判斷：先範圍（problem）、再旗標與白名單（classify）

```mermaid
flowchart TD
    %% 宣告區
    Start(["gh api／glab api 指令"])
    HasHost{"帶 --hostname？"}
    FindEndpoint{"找得到唯一端點？"}
    HasPlaceholder{"含 placeholder 或 graphql？"}
    InScope{"在設定的 repo 底下？"}
    Refuse(["拒絕：read／plan save 不收"])
    ReadOnly{"只用唯讀旗標？"}
    Allowlisted{"端點在白名單？"}
    ExtraL2{"符合 extra_l2？"}
    TierL2(["L2：逐步核准"])
    TierL0(["L0：read 可直接執行"])

    %% 連線區
    Start ==> HasHost
    HasHost -- "是" --> Refuse
    HasHost == "否" ==> FindEndpoint
    FindEndpoint -- "否" --> Refuse
    FindEndpoint == "是" ==> HasPlaceholder
    HasPlaceholder -- "是" --> Refuse
    HasPlaceholder == "否" ==> InScope
    InScope -- "否" --> Refuse
    InScope == "是" ==> ReadOnly
    ReadOnly -- "否" --> TierL2
    ReadOnly == "是" ==> Allowlisted
    Allowlisted -- "否" --> TierL2
    Allowlisted == "是" ==> ExtraL2
    ExtraL2 -- "是" --> TierL2
    ExtraL2 == "否" ==> TierL0
```

- 前四個判斷在 `problem()`，結果是拒絕。後面的在 `classify()`，結果是分級。
- **端點**：`api` 之後第一個不是旗標、也不是旗標值的參數。可省略開頭的 `/`，比對前先去掉 `?` 之後的查詢字串。
- **placeholder**：
  - GitHub 認 `{` 開頭的區段（`{owner}`、`{repo}`、`{branch}`）。
  - GitLab 認 `:` 開頭的區段（`:fullpath`、`:id`、`:branch`）。
- **範圍**：
  - GitHub：端點等於 `repos/<repo>`，或以 `repos/<repo>/` 開頭。
  - GitLab：端點等於 `projects/<quote(repo, safe="")>`，或以它加 `/` 開頭；`%2F` 大小寫都接受。
  - 數字 project id 無法驗證，算越界。
- **唯讀旗標**（`api` 規則的白名單；寫法用 `find_option` 支援的 `--x v`／`--x=v`）：
  - GitHub：`--jq`／`-q`、`--template`／`-t`、`--paginate`、`--include`／`-i`、`--silent`、`--cache`；`-X`／`--method` 只接受 `GET`。
  - GitLab：`--paginate`、`--include`／`-i`、`--silent`、`--output`；`-X`／`--method` 只接受 `GET`。
  - 其餘旗標（`-f`、`-F`、`--raw-field`、`--field`、`--input`、`-H`、`--header`、`--preview`、未知旗標）一律 L2。
  - **為什麼用白名單**：gh 遇到 `-f`／`-F` 會自動改成 POST，`-H` 也可能帶 method override。列出「寫入旗標」容易漏，列出唯讀旗標才安全。
- **白名單端點**：在服務類別內以「repo 之後的尾段」表示。GitHub 是 `""`、`vulnerability-alerts`、`automated-security-fixes`；GitLab 是 `""`、`pipeline_schedules`。要求整段完全相等，不做前綴比對。

**替代方案**：把 api 當成一般 `Rule`，以 `words = ("api",)` 判 L0。這樣分不出路徑與旗標，不採用。

**實作落點**：新增 `ApiPolicy`（strategy），由 `GithubService`／`GitlabService` 各持一個實例，提供端點格式、placeholder 辨識、唯讀旗標與白名單。

- `ServiceTarget.problem()`／`classify()` 遇到 `argv[1] == "api"` 且服務有 `api_policy` 時，交給它處理。
- Woodpecker 與 Cloudflare 沒有 `api_policy`，行為不變。

### 2. 位置參數檢查擴充為「每條規則可帶驗證函式」

- `glab ci trace` 需要**剛好一個**位置參數；`Rule.max_positionals` 只能限制上限。
- `gh pr view` 的位置參數不能是 URL。

做法：

- `Rule` 新增 `min_positionals: int = 0`，給 `ci trace` 用。
- `Rule` 新增 `positional_check`，型別是 callable 或 None：回傳空字串表示通過，否則回傳錯誤訊息。`gh pr view`／`gh pr list` 用它擋含 `://` 的參數。
- 兩種不符的處置不同：
  - **URL** 會繞過範圍，屬於範圍問題，在 `problem()` 拒絕。
  - **`ci trace` 少了 job** 只是不能無人值守，在 `classify()` 回 L2，理由寫「需指定 job」。這樣比照 spec：「不帶 job」不是 L0，但不算越界。
- 計算位置參數要略過旗標值，所以各服務的 `value_options` 也要補上新旗標：
  - GitLab：`--pipeline-id`、`--output`、`-F`
  - GitHub：`--state`、`-s`、`--search`、`-S`、`--label`、`-l`、`--author`、`-A`、`--base`、`-B`、`--head`、`-H`、`--jq`、`-q`、`--template`、`-t`、`--assignee`

**替代方案**：直接寫死在 `ci trace` 與 `pr view` 的特例 if 裡。這樣規則表就看不出限制，不採用。

### 3. `glab ci trace` 不另設尾段截斷

job log 的結果摘要（測試數、失敗數）通常在最後幾行，現行截斷會保留尾段 100 行，已經夠用。執行中的 job 到 120 秒逾時就停，`RunResult` 會回報逾時，Agent 看得到「執行逾時」。

**替代方案**：為 `ci trace` 改成「只留尾段 200 行」。這要讓 `Masker` 依指令切換策略，增加耦合，收益不大，不採用。

### 4. `gh run view --log` 與 `glab job view`

- 現有 `run view` 前綴規則已涵蓋 `--log`。只在 reference 註明，並補一個測試鎖住行為。
- `glab job view` 不存在，不新增規則。reference 註明要改用 `glab ci trace`／`glab ci get`。

## Risks / Trade-offs

- [越界 api 從 L2 改為拒絕，會退件既有計畫] → proposal 已標 BREAKING，`ops-agents.md` 加升級說明。luke 的稽核紀錄（`p-20261205-153204-6842`）用的端點都在範圍內，不受影響。
- [job log 可能含遮罩規則認不得的秘密，例：自訂名稱的值] → 已有 `[policy] extra_mask_names` 可以補。在 reference 提醒：log 中的秘密只能靠名稱規則遮罩，專案應把 CI 變數設為 masked。
- [`glab ci trace` 對執行中的 job 會占滿 120 秒] → 在 reference 建議先用 `glab ci get` 確認 job 已結束。
- [唯讀旗標清單隨 CLI 版本變動] → 不認得的旗標一律 L2，不會誤放寬；reference 標註撰寫時的 CLI 版本。
- [`gh api repos/<repo>` 回傳內容大，例：含 `security_and_analysis` 的整包 JSON] → 建議搭配 `--jq` 取欄位，輸出仍有 200 行截斷。

## Migration Plan

1. 合併後，在 luke 重跑 installer，更新 `ops-gateway` 與 `service-ops`，設定檔不用改。
2. 以 `ldops read gitlab -- glab ci trace <job-id>`、`glab schedule list`，`ldops read github -- gh api repos/<repo>/vulnerability-alerts` 驗收。這些指令應直接執行，不需要核准。
3. 回滾：重跑舊版 installer 即可，沒有資料或設定遷移。
