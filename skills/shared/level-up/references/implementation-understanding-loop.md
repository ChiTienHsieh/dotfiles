# Implementation Understanding Loop

這是 `level-up` 的 implementation mode 總覽。它把任務切成 pre / during / post 三段，用來把還不知道的事挖出來、留下決策脈絡、確認 user 在 merge/push 前真的懂關鍵改動。

## 何時觸發

- 陌生 codebase、陌生技術、長任務、多 agent 接力。
- 會改 data model、type/API contracts、architecture、user-facing behavior。
- guardrail / SSOT / prompt / skill / workflow 這類會改變 agent 行為的檔案。
- user 明確要求 implementation plan、decision review、post-implementation note、merge-readiness quiz。

## 直接做的情況

- typo、純格式化、機械 rename、低風險小 patch。
- user 已明確要求只做小範圍修補，且沒有架構或使用者可見決策。
- 已有清楚 spec、diff 很小、review 不需要額外理解材料。

## 共同原則

- **Decisions-first, mechanics-last**：先放 user 最可能想改或想審的決策（設計取捨、data model、type/API contracts、user-facing behavior），機械性重構放最後。

## 三段如何串起來

- **Pre**：把 unknown unknowns 變成可決策的 known unknowns，產出 decisions-first implementation plan。
- **During**：如果偏離 plan、做保守假設、或遇到會影響 review 的決策，記在既有 PR body / report / handoff note；長任務或多 agent 接力才開獨立 notes。記這些是一般實作行為，不算教學；debrief 要出題時才拿這些紀錄當素材。
- **Post**：用 during 的決策紀錄加上 diff 當素材，產出 decisions-first 理解報告與 quiz。
