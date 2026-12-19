# Tasks

## 1. 腳本（先寫測試）

- [x] 1.1 `base-sync.sh`：測試（主幹沒前進、前進無衝突、衝突列出檔案且工作樹不變、主幹不存在、不支援 `--write-tree` 的 git、缺參數）與實作：7 個案例通過
- [x] 1.2 `merge-lock.sh`：測試（取得、他人持有時等待與逾時、釋放後由等待者取得、同一 change 沿用、不同 worktree 共用、renew 成功與失去鎖、PR 已合併與逾時的殘留清除、PR 查不到不清除、只釋放自己的鎖、兩個等待者只有一個取得、缺參數）與實作：15 個案例通過；並行測試抓到清除殘留鎖的競態，改以互斥目錄核對，另跑 60 輪、每輪 10 個等待者都剛好一個取得
- [x] 1.3 `ci-wait.sh`：測試（通過、失敗列出名稱與連結、仍在跑、先等後通過、head 更新前等待與不更新時報錯、沒有 CI、PR 衝突、單次查詢失敗後恢復、缺參數）與實作：18 個案例通過，查詢語法另以真實 PR 確認

## 2. 角色 skill

- [x] 2.1 `issue-integrator/SKILL.md`：邊界、檢查前與收尾前試合併、收尾的 merge commit 處理、合併段（鎖、merge、分段等 CI、`--match-head-commit`、重驗 3 次）、護欄、frontmatter 說明
- [x] 2.2 `backend-processor/SKILL.md`、`frontend-processor/SKILL.md`：同步主幹模式

## 3. 兩種 kit

- [x] 3.1 `ship-issue.md` 兩份：停下條件、退回規則、審查輪次、同步主幹流程、第 4、6、7.1、10 步
- [x] 3.2 `CLAUDE.md`、`osamu.md`、`openspec/handoff-template.md` 兩份同步
- [x] 3.3 `docs/multi-agent-workflow.md` 兩份：流程說明、停下條件、既有專案升級步驟

## 4. 收尾

- [x] 4.1 `README.md`：說明與測試指令
- [x] 4.2 installer 測試補案例：選 kit 時腳本會裝到目標專案，且能在該專案執行
- [x] 4.3 跑本次測試、既有的 installer 與 kit hook 測試、`openspec validate --strict`、腳本的 `bash -n`（有 shellcheck 就一併跑），並渲染 design 的 mermaid 圖：全部通過，shellcheck 無警告
