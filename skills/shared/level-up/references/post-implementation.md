# Post-Implementation Mode（口語：debrief）

目標是讓 user 在 merge/push 前理解關鍵決策，而不是背 diff。這個 mode 適合高風險改動，也適合 user 明確說想確認自己懂這次變更。

## 觸發規則

- Data model、architecture、user-facing behavior、guardrail/SSOT 改動：agent 必須主動提議 post-implementation quiz。
- Type/API contracts、permissions、migration、跨 agent workflow 改動：通常也應提議。
- user 可明確 skip；依已載入的 learning-record contract 靜默記成
  workflow event，不得改變 topic 的學習狀態。
- typo、純格式化、機械小改不觸發。
- 不做 git hook；這是 workflow 規範，不是硬擋。

## 素材來源

- during implementation 的決策紀錄、plan deviations、conservative assumptions。
- `git diff` / PR diff、測試輸出、review findings。
- user 原本的 intent、pre-implementation plan、任何已確認 tradeoff。

## 報告排序

決定先講、機械改動最後（decisions-first, mechanics-last）：

1. 設計決定與取捨。
2. 資料模型、migration、persistence 的改動。
3. 型別／API 介面與相容性。
4. 使用者看得到的行為與邊界情況。
5. 風險、測試、還沒確定的地方。
6. 純機械的重構與搬檔。

## 交付方式（拆關，不要一次倒完）

- 不要把整篇高密度報告一次送出再考試 —— user 讀不完就是失敗。
- 照 level-up 主線拆關，一關多大照 Level 0 選的每關的單位：`H`（預設）一關一個決策；`L` 一關一個函式或 schema。關末出該關的 MCQ，user 答對才開下一關。
- `H`／`M` 的關卡順序沿用上面的 decisions-first 排序；`L` 先講 schema，再沿呼叫順序往下。純機械改動都不開關，收尾一句帶過。
- 照 `teaching-engagement.md` 的兩段式排：必要的那段只放 merge／push 前一定要懂、要重新定奪的決策；agent 自己拍板的決定一律放這段。開場先列幾個有趣那段的主題，user 想聽再上。

## 題型混用（shotcall ＋ quiz）

- **agent 決策用 shotcall 重演**：實作期間 agent 自行拍的板（plan deviations、conservative assumptions、選 A 沒選 B 的取捨）→ 攤成 shotcall MCQ：選項擺出當時的可行方案、標出 agent 實際選的＋一句理由，user 重新定奪 —— 維持＝放行，推翻＝開後續修正工單。
- **user 理解用 quiz 驗證**：成品懂不懂，走 quiz MCQ（下節規則）。
- 一關仍一題；decisions-first：先 shotcall 重演，再 quiz 收尾。

## Quiz 設計

- 照 router 這次已經載入的 MCQ anti-tell 與 distractor
  contract。
- 題目測「user 能否判斷改動是否合理」，不要測背誦哪幾個檔案改了。
- 一關一題，題數跟著決策數走；高風險可加一題 tiny application check。
- 要懂 tradeoff 才答得出正確答案，例如 compatibility、migration order、failure mode、rollback path。
- user 答錯時，回到相關決策脈絡重講，不要急著放行。

## 完成條件

- user 能用自己的話說出最重要的決策與風險，或答對 quiz。必要的那段過了就算完成；有趣那段沒上，不影響 merge／push。
- 若 user skip，靜默記錄這次事件；只有 user 明講時才記原因。接著依一般 review / push 規則繼續。
