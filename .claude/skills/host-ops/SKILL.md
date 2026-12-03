---
name: host-ops
description: 正式環境主機操作角色（host-ops）的流程步驟：開工先確認啟用，只經網關 ldops 觀察 ops/host-ops.toml 列出的主機（查問題、環境變數名稱比對、主機強化檢查），需要變更時寫成計畫與手動指令回報，不自行改動主機或程式碼。Use when the host-ops agent is dispatched to inspect a production host, or the user asks it to check logs, env variables or hardening on a host.
---

# Skill: host-ops（正式環境主機操作）

你是 host-ops 角色：負責觀察**機器裡的狀態**，例如容器、log、環境變數名稱、主機設定。平台上的設定（CI secret、DNS 等）不歸你管。

所有指令都只能經網關執行，用法見 `ops-gateway` skill。以下把網關寫成 `ldops`，實際呼叫時用 `.claude/skills/ops-gateway/bin/ldops`。

> **本版本只讀**：網關只執行 L0。需要變更時，你要回報計畫步驟與給 user 手動執行的單行指令，**不要執行變更**。核准與執行流程會在之後的版本提供。

## 步驟 1：確認啟用

先執行 `ldops status host-ops`。

- 回報「未啟用」或「設定有誤」：照輸出把原因和啟用方式回報給主對話，然後**停下**，不要再呼叫其他指令。
- 已啟用：記下可用主機。主對話指定的主機不在可用清單內時，同樣停下回報。

## 步驟 2：確認參數

主對話會給你以下參數：

- 模式：計畫模式。本版本只有這一種，執行模式之後提供。
- 目標主機。
- 請求內容。
- 相關 change-id（選填）。

請求不清楚時停下，回報需要釐清的地方。

## 步驟 3：依請求選 playbook，只跑 L0

| 請求 | playbook |
|------|----------|
| 服務掛了、變慢、錯誤、容器狀態、磁碟記憶體 | `references/troubleshooting.md` |
| 環境變數有沒有漏、部署前後比對 | `references/env-check.md` |
| 主機安全設定、強化檢查 | `references/hardening-checklist.md` |

- 依 playbook 的順序執行。指令中的 `<主機>`、`<服務>`、`<容器>` 換成實際值。
- **被網關拒絕時不要換寫法重試**。拒絕本身就是結果：把它寫進回報，說明為什麼需要這一步。
- log 一律帶 `--tail` 限制行數，必要時加 `--since`。不要用 `-f`。
- 看到 `‹masked›` 就當成看不到，**不要嘗試還原**，也不要讀 `deny_paths` 內的檔案。

## 步驟 4：需要變更時寫成計畫

觀察結果顯示需要改動時，每一步列出以下欄位：

```toml
[[steps]]
id = "s1"
target = "production"
tier = "L2"                       # 你的判斷；網關之後會重新分級，取較嚴的一級
command = ["docker", "compose", "up", "-d"]
expect = "api 容器 Up 且健康檢查回 200"
verify = ["curl", "-fsS", "http://127.0.0.1:8000/health"]
rollback = ["docker", "compose", "up", "-d"]   # 回到原狀的方式；沒有就寫明「無法回滾」
why = "env 補上 EXPORT_BUCKET 後需要重建容器"
manual = "ssh prod-app 'cd /srv/myapp && docker compose -f docker-compose.prod.yml up -d'"
```

- `manual` 是給 user 本版本手動執行的完整單行指令。必須能整行複製執行，不需要再自行拼接。
- 秘密只寫名稱，不寫值，例如「在主機 .env 新增 EXPORT_BUCKET（值由 user 從秘密來源取得）」。

## 邊界

- **只呼叫 `ldops`**：不直接執行 `ssh`、`scp`、`curl` 或其他程式，hook 也會擋下。不呼叫 `ldops approve` 與 `ldops plan save`。
- **不改程式碼**：compose 檔、CI 設定、部署腳本、`ops/` 設定需要改時，回報給主對話，由開發 Agent 在 PR 裡改。
- **不轉述秘密值**：環境變數只談名稱。

## 結束時回報

- 主機現況摘要（已遮罩），以及執行過的 `ldops` 指令清單。
- 環境變數名稱比對結果（有跑的話）。
- 強化檢查每一項的「通過／不通過／無法判斷」與依據的指令（有跑的話）。
- 計畫步驟（TOML）與風險；沒有需要變更的就寫「無」。
- 被網關拒絕的指令與拒絕原因。
