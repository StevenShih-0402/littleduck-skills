# Tasks

> 測試先行（TDD、AAA）：每組先寫失敗的測試再實作。網關測試以 `uvx pytest tests/ops-gateway` 執行，hook 以 `bash tests/agent-team-ops/guard-ops.test.sh`，installer 以 `bash tests/install.test.sh`。只對本次變更的檔案跑 format／lint。

## 1. 執行基礎：Runner 上傳與稽核欄位

- [x] 1.1 `runners.py` 的 `Runner.run` 新增選填 `stdin_data`（bytes），未給時維持 `DEVNULL`；先在 `tests/ops-gateway/test_runners.py` 以 PATH 上的假 `ssh` 驗證內容經 stdin 送達、不出現在 argv，`uvx pytest tests/ops-gateway/test_runners.py` 通過
- [x] 1.2 `audit.py` 的 `AuditEntry` 新增選填 `plan_id`、`step_id`、`approval_sha256` 並寫入 JSONL；`test_audit.py` 補正向（欄位寫入）與負向（未給時為 null、既有讀取不壞）測試並通過

## 2. 計畫：格式、收件檢查與 plan save／show

- [x] 2.1 新增 `plans.py`：解析 `[[steps]]`（`exec`／`put`／`env-push` 與共通欄位）、最終分級＝max(宣告, 規則)、canonical 雜湊（含主機設定欄位與腳本雜湊）、plan id 產生與存檔到 `plans/<plan-id>.toml`；`tests/ops-gateway/test_plans.py` 驗證分級取嚴、同內容同雜湊、改任一欄位雜湊改變，測試通過
- [x] 2.2 實作 design D4 的收件檢查：停用主機、禁止步驟、`put.src` 在專案外、`put.dest` 超出 `app_dir` 或在 `deny_paths`、秘密目錄在專案內、腳本雜湊不符、L2 缺 `diff`／`verify`／`rollback`（`"none"` 需 `rollback_note`）、`verify` 非 L0；每一條各有負向測試，並驗證拒收訊息列出所有不合格步驟、狀態目錄沒有留下檔案
- [x] 2.3 新增 `commands/plan.py`（`plan save <檔>`、`plan show <plan-id>`），`cli.py` 改接這兩個子指令並更新 USAGE；`test_cli.py` 補流程測試：save 後 show 顯示每步分級與「未核准」，plan id 格式不符或不存在時結束碼非 0，輸出經遮罩

## 3. 核准：approve 與核准紀錄

- [x] 3.1 新增 `approvals.py`：`approvals/<plan-id>.json` 的讀寫（`flock` + `os.replace`）、`approved_at`／`expires_at`／`sha256`／`used_at`、狀態判定（未核准／已核准／已使用／已過期／內容不符）；`tests/ops-gateway/test_approvals.py` 以可注入的時鐘驗證過期、內容不符、已使用三種失效，測試通過
- [x] 3.2 新增 `commands/approve.py`：`--tier L1` 整批、`--step <id>` 單步；拒絕 `--tier L2`、L0 與禁止步驟、已使用步驟；每筆核准寫稽核（含 `approval_sha256`）；`test_cli.py` 補正反向流程測試並通過

## 4. 執行：run、put、env push

- [x] 4.1 新增 `executor.py`：`StepRunner`（核准檢查 → 標已用 → 快照 → 執行 → verify → 失敗時 rollback 並停下）與 `ExecStep`／`PutStep`／`EnvPushStep` 三個策略，`exec` 帶 `script` 時執行前重算雜湊並經 `bash -s` 送出；`tests/ops-gateway/test_executor.py` 以假 `ssh` 驗證：計畫被改動後拒絕、過期拒絕、同一核准第二次拒絕、禁止步驟拒絕、腳本雜湊不符拒絕、未核准步驟讓執行停下
- [x] 4.2 `PutStep` 與 `EnvPushStep`：遠端先備份為 `<dest>.ldops-bak-<plan-id>`、`env-push` 以 `umask 077` 寫入 `env_file`、`rollback = "restore"` 還原備份（原檔不存在時刪除新檔）；測試驗證 `env-push` 的輸出、`plan show` 與 `audit.jsonl` 只含變數名稱、不含任何值（fixture 含 `DB_PASSWORD=hunter2`）
- [x] 4.3 `snapshot_before_l2`：主機為 `true` 時在該主機第一個 L2 步驟前執行一次 `hcloud server create-image`，失敗就停下；`false` 時不呼叫 `hcloud`；以假 `hcloud` 驗證呼叫次數與順序
- [x] 4.4 新增 `commands/run.py`（`run <plan-id> [--step <id>]`、`put <plan-id> <step-id>`、`env push <plan-id> <step-id>`，後兩者檢查 action 相符），`cli.py` 改接，`UnavailableCommand` 只留給 `secret check`；端到端測試跑完首次佈署計畫（mkdir → put → env-push → up -d → verify）與「verify 失敗觸發 rollback、後續步驟不執行」兩條流程
- [x] 4.5 `commands/read.py` 的 L1／L2 拒絕訊息改為指向「寫進計畫 → plan save → 核准 → run」；更新 `test_cli.py` 對應斷言並通過

## 5. doctor 與網關文件

- [x] 5.1 `commands/doctor.py` 新增：`permissions.ask` 缺 `ldops approve` 規則時警告、`[secrets] path` 在專案內時失敗、秘密檔權限寬於 600 時警告；`test_cli.py`（或新增 `test_doctor.py`）補正反向測試並通過
- [x] 5.2 更新 `.claude/skills/ops-gateway/SKILL.md`：子指令表、計畫格式、核准粒度、有效期與一次性、`put`／`env-push`、快照、稽核新欄位，移除「本版本只執行 L0」；人工對照 spec `ops-approval` 每條 requirement 都有對應說明

## 6. Gin 與 host-ops skill

- [x] 6.1 更新 `.claude/skills/host-ops/SKILL.md`：計畫模式輸出可直接 `plan save` 的計畫 TOML（含 `diff`／`verify`／`rollback`），新增執行模式（只用 `plan show`／`run`，被拒就停下回報），移除「本版本只讀」；對照 spec `host-ops-skill` 檢查
- [x] 6.2 新增 `host-ops/references/deploy-routine.md`、`deploy-first.md`、`config-update.md` 三個 playbook，每個附一份範例計畫；`tests/ops-gateway/test_playbooks.py` 直接從 playbook 與 SKILL.md 取出每份範例計畫交給收件檢查（取代複製到 fixtures/，避免文件與 fixture 脫節），並驗證首次佈署的步驟順序
- [x] 6.3 更新 `agent-team-ops/.claude/agents/gin.md`：兩種模式的參數與邊界（不能 `approve`／`plan save`、不改計畫），工具與 hook 不變；確認角色標記仍在

## 7. kit：/ops、settings 範例、hook、範例設定與文件

- [x] 7.1 新增 `agent-team-ops/.claude/commands/ops.md`：依 design D1 的流程與 spec「/ops command orchestrates…」撰寫，含 L1 整批／L2 逐步的 AskUserQuestion 問法與「未選的不核准」規則
- [x] 7.2 新增 `agent-team-ops/.claude/settings.json`（design D6 內容）；在 `tests/agent-team-ops/` 新增測試以 `python3 -m json.tool` 解析，並驗證 ask 含三種寫法、deny 含狀態目錄、沒有 `bypassPermissions`
- [x] 7.3 `guard-ops.sh`：`plan show`／`run` 必須接 plan id、`run` 之後只接受 `--step <id>`，更新檔頭說明；`guard-ops.test.sh` 補 `run p-…`／`plan show p-…` 放行、`run` 無參數與 `put`／`env push`／`plan save` 拒絕等測試並通過
- [x] 7.4 更新 `ops/host-ops.example.toml`：`[secrets]` 檔案配置說明（`<path>/<主機>.env`）、`approval_ttl_minutes` 註解改為現行行為，`snapshot_before_l2` 維持 `false`；既有的範例解析測試仍通過
- [x] 7.5 更新 `agent-team-ops/docs/ops-agents.md`：核准流程與 `/ops`、秘密目錄、狀態目錄內容（plans／approvals）、`bypassPermissions` 說明、從唯讀版升級需手動合併的 `gin.md`／`guard-ops.sh`／`settings.json` 片段；`bash tests/install.test.sh` 驗證新檔案（`ops.md`、`settings.json`）被安裝、已存在的 `settings.json` 不被覆寫

## 8. README 與整合驗證

- [x] 8.1 更新 README 的 `ops-gateway`／`host-ops`／`agent-team-ops` 說明與「維運 Agent（選用）」段落，移除「只讀」，加上 `/ops`；`install.sh` 的 `--list` 說明文字同步並由 `install.test.sh` 驗證
- [x] 8.2 整合驗證：`uvx pytest tests/ops-gateway`、`bash tests/agent-team-ops/guard-ops.test.sh`、`bash tests/install.test.sh` 全數通過；在暫存目錄安裝 `agent-team-ops` 後執行 `ldops status host-ops` 與 `ldops plan show p-x`，確認未啟用時拒絕

## Workflow follow-up

- 實機驗收（`/ops` 完成測試服務首次佈署、健康檢查失敗回到上一版）延到四個階段完成後，在 littledick_website 一次做。
- 依 issue 流程由 `/issue-solver` 歸檔並開 PR。
