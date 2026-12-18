# Proposal

## Why

SDP-262（讓 Otose 查 code_city-releases 的 Release）分析時發現，SDP-261 加的 `extra_repos` 做不到「releases repo 只開 L0」：`gh release list`／`gh release view` 沒有分級規則，比對不到一律 L2，查一次 Release 就要寫計畫逐步核准；`gh api repos/<repo>/releases` 也不在唯讀白名單。另一方面，`extra_repos` 套用和主 repo 一樣的全部規則，`gh secret set`、`gh workflow run` 經核准後都能對它執行；`[policy] extra_l2` 只能調成 L2、不能拒絕，而且網關分級前會拿掉 `--repo`，無法依 repo 區分。本變更（SDP-264）補上這兩個缺口。

## What Changes

- `gh release list`、`gh release view [<tag>]` 列為 L0；其餘 `gh release` 子指令（`create`、`edit`、`delete`、`upload`、`download` 等）維持比對不到規則的 L2。
- `gh api` 唯讀白名單加入 Release 端點：`repos/<repo>/releases`、`releases/latest`、`releases/<id>`、`releases/<id>/assets`、`releases/tags/<tag>`，只帶唯讀旗標的 GET 為 L0。
- `[services.github]` 新增選填 `readonly_repos`：列出的 repo 只允許 L0，分級為 L1 以上的指令（含比對不到規則的 L2、被 `extra_l2` 調高的指令）一律改判**禁止**，`read` 與 `plan save` 都不收。對象 repo 依 `--repo`／`-R` 的值（不帶時為主 repo），`gh api` 則依端點的 `repos/<repo>`。
- `readonly_repos` 的每一項必須是 `repo` 或 `extra_repos` 之一，否則整份設定失效。
- 計畫雜湊：只在設定了 `readonly_repos` 時把它納入服務的雜湊欄位，未設定的設定檔雜湊不變，既有核准不失效。
- 文件與範例同步：`service-ops` 的 `references/github.md`、`SKILL.md`，`ops-gateway` 的 `SKILL.md`，`agent-team-ops/ops/service-ops.example.toml`（以註解示範）、`docs/ops-agents.md`。既有設定檔不用改。

與 issue 原文的差異：
- 「宣告某個 repo 唯讀」落為 `readonly_repos` 清單（而非在 `extra_repos` 每一項加屬性），既有 `extra_repos = ["owner/name"]` 寫法不變；主 repo 也可以列入。
- 唯讀 repo 上的 L1 以上一律判為**禁止**（不是調成 L2），因為 L2 仍可經逐步核准執行，達不到「只開 L0」。
- `gh release download` 不列 L0：它會把檔案寫到本機工作目錄，不屬於唯讀查詢。

## Capabilities

### New Capabilities
無。

### Modified Capabilities
- `ops-gateway`：新增 `gh release list`／`view` 的 L0 規則；`gh api` 唯讀白名單加入 Release 端點；新增 github 唯讀 repo 的分級規則；github 設定驗證加入 `readonly_repos`。
- `service-ops-skill`：github reference 記載 Release 查詢與唯讀 repo 的行為。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/` 的 `config.py`（`readonly_repos` 欄位與驗證）、`services.py`（`gh release` 規則、唯讀 repo 判定、雜湊欄位）、`service_api.py`（Release 端點白名單）。
- 測試：`tests/ops-gateway/` 的 `test_config.py`、`test_services.py`、`test_service_api.py`，必要時 `test_service_references.py`。
- 文件與 kit：`service-ops` skill、`ops-gateway` SKILL.md、`agent-team-ops/ops/service-ops.example.toml`、`agent-team-ops/docs/ops-agents.md`。
- 相容性：新欄位選填、新增 L0 只放寬唯讀查詢；未設定 `readonly_repos` 的專案行為與雜湊都不變。
