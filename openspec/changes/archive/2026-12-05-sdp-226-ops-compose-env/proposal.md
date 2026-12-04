# Proposal

## Why

SDP-225 在 littleduck_website 實機導入 Nana（host-ops）後發現網關 `ldops` 有幾個缺口（SDP-226，並併入 SDP-216 的上游要求）：

- staging／prod 的 compose 檔用 `image: ${LITTLEDUCK_API_IMAGE:?…}`。這個值由 CD 帶入，不在主機 `.env`，網關卻沒辦法帶變數。結果「推 `.env` → 重建容器」一定要 user 手動補一步，連 L0 的 `docker compose ps`／`logs` 都因插值失敗而不能用。
- `docker logs` 沒有規則，被判 L2；`docker inspect` 可以讀全機任何容器（含同主機的 mygo），沒有範圍。
- 遮罩只認內建名稱規則，`ECPAY_HASH_IV`、`ECPAY_MERCHANT_ID` 這類名稱不會被遮；log 中的 IP 也會原樣外露。
- `ldops plan show` 遇到 `rollback = ["restore", [...]]`（文件明載的合法格式）會丟 `TypeError`，核准前看不到步驟細節。

## What Changes

- **主機設定新增 `compose_env`**：`compose_env = { LITTLEDUCK_API_IMAGE = "image.txt" }`，鍵是環境變數名稱，值是 `app_dir` 內的檔案（內容就是變數值，例：CD 上傳的 `image.txt`）。
  - 網關在主機上執行**任何** `docker compose` 指令時（`read` 的 L0、計畫的 exec／verify／rollback），先從這些檔案讀值、帶入環境再執行；分級規則不變，`up -d` 仍是 L1。
  - 變數值只在主機端讀取，不經過 Agent，也不出現在本機 argv、計畫與稽核紀錄。
  - 設定驗證：名稱須為環境變數格式、不得像秘密（含 `SECRET`／`TOKEN`／`PASS`／`KEY` 等）；檔案須在 `app_dir` 內、不在 `deny_paths`。
  - `compose_env` 納入核准雜湊；`plan show` 顯示 compose 步驟會帶入哪些變數、來自哪個檔案。
- **主機設定新增 `containers` 白名單**：
  - `docker logs --tail N <容器>`（不可 `-f`）在容器屬於白名單時為 L0。
  - 設了 `containers` 時，`docker inspect` 只有指定白名單內的容器才算 L0，其餘 L2。
  - 未設 `containers` 時：`docker logs` 維持 L2、`docker inspect` 維持現行規則（向下相容）。
- **`[policy] extra_mask_names`**：列出額外要遮罩值的變數名稱（兩個角色都適用），只能讓遮罩更嚴。
- **內建遮罩新增 IP**：IPv4 遮最後一段（`203.0.113.‹masked›`），IPv6 只保留前三組。
- **修正 `plan show`**：rollback 為動作清單時逐項顯示（`restore` → 還原備份；argv → 指令），不再丟例外。
- **文件**：`ops-gateway/SKILL.md`、`agent-team-ops/ops/host-ops.example.toml`、`agent-team-ops/docs/ops-agents.md` 說明新欄位；`host-ops` skill 的「查問題」「更新設定」playbook 改用 `docker logs`／帶 `compose_env` 的 compose 指令。

**不是破壞性變更**：新欄位皆選填，未設定時行為與現行相同。唯一調嚴的是「設了 `containers` 之後的 `docker inspect`」，只對主動加設定的專案生效。

**不在本 change**：

- 讓計畫步驟自帶變數值（做法 A）或辨認 `env NAME=… docker compose`（做法 C）：`env …` 開頭的指令仍比對不到規則、判 L2。要換映像版本仍走 CD。
- `docker ps` 的容器範圍過濾、資料庫查詢結果的個資欄位遮罩、`nginx -t`。
- littleduck_website 本身的設定（`ops/host-ops.toml` 加 `compose_env`／`containers`／`extra_mask_names`）：修好後在該專案重跑 installer 並以 `/ops api-staging` 驗收。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `ops-gateway`：主機設定新增 `compose_env` 與 `containers`；compose 指令帶入主機檔案變數；`docker logs` 與 `docker inspect` 的分級依容器白名單；遮罩新增 `extra_mask_names` 與 IP 規則。
- `ops-approval`：核准雜湊納入 `compose_env`；`plan show` 正確顯示動作清單型 rollback，並列出 compose 步驟帶入的變數來源。
- `host-ops-skill`：「查問題」「更新設定」playbook 改用新規則（`docker logs --tail N <容器>`、compose 指令由網關帶入映像變數）。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/`（`config.py`、`tiers.py`、`targets.py`、`runners.py`、`masking.py`、`plans.py`、`commands/base.py`、`commands/read.py`、`commands/plan.py`、`executor.py`）。
- 測試：`tests/ops-gateway/`（`test_config.py`、`test_tiers.py`、`test_masking.py`、`test_runners.py`、`test_cli.py`、`test_plans.py`、`test_flow.py`）。
- 文件：`.claude/skills/ops-gateway/SKILL.md`、`.claude/skills/host-ops/SKILL.md`、`agent-team-ops/ops/host-ops.example.toml`、`agent-team-ops/docs/ops-agents.md`。
- 已安裝的專案需重跑 installer 更新 `ops-gateway`；不改設定就維持舊行為。
