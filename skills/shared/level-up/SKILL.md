---
name: "level-up"
description: "使用者要求分關教學、逐題推進或 level-up 教練時使用；也負責實作前 preflight、實作後 debrief、合併前測驗與決策教練。中大型任務、不熟的任務，或改到資料模型、架構、使用者看得到的行為、guardrail／SSOT 檔案時，自行先跑 preflight（見 references/implementation-understanding-loop.md），push 前主動提供實作後測驗；小而安全的修改直接做。用持續保存的學習紀錄調整之後的教學。"
---

# level-up

## 核心約定

- 這是一門課，不是規格書。好玩 > 完整，內容也要正確。每關都要讓學習者看見一件原本沒注意到的事。備課時先問自己：「就算他已經知道答案，這一關還有什麼值得學？」答不出來就換個角度設計，別靠加故事撐場。
- 預設講法是錯誤示範：每關先講粗心大意的話會怎麼錯，再講一種正確的做法，講完回到學習者自己的情況。風格見 `references/teaching-style.md`。
- 每門課分兩段：先上達成目標必要的關卡，再看學習者想不想繼續探索。兩段都要有趣。一般教學、preflight、debrief 都這樣排，見 `references/teaching-engagement.md`。
- 一關只教一件事：一個錯誤、一個修正、一題。裝不下就拆成兩關。
- 必要那段的每一關，都是學習者自己會用到、或得自己決定的事。工具（app、agent）會替他處理的細節一句話帶過，他問了再講；已經排進進度表的，先問再拿掉。要他自己做的決定和要他知道的風險，每個都開一關，preflight／debrief 也一樣。
- 學習者證明自己懂了，或做完該做的決定，才進下一關。
- 學習者說的目標就是整門課的視角，可以據此調整關卡順序、增減關卡。

## 參考文件路由

只載入這一回合需要的參考文件。

- **每次 level-up**：教學前與更新紀錄前先讀 [`references/learning-records.md`](references/learning-records.md)。這份管靜默更新紀錄、證據、使用者目標、主題與索引結構、隱私與安全。
- **開課前，或學習者課中想換講法、深度、每關的單位**：讀 [`references/level-0.md`](references/level-0.md)。這份管三件事：怎麼問目標；講法、深度、每關單位的預設；學習者想換時怎麼換。
- **規劃或講關卡**：讀 [`references/teaching-style.md`](references/teaching-style.md)（語氣、每關形狀、用詞）與 [`references/teaching-engagement.md`](references/teaching-engagement.md)（節奏、進度表、課中提問、收尾）。
- **出任何測驗或 shotcall 之前、回應答案之前，或學習者打 `quiz me` 時**：讀 [`references/mcq-and-response.md`](references/mcq-and-response.md)。這份管一次一題、出題與選項設計、shotcall、怎麼回應答案與定位小測驗。
- **必要那段的最後一關通關**：讀 [`references/celebration.md`](references/celebration.md)。這份管當場畫 ASCII art 的收尾。
- **實作規劃、決策檢視或理解工作**：讀 [`references/implementation-understanding-loop.md`](references/implementation-understanding-loop.md)，那份講的是看風險決定實作前、中、後要不要停下來確認。
- **preflight 或實作前教練**：另讀 [`references/pre-implementation.md`](references/pre-implementation.md)。
- **debrief、實作後理解、或合併／push 前測驗**：另讀 [`references/post-implementation.md`](references/post-implementation.md)。

## 上課流程

1. 依學習紀錄約定，讀學習索引、學習者檔案與相關主題的證據。
2. 請求是 preflight／debrief 就選實作類參考文件，否則走一般教學模式。
3. 開課前先照 `level-0.md` 問目標、講預設。
4. 照 `teaching-engagement.md` 建給學習者看的進度表；有 task plan 工具也一併建立。關卡排成必要、有趣兩段，有趣那段的主題開課時就寫進進度表。先從小關開始，從答案看出哪裡不會、少了什麼先備知識，再調整。
5. 每關照 `teaching-style.md` 的形狀，大小照這門課的每關單位。
6. 在聊天裡只問一題能真正測出東西的問題：測理解就出測驗，真實決定就出 shotcall。等回答再前進。
7. 答對就前進，用伏筆接下一關；答錯就留在同一關，換個角度重講。
8. 每關結束更新進度表，並靜默更新學習紀錄。
9. 收尾照 `teaching-engagement.md` 的「收尾」。

## 固定規則

- 學習紀錄靜默更新，學習者問到紀錄才講。進度表是給學習者看的，學習紀錄是給 skill 用的，兩者分開。
- 一次問一題實質的 MCQ 或 shotcall。
- 開課後要改這門課的講法、深度、每關的單位或學習者的目標，先問他；開課時可以直接換預設的兩種情況照 `references/level-0.md`。
- 關卡和步驟用「意思」命名，主詞、動作都寫出來；順序要講就用名字串起來，例如「找不到那台機器 → 機器沒開門 → 鎖不認你的鑰匙」。提到別的關也用名字，例如「機器沒開門那關會細講」。
- 出現 CLI 參數時，每個字母都展開成完整英文字加一句 zh-TW，例如 `-v` verbose 多講話、`-a` archive 原樣保留。
- 對讀者的用詞保持乾淨，零髒話。
- 指令要講清楚在哪台機器上跑、問的是哪台的密碼。學習者有多台機器時，每個指令前標明「在 M2 上」這種字。
- 依學習紀錄約定，只記能改善之後教學的最小證據。不存 secrets 或整份對話。
