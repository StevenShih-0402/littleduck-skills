# Proposal

## Why

code_city 在 SDP-227 第一次實際導入 service-ops 時發現，網關讀 `services.env` 只能讀單行值：`NAME="第一行⏎第二行"` 會讀成 `"第一行`（開頭引號沒拿掉），`NAME=第一行⏎第二行` 會讀成 `第一行`，而且 `doctor`、`secret check`、`plan save` 都沒有警告，截斷後的值會被直接設成 GitHub secret。SDP-193 要把 minisign 私鑰（`MINISIGN_SECRET_KEY`，兩行）設成 GitHub environment secret，目前沒辦法經網關完成。（Linear SDP-232）

## What Changes

- `services.env` 支援 dotenv 常見的**雙引號跨行**：`NAME="第一行` 換行 `第二行"` 讀出的值含換行，與檔案內容逐字相同（不含外層引號）。
- 雙引號、單引號內的反斜線**維持現在的行為**，不做 `\n` 等跳脫轉換；單行值的解析結果與現在完全相同。
- 格式錯誤一律報出來，不再靜默截斷或略過：
  - 引號沒有成對（開頭有引號、到檔尾都沒有結尾引號）。
  - 無法解析的行：不是註解、不是空行、也不是 `NAME=value` 開頭（例如沒加引號的值換行後留下的續行）。
  - 結尾引號後面還有註解以外的內容。
- 有格式錯誤時，`secret check`、`plan save`（`stdin_secret`）與 `run` 都以非零結束並指出**檔名與行號**，訊息不含任何值；`doctor` 對已啟用的 service-ops 解析 `services.env`，格式錯誤時該項檢查失敗。
- 多行值的每一個非空白行也加入執行輸出的逐字遮罩，避免 CLI 逐行回顯時漏遮。
- 文件（ops-gateway SKILL.md、service-ops SKILL.md、`agent-team-ops/docs/ops-agents.md`）補上多行值的寫法與錯誤格式說明。

**行為變更（非 API）**：原本會被靜默略過的錯誤行，改為讓上述指令失敗。已有的 `services.env` 若含這類錯誤行，升級後需要先修正。

## Capabilities

### New Capabilities

（無）

### Modified Capabilities

- `ops-approval`：「Secrets are injected through stdin by reference」補上 `services.env` 的格式（雙引號跨行）與格式錯誤時 `plan save`／`run` 必須失敗。
- `ops-gateway`：`secret check` 遇到格式錯誤必須失敗；`doctor` 必須檢查 `services.env` 能否解析。

## Impact

- 程式：`.claude/skills/ops-gateway/lib/ldops_gateway/secret_store.py`（解析器改寫）、`commands/doctor.py`（新增解析檢查）、`executor.py`（多行值逐行遮罩）。`plans.py`、`commands/secret_check.py` 已會把 `SecretStoreError` 轉成錯誤，行為由解析器帶動。
- 測試：`tests/ops-gateway/test_secret_store.py`、`test_service_flow.py`、`test_service_cli.py`（或 doctor 所在的 CLI 測試）。
- 文件：ops-gateway／service-ops SKILL.md、`agent-team-ops/docs/ops-agents.md`。
- 不影響主機的 `<主機>.env`（`env-push`／`env check` 只比對名稱、整檔上傳，不經這個解析器）。
- 已安裝網關的專案需要重跑 installer 才會拿到新版。
