# Tasks

網關測試指令：`uvx pytest tests/ops-gateway`。

## 1. 備份檔沿用原檔的保護

- [x] 1.1 `is_denied_path` 涵蓋備份、`.absent` 標記與暫存檔，後綴常數與 `executor.py` 共用；以 `test_hostpaths.py`、`test_tiers.py`、`test_plans.py` 驗證
- [x] 1.2 端到端測試：讀受保護檔案的備份時被拒絕、寫入稽核且不連線；一般檔案的備份仍可讀（`test_cli.py`）

## 2. 範例設定與文件

- [x] 2.1 `ops/host-ops.example.toml` 的 `deny_paths` 加入 `.git`；以 `test_config.py` 載入範例驗證
- [x] 2.2 更新 `ops-gateway` 的 `SKILL.md` 與 `docs/ops-agents.md` 的升級說明，內容與實作一致

## 3. 整合驗證

- [x] 3.1 執行網關、hook 與 installer 測試，沒有新增的失敗
  （註：`test_doctor_checks_rclone_for_r2` 在改動前就失敗，原因是本機 `/usr/bin` 有安裝 rclone，與本次變更無關）

## Workflow follow-up

- 合併後在 luke 重跑 installer，將 `.git` 加入其 `deny_paths`，並驗收維運 Agent 讀取受保護檔案的備份會被拒絕。
- 其他使用維運 kit 的專案同樣重跑 installer 並加入 `.git`。
