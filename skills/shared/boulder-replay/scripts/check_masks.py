"""Flag empty frames and abrupt area changes in one continuous shot of one person."""

import argparse
import math
from pathlib import Path
from statistics import median


def find_mask_issues(areas, fps=60, threshold=0.20):
    """Yield (zero-based frame, reason, fractional change) for visual review."""
    if not math.isfinite(fps) or fps <= 0:
        raise ValueError("fps must be positive and finite")
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("threshold must be positive and finite")

    values = [float(area) for area in areas]
    if not values or any(not math.isfinite(area) or area < 0 for area in values):
        raise ValueError("expected a nonempty sequence of finite, non-negative areas")

    # Compare with a local baseline, not the previous (possibly broken) frame.
    radius = max(1, round(fps / 6))
    for frame, area in enumerate(values):
        if not area:
            yield frame, "blank", -1.0
            continue
        window = values[max(0, frame - radius):frame + radius + 1]
        reference = median(value for value in window if value > 0)
        change = (area - reference) / reference
        if abs(change) >= threshold:
            yield frame, "shrink" if change < 0 else "growth", change


def mask_areas(path):
    """Read an alpha mask one frame at a time, without changing the source."""
    import numpy as np

    if path.suffix.lower() != ".npy":
        raise ValueError("expected an uncompressed .npy file")
    masks = np.load(path, allow_pickle=False, mmap_mode="r")
    if (not isinstance(masks, np.ndarray) or masks.ndim != 3
            or masks.dtype != np.uint8 or 0 in masks.shape):
        raise ValueError("expected nonempty uint8 masks shaped (frames, height, width)")
    for frame in masks:
        yield np.count_nonzero(frame >= 128)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mask", type=Path, help="uint8 alpha masks (0–255) in a .npy file")
    parser.add_argument("--fps", type=float, default=60, help="mask frame rate (default: 60)")
    parser.add_argument("--threshold", type=float, default=0.20,
                        help="minimum fractional area change (default: 0.20)")
    args = parser.parse_args()
    found = False
    try:
        for frame, reason, change in find_mask_issues(mask_areas(args.mask), args.fps, args.threshold):
            print(f"frame={frame} time={frame / args.fps:.3f}s reason={reason} change={change:+.1%}")
            found = True
    except ImportError:
        parser.error("NumPy is required to read .npy masks")
    except (EOFError, OSError, ValueError) as exc:
        parser.error(str(exc))
    return int(found)


if __name__ == "__main__":
    raise SystemExit(main())
