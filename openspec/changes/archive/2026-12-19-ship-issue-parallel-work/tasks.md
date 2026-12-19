# Tasks

## 1. 腳本（先寫測試）

- [x] 1.1 `heavy-lock.sh`：測試（結束碼照傳、兩個專案輪流、多個等待者不重疊、逾時不執行、持有者被強制結束、包裝程序被終止、殘留子程序、巢狀、背景執行與分段等待、沒有 flock、鎖檔建不起來、參數錯誤）與實作
- [x] 1.2 `ship-state.sh`：測試（全新、各階段對應的步驟、重建 worktree、未推送、未提交、分岔、merge 或 rebase 做到一半、單人流程、多條分支、PR 合併或關閉、合併後維運、參數錯誤）與實作

## 2. 角色 skill

- [x] 2.1 `issue-integrator`：`heavy-commands.md`、檢查與合併段的重型指令、片段檔與版號檢查
- [x] 2.2 `backend-processor`、`frontend-processor`：重型指令排隊、片段檔與版號
- [x] 2.3 `issue-architect`、`issue-processor`：不排跳版號的任務、照片段檔規範

## 3. 兩種 kit

- [x] 3.1 `ship-issue.md`：第 0 步偵測既有進度、中斷後接續、停下條件
- [x] 3.2 `CLAUDE.md`：重型指令、片段檔、片段檔目錄
- [x] 3.3 fullstack 的 `guard-write-scope.sh`：放行片段檔目錄，附測試
- [x] 3.4 `docs/multi-agent-workflow.md`：停下條件、常見問題、升級步驟

## 4. 收尾

- [x] 4.1 根目錄 `CLAUDE.md`、`README.md`
- [x] 4.2 installer 測試補排隊鎖的案例
- [x] 4.3 跑腳本、installer、hook 測試與 `openspec validate --strict`、shellcheck，渲染 mermaid 圖，並在沙箱確認兩個 issue 各自新增決策紀錄時不會衝突
