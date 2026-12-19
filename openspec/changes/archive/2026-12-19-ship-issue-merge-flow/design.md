# Design

## Context

`issue-integrator` 分檢查、收尾、歸檔、合併四段，只有合併段會看主幹有沒有前進。並行任務一多，就會出現：

- 衝突到合併段才發現。這時 change 已歸檔，不能退回開發 Agent，只能停下等 user。
- PR 衝突時 GitHub 不建立 merge ref，CI 不會執行，`statusCheckRollup` 是空的，容易誤判為「無 CI」。
- A 重驗時 B 合併了，A 就要重驗；兩個任務可以一直互相使對方失效。
- 合併段用 rebase，收尾 HEAD 不再是祖先，而且要 force push（luke 曾被權限檢查擋下）。
- `timeout 30m gh pr checks --watch` 超過單次 Bash 上限（10 分鐘）。

參考來源是 ignsw_agents_team 的 `merge-lock.sh`（IGN-320）與分段等 CI（IGN-250）。前者 2026-12-17 才合併，還沒有實際使用的成效紀錄，所以本變更取它的行為規則，不照搬實作。

## Goals / Non-Goals

**Goals：**
- 衝突在整輪檢查之前就發現並處理，不消耗退回次數。
- 同一 repo 的合併段互斥；鎖可跨多次指令，中斷後可沿用，不會永久卡住。
- PR 開出後不因同步主幹改寫歷史。
- 既有專案只更新 skill 也能運作；沒有腳本時照舊執行。

**Non-Goals：**
- 跨機器的合併鎖：鎖在本機的 git 目錄，只管同一份 clone 的所有 worktree。
- 自動解合併段（歸檔後）的衝突。
- 減少版本號、README 這類衝突本身（片段檔，SDP-275）。

## Decisions

### 1. 三個時機試合併，有衝突就同步後重新檢查

```mermaid
flowchart TD
    %% 宣告區
    Start(["實作完成"])
    subgraph PrePR["PR 前"]
        TryCheck{"檢查前衝突？"}
        Check("檢查與審查")
        TryFinish{"收尾前衝突？"}
    end
    Finish("收尾、開 PR")
    subgraph InPR["PR 中"]
        TryCi{"等 CI 前衝突？"}
        WaitCi("分段等 CI 與審核")
    end
    subgraph Sync["同步主幹"]
        BeginMerge("主對話開始 merge")
        Resolve{"開發 Agent 解得開？"}
        Push("提交並一般 push")
    end
    Archive(["歸檔後進合併段"])
    AskUser(["停下問 user"])

    %% 連線區
    Start ==> TryCheck
    TryCheck == "否" ==> Check
    Check ==> TryFinish
    TryFinish == "否" ==> Finish
    Finish ==> TryCi
    TryCi == "否" ==> WaitCi
    WaitCi ==> Archive
    TryCheck -- "是" --> BeginMerge
    TryFinish -- "是" --> BeginMerge
    TryCi -- "是" --> BeginMerge
    BeginMerge --> Resolve
    Resolve -- "是" --> Push
    Resolve -- "否" --> AskUser
    Push -- "重新檢查，不計退回" --> TryCheck
```

- `base-sync.sh` 以 `git merge-tree --write-tree`（git 2.38 起）試合併，不動工作樹與 index。
- 沒衝突但主幹有前進：還沒有 PR 時，integrator 在檢查前直接合入，檢查就是對著最新主幹跑，收尾重切時 merge commit 會被攤平。已有 PR 時不合入，避免每輪都多一筆 merge commit，留給合併段處理。
- 收尾前只看衝突：沒衝突就不合入，否則剛做完的檢查會失效。
- 同步由主對話開始 merge，而不是由開發 Agent：fullstack 的衝突可能同時落在前端、後端與兩者之外（例：根目錄 README），沒有一個開發 Agent 的寫入範圍能全部涵蓋。主對話只解兩端之外的檔案。
- 合入後測試失敗照一般退回處理：沒有文字衝突的語意問題需要開發 Agent 修程式，性質與退回相同。

### 2. 合併段持鎖，改用 merge

```mermaid
sequenceDiagram
    participant A as 任務 A
    participant Lock as 合併鎖
    participant B as 任務 B
    participant GH as GitHub

    A->>Lock: acquire
    Lock-->>A: 取得
    B->>Lock: acquire，每次最多等 9 分鐘
    A->>A: merge 最新主幹並重跑檢查
    A->>Lock: renew
    A->>GH: 一般 push
    A->>GH: 分段等 CI
    A->>Lock: renew
    A->>GH: 合併已驗證的 commit
    GH-->>A: MERGED
    A->>Lock: release
    Lock-->>B: 取得
    B->>B: merge 最新主幹並重跑檢查
```

- **位置**：`<git common dir>/littleduck-merge.lock`。同一 repo 的所有 worktree 共用，不進版控，不需要設定。
- **識別**：以 change-id 為持有者，因為合併段由多次獨立的 Bash 呼叫組成，沒有能持續存活的程序可當持有者（`flock` 因此不適用，macOS 也沒有內建）。
- **指令分開**：`acquire` 用來取得或中斷後接續，`renew` 只在鎖仍是自己的時成功。呼叫端只看結束碼，不必解析文字判斷「取得」與「沿用」。
- **殘留**：持有者的 PR 已 MERGED／CLOSED，或超過 120 分鐘沒有 renew。查不到 PR 狀態時不算殘留。
- **清除**：先取得一個短暫的互斥目錄（`<鎖>.guard`），在裡面重新核對持有者才移除。只靠改名不夠：實測多個等待者同時判定殘留時，較慢的那個會把新持有者剛建好、還沒寫記錄的鎖搬走。
- **時間**：每次等 540 秒、最多 10 次（90 分鐘），逾時停下回報。
- **次數**：主幹在等 CI 期間仍可能被人工合併推進，所以重驗最多 3 次。

### 3. 收尾遇到 merge commit 不重切

範圍內有 merge commit 時 `reset --soft` 會把主幹的改動混進功能 commit，所以只在 `git rev-list --merges <收尾 HEAD>..HEAD` 為空時重切。代價是這種情況 PR 會留下 WIP commit；比起主幹改動混入，這個代價較小。還沒有 PR 時不受影響：起點取 merge-base，合入的主幹內容不在範圍內。

增量審查的範圍跨過 merge commit 時，`git diff <已審到> HEAD` 會含主幹的改動，因此加上「本分支相對主幹改過的檔案」作為路徑限制。兩邊都改過的檔案仍會出現主幹的改動，這正好是需要看的地方。

### 4. 分段等 CI

`ci-wait.sh` 每次最多等 540 秒，結束碼區分通過（0）、失敗（1）、錯誤（2）、仍在跑（3）、PR 衝突（4）。呼叫端以「上限分鐘數 ÷ 9，無條件進位」為最多次數。查詢只用一次 `gh pr view --json headRefOid,mergeable,statusCheckRollup`，同名 check 取最新一筆；不用 `gh pr checks --json`，因為較舊的 `gh`（例：Ubuntu 24.04 內建的 2.45）沒有這個選項。單次查詢失敗視為暫時性問題，下一輪再查。

## Risks / Trade-offs

- [持有者忘記釋放] → PR 合併或關閉後等待者立即清除；其他情況 120 分鐘後清除。
- [重跑檢查超過 120 分鐘沒有 renew，鎖被別人清掉] → push 與合併前都要 renew，失敗就停下，不會兩個任務都合併。
- [clone 不同份就互不知道] → `--match-head-commit` 與合併前再 fetch 仍在，最多是多重驗一次。
- [既有專案的 `ship-issue.md` 不認得「需同步主幹」] → integrator 的回報寫明下一步該做什麼，主對話照做即可；文件另列升級步驟。

## Migration Plan

1. 專案重跑 installer，取得新的 skill 與腳本。
2. 依 `docs/multi-agent-workflow.md` 的升級段落，手動合併 `ship-issue.md`、`CLAUDE.md`、integrator 定義檔。
3. 還原：改回舊版 skill 即可；殘留的鎖目錄不影響舊版流程。

## Open Questions

無。
