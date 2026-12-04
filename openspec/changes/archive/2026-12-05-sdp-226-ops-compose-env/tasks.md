# Tasks

> 依 TDD：每項先寫失敗的測試（AAA、流程式／正負向呼叫，不做欄位存在型斷言），再實作。測試在 `tests/ops-gateway/`，以 `python -m pytest tests/ops-gateway -q` 執行；format／lint 只跑本次變更的檔案。

## 1. 修正 plan show 的動作清單 rollback

- [x] 1.1 `test_flow.py` 新增：`put` 步驟 `rollback = ["restore", ["docker", "compose", "up", "-d"]]` 時 `ldops plan show` 結束碼 0，輸出依序含「還原上傳前的備份」與 `docker compose up -d`；確認測試先紅後綠
- [x] 1.2 `commands/plan.py` 的 `_rollback_text` 改用 `rollback_actions()` 逐項顯示（`restore` → 還原備份、argv → `shlex.join`，以「→」串接）；1.1 與既有 plan show 測試通過

## 2. 路徑工具搬到 hostpaths.py

- [x] 2.1 新增 `lib/ldops_gateway/hostpaths.py`（`resolve_host_path`、`is_inside`、`is_denied`），`tiers.py`、`plans.py` 改從此 import；新增 `tests/ops-gateway/test_hostpaths.py` 驗證相對路徑以 app_dir 為基準、`..` 不能跳出、deny_paths 命中；既有 `test_tiers.py`、`test_plans.py` 全數通過

## 3. compose_env 設定與執行

- [x] 3.1 `test_config.py` 新增正負向：合法 `compose_env = { LITTLEDUCK_API_IMAGE = "image.txt" }` 可載入；名稱含 `PASS`／`KEY` 等、名稱格式錯、檔案在 app_dir 外（`../x`、`~/x`、絕對路徑在外）、檔案落在 deny_paths、值不是字串時設定被拒且訊息點名 `hosts.<name>.compose_env.<NAME>`
- [x] 3.2 `config.py`：`HostConfig` 新增 `compose_env: tuple[tuple[str, str], ...]`，`_parse_host` 依 design 決策 3 驗證；3.1 通過
- [x] 3.3 `test_runners.py` 新增：`SshRunner(env_files=…)` 組出的遠端字串為 `cd <app_dir> && NAME=$(cat -- '<file>') && export NAME && <argv>`，路徑含空白或 `;` 時仍是單一引號字串；未給 env_files 時與現行相同
- [x] 3.4 `runners.py`：`SshRunner` 新增選填 `env_files`；3.3 通過
- [x] 3.5 `test_flow.py`／`test_plans.py` 新增：設了 `compose_env` 的主機，`docker compose up -d api` 步驟分為 L1、實際送出的遠端指令含 `-f <compose_file>` 與變數前綴；`df -h` 不帶前綴；步驟自帶 `-f` 照舊被去除；`env LITTLEDUCK_API_IMAGE=x docker compose up -d api` 仍為 L2 且不補 `-f`；稽核紀錄的 argv 含 `LITTLEDUCK_API_IMAGE=<image.txt>` 而無值
- [x] 3.6 `targets.py`：`HostTarget.run` 對 compose 指令帶 `env_files`、executed argv 加顯示用 token；新增 `compose_env_note(argv)`；`digest_fields` 只在 `compose_env` 非空時加入；3.5 通過
- [x] 3.7 `test_cli.py` 新增：`ldops read api-staging -- docker compose logs --tail 50 api` 經假 SSH 送出的指令含變數前綴與 `-f`；遠端回傳 cat 失敗時 `read` 回傳非 0 結束碼
- [x] 3.8 `commands/read.py` 的主機路徑改呼叫 `HostTarget.run`（`hcloud` 維持本機），移除自行呼叫的 `with_compose_file`；3.7 與既有 read 測試通過
- [x] 3.9 `test_plans.py`／`test_flow.py` 新增：步驟核准後改 `compose_env` 的檔案，`run` 以雜湊不符拒絕；未設 `compose_env` 的主機，雜湊與改動前相同（以固定計畫比對既有雜湊值）
- [x] 3.10 `test_cli.py` 新增：`plan show` 對 compose 步驟、verify、rollback 顯示 `LITTLEDUCK_API_IMAGE ← image.txt`；`commands/plan.py` 與 `executor.describe` 加入附註後通過

## 4. containers 白名單

- [x] 4.1 `test_config.py` 新增：`containers` 為合法名稱陣列可載入；含空白、`-` 開頭或非字串時被拒
- [x] 4.2 `config.py`：`HostConfig` 新增 `containers: tuple[str, ...]`；4.1 通過
- [x] 4.3 `test_tiers.py` 新增（依 design 決策 4 的流程圖逐條）：白名單內 `docker logs --tail 100 <c>` 為 L0；不在白名單、無 `--tail`、`-f`、多個容器、未知選項皆非 L0；未設 `containers` 時 logs 為 L2、`docker inspect --format {{.State.Status}} any` 維持 L0；設了 `containers` 時 inspect 白名單外容器為 L2；`--format` 不安全時仍為 L2
- [x] 4.4 `tiers.py`：`_docker` 新增 `logs` 規則與 inspect 白名單檢查；4.3 與既有 `test_tiers.py` 通過
- [x] 4.5 ~~`commands/doctor.py` 對 health 中不在白名單的容器發出警告~~：實作時確認 `health` 列出的指令在分級時優先判為 L0、不受 `containers` 影響，警告沒有必要；改以 `test_tiers.py` 的 `test_configured_health_command_stays_l0_with_container_list` 鎖住此行為（design 的風險敘述同步修正）

## 5. 遮罩：extra_mask_names 與 IP

- [x] 5.1 `test_masking.py` 新增：`ECPAY_HASH_IV=abc123`、`"ECPAY_MERCHANT_ID": "3002607"`、`ECPAY_MERCHANT_ID: 3002607` 在 extra 名稱下值被遮、名稱保留；未列入時不遮；IPv4 `203.0.113.45` → `203.0.113.‹masked›`；IPv6 完整與 `::` 形式只留前三組；`12:34:56`、`0.1.0-9f18489`、`1.2.3`、`1.2.3.4.5`、MAC 位址不被遮
- [x] 5.2 `masking.py`：新增 IP 規則（只用於指令輸出，`mask_output`；計畫內容、plan show、稽核 argv 保留完整 IP，實作中經 user 決定）與 `Masker.with_extra_names(names)`；5.1 通過
- [x] 5.3 `test_config.py` 新增：`[policy] extra_mask_names` 合法時兩個角色皆可載入；非字串陣列或名稱格式錯時被拒並點名 `policy.extra_mask_names`；`config.py` 的 `RoleConfig` 新增 `extra_mask_names` 後通過
- [x] 5.4 `test_cli.py` 新增：設定 `extra_mask_names` 後，`ldops read` 的輸出與稽核紀錄都不含該變數值；`commands/base.py` 的 `load_enabled` 改以設定建立 masker 後通過

## 6. 文件

- [x] 6.1 `.claude/skills/ops-gateway/SKILL.md`：主機設定說明加 `compose_env`、`containers`、`[policy] extra_mask_names`；L0 表加 `docker logs --tail N <白名單容器>` 與 inspect 範圍；遮罩清單加 IP；雜湊涵蓋加 `compose_env`；註明「`compose_env` 綁的是檔案不是值，重建的是現行版本」。核對文件中的範例指令可被 `ldops` 依文件分級
- [x] 6.2 `agent-team-ops/ops/host-ops.example.toml` 加三個欄位的註解範例，並確認範例檔能被 `load_role_config` 載入（`test_config.py` 若已有範例載入測試則沿用）
- [x] 6.3 `.claude/skills/host-ops/SKILL.md`：「查問題」改用 `docker logs --tail N <容器>`（白名單外退回 `docker compose logs`）；「更新設定」重建步驟寫成 `["docker", "compose", "up", "-d", "<service>"]`，註明不可加 `env` 前綴或 `-f`；`test_playbooks.py` 若有對應檢查則同步更新並通過
- [x] 6.4 `agent-team-ops/docs/ops-agents.md` 加升級說明：重跑 installer 後需在 `ops/host-ops.toml` 自行加入新欄位，不加則維持舊行為

## 7. 整體驗證

- [x] 7.1 `python -m pytest tests/ops-gateway -q` 全數通過；對本次變更的 Python 檔跑 format／lint 無錯誤
- [x] 7.2 以 `test_flow.py` 的假 SSH fixture（`test_config_update_with_compose_env_runs_end_to_end`）走一次「env-push → `docker compose up -d api` → health」計畫：`plan save` 分級為 L2／L1／L0、`plan show` 正常顯示、`run` 送出的遠端指令含變數前綴

## Workflow follow-up

- 歸檔後在 littleduck_website 重跑 installer，`ops/host-ops.toml` 加入 `compose_env`／`containers`／`extra_mask_names`，以 `/ops api-staging` 重跑更新設定流程驗收（design 的 Migration Plan）。
