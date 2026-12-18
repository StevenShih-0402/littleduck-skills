# Design

## Context

網關 `ldops` 的 `github` 服務由 `GithubService`（`services.py`）以規則表分級，比對不到一律 L2；`gh api` 另交給 `service_api.py` 的 `GITHUB_API`（`ApiPolicy`）檢查端點範圍與唯讀白名單。SDP-261 加的 `extra_repos` 讓 `--repo`／`-R` 能選清單內的 repo：`GithubService.classify` 分級前會用 `_without_repo` 拿掉 `--repo`，所以所有 repo 走同一套規則。`[policy] extra_l2` 只能把 L0／L1 調成 L2，L2 仍可經 `/ops` 逐步核准執行。

結果：查 Release 一律 L2；releases repo 上的 `gh secret set`、`gh workflow run` 經核准仍能執行，無法做到「這個 repo 只開 L0」。

## Goals / Non-Goals

**Goals：**
- `gh release list`／`gh release view` 與 `gh api` 的 Release GET 為 L0。
- github 可宣告唯讀 repo：只允許 L0，其餘判為禁止。
- 未設定 `readonly_repos` 的專案行為與計畫雜湊都不變。

**Non-Goals：**
- `gh release download`／`create`／`delete` 等寫入或落地檔案的指令（維持 L2）。
- gitlab、woodpecker 的唯讀 repo（目前只有 github 有多 repo）。
- 讓 `extra_l2` 能依 repo 區分或支援「禁止」。

## Decisions

### 1. 分級流程：唯讀 repo 在最後一關把 L0 以外判為禁止

```mermaid
flowchart TD
    %% 宣告區
    Start(["gh 指令進入"])
    ScopeCheck{"範圍合法？"}
    Refuse(["拒絕，不執行"])
    IsApi{"gh api？"}
    ApiTier("端點白名單分級")
    RuleTier("規則表分級")
    Policy("套用 extra_l2")
    ResolveRepo("找出對象 repo")
    IsReadonly{"在 readonly_repos？"}
    IsL0{"分級為 L0？"}
    Forbidden(["禁止"])
    Tiered(["L0 執行／L1–L2 進計畫"])

    %% 連線區
    Start ==> ScopeCheck
    ScopeCheck -- "否" --> Refuse
    ScopeCheck == "是" ==> IsApi
    IsApi -- "是" --> ApiTier
    IsApi == "否" ==> RuleTier
    ApiTier --> Policy
    RuleTier ==> Policy
    Policy ==> ResolveRepo
    ResolveRepo ==> IsReadonly
    IsReadonly == "否" ==> Tiered
    IsReadonly -- "是" --> IsL0
    IsL0 -- "是" --> Tiered
    IsL0 -- "否" --> Forbidden
```

- 對象 repo：一般指令取 `--repo`／`-R` 的值（不帶時為主 `repo`）；`gh api` 取端點 `repos/<owner>/<name>` 的部分，packages 端點不屬於任何 repo，不受影響。比對不分大小寫。
- 唯讀判定放在 `extra_l2` 之後：被 `extra_l2` 調成 L2 的讀取在唯讀 repo 上會變成禁止，方向仍是「只會更嚴」。
- 判為禁止而不是 L2：L2 仍可經逐步核准執行，達不到 issue 要的「只開 L0」。`read` 與 `plan save` 既有的禁止處理（`commands/read.py`、`plans.py`）直接沿用，不用新增路徑。

依據：`.claude/skills/ops-gateway/lib/ldops_gateway/services.py`、`service_api.py`

### 2. 設定形式：`readonly_repos` 清單

```toml
[services.github]
repo = "acme/code_city"
extra_repos = ["acme/code_city-releases"]
readonly_repos = ["acme/code_city-releases"]
```

- 選清單而非把 `extra_repos` 改成表格（`{ repo = "…", readonly = true }`）：既有 `extra_repos = ["owner/name"]` 寫法不用改，驗證也簡單。
- 每一項必須是 `repo` 或 `extra_repos` 之一，避免打錯名稱卻以為已經唯讀；主 repo 也可列入（整個服務只剩 L0）。
- `digest_fields` 只在有設定時加入 `readonly_repos`，與 `extra_repos`／`packages` 的做法一致，未設定的服務雜湊不變。

### 3. `gh release` 規則與 API 白名單

| 指令／端點 | 分級 | 備註 |
|------|------|------|
| `gh release list` | L0 | `max_positionals=0`；`--order`／`-O` 加進帶值旗標，避免值被當成位置參數 |
| `gh release view [<tag>]` | L0 | `max_positionals=1` |
| `gh release download` 等其他子指令 | L2 | 不加規則，走比對不到的 L2；`download` 會寫本機檔案，不算唯讀 |
| `gh api repos/<repo>/releases` | L0 | 唯讀旗標同既有白名單 |
| `…/releases/latest`、`…/releases/<數字>`、`…/releases/<數字>/assets`、`…/releases/tags/<tag>` | L0 | `_github_scopes` 的 readable 正規表示式；tag 段為 `[^/]+` |

## Risks / Trade-offs

- [Release 內容可能含敏感字串] → 輸出照常經遮罩與截斷，與其他 L0 相同。
- [`gh release view --web` 會嘗試開瀏覽器] → 只是本機行為、不改遠端狀態，維持 L0；reference 註明不要用。
- [唯讀 repo 上被 `extra_l2` 調高的讀取變成禁止] → 屬於調嚴，符合 `[policy]` 只能調嚴的原則；在文件說明。

## Migration Plan

既有設定檔不用改。要讓某 repo 唯讀時，在 `[services.github]` 加 `readonly_repos`；加入後該服務的計畫雜湊改變，先前核准的計畫需重新核准。各專案以重跑 `install.sh agent-team-ops` 升級網關（code_city 的設定由 SDP-262 處理）。
