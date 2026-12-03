# Tasks

> 測試先行（TDD、AAA）：看板原型的解析邏輯先寫失敗的測試再實作，以 `node --test tests/prototypes/agent-progress-dashboard/handoff-status.test.mjs` 執行。流程文件（`ship-issue.md`、skill、範本）沒有可執行測試，以「對照 delta spec 每個 scenario 逐條核對」與 `grep` 驗證。只對本次變更的檔案跑 format／lint。兩個 kit 的同名檔案要同步修改，差異只限 fullstack／single-side 原本就不同的段落。

## 1. handoff 範本

- [x] 1.1 兩個 kit 的 `openspec/handoff-template.md`：階段註解與階段值清單加入 `ops-pre`（`reviewing` 與 `pr-checking` 之間，由主對話寫入、完成後改回 `reviewing`）與 `ops-post`（`archived` 之後，只寫在 worktree 不 commit）；新增「## 維運紀錄」表格（任務編號、角色、目標、plan id、結果、時間），放在狀態區塊之後。驗證：`grep -n "ops-pre\|ops-post\|## 維運紀錄"` 兩份都命中，且對照 agent-team-kit 的「Ops stages and record in the template」scenario

## 2. issue-architect

- [x] 2.1 `.claude/skills/issue-architect/SKILL.md` 輸入表新增 `ops` 參數（`未安裝`，或各角色啟用／未啟用與可用目標），缺少時停下並在訊息指出「更新 ship-issue.md 或在 prompt 補 `ops：未安裝`」。驗證：對照 issue-architect-skill 的「Missing ops state」scenario
- [x] 2.2 `tasks.md` 規則：允許 `[OPS:<pre|post>][<service-ops|host-ops>]` 任務、寫在最後的「維運」章節、依 design D2 的表格判斷時機與角色；部署任務點名健康檢查；角色未啟用時附單行指令且不含秘密值；未安裝時不寫 `[OPS]`、改在 `design.md` 寫部署備註。「結束時回報」加上 `[OPS:pre]`／`[OPS:post]` 任務數。驗證：對照 issue-architect-skill 的 ADDED 兩條 requirement 與「Tasks are tagged by side」的 scenario 逐條核對
- [x] 2.3 兩個 kit 的 architect 定義（`hyuse.md`）若有描述任務標記的文字，同步提到 `[OPS]`；沒有就不改。驗證：`grep -n "\[BE\]" agent-team-*/.claude/agents/hyuse.md` 的每處都已檢視

## 3. issue-integrator

- [x] 3.1 `.claude/skills/issue-integrator/SKILL.md`：「檢查」的 tasks 核對排除 `[OPS]` 並把未勾選的 `[OPS]` 列為「待維運」；「收尾」的「需重新檢查」白名單加入「`tasks.md` 只有 `[OPS]` 行勾選」。驗證：對照 issue-integrator-skill 的三個 scenario

## 4. /ship-issue（兩個 kit）

- [x] 4.1 第 0 步新增維運偵測（design D1）：角色標記判斷安裝、`ldops status <角色>` 判斷啟用與可用目標；第 2 步派 hyuse 的參數加 `ops`。驗證：對照 agent-team-kit「Orchestration detects the ops agents…」兩個 scenario
- [x] 4.2 新增第 5.5 步（design D3、D4）：有 `[OPS:pre]` 才執行；階段 `ops-pre`；依角色分組、先 service-ops 後 host-ops，照 `.claude/commands/ops.md` 步驟 1～6（派工 prompt 另帶任務全文與 change-id）；未啟用時停下給單行指令、user 回覆完成後記「手動完成」；有步驟不核准時問手動或中止；失敗停下、不計退回；完成後寫維運紀錄、勾任務、階段改回 `reviewing`，commit `wip(<ISSUE-ID>): 維運（PR 前）` 並 push。驗證：對照「Orchestration runs pre-PR ops tasks…」四個 scenario
- [x] 4.3 新增第 10.5 步：合併成功後有 `[OPS:post]` 才執行；階段 `ops-post`；部署後跑健康檢查；未啟用不停下、列入最終報告；失敗停下、不退回開發；`handoff.md`／`tasks.md` 只寫 worktree 不 commit。驗證：對照「Orchestration runs post-merge ops tasks…」四個 scenario
- [x] 4.4 停下條件表新增「維運步驟待核准（含未啟用時的手動處理）」「維運步驟失敗」；7.1 CI 失敗時若失敗原因是缺 secret／變數且對應到 `[OPS]` 任務，停下問 user 而不是退回開發；第 11 步最終報告加入維運清單與 worktree 有未提交維運紀錄的提醒；文末補「沒有 `[OPS]` 任務或維運未安裝時跳過 5.5、10.5」。驗證：對照 agent-team-kit 的 MODIFIED「no fixed user checkpoints」「archives and merges」與「Projects without ops tasks keep the current flow」scenario；`diff` 兩份 `ship-issue.md` 只剩原有的 fullstack／single-side 差異

## 5. 看板原型（TDD）

- [x] 5.1 先寫失敗的測試：`handoff-status.test.mjs` 新增 `ops-pre`／`ops-post` 的 `mapStage`、兩種結構 `buildLane` 含兩個選用維運格、完成度另計 `[OPS:`（spec 的「維運任務另計」）、負責角色依下一步任務／第一個未勾選任務／預設值三種情況（spec 的兩個維運 scenario）。驗證：`node --test tests/prototypes/agent-progress-dashboard/handoff-status.test.mjs` 新測試失敗、舊測試通過
- [x] 5.2 實作 `handoff-status.js`（design D7）讓 5.1 通過。驗證：`node --test tests/prototypes/agent-progress-dashboard/handoff-status.test.mjs` 全部通過
- [x] 5.3 `demo-data.js`：`STAGE_COMMENT` 加兩個階段；新增 `ops-pre`（Replica）與 `ops-post`（Gin）靜態示範任務；重播快照加入 `reviewing → ops-pre → reviewing → pr-checking → … → archived → ops-post`。驗證：測試仍全過，且原型涵蓋 spec「原型涵蓋所有情境」列出的每一種
- [x] 5.4 `index.html`（卡片看板）顯示兩個維運階段、Replica／Gin 負責角色與維運完成度；`base.html`（RPG 基地）新增 Replica、Gin 兩個選用工作站、頭盔外觀與色彩變數，`stationOf` 對維運階段回傳 `ops:<角色>`。驗證：用本機 Playwright（見記憶的 PLAYWRIGHT_FROM 路徑）截兩頁，確認兩張維運示範卡、兩個工作站各有一個角色，且重播經過 Replica 站與 Gin 站；亮暗主題都可讀

## 6. 文件

- [x] 6.1 兩個 kit 的 `CLAUDE.md`：交接規則的階段鏈加入 `ops-pre`／`ops-post`（註明只有裝了維運 kit 且有 `[OPS]` 任務才會經過）；層層把關表加「PR 前：維運（`[OPS:pre]`）」「合併後：維運（`[OPS:post]`）與健康檢查」兩列，並把「合併後的…不在本流程內」改成只排除功能開關、逐步上線、觀察與回滾。驗證：兩份 `diff` 只剩原有差異
- [x] 6.2 兩個 kit 的 `docs/multi-agent-workflow.md`：流程圖或步驟說明加入 5.5／10.5 與「維運（選用）」一節，連到 `docs/ops-agents.md`。驗證：`grep -n "5.5\|10.5\|OPS:pre"` 命中
- [x] 6.3 `agent-team-ops/docs/ops-agents.md` 新增「與 `/ship-issue` 整合」一節（時機表、核准時機、未啟用與未安裝的行為）與「升級既有 agent-team 專案」說明（architect／integrator skill 重跑 installer 即更新；`ship-issue.md`、`handoff-template.md`、`CLAUDE.md` 要手動合併的段落）。驗證：對照 agent-team-ops-kit 的兩個 scenario
- [x] 6.4 README：kit 說明的 `/ship-issue` 描述補上「裝了維運 kit 時，在 PR 前與合併後自動派 Replica／Gin，只在核准時停下」。驗證：`grep -n "OPS\|維運" README.md` 命中 agent-team 段落

## 7. 驗證

- [x] 7.1 `openspec validate sdp-224-ops-ship-issue --strict` 通過
- [x] 7.2 `bash tests/install.test.sh` 與 `bash tests/agent-team-fullstack/guard-write-scope.test.sh`、`bash tests/agent-team-single-side/guard-write-scope.test.sh` 仍全部通過（確認 kit 檔案變動沒打壞 installer 與 hook）

## Workflow follow-up

- 四個階段完成後，把 kit 更新到 littledick_website 做實機測試：一張需要新環境變數的 issue 從 `/ship-issue` 跑到部署後健康檢查，user 只在核准維運步驟時介入；另以未裝維運 kit 的狀態確認行為不變。
