# Tasks

> 測試先行（TDD、AAA）：每組先寫失敗的測試再實作。網關測試以 `uvx pytest tests/ops-gateway` 執行，hook 以 `bash tests/agent-team-ops/guard-ops.test.sh`，installer 以 `bash tests/install.test.sh`。服務一律以 PATH 上的假 `gh`／`glab`／`woodpecker-cli` 與本機假 Cloudflare API 測試，不連真實服務。只對本次變更的檔案跑 format／lint。

## 1. 設定：服務欄位與秘密來源

- [x] 1.1 `config.py` 的服務改為 `ServiceConfig`（`enabled`、github／gitlab／woodpecker 的 `repo`、cloudflare 的 `zone`、選填 `token_env`）。啟用的服務缺範圍欄位、`token_env` 不是變數名稱、出現未知服務名稱時，整份設定失效並點名欄位。`test_config.py` 補正向（四個服務解析）與負向（缺 repo、token 寫成值、未知服務）測試並通過
- [x] 1.2 新增 `secret_store.py`（避免與標準庫 `secrets` 同名）：解析 `<secrets.path>/services.env`（`NAME=value`、引號、`#` 註解、空行），分別提供「只取名稱」與「取單一值」兩個方法。`tests/ops-gateway/test_secret_store.py` 驗證解析結果、名稱清單不含值、檔案不存在時的錯誤訊息不含路徑以外的內容

## 2. 目標抽象與服務分級

- [x] 2.1 依 design D1 新增 `targets.py`：`Target` 介面，`HostTarget` 包住既有 `TierClassifier`／`SshRunner`／`with_compose_file`；`RoleConfig.get_target()` 依角色回傳。既有 `uvx pytest tests/ops-gateway` 全數通過，證明主機行為不變
- [x] 2.2 以實際 `gh --help`（2.45.0）與 `woodpecker-cli --help`（3.20.1）校正 design D5 的子指令表；`glab` 能安裝就同樣校正，不能就依官方文件。把各 CLI 的版本與差異寫進 5.2 的 references（校正結果已反映在 design D5 表格）
- [x] 2.3 新增 `services.py`：`GithubService`、`GitlabService`、`WoodpeckerService`、`CloudflareService`，各自實作分級、指令歸屬與範圍參數補上；自帶 `--repo`／`-R`／`--repository`／`--org`／`--zone` 或位置參數 repo 時拒絕。`tests/ops-gateway/test_services.py` 涵蓋 spec 的 Service read-only／changes／forbidden／unknown subcommand、Agent targets another repository、Command for the wrong service 各情境，並驗證 `extra_l2` 對服務指令只能調嚴
- [x] 2.4 新增 `cloudflare.py` 的 `CloudflareRunner`（實作 `Runner` 介面，`urllib` 呼叫 API，`LDOPS_CLOUDFLARE_API` 可覆寫 base URL，zone 名稱轉 zone id，輸出為文字表格）。以本機 `http.server` 假 API 測試 `list`／`create`／`delete`；token 未設定時不發請求；token 不出現在輸出與稽核

## 3. read、secret check、status、doctor

- [x] 3.1 `commands/read.py` 改用 `Target`：主機維持原行為，服務在本機執行並補範圍參數；`read` 依目標名稱判斷角色（主機名稱查 host-ops，服務名稱查 service-ops）。`test_service_cli.py` 補 Service L0 command runs、Disabled service refused（含稽核紀錄、未執行假 CLI）
- [x] 3.2 新增 `commands/secret_check.py`，`cli.py` 改接並移除 `UnavailableCommand` 與 `unavailable.py`、更新 USAGE。以假 CLI 回傳 secret 名稱清單，測試 Secret missing on one service 與 secrets not configured；斷言輸出與 `audit.jsonl` 不含 fixture 的值
- [x] 3.3 `commands/doctor.py` 對已啟用的服務檢查 CLI（`gh`／`glab`／`woodpecker-cli`，印出版本）與 `token_env`，停用的服務不檢查；`test_service_cli.py` 補 Service CLI missing 情境
- [x] 3.4 `commands/status.py` 對 service-ops 列出可用與停用的服務（沿用 `target_states()`）；補一則正向測試

## 4. 計畫、核准與執行支援服務

- [x] 4.1 `plans.py`：
  - 頂層 `role`（未寫為 `host-ops`），`PlanValidator` 改依角色取 `Target`。
  - 目標不屬於該角色時整份拒收。
  - `digest()` 改用 `Target.digest_fields()`。
  - `commands/{plan,approve,run}.py` 移除寫死的 `ROLE`，改由計畫決定角色。
  - `test_service_flow.py` 補以下情境：Existing host plan without role、Mixed targets rejected、Disabled service rejected、Role disabled after save。
- [x] 4.2 `stdin_secret` 的收件檢查：只限 service-ops 的 `exec` 步驟；名稱必須存在於 `services.env`；`[secrets]` 必須在 repo 外；拒絕秘密值選項帶字面值（`--body`／`-b`、`--value`／`-v`，woodpecker 的 `@/dev/stdin` 除外）。補 Unknown secret name、Literal value in argv 負向測試，並驗證錯誤訊息不含任何值
- [x] 4.3 `executor.py` 新增服務步驟策略：執行時才讀秘密值並以 `stdin_data` 送出；輸出先逐字替換本次注入的值再遮罩；稽核的 `out_sha256` 以替換後輸出計算；`digest()` 加入秘密值摘要。端到端測試 Same secret to two services：假 `gh`／`woodpecker-cli` 把 stdin 與 argv 寫到檔案，斷言值只出現在 stdin，並對 argv、輸出、存檔計畫、`plan show`、`audit.jsonl` 做 grep 都不含值；另測 Secret changed after approval
- [x] 4.4 確認 `woodpecker-cli repo secret add --value @/dev/stdin` 在 3.20.1 可行：以一個本機假 Woodpecker server 或閱讀 CLI 原始碼確認 `@` 讀檔行為。不可行時改走 design D3 的 600 暫存檔備案（執行後刪除），並補測試驗證暫存檔在成功與失敗時都被刪除。結果：以真實 `woodpecker-cli` 3.20.1 對本機假 server 實測可行（POST body 的 value 來自 stdin），不需要備案；另發現 Woodpecker 會把 secret 名稱存成小寫，`secret check` 已改為不分大小寫比對
- [x] 4.5 Cloudflare 端到端測試：計畫含 `cf dns create`（verify 為 `cf dns list`）與 `cf dns delete`，核准後 `run` 對假 API 依序新增再刪除；再測 verify 失敗時觸發 rollback

## 5. service-ops skill 與 references

- [x] 5.1 新增 `.claude/skills/service-ops/SKILL.md`：開工檢查、計畫模式（只觀察、產出 `role = "service-ops"` 的計畫）、執行模式、秘密只以名稱引用、不改程式碼、不自帶範圍參數。逐條對照 `specs/service-ops-skill/spec.md` 的每個 Requirement
- [x] 5.2 新增 `references/github.md`、`gitlab.md`、`cloudflare.md`、`woodpecker.md`：依 2.2 的校正結果列出 argv 形式、分級、網關補上的範圍參數、stdin 秘密的寫法、撰寫時的 CLI 版本與計畫範例。以 `tests/ops-gateway/test_service_references.py` 對每份範例計畫跑收件檢查，驗證可被收件
- [x] 5.3 更新 `.claude/skills/ops-gateway/SKILL.md`：服務目標、`secret check`、計畫的 `role` 與 `stdin_secret`，並移除「之後版本提供」的說法

## 6. kit：Replica、範例設定、/ops 與安裝

- [x] 6.1 新增 `agent-team-ops/.claude/agents/replica.md`（tools `Read, Grep, Glob, Bash`、skills `service-ops`、hook `guard-ops.sh service-ops`、角色標記），並更新 `gin.md` 的 description 不再暗示它是唯一的維運 Agent。用 grep 驗證 frontmatter 欄位與標記
- [x] 6.2 新增 `agent-team-ops/ops/service-ops.example.toml`（`enabled = false`、四個服務各自開關與範圍、`token_env` 只寫名稱、`[secrets]` 與 `services.env` 說明）。在 `tests/ops-gateway/test_config.py` 補測試：範例可被 `load_role_config` 解析，且不含 token、IP、`user@host`
- [x] 6.3 `tests/agent-team-ops/guard-ops.test.sh` 補 service-ops 的正反向：`ldops secret check` 放行、`gh secret set` 拒絕、service-ops 未啟用時只放行 `status`。執行 `bash tests/agent-team-ops/guard-ops.test.sh` 全數通過；`guard-ops.sh` 僅在測試顯示需要時才修改
- [x] 6.4 更新 `agent-team-ops/.claude/commands/ops.md`，依 design D6 依目標分派。用 grep 對照 spec 的四個 /ops 情境逐一確認步驟涵蓋，包括 Target is neither a host nor a service
- [x] 6.5 `install.deps` 的 `agent-team-ops` 列加 `skill:service-ops` 並更新註解；`tests/install.test.sh` 補 Ops kit alone 的新檔案與 Replica added to an existing ops install 情境。`bash tests/install.test.sh` 通過
- [x] 6.6 更新 `agent-team-ops/docs/ops-agents.md`：Replica 列改為可用、啟用步驟、`services.env`、各服務最小權限 token 建議、由階段 2 升級時如何合併 `ops.md`。同步更新 README 的維運段落，移除「之後提供」。對照 spec 的 Reader enabling Replica 與 Upgrading from the approval release 兩個情境確認內容

## 7. 整合檢查

- [x] 7.1 跑完整測試：`uvx pytest tests/ops-gateway`、`bash tests/agent-team-ops/guard-ops.test.sh`、`bash tests/install.test.sh`，全部通過；`openspec validate sdp-223-ops-replica --strict` 通過
- [x] 7.2 在 scratchpad 建一個測試專案：以 `install.sh agent-team-ops` 安裝，用假 CLI 跑一次驗收流程的模擬。內容是：`secret check` → `plan save`（同一 secret 推到 github 與 woodpecker）→ `approve` 兩個 L2 → `run`，以及 Cloudflare 新增再刪除。最後對狀態目錄與輸出 grep 確認找不到秘密值（結果：CLI 只從 stdin 收到值、argv／輸出／狀態目錄／專案都找不到秘密值與 Cloudflare token；過程中發現只啟用 service-ops 時 `ldops audit` 預設找 host-ops 而失敗，已改為未指定 `--role` 時列出所有已啟用角色，補測試與 ops-gateway delta）

## Workflow follow-up

- 實機驗收（同一個 secret 加到 GitHub Actions 與 Woodpecker、Cloudflare 測試 DNS 記錄新增再刪除）延到四個階段完成後，在 littledick_website 一次做。
- 實作完成後由 `/issue-solver sdp-223-ops-replica` 歸檔並開 PR。
