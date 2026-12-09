# Post-Implementation Mode（口語：debrief）

目標是讓 user 在 merge/push 前理解關鍵決策。

## 觸發規則

- Data model、architecture、user-facing behavior、guardrail/SSOT 改動：agent 必須主動提議 post-implementation quiz。
- Type/API contracts、permissions、migration、跨 agent workflow 改動：通常也應提議。
- user 可以 skip；skip 了學習紀錄和主題狀態維持原樣，接著依一般 review / push 規則繼續。
- typo、純格式化、機械小改直接做。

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

## 交付方式：拆關

- user 一次讀不完整篇報告，所以照 level-up 主線拆關，一關多大照開課時定的每關單位：預設一關一個決策；以函式為單位就一關一個函式或 schema。關末出該關的 MCQ，user 答對才開下一關。
- 以決定或流程為單位時，關卡順序沿用上面的 decisions-first 排序；以函式為單位時先講 schema，再沿呼叫順序往下。純機械改動收尾一句帶過。
- 照 `teaching-engagement.md` 的兩段式排：必要的那段只放 merge／push 前一定要懂、要他重新決定的事；agent 自己做的決定一律放這段。開場先列幾個有趣那段的主題，user 想聽再上。

## 題型混用（shotcall ＋ quiz）

- **agent 決策用 shotcall 重演**：實作期間 agent 自己做的決定（plan deviations、conservative assumptions、選 A 沒選 B 的取捨）改寫成 shotcall MCQ：選項擺出當時的可行方案、標出 agent 實際選的＋一句理由，讓 user 重新決定。維持原本的選擇就是放行，推翻就多一件之後要修的事。
- **user 理解用 quiz 驗證**：成品懂不懂，走 quiz MCQ（下節規則）。
- 一關仍一題；decisions-first：先 shotcall 重演，再 quiz 收尾。

## Quiz 設計

- 出題與錯誤選項的規則照 `mcq-and-response.md`。
- 題目測「user 能否判斷改動是否合理」。
- 一關一題，題數跟著決策數走；高風險可加一題 tiny application check。
- 要懂 tradeoff 才答得出正確答案，例如 compatibility、migration order、failure mode、rollback path。
- user 答錯時，回到相關決策脈絡重講。

## 完成條件

- user 能用自己的話說出最重要的決策與風險，或答對 quiz。必要的那段過了，debrief 就算完成；有趣那段可以等 merge／push 之後再上。
