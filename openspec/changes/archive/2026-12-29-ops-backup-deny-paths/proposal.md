# Proposal

## Why

網關上傳檔案（`put`、`env-push`）時，會在主機上留下 `<檔名>.ldops-bak-<plan-id>` 備份。這些備份不受 `deny_paths` 保護，維運 Agent 可以用 L0 的 `cat` 直接讀到舊的 `.env`（SDP-294，由 SDP-292 第 3 項移入）。

## What Changes

- `deny_paths` 的保護延伸到網關產生的備份檔、`.absent` 標記與上傳暫存檔。既有設定檔不用改就生效。
- `ops/host-ops.example.toml` 的 `deny_paths` 加入應用程式目錄的 `.git`。

**與 issue 原文的差異**

- **不做 `ldops approve` 的 TOTP 二次驗證**（2026-12-29 由 user 決定）：每個 L2 步驟都要輸入一組驗證碼，日常維運太費工。核准維持只靠 Claude Code 的原生權限提示。網頁登入的 MFA 由 SDP-293、SDP-295、SDP-296 處理。
- 同步回 luke 屬於 luke 專案的操作，不在本 repo 的變更內。

## Capabilities

### New Capabilities

無。

### Modified Capabilities
- `ops-gateway`：`deny_paths` 涵蓋網關產生的備份與暫存檔。
- `agent-team-ops-kit`：主機範例設定的 `deny_paths` 包含 `.git`。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/` 的 `hostpaths.py`、`executor.py`。
- 文件與 kit：`ops-gateway` 的 `SKILL.md`、`agent-team-ops/ops/host-ops.example.toml`、`agent-team-ops/docs/ops-agents.md`。
- 既有專案：重跑 installer 後備份保護立即生效；`.git` 要手動加進自己的 `ops/host-ops.toml`。
