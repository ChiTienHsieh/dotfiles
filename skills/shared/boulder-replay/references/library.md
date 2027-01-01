# 共用剪輯庫 boulder_replay

兩個工具都讀技能裡的 [Python 原始碼](../scripts/boulder_replay/)。把 `skill` 設為正在使用的 `SKILL.md` 所在目錄。從影片的工作目錄執行，不必把模組複製進去，也不用改全域的 Python 設定。

```sh
# Codex 的例子。Claude 改用 "$HOME/.claude/skills/boulder-replay"。
skill="$HOME/.codex/skills/boulder-replay"
PYTHONPATH="$skill/scripts" python3 edit.py
```

Python 3.10 以上。時間軸、字幕時間、`media.probe` 和 `media.verify` 只用標準函式庫；讀寫影片另需 FFmpeg 和 ffprobe。要畫字幕，加 Pillow、fontconfig 和技能指定的字型；做特效或輸出預覽（會檢查片尾）加 NumPy 和 OpenCV；混音加 NumPy，處理人聲、控制動態或比對聲音再加 SciPy。已有專案環境就沿用。另開環境的例子：

```sh
PYTHONPATH="$skill/scripts" uv run --no-project --with pillow --with numpy --with opencv-python-headless --with scipy python edit.py
```

## 先定一份時間軸

以下用兩個假想鏡頭示範。素材先依時間戳對齊同一幀率，起點算進去，終點不算。重播同一段時換鏡頭名稱，不用複製原片。

```python
from boulder_replay import Timeline, source_indices
from boulder_replay.captions import stages

cut = Timeline([("wide", "A", 60, 180), ("close", "B", 30, 150)], fps=60)
assert len(cut) == 240
assert cut.locate(120) == ("close", "B", 30)
cue = {"chunks": [[cut.seconds("close", .75), "再高一點，"],
                  [cut.seconds("close", 1.25), "就到了！"]], "end": 3.9}
assert stages(cue)[0] == (2.25, 2.75, "再高一點，就到了！", "再高一點，")
```

- `cut.locate(格數)` 回傳鏡頭、素材代號、對齊後的素材格數。`cut.seconds(鏡頭, 原片秒數)` 把原片的起音換成剪輯時間，不把聲音四捨五入到整格。這份時間軸用於原速剪接；變速、定格和轉場要由各片另做時間對應。
- 原片幀距不固定，且需要讀取原始逐格資料時，用 `source_indices(pts, time_base, frames, fps=60, rounding="near")`。傳入依顯示順序排列的整數時間戳、每刻幾秒（如 `"1/600"`）、**這段素材對齊後的總格數**。以首格為零，回傳各格對應的原始畫格索引。要和實際的 FFmpeg 濾鏡一致；標準 `render.py` 用的是 `rounding="down"`。不要對已經對齊的畫面再套一次。

## 字幕和畫面

- [seven.tiles](../scripts/seven.py) 畫 7. 的粉紅框；`captions.friend_tiles(cue, "TW", width=432)` 畫白底岩友對話，至多兩行，可手動用 `\n` 換行。都回傳「起秒、迄秒、Pillow 透明圖」。先算好每個狀態，再從第一個字開始逐段顯示，同一段只畫一次。改用自訂版面就直接讀 `stages`。預覽和正式版用同一份起音資料，寬度填當次畫面寬度。標準 `render.py` 的 `speech` 格式不變。
- [effects](../scripts/boulder_replay/effects.py) 用 OpenCV 的 8 位元 BGR 畫面和 BGRA 透明圖層。色筆填 RGB。下面延續前例，以合成畫面試排。疊字在推鏡之後，避免字跟著岩牆縮放。

```python
import cv2
import numpy as np
from boulder_replay import captions, effects

frame = np.zeros((768, 432, 3), dtype=np.uint8)
tiles = [(a, b, cv2.cvtColor(np.asarray(tile), cv2.COLOR_RGBA2BGRA))
         for a, b, tile in captions.friend_tiles(cue, width=frame.shape[1])]
t = 2.6
frame = effects.zoom(frame, 1.05, center=(201, 380))
effects.ring(frame, 201, 380, 32, 18, (255, 230, 120), progress=effects.ease((t-2.2)/.5))
for start, end, tile in tiles:
    if start <= t < end:
        effects.dim(frame, 100 + tile.shape[0]//2, 45, .35*effects.fade(t, 2.25, 3.9))
        effects.over(frame, tile, 20, 100)
```

- `effects.chalk`、`ring`、`dim`、`over` 直接改傳入的畫面；`zoom`、`isolate` 回傳新畫面。`effects.isolate(frame, other, person=person, keep=keep)` 只把 `other` 選到的岩點轉灰階，保留人物和可用造型。三張遮罩都要跟當格對齊，單通道 `uint8`，255 全選，0 不選。它不會猜路線、追蹤手腳或補齊漏掉的人物遮罩。沿用 [check_masks.py](../scripts/check_masks.py) 找異常格，再逐格看邊緣。
- 別把 10 位元 HDR 原片降成 8 位元再當正式版。HDR 可沿用透明圖層（`hdr=True`）和幾何位置，依正式版色彩流程合成。

## 混音和輸出

先用 `from boulder_replay import audio, media` 匯入需要的模組。

- 原音有低頻雜音時，可試 `audio.voice(room)` 讓說話聲更清楚。忽大忽小時再試 `audio.compress(room, threshold=-16, ratio=3)`。混完用 `audio.limit(dest, ceiling=-2)` 留出峰值空間。這三個函式都回傳新陣列，預設每秒 48,000 個樣本，其他取樣率要傳 `rate`。這些是可選的處理方式，先和原音比較，編碼後再聽一次。
- `audio.mix_into(dest, clip, at=2, start=.5, end=1.5, gain=[(0, -9), (.3, -3), (.9, -12)], rate=48000)`：在第 2 秒混入原音的 0.5 到 1.5 秒。兩邊用同取樣率、同聲道數的浮點陣列，第一維是樣本。音量控制點相對於這段聲音的開頭，單位是秒和分貝；也可只給一個分貝數。超過目的音軌尾端會截短，回傳實際混入的樣本數。混完再檢查峰值。標準混音仍用 [mix.py](../scripts/mix.py)。
- `lag, match = audio.alignment(reference, actual)`：用同取樣率、等長的單聲道片段比對同一聲響。正值表示成片晚了 `lag` 個樣本。相關性低、重複鼓點或只有背景聲時別只看數字；回到畫面檢查動作對拍。
- `media.preview("edit.mp4", "v0.1.0 預覽.mp4")` 用已合成、方向正確、正方形像素、標為 Rec.709 的 SDR 影片。無聲影片可加 `mix="mix.wav"` 指定已對好的完整混音。預設寬 360、每秒 24 格、保留比例，Mac 硬體編碼失敗會報錯。輸出前先做[片尾檢查](../SKILL.md#片尾讓人一直動)，畫面停住就報錯。片尾是字卡、感謝字幕或空牆時，用 `card=59.8` 寫明它從第幾秒開始。相容性或硬體限制的選項見 [預覽規則](../SKILL.md#先看預覽)。不覆寫檔案，不直接轉 HDR。
- `media.probe(path)` 回傳影像軌、秒數、平均幀率、聲音軌。自訂輸出用 `media.verify(path, len(cut), cut.fps)` 檢查同幀率的成片長度、音畫起點並完整解碼計格。這不代表台詞、動作或音樂已對拍。Dolby Vision 的壓檔設定，還有格式和逐格資訊的驗證，都在 [dolby.py](../scripts/dolby.py)，用法見[保留 iPhone 的 Dolby Vision](../SKILL.md#保留-iphone-的-dolby-vision)。
