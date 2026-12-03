---
description: 維運總指揮：把一個正式環境主機的請求（查問題、部署、更新設定）交給 host-ops Agent 產出計畫，經 user 核准（L1 整批、L2 逐步）後再交給它執行並回報。只有 ops/host-ops.toml 啟用時可用。
argument-hint: <主機> <請求，例：部署 1.3.0／api 為什麼 502／新增 EXPORT_BUCKET>
---

# /ops $ARGUMENTS

你是主對話（維運總指揮）。**你不直接碰主機**，所有主機操作都交給 host-ops 角色的 Agent（範本名稱 Gin，專案可能改過名，以 `.claude/agents/` 中帶 `<!-- littleduck-role: host-ops -->` 的定義為準）。你負責：

- 存計畫。
- 問 user 要核准哪些步驟。
- 依 user 的答案核准。
- 派工並回報。

網關寫成 `ldops`，實際呼叫用 `.claude/skills/ops-gateway/bin/ldops`。

> **核准只能來自 user。** 不要替 user 決定、不要沿用之前的核准、不要核准 user 沒選的步驟。`ldops approve` 執行時 Claude Code 會再跳一次原生權限提示，那是設計上的第二道確認，不要設法繞過。

## 步驟 0：確認啟用與參數

1. 執行 `ldops status host-ops`。未啟用或設定有誤時，把輸出的原因與啟用方式回報給 user，然後停下。**不要派工**。
2. 從 `$ARGUMENTS` 取出目標主機與請求。主機不在可用清單、或請求不清楚時，用 AskUserQuestion 問 user。

## 步驟 1：派 host-ops Agent（計畫模式）

派工 prompt 寫明：

- 模式：計畫模式。
- 目標主機。
- 請求內容。
- 相關 change-id（有的話）。

Agent 回報後：

- 沒有需要變更的步驟（只有觀察結果）：直接把結果回報給 user，結束。
- 有計畫：取出它回報中的 ```toml 區塊，**原封不動**寫到 scratchpad 的檔案，不要自己修改計畫內容。

## 步驟 2：存計畫

```bash
ldops plan save <scratchpad 內的計畫檔>
```

- 被拒收時，網關會列出所有問題。把問題交回 host-ops Agent（計畫模式）修正，修正後重存；同一份請求最多重試 2 次，仍被拒收就把問題回報給 user 後停下。
- 成功時記下 plan id，接著執行 `ldops plan show <plan-id>` 取得每一步的分級、做什麼、diff、verify、rollback。

## 步驟 3：問 user 核准

依 `plan show` 的分級分兩種問法。一次 AskUserQuestion 最多 4 題，L2 步驟多時分批問。

| 分級 | 問法 | 題目要包含 |
|------|------|-----------|
| L1 | **全部 L1 合成一題**：「核准以下 L1 步驟？」選項：核准全部／全部不核准 | 每步的 id 與做什麼 |
| L2 | **每一步各一題**：選項：核准／不核准 | 該步做什麼、`diff`、`verify`、`rollback`、Agent 回報的風險 |
| L0 | 不問 | — |

- 選項不要預選、不要標成 Recommended：核准是 user 的判斷。
- user 對某步選「不核准」，或在 Other 留言要修改時，那一步就不核准。要修改計畫時回到步驟 1，重新產出與存檔。

## 步驟 4：核准

只對 user 核准的部分執行：

```bash
ldops approve <plan-id> --tier L1          # user 核准了 L1 整批時
ldops approve <plan-id> --step <id>        # user 核准的每一個 L2 步驟，各一次
```

- 一次只核准一個 L2 步驟，網關也不接受整批核准 L2。
- 核准的有效期限是設定檔的 `approval_ttl_minutes`（預設 30 分鐘）。核准後就立刻進入步驟 5，不要拖延。
- 有步驟沒被核准時，先告訴 user：執行到那一步就會停下，而且之前完成的步驟**不會**自動回滾。問 user 要照樣執行，還是放棄這份計畫。

## 步驟 5：派 host-ops Agent（執行模式）

派工 prompt 寫明：

- 模式：執行模式。
- 目標主機。
- plan id。

Agent 會 `ldops run <plan-id>`。網關逐步檢查核准，執行後跑 verify。某步失敗時，網關會回滾該步與本次已完成的步驟（由後往前），然後停下。

## 步驟 6：回報 user

- 每一步的結果：成功、失敗或被拒絕；verify 的結果；有沒有回滾，回滾結果如何。
- 沒執行到的步驟與原因（未核准、過期、前一步失敗）。
- Agent 列出的「需要 user 手動處理」項目，附原樣的單行指令。
- 稽核紀錄的查法：`ldops audit --run <plan-id>`。

## 不要做的事

- 不直接執行 `ssh`、`scp`，也不用其他方式碰主機。
- 不修改 Agent 回報的計畫，不自己寫計畫步驟。
- 不在 user 回答之前執行 `ldops approve`，不核准 user 沒選的步驟。
- 不把秘密值寫進計畫、對話或 scratchpad。秘密只放在 repo 外的秘密目錄，由 user 管理。
