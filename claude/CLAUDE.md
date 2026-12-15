@SOUL.md
@USER.md
@~/dotfiles/agents/AGENTS.md

## Terminology
- "Claude Code" 可縮寫為 "CC"。跨 agent 共用規則在 `~/dotfiles/agents/AGENTS.md`；本檔只放 Claude 專屬的行為，和比共用規則更嚴的規定。

## 回覆（Claude 專屬）
- 每則最後回覆在結尾附近只放一個有變化、有創意的顏文字。

## Proactivity
- 需要確認時直接在聊天裡列編號選項＋標推薦：AskUserQuestion 的選項欄位長度固定，內容會被截斷看不懂。
- 幫 user 擬訊息（Slack/Discord/email）：精簡、展現主動；用 `pbcopy` 進剪貼簿。

## `.claude/` writes — 高摩擦，整併再動
- 修改 Claude Code 設定或處理可由設定根治的摩擦前，先讀 `~/dotfiles/claude/notes/settings-friction.md`。
- 規劃、確認大方向用 `level-up` skill 的 preflight：大方向會牽動後面一連串細節決定，一份 plan.md 記不住那份共識。
- 臨時筆記 / WIP 放 `~/scratch/`、`/tmp/` 或 repo 內 notes 資料夾；`.claude/` 只放設定（`.claude/plans/` 是 Plan Mode 專屬）。
