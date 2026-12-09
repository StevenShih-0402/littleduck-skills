# Tasks

> 依 TDD：每項先寫失敗的測試（AAA、流程式／正負向呼叫，不做欄位存在型斷言），確認先紅再實作。測試在 `tests/ops-gateway/`，以 `uvx pytest tests/ops-gateway -q` 執行（README 的測試指令）；format／lint 只跑本次變更的檔案。測試用的秘密值一律是假值。

## 1. services.env 解析器（design 決策 1、2）

- [x] 1.1 `test_secret_store.py` 新增正向案例：雙引號跨兩行（含 `export` 前綴）讀出含 `\n` 的完整值且無外層引號；結尾引號後接 `# 註解` 可接受；字面 `\n`（引號內外各一）原樣保留 18 字元；跨行值後面的下一個 `NAME=` 仍正常讀到；CRLF 檔案的多行值以 `\n` 接回；既有單行案例不變。確認先紅
- [x] 1.2 `test_secret_store.py` 新增負向案例，各自斷言 `SecretStoreError` 訊息含 `services.env` 與正確行號、且不含任何值片段：未加引號後的續行（實測 C，報第 2 行）；雙引號到檔尾未關（實測 A 去掉結尾引號，報開引號那行）；結尾引號後有非註解文字；檔案中段一行垃圾文字會讓 `names()` 也失敗（不回傳部分名稱）。確認先紅
- [x] 1.3 `secret_store.py`：新增純函式 `parse_services_env(text)` 依 design 流程圖實作，`SecretStore._load` 改呼叫它並在錯誤訊息補檔名；`SecretStoreError` 帶行號。1.1、1.2 與既有 `test_secret_store.py` 全數通過

## 2. 指令層的錯誤回報（ops-approval／ops-gateway delta）

- [x] 2.1 `test_service_flow.py` 新增：`services.env` 含續行時，帶 `stdin_secret` 的計畫 `plan save` 非零結束、訊息含行號、未存檔、輸出不含值；核准後把檔案改成引號未關，`run` 拒絕該步且假 CLI 未被呼叫。先紅後實作（預期只需 1.3 即通過；不通過再補 `plans.py`／`executor.py` 的錯誤傳遞）
- [x] 2.2 `test_service_flow.py` 新增：雙引號兩行的 `MINISIGN_SECRET_KEY` 經 `stdin_secret` 執行，假 CLI 從 stdin 收到完整兩行；假 CLI 只回顯第二行時，輸出與 `audit.jsonl` 都不含任一行。確認先紅
- [x] 2.3 `executor.py`：遮罩改為整段值＋每個非空白行（由長到短）逐字遮掉（design 決策 4）；2.2 與既有 `test_echoed_secret_is_masked_in_output_and_audit` 通過
- [x] 2.4 `test_service_cli.py` 新增：`ldops secret check` 遇到格式錯誤非零結束、指出行號、假 `gh` 未被呼叫、不列出部分名稱；通過（預期由 1.3 帶動）
- [x] 2.5 `test_service_cli.py`（doctor 測試所在處）新增：service-ops 啟用且 `services.env` 引號未關時 doctor 印 `✗` 含行號並非零結束、輸出不含值；雙引號兩行時印 `✓` 格式正確；檔案不存在時維持「尚未建立」。確認先紅
- [x] 2.6 `commands/doctor.py`：`_check_secrets` 對 service-ops 的 `services.env` 呼叫 `SecretStore.names()` 做解析檢查（design 決策 3），更新檔頭第二行註解；2.5 通過

## 3. 文件

- [x] 3.1 `.claude/skills/ops-gateway/SKILL.md`：秘密檔段落補多行寫法（雙引號跨行、反斜線不轉義、值內不可含 `"`）與「格式錯誤時 doctor／secret check／plan save／run 會指出行號並失敗」；`doctor` 列補「services.env 可解析」。以 grep 確認已寫入
- [x] 3.2 `.claude/skills/service-ops/SKILL.md` 第 98 行附近：`NAME=value` 補多行金鑰的寫法；`agent-team-ops/docs/ops-agents.md` 第 133 行附近的 `services.env` 範例補一段多行金鑰範例與升級說明（舊檔若有被默默略過的行，升級後會報錯）。以 grep 確認兩份文件都提到雙引號跨行

## 4. 整體驗證

- [x] 4.1 `uvx pytest tests/ops-gateway -q` 全數通過；對本次變更的 Python 檔跑 format／lint 無錯誤
- [x] 4.2 `openspec validate ops-multiline-secret --strict` 通過

## Workflow follow-up

- 歸檔後在 code_city 重跑 installer，把 `MINISIGN_SECRET_KEY` 以雙引號兩行寫進 `services.env`，`ldops doctor` 與 `ldops secret check` 通過後，再接續 SDP-193 的 GitHub environment secret 設定。
