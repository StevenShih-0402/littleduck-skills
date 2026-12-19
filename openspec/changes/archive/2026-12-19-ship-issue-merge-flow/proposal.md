# Proposal

## Why

同一個 repo 並行跑多條 `/ship-issue` 時，合併段會花很多時間在 rebase 和等待。code_city 的 SDP-198 合併時衝突 3 次；SDP-195 衝突 2 次，而且被算進退回次數，最後超過上限、由 user 核准才繼續。主因有四個：衝突拖到合併段才發現、多個任務同時進合併段互相使對方失效、一次阻擋到底的 CI 等待受單次指令時間限制、rebase 改寫歷史後需要 force push。本變更（SDP-276）參考 ignsw_agents_team 的做法，處理這四點。

## What Changes

- **提早發現衝突**：integrator 在檢查前與收尾前、主對話在等 CI 前，試合併最新主幹。有衝突就當場同步，**不計入退回次數**，修完從檢查重來。
- **同步主幹**：由主對話開始 `git merge`，各端的衝突派該端的開發 Agent 以新的「同步主幹模式」解。解不開才停下問 user。
- **合併鎖**：同一個 repo 一次只有一個任務做「同步、重驗、等 CI、合併」。鎖以 change-id 識別，可跨多次指令持有；中斷後同一個 change 可沿用；殘留鎖會自動清除。
- **分段等 CI**：每次最多等約 9 分鐘，總上限沿用 `CLAUDE.md`。等待前先確認 PR 的 head 等於本機 HEAD，避免讀到舊 commit 的結果。
- **PR 開出後改用 merge 同步**：不 rebase、不為同步而 force push。收尾範圍內有 merge commit 時不重切，改用一般 push，增量審查的起點因此一直有效。
- **合併時鎖定 commit**：`gh pr merge` 加上 `--match-head-commit`，只合併驗證過的 commit。主幹在等待期間持續前進時，最多重驗 3 次。
- 找不到腳本或環境不支援時，照舊方式執行並在報告註明。
- 兩種 kit 的 `ship-issue.md`、`CLAUDE.md`、Agent 定義與說明文件同步，並寫明既有專案的升級步驟。

與 issue 原文的差異：
- 衝突由開發 Agent 解，不由 integrator 解：integrator 依規定不改程式碼。
- 合併段（已歸檔之後）的衝突仍停下交給 user：開發 Agent 的寫入範圍不含已歸檔的 change。
- PR 開出後，收尾段對「退回修正的 commit」仍會重切並以 `--force-with-lease` 推送（範圍內沒有 merge commit 時）。這是既有行為，不是同步主幹造成的，且不動上次收尾之前的 commit。

## Capabilities

### New Capabilities
無。

### Modified Capabilities
- `issue-integrator-skill`：提早發現衝突、合併鎖、分段等 CI；合併段改用 merge 與 `--match-head-commit`；收尾段遇到 merge commit 不重切。
- `agent-team-kit`：主對話的同步主幹流程、CI 等待方式、增量審查範圍、升級說明。
- `backend-processor-skill`、`frontend-processor-skill`：新增「同步主幹模式」。

## Impact

- 新增：`.claude/skills/issue-integrator/scripts/` 的 `base-sync.sh`、`merge-lock.sh`、`ci-wait.sh`，與 `tests/.claude/skills/issue-integrator/scripts/` 的測試。
- 修改：`issue-integrator`、`backend-processor`、`frontend-processor` 的 `SKILL.md`；兩種 kit 的 `ship-issue.md`、`CLAUDE.md`、`osamu.md`、`docs/multi-agent-workflow.md`；`README.md`。
- 既有專案：重跑 installer 就會拿到新的 skill 與腳本；`ship-issue.md` 等骨架檔不會被覆寫，要依文件手動合併。只更新 skill 也能運作。
- 不在範圍：更新四個專案的安裝內容、SDP-275 的三項（片段檔、重型指令排隊鎖、中斷後自動接續）。
