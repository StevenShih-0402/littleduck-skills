# Tasks

## 1. 網關核心（TDD，`uvx pytest tests/ops-gateway`）

- [x] 1.1 先寫 `tests/ops-gateway/test_config.py`。涵蓋 spec「Gateway is enabled only by a project config file」「Config files hold no secrets」的所有 Scenario：缺檔、`enabled = false`、逐台開關、TOML 錯誤、缺 `ssh`／`app_dir`、`ssh` 含 `@`／IP、`project` 不合法字元。執行後確認失敗
- [x] 1.2 建立 `.claude/skills/ops-gateway/lib/ldops_gateway/config.py`：tomllib、dataclass、驗證錯誤帶欄位名稱。檔頭兩行註解，1.1 的測試通過
- [x] 1.3 先寫 `tests/ops-gateway/test_tiers.py`，以表驅動列出 spec「Commands are classified into tiers」「File reads are limited to allowed paths」「Hetzner server description is a read-only target」的每個指令及預期分級（含 `logs` 未帶 `--tail`、`../` 穿越、`extra_l2` 只能調嚴），確認失敗後實作 `tiers.py`，讓測試通過
- [x] 1.4 先寫 `tests/ops-gateway/test_masking.py` 與 `tests/ops-gateway/fixtures/` 下的遮罩 fixture（spec「Output is masked」的每種秘密，以及 1000 行截斷），確認失敗後實作 `masking.py`，讓測試通過，且斷言輸出不含任何原值
- [x] 1.5 先寫 `tests/ops-gateway/test_audit.py`：寫入欄位、拒絕也記錄、不含秘密、`LITTLEDUCK_OPS_STATE` 未設定時落在 `~/.local/state/littleduck-ops/<project>/`（以 `HOME` 指向暫存目錄驗證）。確認失敗後實作 `audit.py`，讓測試通過

## 2. 網關子指令與執行（TDD）

- [x] 2.1 實作 `runners.py`（`SshRunner`、`LocalRunner`），並先寫 `tests/ops-gateway/test_runners.py`。在 PATH 放假的 `ssh`／`hcloud` 腳本，把收到的參數寫進檔案，驗證 BatchMode、ConnectTimeout、`cd app_dir`、`-f compose_file` 自動補上、`ls '/srv/myapp;reboot'` 在遠端是單一參數
- [x] 2.2 先寫 `tests/ops-gateway/test_cli.py`，涵蓋 `status`（含 `--check` 結束碼）、`read`（L0 執行、L1 拒絕且訊息說明核准流程尚未提供、禁止指令不連線且留紀錄、未啟用拒絕）、`env check`（缺少／多出名稱，輸出與紀錄都不含值）、`audit`、`doctor`（缺 `HCLOUD_TOKEN`、`bypassPermissions` 警告）、尚未提供的子指令（`plan show`、`run`、`secret check`）回報「本版本尚未提供」。確認失敗
- [x] 2.3 實作 `commands/*.py` 與 `cli.py`，以及啟動檔 `.claude/skills/ops-gateway/bin/ldops`（可執行、shebang `python3`、檢查 Python ≥ 3.11 否則印出錯誤）。`uvx pytest tests/ops-gateway` 全部通過
- [x] 2.4 撰寫 `.claude/skills/ops-gateway/SKILL.md`：子指令一覽、誰能用哪個子指令、分級表、遮罩與紀錄位置、本版本只執行 L0。內容只寫角色名稱、不寫 Agent 名稱（以 `grep -n -i 'gin\|replica' .claude/skills/ops-gateway -r` 確認沒有命中）

## 3. host-ops skill

- [x] 3.1 撰寫 `.claude/skills/host-ops/SKILL.md`：開工先跑 `ldops status host-ops`、計畫模式只用 L0、需要變更時回報計畫步驟與手動單行指令、邊界（不改程式碼、不碰 `deny_paths`、不還原遮罩）。逐條對照 spec `host-ops-skill` 的四個 Requirement
- [x] 3.2 新增 `.claude/skills/host-ops/references/`：`troubleshooting.md`、`env-check.md`、`hardening-checklist.md`。每項列出要執行的 `ldops read` 指令與判定方式，並以 2.3 的網關確認清單內每條指令都被分為 L0（補一個參數化測試，在 `test_tiers.py` 讀取 playbook 指令清單）

## 4. agent-team-ops kit 與 hook

- [x] 4.1 先寫 `tests/agent-team-ops/guard-ops.test.sh`（沿用 `guard-write-scope.test.sh` 的沙箱與 AAA 寫法）。
  - 放行：`ldops read …`、相對路徑與專案絕對路徑形式、未啟用時的 `ldops status host-ops`。
  - 拒絕：`ssh`、`scp`、`python3 …/ldops`、`ldops approve`、`ldops plan save`、`ldops put`、`ldops env push`、`;`、`&&`、`||`、`|`、`$(…)`、反引號、`>`、`<`、換行、未啟用時的 `read`、網關不存在時的 `read`、未知角色。
  - 確認失敗。
- [x] 4.2 建立 `agent-team-ops/.claude/hooks/guard-ops.sh`（可執行）。4.1 全數通過
- [x] 4.3 建立 `agent-team-ops/.claude/agents/gin.md`：frontmatter 依附件範本，`color: orange`，`tools: Read, Grep, Glob, Bash`，skills 為 `host-ops`，PreToolUse Bash hook。內文帶 `<!-- littleduck-role: host-ops -->`，「開工先讀」與「邊界」改寫為本版本只讀
- [x] 4.4 建立 `agent-team-ops/ops/host-ops.example.toml`（`snapshot_before_l2 = false`、`[secrets] source = "dir"`、`deny_paths` 含 env 檔與 `~/.ssh`，`[policy]` 只有 `extra_l2`）。在 `test_config.py` 補一個測試：範例檔可被載入，且不含 IP、`@`、token 樣式
- [x] 4.5 撰寫 `agent-team-ops/docs/ops-agents.md`：安裝、三種狀態、啟用步驟、`ldops doctor`、稽核位置、本版本只讀、帳號與主機端建議、不要用 `bypassPermissions`。對照 spec「Setup document explains enablement and scope」
- [x] 4.6 以 `grep -rnE 'ignsw|IngenuityOA|/home/|[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+' agent-team-ops .claude/skills/ops-gateway .claude/skills/host-ops` 確認沒有公司名稱、個人路徑或 IP（測試 fixture 的保留位址除外）

## 5. installer

- [x] 5.1 在 `tests/install.test.sh` 先補測試，確認失敗：
  - ops kit 單獨安裝的檔案清單、不建 `CLAUDE.md`。
  - fullstack 後再裝 ops 會建立 `gin.md`，且五個既有定義不變。
  - `gin.md` 改名為 `kuro.md`（保留標記）後重跑不重建。
  - 無標記的舊定義改名後重跑 fullstack 仍整組略過。
  - 有標記的 fullstack 定義改名後重跑不重建。
  - 重跑 ops 會更新 `ops-gateway`，且不覆寫 `guard-ops.sh`。
  - `--list` 含 `agent-team-ops`。
  - `all` 不含任何 ops kit 檔案。
- [x] 5.2 兩個 kit 的九份 Agent 範本在 frontmatter 後加角色標記（fullstack：architect／backend／frontend／integrator／reviewer；single-side：architect／developer／integrator／reviewer），並補一個測試驗證標記有效（實作調整：CLAUDE.md 禁止結構型斷言，改為行為測試 `test_each_core_role_is_restored_alone`：全部改名後刪掉其中一份，重跑只補回該角色；兩種 kit 的九份範本逐一驗證）
- [x] 5.3 修改 `install.sh`：`KIT_NAMES` 加 `agent-team-ops`、usage 說明、`install_kit` 依 design D9 的判斷與略過訊息、檔頭註解更新。`install.deps` 加 `agent-team-ops` 列並更新 kit 列的註解說明。`bash tests/install.test.sh` 全數通過（含既有情境）
- [x] 5.4 確認 `completions/install.bash` 由 `--list` 產生，不需修改：`source` 後補齊 `agent-team-o` 得到 `agent-team-ops`（以 `compgen` 手動驗證）

## 6. 文件同步

- [x] 6.1 更新兩個 kit 的 `CLAUDE.md` 與 `docs/multi-agent-workflow.md` 中描述「`.claude/agents/` 已有任何 Agent 定義時不建立範本」的段落，改為依角色標記判斷與無標記相容規則（`grep -rn '已有任何 Agent 定義' agent-team-* README.md` 沒有過時描述）
- [x] 6.2 更新 README：「內含資產」加 `ops-gateway`／`host-ops`／`agent-team-ops`；安裝範例加 `agent-team-ops` 一行指令；「選項與安裝內容」表加一列；新增「維運 Agent（選用）」小節，連到 kit 的 `docs/ops-agents.md`。照抄 README 的本地安裝指令到暫存目錄執行，確認成功
- [x] 6.3 對本次變更的 shell 檔跑 `shellcheck`（有裝時），Python 檔跑 `uvx ruff check` 與 `uvx ruff format --check`，只限本次新增或修改的檔案

## 7. 整合驗證

- [x] 7.1 跑完整驗證：`uvx pytest tests/ops-gateway`、`bash tests/agent-team-ops/guard-ops.test.sh`、`bash tests/agent-team-fullstack/guard-write-scope.test.sh`、`bash tests/agent-team-single-side/guard-write-scope.test.sh`、`bash tests/install.test.sh`，全數通過
- [x] 7.2 端對端：暫存目錄裝 `agent-team-ops`，先確認 `ldops status host-ops` 回報未啟用。接著複製範例、設 `enabled = true`、`ssh` 指向測試用假 `ssh` 腳本，執行 `ldops read production -- docker compose ps` 與 `ldops env check production`，確認輸出已遮罩、`audit.jsonl` 各有一筆且不含值
- [x] 7.3 `openspec validate sdp-220-ops-agents-phase1 --strict` 通過

## Workflow follow-up

- user 在自己的 Hetzner 主機上做實機驗收（見 design.md「執行驗證觀察點」），確認後再開階段 2 的 issue（核准與可變更的 Gin、`/ops`）。
- 以 `/issue-solver sdp-220-ops-agents-phase1` 歸檔並開 PR。
- 階段 3（Replica）、階段 4（接上 `/ship-issue`）另開 issue。
