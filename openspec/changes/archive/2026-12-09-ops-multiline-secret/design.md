# Design

## Context

- `SecretStore`（`secret_store.py`）是 `services.env` 唯一的讀取點；`names()`、`value()`、`digest()` 每次都重讀整檔。呼叫端：`plans.py`（`plan save` 檢查名稱、核准時算 digest）、`executor.py`（`run` 取值）、`commands/secret_check.py`（列名稱）。這三處都已把 `SecretStoreError` 轉成非零結束，**錯誤只要從解析器丟出，就會一路傳到使用者**。
- 現況解析是 `splitlines()` + 單行正規式，續行與不成對的引號都被默默略過（見 proposal「Why」）。
- `doctor` 目前對秘密檔只看權限、不讀內容。
- `run` 的輸出遮罩是 `output.replace(secret, MASK)`，只認整段值。
- 主機用的 `<主機>.env` 走 `envfiles.py`，只取名稱、整檔上傳，不在本次範圍。

## Goals / Non-Goals

**Goals:**

- 雙引號跨行讀得到完整值。
- 任何無法完整解析的內容都讓整份檔案「讀不了」，而不是讀一部分。
- 錯誤訊息只含檔名與行號。

**Non-Goals:**

- 不做 `\n`、`\\`、`\"` 等跳脫（user 決定，避免既有含反斜線的值被改寫）。
- 不支援 `<secrets>/<NAME>` 獨立檔案、單引號跨行、變數展開 `${X}`。
- 不改主機 `.env` 的解析。

## Decisions

### 1. 逐行狀態機解析，錯誤即整檔失敗

```mermaid
flowchart TD
    %% 宣告區
    ReadLine(["讀下一行"])
    IsEof{"已到檔尾？"}
    IsSkippable{"空行或 # 註解？"}
    IsEntry{"符合 NAME= 開頭？"}
    OpensQuote{"值以雙引號開頭？"}
    ClosedSameLine{"同一行有結尾引號？"}
    TakeSingle("依現行規則取單行值")
    CollectLines("往下收行直到結尾引號")
    FoundClose{"找到結尾引號？"}
    TailOk{"引號後只剩空白或註解？"}
    StoreValue("記下 NAME 與值")
    Done(["回傳全部名稱與值"])
    ErrDangling(["錯誤：無法解析的行"])
    ErrUnclosed(["錯誤：引號沒有成對"])
    ErrTail(["錯誤：引號後有多餘內容"])

    %% 連線區
    ReadLine ==> IsEof
    IsEof == "是" ==> Done
    IsEof -- "否" --> IsSkippable
    IsSkippable -- "是" --> ReadLine
    IsSkippable -- "否" --> IsEntry
    IsEntry -- "否" --> ErrDangling
    IsEntry -- "是" --> OpensQuote
    OpensQuote -- "否" --> TakeSingle
    OpensQuote -- "是" --> ClosedSameLine
    ClosedSameLine -- "是" --> TailOk
    ClosedSameLine -- "否" --> CollectLines
    CollectLines --> FoundClose
    FoundClose -- "否" --> ErrUnclosed
    FoundClose -- "是" --> TailOk
    TailOk -- "否" --> ErrTail
    TailOk -- "是" --> StoreValue
    TakeSingle --> StoreValue
    StoreValue --> ReadLine
```

- 「現行規則」＝目前 `_unquote` 的行為：單引號、或同一行頭尾成對的雙引號就去掉，否則原樣（含未加引號的值）。單行值的結果與現在逐字相同，既有測試不需改。
- 結尾引號＝雙引號區段中**第一個**出現的 `"`；值內不能含 `"`（不做跳脫的代價，金鑰與 token 不會用到）。
- 錯誤行號：無法解析的行報該行；引號沒成對報**開引號那一行**（user 才知道從哪裡改）。
- `SecretStoreError` 新增行號資訊，訊息格式：`services.env 第 N 行：<原因>`，不含行內容。
- 依據：`.claude/skills/ops-gateway/lib/ldops_gateway/secret_store.py`

**替代方案**：只解析被引用的那個 NAME、其他行壞了不管——被否決，因為壞掉的那行可能正是 user 以為已設定好的另一個 secret，整檔失敗才不會漏。

### 2. 解析器獨立成函式，`SecretStore` 只負責讀檔

`parse_services_env(text) -> dict[str, str]` 為純函式，`SecretStore._load` 讀檔後呼叫它並補上檔名。好處：測試可直接餵字串，三種實測寫法（A／B／C）各一組正負向案例；`doctor` 也透過 `SecretStore(...).names()` 檢查，不另寫一份規則（單一職責、單一來源）。

### 3. doctor 新增「services.env 可解析」檢查

在 `_check_secrets` 中，只對 service-ops 角色、且 `services.env` 存在時呼叫 `SecretStore.names()`：成功印 `✓ services.env 格式正確（N 個名稱）`，失敗印 `✗` 加錯誤訊息並讓 doctor 失敗。檔案不存在維持現在的 `· 尚未建立`。不印任何名稱以外的內容。

### 4. 多行值逐行遮罩

`executor.py` 第 160 行附近的遮罩，改為先遮整段值，再遮值內每一個去除前後空白後非空的行（由長到短，避免短行先遮造成長行殘留）。單行值行為不變。

## Risks / Trade-offs

- [既有 `services.env` 含原本被默默略過的垃圾行，升級後指令開始失敗] → 這正是本次要的行為；錯誤訊息帶行號，文件加升級說明。
- [值含雙引號無法表示] → 屬既定取捨；需要時再另開 change 加跳脫或獨立檔案。
- [逐行遮罩把短而常見的行（如 minisign 的 `untrusted comment: …`）也遮掉] → 只影響輸出可讀性，不影響安全，接受。
- [CRLF 檔案] → `splitlines()` 已處理 `\r\n`；多行值以 `\n` 接回，文件註明。

## Migration Plan

1. 合併後各專案重跑 installer 取得新版網關。
2. 執行 `ldops doctor`：若 `services.env` 有格式錯誤會直接指出行號，修正後再跑 `ldops secret check`。
3. 回滾：還原 installer 版本即可，`services.env` 格式向下相容（單行值不變）。
