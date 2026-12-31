"""Block a video that ends on someone who has stopped moving, as in a freeze frame."""
import argparse
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

import cv2 as cv
import numpy as np

W, H, RATE, SECONDS = 360, 640, 10, 4
HOLD = .8  # A shorter hold reads as a beat, not as a freeze.
# The biggest patch that may still change. Lights blinking around a person Vision has found may be
# bigger, as long as nothing larger moves inside the person's box or anywhere in the picture.
STILL, STILL_WITH_PERSON = .001, .01

# Vision ships with macOS and works offline, so the picture never leaves this computer.
VISION = """
ObjC.import("Vision");
function run([path]) {
  const people = $.VNDetectHumanRectanglesRequest.alloc.init;
  people.upperBodyOnly = false;
  people.usesCPUOnly = true;  // Agent sandboxes cannot reach the Neural Engine.
  const picture = $.VNImageRequestHandler.alloc.initWithURLOptions(
    $.NSURL.fileURLWithPath(path), $());
  if (!picture.performRequestsError($([people]), null)) return "[]";
  return JSON.stringify(people.results.js.map(({boundingBox: {origin, size}}) =>
    [origin.x, 1 - origin.y - size.height, origin.x + size.width, 1 - origin.y]));
}
"""


def tail(path, end=None):
    """Read the seconds before `end`, or before the end of the file, as small grey pictures."""
    if end is not None and not end > 0:
        raise ValueError("--card needs the second where the card starts")
    span = ["-sseof", f"-{SECONDS}"] if end is None else [
        "-ss", f"{max(0, end-SECONDS)}", "-t", f"{min(end, SECONDS)}"]
    raw = sp.check_output([
        "ffmpeg", "-v", "error", "-nostdin", *span, "-i", str(Path(path).resolve()),
        "-map", "0:V:0", "-vf", f"fps={RATE},scale={W}:{H}:force_original_aspect_ratio=decrease"
        f":flags=area,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,format=gray", "-f", "rawvideo", "-"])
    if not raw:
        raise ValueError(f"No pictures there in {path}")
    pictures = np.frombuffer(raw, np.uint8).reshape(-1, H, W)
    if end is not None and len(pictures) < (min(end, SECONDS)-.5)*RATE:
        raise ValueError(f"{path} is over before second {end}")
    return pictures


def find_people(picture):
    """Box the people Vision sees. Empty without macOS, and small climbers are often missed."""
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"last.png"
        cv.imwrite(str(path), picture)
        try:
            found = json.loads(sp.check_output(
                ["osascript", "-l", "JavaScript", "-e", VISION, str(path)],
                stderr=sp.DEVNULL, timeout=30))
        except (OSError, ValueError, sp.SubprocessError):
            return []
    boxes = [[round(min(max(v, 0), 1)*size) for v, size in zip(box, (W, H, W, H))] for box in found]
    return [(x, y, right, bottom) for x, y, right, bottom in boxes if right-x > 9 and bottom-y > 9]


def level(picture):
    """Even out brightness and contrast, so a fade does not count as movement."""
    soft = cv.GaussianBlur(picture, (3, 3), 0).astype(np.float32)
    return np.clip((soft-soft.mean())/max(soft.std(), 1)*50+120, 0, 255).astype(np.uint8)


def outside(a, b):
    """How far each pixel of `a` falls outside the range of the nine around it in `b`."""
    near = np.ones((3, 3), np.uint8)
    return np.maximum(cv.subtract(cv.erode(b, near), a), cv.subtract(a, cv.dilate(b, near)))


def follow(now, then, points, guess):
    """Find the points of `now` in `then`. Return them and the one push, pan or turn they share."""
    look = dict(winSize=(17, 17), maxLevel=3, flags=cv.OPTFLOW_USE_INITIAL_FLOW)
    found, _, _ = cv.calcOpticalFlowPyrLK(now, then, points, guess.copy(), **look)
    back, _, _ = cv.calcOpticalFlowPyrLK(then, now, found, points.copy(), **look)
    good = np.linalg.norm(back-points, axis=2)[:, 0] < .3
    drift = None
    if good.sum() >= 12:
        drift, _ = cv.estimateAffinePartial2D(points[good], found[good], method=cv.LMEDS)
    return found, drift


def changes(now, then, drift):
    """Mark what neither the shared drift (the still) nor staying put (a title on it) explains."""
    gaps = []
    for move in (np.eye(2, 3), drift):
        if move is not None:
            lined = cv.warpAffine(then, move, (W, H), now.copy(), borderMode=cv.BORDER_TRANSPARENT,
                                  flags=cv.INTER_LINEAR | cv.WARP_INVERSE_MAP)
            gaps.append(np.minimum(outside(now, lined), outside(lined, now)))
    return cv.morphologyEx((np.min(gaps, axis=0) > 14).astype(np.uint8), cv.MORPH_CLOSE,
                           np.ones((5, 5), np.uint8))


def held(pictures):
    """Return (seconds the last visible picture stood still, seconds left after it, people in it)."""
    contrast = pictures.reshape(len(pictures), -1).std(1)
    last = int(np.nonzero(contrast >= np.percentile(contrast, 90)/2)[0][-1])
    after = (len(pictures)-1-last)/RATE
    now = level(pictures[last])
    points = cv.goodFeaturesToTrack(now, 250, .01, 9)
    if points is None:  # Nothing to follow in a blank picture.
        points = np.zeros((1, 1, 2), np.float32)
    people = find_people(pictures[last])
    limit = STILL_WITH_PERSON if people else STILL
    found, steps = points, 0
    for picture in pictures[:last][::-1]:
        then = level(picture)
        found, drift = follow(now, then, points, found)
        changed = changes(now, then, drift)
        for x, y, right, bottom in [(0, 0, W, H), *people]:
            _, _, stats, _ = cv.connectedComponentsWithStats(changed[y:bottom, x:right])
            if max(stats[1:, cv.CC_STAT_AREA], default=0) >= limit*(right-x)*(bottom-y):
                return steps/RATE, after, people
        steps += 1
    return steps/RATE, after, people


def problem(path, card=None):
    """Describe a frozen ending, or return None when the video may go out.

    `card` is the second where a title card or an empty wall takes over. The last picture may then
    stand still as long as nobody is in it, and the seconds before the card are checked instead.
    """
    seconds, after, people = held(tail(path))
    if seconds >= HOLD and (people or card is None):
        where = f"片尾倒數 {seconds+after:.1f} 秒起，畫面停住 {seconds:.1f} 秒"
        if people:
            return f"{where}，裡面有人。重剪，讓人一直動到最後。"
        return (f"{where}。裡面有人就重剪，讓人一直動到最後。如果是字卡、感謝字幕、空牆或黑畫面，"
                "用 --card 寫明它從第幾秒開始（Python 用 card=秒數），改查那之前的畫面。")
    if card is not None:
        seconds, after, _ = held(tail(path, card))
        if seconds >= HOLD:
            return (f"第 {card-after-seconds:.1f} 秒起，畫面停住 {seconds:.1f} 秒才換成字卡或空牆。"
                    "重剪，讓人一直動到最後。")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("--card", type=float, metavar="SECONDS",
                        help="When the title card or empty wall at the end starts")
    args = parser.parse_args()
    try:
        issue = problem(args.video, args.card)
    except sp.CalledProcessError:  # FFmpeg has already said why.
        parser.error(f"Cannot read {args.video}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if issue:
        print(issue)
    return int(bool(issue))


if __name__ == "__main__":
    raise SystemExit(main())
