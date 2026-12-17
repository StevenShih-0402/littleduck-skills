# Tasks

## 1. 設定（config）

- [x] 1.1 先寫測試（`tests/ops-gateway/test_config.py`）：jenkins 缺 `token_env`／`user_env`／`jobs`、http url、r2 缺 `account_id`、憑證欄位寫成值、主機命名為 `jenkins`／`r2`、github 的 `extra_repos`／`packages` 格式錯誤皆整份失效；合法設定能載入且 `repos` 包含主 repo 與 extra_repos
- [x] 1.2 `config.py`：`SERVICE_SCOPES` 加入 `jenkins`／`r2`，`ServiceConfig` 新增 `url`、`jobs`、`user_env`、`bucket`、`account_id`、`access_key_env`、`secret_key_env`、`extra_repos`、`packages` 與 `repos` 屬性；`_parse_service` 拆成每服務的小解析函式

## 2. GitHub 多 repo 與 GHCR

- [x] 2.1 先寫測試（`test_services.py`、`test_service_api.py`）：`--repo`／`-R` 在清單內保留且不補主 repo、清單外拒絕、未設 extra_repos 時帶 `--repo` 仍拒絕、`GH_REPO` 跟著選定 repo；extra repo 的 api 白名單為 L0；package 的 GET 為 L0、DELETE 單一版本 L2、DELETE package 禁止、清單外 package 拒絕、`%2F` 名稱可比對、`extra_l2` 仍可調嚴
- [x] 2.2 `services.py`：`GithubService` 的範圍檢查與 `prepare`／`environment` 支援 repo 清單
- [x] 2.3 `service_api.py`：`ApiPolicy` 改為多前綴（repo 與 package），加入 package 白名單與 DELETE 分級；`gitlab` 行為不變

## 3. Jenkins 內建 client

- [x] 3.1 先寫測試：`tests/ops-gateway/fake_jenkins.py`（同 `fake_cloudflare.py` 的本機假伺服器）與 `test_jenkins.py`：各 `jk` 指令的請求路徑、folder job 轉換、basic auth header、token 缺漏不發請求、輸出不含 token、403 訊息
- [x] 3.2 新增 `jenkins.py`（`JenkinsRunner`，標準庫 urllib，`LDOPS_JENKINS_API` 覆寫 base 只供測試）
- [x] 3.3 `services.py`：`JenkinsService` 規則表（L0／L1／L2／禁止）、job 清單範圍檢查、不支援指令的說明；`test_services.py` 補分級與拒絕案例
- [x] 3.4 `test_service_flow.py` 補流程：`read` 讀 log、`jk build trigger` 經計畫核准後執行並寫稽核

## 4. R2（rclone）

- [x] 4.1 先寫測試（`test_services.py`）：路徑補上 `ldops_r2:<bucket>/`、含 `:`／`..`／開頭 `/` 拒絕、`--config`／`--s3-…` 拒絕、L0 帶非白名單旗標調 L2、`deletefile`／`delete <path>` 為 L2、`purge`／無路徑 `delete`／根目錄 `rmdir` 禁止；環境變數含 `RCLONE_CONFIG=/dev/null` 與 remote 設定，argv 與稽核不含金鑰
- [x] 4.2 `services.py`：`R2Service`（`program = "rclone"`）規則表、路徑改寫、`environment`／`preflight`

## 5. doctor

- [x] 5.1 先寫測試（`test_cli.py` 或對應 doctor 測試）：r2 缺 `rclone` 失敗、jenkins 印內建 client 且不檢查 Java、各憑證變數名稱未設定時失敗
- [x] 5.2 `commands/doctor.py` 與 `SERVICE_PROGRAMS`：依服務列出所有憑證變數並檢查；`SECRET_LIST_COMMANDS` 不變

## 6. 文件與 kit

- [x] 6.1 `service-ops`：新增 `references/jenkins.md`、`references/r2.md`（含可被 `plan save` 收件的計畫範例），`github.md` 補 packages 與 extra_repos；SKILL.md 的服務清單、護欄（不帶 bucket／URL、`--repo` 只能選 extra_repos）同步；`test_service_references.py` 的設定與 `test_every_reference_has_an_example` 加入新服務
- [x] 6.2 `ops-gateway/SKILL.md`：分級表、範圍說明、doctor 說明、服務名稱清單
- [x] 6.3 `agent-team-ops/`：`ops/service-ops.example.toml` 加 `[services.jenkins]`／`[services.r2]`（皆 `enabled = false`）與 github 的 `extra_repos`／`packages` 註解；`replica.md`、`commands/ops.md` 的服務清單；`docs/ops-agents.md` 新增 Jenkins／R2／GHCR 的 token 最小權限與升級時要手動合併的檔案
- [x] 6.4 README：ops-gateway／service-ops／Replica 的服務清單
- [x] 6.5 只對本次變更的檔案跑 format／lint，執行 `tests/ops-gateway` 與 `tests/agent-team-ops` 全部測試
