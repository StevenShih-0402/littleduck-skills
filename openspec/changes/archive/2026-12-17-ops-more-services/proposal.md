# Proposal

## Why

SDP-258 盤點發現，各專案還有幾個外部服務維運 Agent 碰不到：mygo_v2_anon 的 CI／CD 全在 Jenkins，littleduck_website 的 DB 備份與 mygo_v2_anon 的圖片放在 Cloudflare R2，兩個專案的映像都推到 GHCR，code_city 的發版在另一個 repo（code_city-releases）。網關 `ldops` 目前只支援 GitHub、GitLab、Woodpecker、Cloudflare DNS，而且每個服務只能有一個 repo，這些操作只能由 user 手動做。本變更（SDP-261）只處理網關這一側；各專案的啟用設定由 SDP-258 底下其他 sub-issue 處理。

## What Changes

- 新增 `jenkins` 服務：由網關**內建 REST client**（程式名 `jk`，同 `cf` 的做法）操作，不需要 Java。範圍是設定的 `url` 加 `jobs` 清單。L0：job 狀態、build 清單與結果、console log（遮罩並截斷）；L1：觸發 job（可帶參數）；L2：停止執行中的 build；credentials 一律不提供。
- 新增 `r2` 服務：以 `rclone` 操作，bucket 由設定決定。網關以環境變數組出臨時 remote（S3 相容、Cloudflare provider），Agent 只寫 bucket 內的相對路徑。L0：`ls`／`lsl`／`lsf`／`lsjson`／`size`；L2：`deletefile`、`delete`（必須指定路徑）；禁止：`purge`、刪整個 bucket（`rmdir` 根目錄）。憑證用 bucket 級 R2 API token（S3 access key），只寫環境變數名稱。
- GitHub 新增 `packages` 清單（GHCR）：`gh api` 允許 `users|orgs/<owner>/packages/container/<name>` 與其 `versions`、`versions/<id>`。GET 為 L0；`-X DELETE` 刪單一版本為 L2；刪整個 package 為禁止；清單外的 package 拒絕。
- GitHub 新增 `extra_repos` 清單：`--repo`／`-R` 可以帶，但值必須是 `repo` 或 `extra_repos` 之一，否則拒絕；不帶時照舊補上主 repo。`gh api` 的端點也可落在任一已設定的 repo 底下。
- `doctor` 檢查新服務：jenkins 顯示使用內建 client 並檢查 `user_env`／`token_env`；r2 檢查 `rclone` 在 PATH（印版本）與 `access_key_env`／`secret_key_env`。
- 文件同步：`service-ops` 新增 `references/jenkins.md`、`references/r2.md`，`github.md` 補 packages 與 extra_repos；`ops-gateway` SKILL、`service-ops.example.toml`、`replica.md`、`/ops`、`docs/ops-agents.md`、README 的服務清單一併更新。
- 新服務照現有規則：比對不到規則一律 L2、禁止清單、輸出遮罩、稽核、`[policy] extra_l2` 只能調嚴。

與 issue 原文的差異：
- Jenkins 不用 `jenkins-cli.jar`，改內建 REST client，所以不需要 Java，doctor 也不檢查 Java（user 於 2026-12-17 選定）。
- Jenkins credentials 不提供任何指令（原文建議 L2）。REST 端的 credentials API 需外掛且回應可能含秘密欄位，風險高於效益；需要時由 user 在 Jenkins UI 操作。
- R2 用 `rclone` 而非 `wrangler r2`：wrangler 用帳號級 API token，無法只限定單一 bucket。
- `extra_repos` 本次只支援 `github`。

## Capabilities

### New Capabilities
無。Jenkins、R2、GHCR 與多 repo 都是既有 `ops-gateway` 的服務分級與範圍限定，併入該能力，不另開。

### Modified Capabilities
- `ops-gateway`：新增 jenkins 內建 client、r2（rclone）服務、GHCR packages 範圍與 API 分級、github 多 repo 範圍；doctor 涵蓋新服務；服務範圍限定的需求改寫為允許清單內的 repo。
- `service-ops-skill`：references 增加 jenkins、r2，github reference 補 packages 與 extra_repos；不繞過網關的程式清單加上 `rclone`。
- `agent-team-ops-kit`：服務設定範例列出六個服務；設定文件說明 Jenkins／R2 token 的最小權限與 GHCR 所需的 token 範圍。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/` 的 `config.py`（新服務欄位與驗證）、`services.py`（JenkinsService、R2Service、github 多 repo）、`service_api.py`（packages 端點與 DELETE 分級）、新增 `jenkins.py`（內建 client）、`commands/doctor.py`。
- 測試：`tests/ops-gateway/` 對應新增 `test_jenkins.py`（以本機假伺服器，同 `fake_cloudflare.py`）與擴充 `test_config.py`、`test_services.py`、`test_service_api.py`、`test_service_references.py`。
- 文件與 kit：`service-ops` skill、`ops-gateway` SKILL.md、`agent-team-ops/`（example toml、replica.md、ops.md、docs/ops-agents.md）、README。
- 外部依賴：r2 需要本機安裝 `rclone`；jenkins 只用標準庫。不影響既有服務的設定格式（新欄位皆為選填），屬向後相容。
