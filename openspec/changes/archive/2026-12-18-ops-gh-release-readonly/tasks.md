# Tasks

## 1. 設定（config）

- [x] 1.1 先寫測試（`tests/ops-gateway/test_config.py`）：`readonly_repos` 列入 `repo` 或 `extra_repos`（大小寫不同也可）時能載入；列入未設定的 repo、非 owner/name 格式時整份失效並指出 `services.github.readonly_repos`
- [x] 1.2 `config.py`：`ServiceConfig` 新增 `readonly_repos`，`_github_fields` 解析並驗證

## 2. gh release 與 API 白名單

- [x] 2.1 先寫測試（`test_services.py`、`test_service_api.py`）：`gh release list`（含 `--limit`、`--order desc`、`--repo <extra>`）與 `gh release view [<tag>]` 為 L0 並補 `--repo`；`release list` 帶多餘位置參數拒絕；`release download`／`delete` 為 L2；`extra_l2 = ["gh release list"]` 調為 L2；`releases`、`releases/latest`、`releases/123`、`releases/123/assets`、`releases/tags/v1.0.0` 的 GET 為 L0，`-X POST`／`-f` 為 L2
- [x] 2.2 `services.py`：`GithubService.rules` 加 `release list`／`release view`，`value_options` 加 `--order`／`-O`
- [x] 2.3 `service_api.py`：`_github_scopes` 的 readable 加入 Release 端點

## 3. 唯讀 repo

- [x] 3.1 先寫測試（`test_services.py`）：唯讀 extra repo 上 `gh release view`、`gh run list`、`gh api repos/<ro>/releases` 為 L0；`gh secret set`、`gh workflow run`、`gh run rerun`、比對不到的指令、`gh api -X DELETE repos/<ro>/releases/1` 為禁止且理由寫出 repo；被 `extra_l2` 調高的讀取為禁止；主 repo 不受影響；主 repo 列入唯讀時不帶 `--repo` 的 L1 為禁止；packages 端點不受影響
- [x] 3.2 `services.py`：`GithubService.classify` 依對象 repo（`--repo` 值、主 repo 或 api 端點的 `repos/<repo>`）套用唯讀判定；`digest_fields` 只在有設定時加入 `readonly_repos`（測試：未設定時雜湊與升級前相同）
- [x] 3.3 流程測試（`test_service_flow.py` 或對應檔）：`read` 對唯讀 repo 的 L0 正常執行、L1 指令被拒；`plan save` 含唯讀 repo 上 `gh secret set` 的計畫被拒並指出步驟
- [x] 3.4 （實作時追加）`GithubService.secret_value_problem` 先拿掉已選定的 `--repo`：原本 `plan save` 以原始 argv 數位置參數，`--repo <extra>` 的值被當成秘密值，對 extra repo 的 `gh secret set` 一律被拒（SDP-261 遺留），也讓唯讀 repo 的拒收理由不是「禁止」；補 `test_selected_repo_is_not_taken_as_secret_value` 與 `test_secret_set_on_writable_extra_repo_saved_as_l2`

## 4. 文件與 kit

- [x] 4.1 `service-ops/references/github.md`：指令表加 `gh release list`／`view`（L0，`--web` 不要用），`gh api` 白名單加 Release 端點，新增「唯讀 repo」小節（只 L0、其餘禁止、不要為它寫計畫）；`service-ops/SKILL.md` 護欄補一句
- [x] 4.2 `ops-gateway/SKILL.md`：分級表與範圍說明加 `gh release`、Release 端點與 `readonly_repos`；設定欄位說明加 `readonly_repos`
- [x] 4.3 `agent-team-ops/ops/service-ops.example.toml`：以註解示範 `readonly_repos`；`agent-team-ops/docs/ops-agents.md`：說明 `readonly_repos` 的用途、加入後計畫需重新核准
- [x] 4.4 檢查 `test_service_references.py` 是否需補案例（reference 的計畫範例仍能被 `plan save` 收件）：github.md 未新增計畫範例，既有測試全數通過，不需補
- [x] 4.5 只對本次變更的檔案跑 format／lint，執行 `tests/ops-gateway` 與 `tests/agent-team-ops` 全部測試
