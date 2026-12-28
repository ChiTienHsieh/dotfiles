"""Normal-speed edit lists on a common integer frame grid, with half-open cuts."""
from bisect import bisect_right
from fractions import Fraction
from itertools import pairwise
from math import isfinite


def source_indices(pts, time_base, frames, *, fps=60, rounding="near"):
    """Map output frames to zero-based display indices (FFmpeg fps:round=near or down).

    Use integer presentation ticks in display order, with time_base as a rational
    string or Fraction. The first picture is time zero. Pass the actual output
    count because the time of the last frame alone does not give its duration.
    """
    if type(fps) is not int or fps <= 0 or rounding not in ("near", "down"):
        raise ValueError("Use a positive integer editing rate and near or down rounding")
    ticks = list(pts)
    step = Fraction(time_base) * fps
    if (not ticks or type(frames) is not int or frames < 0 or step <= 0
            or any(type(t) is not int for t in ticks)
            or any(a >= b for a, b in pairwise(ticks))):
        raise ValueError("Expected increasing integer timestamps and a positive time base and rate")
    n, d = step.numerator, step.denominator
    half = d if rounding == "near" else 0
    slots = [(2 * (t - ticks[0]) * n + half) // (2 * d) for t in ticks]
    return [bisect_right(slots, i) - 1 for i in range(frames)]


class Timeline:
    """(unique shot name, source ID, first frame, exclusive stop) after FPS alignment."""

    def __init__(self, shots, *, fps=60):
        if type(fps) is not int or fps <= 0:
            raise ValueError("Use a positive integer editing rate")
        self.fps = fps
        self._shots = {}
        self._starts = []
        self._length = 0
        for name, source, start, stop in shots:
            if not isinstance(name, str) or not name.strip() or name in self._shots:
                raise ValueError("Give every shot a distinct name, including replays")
            if type(start) is not int or type(stop) is not int or not 0 <= start < stop:
                raise ValueError(f"Invalid source interval for {name}")
            self._starts.append(self._length)
            self._shots[name] = (source, start, stop, self._length)
            self._length += stop - start
        if not self._shots:
            raise ValueError("Supply at least one shot")
        self._names = tuple(self._shots)

    def __len__(self):
        return self._length

    def locate(self, frame):
        """Return shot, source and aligned source frame for one output frame."""
        if type(frame) is not int or not 0 <= frame < len(self):
            raise IndexError(frame)
        name = self._names[bisect_right(self._starts, frame) - 1]
        source, start, _, offset = self._shots[name]
        return name, source, start + frame - offset

    def seconds(self, name, source_seconds):
        """Place a source cue (or its exclusive end) without rounding the audio."""
        _, start, stop, offset = self._shots[name]
        if not isfinite(source_seconds) or not start/self.fps <= source_seconds <= stop/self.fps:
            raise ValueError(f"Cue outside {name}")
        return source_seconds + (offset - start)/self.fps
