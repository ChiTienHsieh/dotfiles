# 私人寫作紀錄

跨專案的寫作偏好只記原則，不記原文。只保留會改變下次代筆方式的證據。

- 有 `~/mindfiles` 時先讀其中的 `AGENTS.md`，依規則同步。使用 `voice/` 下的 `INDEX.md`、`voice-profile.md` 和 `topics/<context-slug>.md`。
- 更新後只同步這次改過的私人紀錄，例：`~/mindfiles/bin/mindfiles save voice/voice-profile.md`。專案探索分支與原稿不在同步範圍，仍依[探索流程](exploration-workflow.md)分開處理。
- 沒有安裝 mindfiles 時，只用本機的 `~/.local/share/learn-my-voice/learning/`，檔案結構相同，不推送。既有私人目錄無法讀寫或同步時，保留原狀並告知使用者，仍可繼續當次共編。
- 不把紀錄放回 skill 或公開專案。只有使用者要求公開時，才另外整理去識別化的範例。

## Topic 格式

`topics/<context-slug>.md` 使用 lowercase ASCII 與 hyphen 命名，格式如下：

```markdown
# <Context>

## Scope
- Audience:
- Document types:

## Confirmed choices
- ...

## Working hypotheses
- ...

## Avoid
- ...

## Evidence
- YYYY-MM-DD, `<repo>:<explore commit>`: observed revision and narrow inference.
```

## Evidence 與升格

符合任一條才可放進 `Confirmed choices`：

- 使用者明確表達喜歡、排斥或指定寫法。
- 使用者明確接受 agent 的寫法。
- 至少兩組獨立修改支持同一偏好，且沒有反例。

其他觀察先放 `Working hypotheses`。Project-specific observation 先進 topic；只有跨
至少兩種情境仍成立，或使用者明確宣告為通用偏好，才升格到 `voice-profile.md`。
反例出現時縮窄、降回 hypothesis 或移到 `Avoid`，並保留最小必要 provenance。

開始代寫前讀 `INDEX.md`、`voice-profile.md` 與最接近的 topic。完成有意義的修改後
才更新 records；沒有新 evidence 就不動檔案。
