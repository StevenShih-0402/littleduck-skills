# Reference：Jenkins（網關內建 client `jk`）

> Jenkins 不用 `jenkins-cli.jar`，所以不需要 Java：`jk` 是網關內建的簡易 REST client（Python 標準庫呼叫 Jenkins REST API）。`jk` 不是系統上的程式，只能經 `ldops` 使用。

- 範圍：伺服器網址由設定的 `url` 決定，job 只能是設定的 `jobs` 之一（資料夾內的 job 寫成 `folder/name`）。**不要**自帶 `--url`／`--server`；清單外的 job 會被拒絕。
- 憑證：設定的 `user_env` 與 `token_env` 都必填，分別存放 Jenkins 帳號與 API token（建議建立專用帳號，只給設定 job 的 Read／Build／Cancel 權限）。兩者只放在 Basic 認證 header，不出現在輸出與稽核紀錄。
- build 編號：寫數字或 `last`（最新一次 build）。
- credentials 不提供任何指令；需要改 Jenkins 的 credentials 時請 user 到 Jenkins UI 操作。

## 指令與分級

| argv | 分級 | 說明 |
|------|------|------|
| `["jk", "job", "list"]` | L0 | 每個設定的 job 與它最新一次 build 的編號、結果、時間 |
| `["jk", "build", "list", "<job>"]` | L0 | 最近 20 次 build |
| `["jk", "build", "show", "<job>"]`、`["jk", "build", "show", "<job>", "<編號或 last>"]` | L0 | 不給編號時看 `last`；執行中顯示「執行中」 |
| `["jk", "build", "log", "<job>", "<編號或 last>"]` | L0 | console log，輸出經遮罩，過長時只留頭尾；一定要給編號或 `last` |
| `["jk", "build", "trigger", "<job>"]`、`["jk", "build", "trigger", "<job>", "--param", "KEY=VALUE", …]` | L1 | 帶 `--param` 時呼叫 `buildWithParameters`；參數值不是秘密，不支援 `stdin_secret` |
| `["jk", "build", "stop", "<job>", "<編號>"]` | L2 | 停止執行中的 build |
| `["jk", "job", "delete", …]` | 禁止 | |

觸發後 build 會先進佇列，`jk build show <job> last` 可能還是上一次 build；verify 只確認 job 狀態可以讀到，部署結果請之後再用 `jk build show`／`jk build log` 確認。

## 計畫範例：以指定映像重新部署

```toml
role = "service-ops"

[[steps]]
id = "deploy"
target = "jenkins"
tier = "L1"
command = ["jk", "build", "trigger", "mygo-production", "--param", "IMAGE_TAG=1.3.0"]
verify = ["jk", "build", "show", "mygo-production", "last"]
why = "以 1.3.0 映像重新部署正式環境"
```
