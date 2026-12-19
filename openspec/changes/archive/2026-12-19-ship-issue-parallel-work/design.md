# Design

## Context

`/ship-issue` 由主對話派工，步驟之間靠 `handoff.md` 的狀態區塊交接，所以進度本來就在檔案裡，只是沒有人在重新執行時讀它。Agent 的 Bash 前景呼叫最長 10 分鐘，等鎖加上執行很容易超過。

## Goals / Non-Goals

**Goals**
- 並行的 issue 不再因為紀錄檔與版號衝突。
- 同一台機器上的重型指令一次只跑一個，不留殘留鎖。
- 重新執行 `/ship-issue` 就接續，判斷邏輯有測試。

**Non-Goals**
- 不排定先後順序：等待者輪詢搶鎖，不保證先到先得。
- 不管容器內或其他機器上的指令。
- 不自動處理未提交的修改或分岔的分支。

## 流程圖

中斷後重新執行時，怎麼決定從哪一步開始：

```mermaid
flowchart TD
    %% 宣告區
    Start(["重新執行 ship-issue"])
    HasBranch{"有這張 issue 的分支？"}
    Merged{"PR 已合併？"}
    HasWorktree{"worktree 還在？"}
    Clean{"工作樹乾淨且未分岔？"}
    Stage("讀狀態區塊的階段")
    Fresh(["全新開工"])
    Done(["回報已完成"])
    Rebuild("從分支重建 worktree")
    StopUser(["停下交給 user"])
    Jump(["跳到對應步驟"])

    %% 連線區
    Start ==> HasBranch
    HasBranch -- "沒有" --> Fresh
    HasBranch == "有" ==> Merged
    Merged -- "是" --> Done
    Merged == "否" ==> HasWorktree
    HasWorktree -- "不在" --> Rebuild
    Rebuild --> Clean
    HasWorktree == "在" ==> Clean
    Clean -- "否" --> StopUser
    Clean == "是" ==> Stage
    Stage ==> Jump
```

兩個專案同時要跑測試，其中一個用背景執行：

```mermaid
sequenceDiagram
    %% 宣告區
    participant AgentA as 專案 A 的 Agent
    participant Lock as 排隊鎖
    participant AgentB as 專案 B 的 Agent

    %% 連線區
    AgentA->>Lock: run 測試
    Lock-->>AgentA: 取得，開始執行
    AgentB->>Lock: 背景 run --out 輸出檔
    Note over Lock,AgentB: B 輪詢等待，指令還沒執行
    loop 每次最多 9 分鐘
        AgentB->>AgentB: wait --out 輸出檔
    end
    AgentA-->>Lock: 測試結束，核心釋放鎖
    Lock-->>AgentB: 取得，開始執行
    AgentB->>AgentB: wait 讀到結束行，取得結果
```

## Decisions

1. **用 `flock`，不用目錄鎖。** 參考專案以目錄當鎖，要自己判斷持有者是否還活著，腳本超過一千行。檔案鎖由核心管理，程序結束就釋放。macOS 沒有 `flock` 指令，改由內建的 perl 取同一種鎖。合併鎖不能這樣做，因為它跨多次獨立的指令，沒有能一直存活的程序。
2. **指令不繼承鎖。** 編譯器等工具會留下常駐程序，繼承了就會一直占住鎖。代價是包裝程序被 `kill -9` 時，還在執行的指令不再受保護；影響只是可能同時跑兩個，可以接受。
3. **背景執行加分段等待。** 等鎖加上執行可能超過單次 Bash 呼叫的 10 分鐘，所以 `run --out` 把輸出與結束行寫進檔案，`wait` 每次最多等 9 分鐘。`wait` 同時確認執行程序還在，程序死掉時不會一直等。
4. **以結束行的「來源」判讀。** 指令自己也可能回 `75` 或 `2`，只看結束碼會把「沒有執行」當成「測試失敗」。
5. **無法加鎖時照常執行。** 排隊只是為了省記憶體，不應該因此擋住流程；結束行會標示「未加鎖」。
6. **判斷進度寫成腳本，不寫成提示詞。** 分支、PR、工作樹、階段的組合很多，寫成腳本才能逐一測試，也不會每次判斷不同。腳本只讀不改，重建 worktree 的指令印出來由主對話執行。
7. **寧可停下，不猜。** 有未提交的修改、分岔、做到一半的 merge 時停下。唯一的例外是提案還沒提交過、而且只有變更目錄有檔案，那是 architect 的半成品，由它接著寫。
8. **距離最後一筆 commit 不到 15 分鐘時先問 user。** 以前看到既有分支就停，剛好擋住兩個 session 同時做同一張 issue；改成自動接續後要另外防這件事。
9. **片段檔用 issue 代號命名。** 一張 issue 只有一條分支會寫它，所以不會衝突。決策永久保留在各自的檔案，不再合併；變更紀錄在發版時合併。

## Risks / Trade-offs

- 背景指令等鎖最多 1 小時。超過時停下回報，不改成不加鎖執行。
- 沒有先到先得：很多任務同時等時，運氣差的可能等比較久。
- 已安裝的專案若只更新 skill，重型指令會排隊，但中斷後仍照舊停下。
- 決策分散在多個檔案，要看全部時得列出整個目錄。

## Migration Plan

重跑 installer，再依 `docs/multi-agent-workflow.md` 的「升級」一節合併骨架檔。各專案的轉換另開 issue。
