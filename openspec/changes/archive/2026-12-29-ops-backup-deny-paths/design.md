# Design

## Context

動機見 `proposal.md`。`deny_paths` 的判斷集中在 `hostpaths.is_denied_path`，讀檔分級、`put` 收件與 `compose_env` 驗證都經過它。它只比對「等於或位於其下」，所以 `.env.ldops-bak-…` 不算 `.env`。

## Goals / Non-Goals

**Goals:** 網關自己產生的檔案沿用原檔的保護，既有設定檔不用改。

**Non-Goals:** `ldops approve` 的二次驗證；清除主機上既有的備份檔。

## 判斷流程

```mermaid
flowchart TD
    %% 宣告區
    Start(["要讀取或上傳的路徑"])
    Normalize("以 app_dir 正規化")
    InDenied{"在 deny_paths 內？"}
    IsCopy{"是受保護檔案的備份或暫存檔？"}
    Denied(["視為受保護"])
    Continue(["繼續其他檢查"])

    %% 連線區
    Start ==> Normalize
    Normalize ==> InDenied
    InDenied -- "是" --> Denied
    InDenied == "否" ==> IsCopy
    IsCopy -- "是" --> Denied
    IsCopy == "否" ==> Continue
```

依據：`.claude/skills/ops-gateway/lib/ldops_gateway/hostpaths.py`

## Decisions

### 1. 在 `is_denied_path` 比對後綴

除了原本的比對，再檢查路徑是否以 `<項目>.ldops-bak-` 或 `<項目>.ldops-tmp.` 開頭。三個呼叫點一起生效，`.absent` 標記也涵蓋在內。`deny_paths` 列的是目錄時，目錄內檔案的備份本來就在該目錄下。後綴常數與 `executor.py` 共用，避免日後只改一邊。

替代方案是要求使用者在 `deny_paths` 自行列出備份，但檔名含 plan id，無法事先列出。

### 2. `.git` 只加在範例設定

是否存在 `.git`、應用程式目錄在哪裡都因專案而異，所以不寫死在網關，由文件提醒既有專案手動加入。

## Risks / Trade-offs

- [既有專案沒有手動加入 `.git`] → `docs/ops-agents.md` 的升級說明列出這一步。
