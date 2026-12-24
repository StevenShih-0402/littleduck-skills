# Linear 工具怎麼呼叫

issue 系列 skill 讀寫 Linear 只用下面三個工具，參數寫法集中在這份，各 skill 只寫要做什麼。

| 要做的事 | 工具 |
|------|------|
| 讀 issue、parent、sub-issue、comment、團隊的狀態清單 | `mcp__linear__RetrieveEntities` |
| 更新 description、state | `mcp__linear__UpdateIssue` |
| 在 issue 留 comment | `mcp__linear__PostComment` |

工具找不到或參數被拒絕時，以工具本身的說明為準，並在報告註明這份文件需要更新。

## 讀 issue

```json
{
  "entities": [{"type": "Issue", "id": "ENG-99"}],
  "selectByType": {
    "Issue": {
      "identifier": true, "title": true, "description": true, "status": true,
      "labels": true, "team": true, "parentIssue": true, "comments": true,
      "subIssues": {"select": {"identifier": true, "title": true, "description": true, "status": true}}
    }
  }
}
```

- `id` 可以用 issue 代號。回傳的 `id` 是 UUID，**寫入時要用它**。
- 一次最多讀 10 個。只需要部分欄位時，就只選那些欄位。
- **清單可能沒有一次給完**：回傳是 `{page, items}` 且 `page.hasMore` 為 `true` 時，在該欄位加 `"offset": <已讀筆數>` 再讀，直到讀完。
- sub-issue 底下可能還有一層：再以各 sub-issue 的代號讀一次它的 `subIssues`。

## 讀團隊的狀態清單

只在要轉的狀態名稱不存在時才需要。`id` 用團隊代號，也就是 issue 代號 `-` 前面那段：

```json
{
  "entities": [{"type": "Team", "id": "ENG"}],
  "selectByType": {"Team": {"issueStates": true}}
}
```

## 更新 issue

```json
{
  "issue": {"id": "<UUID>"},
  "description": "<完整內容>",
  "state": {"name": "In Progress"}
}
```

- `issue.id` 只接受 UUID，不接受 issue 代號，所以寫入前一定要先讀。
- **`description` 會取代整份內容**：先讀到完整原文，保留原文再加上新段落。讀的時候用了 `limit`、`offset`、`grep`，得到的是片段，不可以拿來寫回。
- 原文裡的 `<issue … />`、`<user … />` 這類標籤原樣寫回。
- 只傳要改的欄位；沒傳的欄位不會變。

## 留 comment

```json
{
  "target": {"type": "Issue", "id": "<UUID>"},
  "body": "<Markdown 內容>"
}
```
